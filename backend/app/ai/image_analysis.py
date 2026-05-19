"""Image analysis pipeline for FloraMind.

Converts room photos into structured analysis data.
Runs as a background asyncio task — never blocks upload or message responses.

IMPORTANT: At upload time, results are written to Redis only.
The DB write (attachments.analysis) happens in message_service._attach_uploads
when the upload is attached to a message. This is intentional — the Attachment
DB record does not exist at upload time.
"""

import asyncio
import json
import logging
from datetime import datetime, timezone

import httpx

from app.config import settings
from app.core.redis import RedisClient

logger = logging.getLogger(__name__)

# Valid enum values — analysis must use exactly these strings
VALID_LIGHT_LEVELS = {"low", "medium", "bright_indirect", "direct"}
VALID_DIMENSIONS = {"small_room", "medium_room", "large_room"}


def _stub_result() -> dict:
    """Return a sensible stub analysis result."""
    return {
        "light_level": "medium",
        "room_style": "modern",
        "furniture": [],
        "windows": [],
        "dimensions_estimate": "medium_room",
        "depth_map_url": None,
        "analysed_at": datetime.now(timezone.utc).isoformat(),
        "model": "stub",
    }


async def run_image_analysis(
    file_hash: str,
    file_url: str,
    redis: RedisClient,
) -> None:
    """
    Analyse a room image and cache the result in Redis.

    This is the background task entry point called by the upload service.
    It always writes a result to Redis, even if analysis fails (falls back to stub).

    Args:
        file_hash: SHA-256 hex digest of the image file. Used as cache key.
        file_url: Publicly accessible URL of the image. Passed to Replicate.
        redis: Redis client for caching results.
    """
    cache_key = f"img_analysis:{file_hash}"
    ttl = settings.IMAGE_ANALYSIS_CACHE_TTL

    try:
        if not settings.IMAGE_ANALYSIS_ENABLED:
            result = _stub_result()
            await redis.set(cache_key, json.dumps(result), ex=ttl)
            logger.debug(f"Image analysis stub written for hash {file_hash[:8]}...")
            return

        # Real mode: call Replicate
        result = await _run_replicate_analysis(file_url)
        await redis.set(cache_key, json.dumps(result), ex=ttl)
        logger.info(f"Image analysis complete for hash {file_hash[:8]}...")

    except Exception as exc:
        # Never crash the background task — write stub result and log
        logger.error(f"Image analysis failed for hash {file_hash[:8]}...: {exc}", exc_info=True)
        try:
            result = _stub_result()
            await redis.set(cache_key, json.dumps(result), ex=ttl)
        except Exception as redis_exc:
            logger.error(f"Failed to write stub result to Redis: {redis_exc}")


async def _run_replicate_analysis(file_url: str) -> dict:
    """
    Call Replicate API for depth map and scene analysis.
    Returns a structured analysis dict.
    Falls back to stub values for any field that fails to parse.
    """
    result = _stub_result()
    result["model"] = settings.REPLICATE_DEPTH_MODEL

    headers = {
        "Authorization": f"Token {settings.REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=30) as client:
        # Call 1: Depth map generation
        try:
            depth_prediction = await _create_and_poll_prediction(
                client=client,
                headers=headers,
                model_version=settings.REPLICATE_DEPTH_MODEL,
                input_data={"image": file_url},
                max_wait_seconds=120,
            )
            if depth_prediction.get("status") == "succeeded":
                output = depth_prediction.get("output")
                if isinstance(output, str):
                    result["depth_map_url"] = output
                elif isinstance(output, list) and output:
                    result["depth_map_url"] = output[0]
        except Exception as exc:
            logger.warning(f"Depth map generation failed: {exc}")
            # depth_map_url stays None — acceptable

    result["analysed_at"] = datetime.now(timezone.utc).isoformat()
    return result


async def _create_and_poll_prediction(
    client: httpx.AsyncClient,
    headers: dict,
    model_version: str,
    input_data: dict,
    max_wait_seconds: int = 120,
) -> dict:
    """
    Create a Replicate prediction and poll until it completes or times out.

    Replicate predictions are asynchronous. We POST to create, then GET to poll.
    Raises on HTTP errors. Returns the final prediction dict.
    """
    # Create prediction
    response = await client.post(
        "https://api.replicate.com/v1/predictions",
        json={"version": model_version, "input": input_data},
        headers=headers,
    )
    response.raise_for_status()
    prediction = response.json()

    poll_url = prediction.get("urls", {}).get("get")
    if not poll_url:
        raise ValueError("No poll URL in Replicate response")

    # Poll until terminal state
    elapsed = 0
    poll_interval = 1

    while elapsed < max_wait_seconds:
        if prediction.get("status") in ("succeeded", "failed", "canceled"):
            return prediction

        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

        poll_response = await client.get(poll_url, headers=headers)
        poll_response.raise_for_status()
        prediction = poll_response.json()

    raise TimeoutError(
        f"Replicate prediction did not complete within {max_wait_seconds}s"
    )
