import asyncio
import logging
from enum import Enum
from typing import Any
from pydantic import BaseModel
import replicate
import replicate.exceptions
from recommender.replicate.models import ReplicateErrorType, ReplicateError, ReplicateResult

logger = logging.getLogger("plant_recommender.replicate")

class ReplicateClient:

    MAX_RETRIES         = 3
    RETRY_BACKOFF_BASE  = 2   # 2, 4, 8 seconds

    def __init__(self, api_token: str):
        self.client = replicate.Client(api_token=api_token)

    # ── Sync ────────────────────────────────────────────────────────────────

    def run(
        self,
        model: str,
        input_payload: dict[str, Any],
    ) -> ReplicateResult | ReplicateError:
        attempt = 0
        last_error = None

        while attempt < self.MAX_RETRIES:
            result = self._call(model, input_payload)

            if isinstance(result, ReplicateResult):
                return result

            last_error = result
            if not result.retryable:
                logger.warning("replicate_non_retryable_error", extra={
                    "event":      "replicate_non_retryable_error",
                    "model":      model,
                    "error_type": result.error_type,
                    "detail":     result.detail,
                    "attempt":    attempt + 1,
                })
                return result

            wait = self.RETRY_BACKOFF_BASE ** attempt
            logger.warning("replicate_retrying", extra={
                "event":      "replicate_retrying",
                "model":      model,
                "error_type": result.error_type,
                "attempt":    attempt + 1,
                "wait_secs":  wait,
            })
            import time
            time.sleep(wait)
            attempt += 1

        return last_error

    def _call(
        self,
        model: str,
        input_payload: dict[str, Any],
    ) -> ReplicateResult | ReplicateError:
        try:
            output = self.client.run(model, input=input_payload)
            return self._build_result(model, output)

        except replicate.exceptions.ReplicateError as e:
            return self._map_replicate_error(model, e)
        except Exception as e:
            return ReplicateError(
                error_type=ReplicateErrorType.UNKNOWN,
                model=model,
                detail=str(e),
                retryable=False,
            )

    # ── Async ───────────────────────────────────────────────────────────────

    async def run_async(
        self,
        model: str,
        input_payload: dict[str, Any],
    ) -> ReplicateResult | ReplicateError:
        attempt = 0
        last_error = None

        while attempt < self.MAX_RETRIES:
            result = await self._call_async(model, input_payload)

            if isinstance(result, ReplicateResult):
                return result

            last_error = result
            if not result.retryable:
                logger.warning("replicate_non_retryable_error", extra={
                    "event":      "replicate_non_retryable_error",
                    "model":      model,
                    "error_type": result.error_type,
                    "detail":     result.detail,
                    "attempt":    attempt + 1,
                })
                return result

            wait = self.RETRY_BACKOFF_BASE ** attempt
            logger.warning("replicate_retrying", extra={
                "event":      "replicate_retrying",
                "model":      model,
                "error_type": result.error_type,
                "attempt":    attempt + 1,
                "wait_secs":  wait,
            })
            await asyncio.sleep(wait)
            attempt += 1

        return last_error

    async def _call_async(
        self,
        model: str,
        input_payload: dict[str, Any],
    ) -> ReplicateResult | ReplicateError:
        try:
            output = await self.client.async_run(model, input=input_payload)
            return self._build_result(model, output)

        except replicate.exceptions.ReplicateError as e:
            return self._map_replicate_error(model, e)
        except Exception as e:
            return ReplicateError(
                error_type=ReplicateErrorType.UNKNOWN,
                model=model,
                detail=str(e),
                retryable=False,
            )

    # ── Shared helpers ───────────────────────────────────────────────────────

    def _build_result(self, model: str, output: Any) -> ReplicateResult:
        if isinstance(output, list):
            output_url = str(output[0]) if output else ""
        else:
            output_url = str(output)
        return ReplicateResult(model=model, output=output, output_url=output_url)

    def _map_replicate_error(
        self,
        model: str,
        e: replicate.exceptions.ReplicateError,
    ) -> ReplicateError:
        detail = str(e)
        status = getattr(e, "status", None)

        if status == 429:
            return ReplicateError(error_type=ReplicateErrorType.RATE_LIMIT,  model=model, detail=detail, retryable=True)
        if status == 408:
            return ReplicateError(error_type=ReplicateErrorType.TIMEOUT,     model=model, detail=detail, retryable=True)
        if status and status >= 500:
            return ReplicateError(error_type=ReplicateErrorType.MODEL_ERROR,  model=model, detail=detail, retryable=True)
        if status and status >= 400:
            return ReplicateError(error_type=ReplicateErrorType.MODEL_ERROR,  model=model, detail=detail, retryable=False)

        return ReplicateError(error_type=ReplicateErrorType.UNKNOWN, model=model, detail=detail, retryable=False)