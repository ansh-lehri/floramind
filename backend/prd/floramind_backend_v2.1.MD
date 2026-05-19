# FloraMind Backend PRD v2.1 — Implementation Plan

> **Document Version:** 2.1 (Sub-Phase 1 — Corrected & Complete)
> **Last Updated:** 2026-03-02
> **Base Codebase:** `bkp_plant_genie_backend`
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Important Note for the Implementing Agent

Read the entire document before writing a single line of code. Every decision in this document is deliberate. Where something seems counterintuitive (e.g. file_blobs table created unconditionally, image analysis not writing to DB at upload time), the reasoning is explained inline. Do not deviate from the specified approach.

---

## Table of Contents

1. [Current State Analysis](#1-current-state-analysis)
2. [New Files to Create](#2-new-files-to-create)
3. [Files to Modify](#3-files-to-modify)
4. [Database Migrations](#4-database-migrations)
5. [Implementation Order](#5-implementation-order)
6. [Critical Architectural Decisions](#6-critical-architectural-decisions)
7. [Redis Key Reference](#7-redis-key-reference)
8. [Hard Constraints](#8-hard-constraints)
9. [Verification Checklist](#9-verification-checklist)
10. [Out of Scope](#10-out-of-scope)

---

## 1. Current State Analysis

### 1.1 What's Already Implemented — Do Not Touch

| Component | Status | Location |
|-----------|--------|----------|
| FastAPI app structure | ✅ Complete | `app/main.py` |
| All database models | ✅ Complete | `app/models/` |
| Google OAuth + anonymous auth | ✅ Complete | `app/services/auth_service.py`, `app/api/routes/auth.py` |
| Rate limiting (Redis-backed) | ✅ Complete | `app/services/rate_limiter.py` |
| WebSocket streaming + Redis PubSub | ✅ Complete | `app/api/routes/websocket.py`, `app/services/stream_manager.py` |
| Anonymous service | ✅ Complete | `app/services/anonymous_service.py` |
| Plant service | ✅ Complete | `app/services/plant_service.py` |
| User service | ✅ Complete | `app/services/user_service.py` |
| All Pydantic schemas | ✅ Complete | `app/schemas/` |
| Error handling middleware | ✅ Complete | `app/api/middleware/` |
| Docker configuration | ✅ Complete | `docker/` |
| Alembic infrastructure | ✅ Complete | `alembic/` |

### 1.2 What Needs Changes

| Component | Status | Location |
|-----------|--------|----------|
| Upload service | ⚠️ Partial | `app/services/upload_service.py` — local only, no SHA-256 hash, no backend abstraction, no analysis trigger |
| AI orchestrator | ⚠️ Replace | `app/ai/orchestrator.py` — old linear engine architecture, must be replaced with thin adapter |
| Message service | ⚠️ Bug | `app/services/message_service.py` — `_attach_uploads` creates placeholder attachments instead of reading real Redis metadata |
| Conversation service | ⚠️ Incomplete | `app/services/conversation_service.py` — missing world model read/write methods |
| Conversations route | ⚠️ Incomplete | `app/api/routes/conversations.py` — POST message endpoint exists but does not trigger AI processing |
| Mock responses | ⚠️ Update | `app/ai/mock_responses.py` — must accept SupervisorState, return world_model_updates |
| Config | ⚠️ Extend | `app/config.py` — missing new settings fields |
| Main app | ⚠️ Minor | `app/main.py` — conditional blob route registration |

### 1.3 What Does Not Exist Yet — Must Create

| Component | Location |
|-----------|----------|
| SupervisorState dataclasses | `app/ai/state.py` |
| Context Assembler | `app/ai/context_assembler.py` |
| Image Analysis | `app/ai/image_analysis.py` |
| Background AI Pipeline | `app/ai/pipeline.py` |
| Storage Backend Abstraction | `app/services/storage.py` |
| File Blob Model | `app/models/file_blob.py` |
| Blob Serving Route | `app/api/routes/blobs.py` |
| DB Migration | `alembic/versions/0002_add_ai_columns.py` |

---

## 2. New Files to Create

### 2.1 `app/ai/state.py` — State Schema Definitions

All state types for the AI pipeline. These are Python dataclasses — not Pydantic, not TypedDict. Sub-Phase 2 (LangGraph) will import and use these exact types. Do not change field names.

```python
"""AI pipeline state schemas for FloraMind.

These dataclasses define the SupervisorState passed to every AI pipeline
invocation. The context assembler populates them; the AI pipeline reads them.
Sub-Phase 2 (LangGraph) will use these exact schemas unchanged.
"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class RoomAnalysis:
    """Structured analysis of an uploaded room image."""
    light_level: Optional[str] = None          # low | medium | bright_indirect | direct
    room_style: Optional[str] = None           # free text, e.g. "scandinavian_minimal"
    furniture: list = field(default_factory=list)   # list of str labels
    windows: list = field(default_factory=list)     # list of {position, size} dicts
    dimensions_estimate: Optional[str] = None  # small_room | medium_room | large_room
    depth_map_url: Optional[str] = None        # Replicate output URL, null in stub mode
    model: Optional[str] = None               # "stub" or Replicate model identifier
    analysed_at: Optional[str] = None         # ISO 8601 timestamp


@dataclass
class WorldModel:
    """The AI pipeline's persistent domain understanding of a conversation.

    Loaded from conversations.world_model at the start of every turn.
    Written back to conversations.world_model after every turn.
    Null fields are valid — first-turn conversations start with all nulls.
    """
    current_recommendation: Optional[dict] = None   # Most recent recommendation shown
    result_history: list = field(default_factory=list)  # All prior recommendations
    room_analysis: Optional[RoomAnalysis] = None    # Structured room image analysis
    plant_candidates: list = field(default_factory=list)  # Plants from last search
    detected_spots: list = field(default_factory=list)    # Placement zones from design engine
    entities: dict = field(default_factory=dict)    # Named entities accumulated across turns
    constraints: dict = field(default_factory=dict) # User constraints accumulated across turns
    uploaded_image_url: Optional[str] = None        # URL of the most recently uploaded image
    uploaded_image_hash: Optional[str] = None       # SHA-256 of most recently uploaded image


@dataclass
class TurnSignals:
    """Objective facts about the current turn, computed by the context assembler."""
    has_new_image: bool = False          # Does this turn include an image attachment?
    image_changed: bool = False          # Is the image different from the last uploaded one?
    has_existing_session: bool = False   # Does world_model.current_recommendation exist?
    references_prior_result: bool = False  # Does the message mention a prior plant/entity?
    turn_count: int = 1                  # Number of prior assistant messages + 1


@dataclass
class SessionContext:
    """User identity and preferences for this turn."""
    user_id: str = ""
    tier: str = "anonymous"             # anonymous | free | premium
    preferences: dict = field(default_factory=dict)  # from users.preferences column


@dataclass
class SupervisorState:
    """Complete state passed to the AI pipeline for every turn.

    Populated entirely by the ContextAssembler. The AI pipeline (dummy or real)
    receives this and nothing else. The orchestrator receives the pipeline result
    and persists it.
    """
    messages: list = field(default_factory=list)        # Prior message history dicts
    session: SessionContext = field(default_factory=SessionContext)
    world_model: WorldModel = field(default_factory=WorldModel)
    turn_signals: TurnSignals = field(default_factory=TurnSignals)
    current_message: str = ""
    current_attachments: list = field(default_factory=list)  # Attachment metadata dicts
```

---

### 2.2 `app/ai/context_assembler.py` — Context Assembly

Gathers all data the AI pipeline needs from DB and Redis, assembles it into a `SupervisorState`. Pure Python — no LangGraph, no LLM, no external API calls. Only reads from DB and Redis.

```python
"""Context Assembler for FloraMind AI pipeline.

Runs before every AI pipeline invocation. Reads from DB and Redis.
Produces a fully populated SupervisorState for the pipeline to consume.
"""

import json
import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.state import (
    RoomAnalysis, SessionContext, SupervisorState, TurnSignals, WorldModel
)
from app.config import settings
from app.core.redis import RedisClient
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)


class ContextAssembler:
    """Assembles SupervisorState from DB and Redis before AI pipeline runs."""

    def __init__(self, db: AsyncSession, redis: RedisClient):
        self.db = db
        self.redis = redis

    async def assemble(
        self,
        conversation_id: str,
        user_id: str,
        tier: str,
        content: str,
        attachment_upload_ids: list[str],
    ) -> SupervisorState:
        """
        Assemble a complete SupervisorState for the current turn.

        Args:
            conversation_id: The conversation this message belongs to.
            user_id: The user sending the message.
            tier: The user's tier (anonymous, free, premium).
            content: The raw text content of the current user message.
            attachment_upload_ids: List of upload IDs attached to this message.
                These are Redis upload:{id} keys — not attachment DB record IDs.

        Returns:
            Fully populated SupervisorState ready for the AI pipeline.
        """
        conv_service = ConversationService(self.db)
        msg_service = MessageService(self.db)
        user_service = UserService(self.db)

        # Step 1: Load world model from DB
        world_model_dict = await conv_service.get_world_model(conversation_id)
        world_model = self._dict_to_world_model(world_model_dict)

        # Step 2: Load recent message history
        messages_raw, _ = await msg_service.list_for_conversation(
            conversation_id,
            limit=settings.CONTEXT_WINDOW_MESSAGES,
        )
        messages = [
            {
                "role": m.role,
                "content": m.content or "",
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages_raw
            if m.status != "failed"
        ]

        # Step 3: Load user preferences
        user = await user_service.get_by_id(user_id)
        preferences = user.preferences or {} if user else {}

        # Step 4: Process attachments — fetch from Redis, get analysis from cache
        current_attachments = []
        latest_image_url = None
        latest_image_hash = None
        assembled_room_analysis = None

        for upload_id in attachment_upload_ids:
            metadata = await self.redis.hgetall(f"upload:{upload_id}")
            if not metadata:
                logger.warning(f"Upload {upload_id} not found in Redis during context assembly")
                continue

            attachment_info = {
                "upload_id": upload_id,
                "file_url": metadata.get("url"),
                "thumbnail_url": metadata.get("thumbnail_url"),
                "mime_type": metadata.get("mime_type"),
                "file_hash": metadata.get("file_hash"),
                "dimensions": {
                    "width": int(metadata.get("width", 0)),
                    "height": int(metadata.get("height", 0)),
                },
                "analysis": None,
            }

            file_hash = metadata.get("file_hash")
            if file_hash:
                # Check Redis cache for image analysis
                cached_analysis = await self.redis.get(f"img_analysis:{file_hash}")
                if cached_analysis:
                    analysis_dict = json.loads(cached_analysis)
                    attachment_info["analysis"] = analysis_dict
                    assembled_room_analysis = self._dict_to_room_analysis(analysis_dict)

                # Track the most recent image
                mime = metadata.get("mime_type", "")
                if mime.startswith("image/"):
                    latest_image_url = metadata.get("url")
                    latest_image_hash = file_hash

            current_attachments.append(attachment_info)

        # Step 5: Compute turn signals
        has_new_image = latest_image_hash is not None
        image_changed = (
            has_new_image
            and latest_image_hash != world_model.uploaded_image_hash
        )

        has_existing_session = world_model.current_recommendation is not None

        references_prior_result = self._check_references_prior_result(
            content, world_model
        )

        # Count prior turns: number of existing assistant messages
        all_messages, _ = await msg_service.list_for_conversation(
            conversation_id, limit=200
        )
        assistant_count = sum(1 for m in all_messages if m.role == "assistant")
        turn_count = assistant_count + 1

        turn_signals = TurnSignals(
            has_new_image=has_new_image,
            image_changed=image_changed,
            has_existing_session=has_existing_session,
            references_prior_result=references_prior_result,
            turn_count=turn_count,
        )

        # If a new image was uploaded, update the world model's image tracking
        # (the pipeline will persist this via world_model_updates)
        if has_new_image and assembled_room_analysis:
            world_model.room_analysis = assembled_room_analysis

        return SupervisorState(
            messages=messages,
            session=SessionContext(
                user_id=user_id,
                tier=tier,
                preferences=preferences,
            ),
            world_model=world_model,
            turn_signals=turn_signals,
            current_message=content,
            current_attachments=current_attachments,
        )

    def _dict_to_world_model(self, data: Optional[dict]) -> WorldModel:
        """Convert a raw dict from DB to a WorldModel dataclass."""
        if not data:
            return WorldModel()
        room_analysis_data = data.get("room_analysis")
        return WorldModel(
            current_recommendation=data.get("current_recommendation"),
            result_history=data.get("result_history", []),
            room_analysis=self._dict_to_room_analysis(room_analysis_data),
            plant_candidates=data.get("plant_candidates", []),
            detected_spots=data.get("detected_spots", []),
            entities=data.get("entities", {}),
            constraints=data.get("constraints", {}),
            uploaded_image_url=data.get("uploaded_image_url"),
            uploaded_image_hash=data.get("uploaded_image_hash"),
        )

    def _dict_to_room_analysis(self, data: Optional[dict]) -> Optional[RoomAnalysis]:
        """Convert a raw dict to a RoomAnalysis dataclass."""
        if not data:
            return None
        return RoomAnalysis(
            light_level=data.get("light_level"),
            room_style=data.get("room_style"),
            furniture=data.get("furniture", []),
            windows=data.get("windows", []),
            dimensions_estimate=data.get("dimensions_estimate"),
            depth_map_url=data.get("depth_map_url"),
            model=data.get("model"),
            analysed_at=data.get("analysed_at"),
        )

    def _check_references_prior_result(self, content: str, world_model: WorldModel) -> bool:
        """
        Check if the current message references a plant or entity from prior turns.
        Simple case-insensitive substring check — sufficient for Sub-Phase 1.
        Sub-Phase 2 will replace this with LLM-based coreference resolution.
        """
        content_lower = content.lower()

        # Check entity names from world model
        for entity_name in world_model.entities.keys():
            if entity_name.lower() in content_lower:
                return True

        # Check plant names in current_recommendation
        if world_model.current_recommendation:
            plants = world_model.current_recommendation.get("plants", [])
            for plant in plants:
                name = plant.get("common_name", "")
                if name and name.lower() in content_lower:
                    return True

        return False
```

---

### 2.3 `app/ai/image_analysis.py` — Image Analysis Pipeline

Runs as a background asyncio task after upload. Never blocks the upload response. Writes results only to Redis at upload time — DB write happens later via `_attach_uploads`.

```python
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
```

---

### 2.4 `app/ai/pipeline.py` — Background Task Entry Point

The coroutine that FastAPI's `BackgroundTasks` calls. Opens its own DB session, runs the full AI pipeline, persists results. The HTTP request session is already closed by the time this runs.

```python
"""Background AI pipeline for FloraMind.

This module is the entry point for async AI processing triggered by the
conversations route. It runs after the HTTP response has been sent.

CRITICAL: This function opens its own DB session. The session from the
HTTP request lifecycle is closed before this function runs. Do not pass
a DB session in from the route handler.
"""

import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.context_assembler import ContextAssembler
from app.ai.orchestrator import AIOrchestrator
from app.core.database import AsyncSessionLocal
from app.core.redis import redis_client
from app.models.message import MessageStatus
from app.services.message_service import MessageService
from app.services.stream_manager import StreamManager

logger = logging.getLogger(__name__)


async def run_ai_pipeline(
    conversation_id: str,
    assistant_message_id: str,
    user_message_id: str,
    user_id: str,
    tier: str,
    message_content: str,
    attachment_upload_ids: list[str],
) -> None:
    """
    Run the full AI pipeline for a single conversation turn.

    Called by FastAPI BackgroundTasks after the HTTP 202 response is sent.
    Opens its own DB session. Handles all exceptions internally — never raises.

    Args:
        conversation_id: The conversation this turn belongs to.
        assistant_message_id: The pending assistant message to fill in.
        user_message_id: The user message that triggered this turn.
        user_id: The user's DB ID.
        tier: The user's tier string (anonymous, free, premium).
        message_content: The text content of the user's message.
        attachment_upload_ids: List of Redis upload IDs attached to the message.
    """
    db: AsyncSession = AsyncSessionLocal()
    stream_manager = StreamManager(redis_client)
    callback = stream_manager.create_callback(assistant_message_id, conversation_id)

    try:
        # Signal pipeline start
        await callback.emit_thinking("starting", "Starting AI pipeline...")

        # Mark assistant message as processing
        msg_service = MessageService(db)
        await msg_service.mark_processing(assistant_message_id)
        await db.commit()

        # Assemble context
        assembler = ContextAssembler(db=db, redis=redis_client)
        state = await assembler.assemble(
            conversation_id=conversation_id,
            user_id=user_id,
            tier=tier,
            content=message_content,
            attachment_upload_ids=attachment_upload_ids,
        )

        # Run orchestrator (dummy or real)
        orchestrator = AIOrchestrator(db=db, redis=redis_client)
        await orchestrator.process(
            state=state,
            callback=callback,
            conversation_id=conversation_id,
            assistant_message_id=assistant_message_id,
        )

        await db.commit()

    except Exception as exc:
        logger.error(
            f"AI pipeline failed for message {assistant_message_id}: {exc}",
            exc_info=True,
        )
        try:
            await db.rollback()
            msg_service = MessageService(db)
            await msg_service.mark_failed(assistant_message_id, str(exc))
            await db.commit()
            await callback.emit_error(
                code="PIPELINE_ERROR",
                message="An error occurred while processing your request. Please try again.",
                recoverable=True,
            )
        except Exception as cleanup_exc:
            logger.error(f"Pipeline cleanup failed: {cleanup_exc}", exc_info=True)
    finally:
        await db.close()
```

---

### 2.5 `app/services/storage.py` — Storage Backend Abstraction

Three concrete backends behind a common interface. The upload service calls only the interface — it has no knowledge of which backend is active.

```python
"""Storage backend abstraction for FloraMind file uploads.

Three backends: local filesystem, AWS S3, MySQL LONGBLOB.
Selected at startup based on STORAGE_TYPE config.
All backends share the same interface so the upload service is backend-agnostic.
"""

import hashlib
import io
import logging
import uuid
from abc import ABC, abstractmethod
from pathlib import Path

import aiofiles
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)


class StorageBackend(ABC):
    """Abstract interface for file storage."""

    @abstractmethod
    async def save(
        self,
        content: bytes,
        filename: str,
        content_type: str,
    ) -> str:
        """
        Save file content and return its publicly accessible URL.

        Args:
            content: Raw file bytes.
            filename: Desired filename (with extension).
            content_type: MIME type of the file.

        Returns:
            Publicly accessible URL string.
        """

    @abstractmethod
    async def delete(self, url: str) -> None:
        """Delete a file by its URL. Silently ignores missing files."""


class LocalStorageBackend(StorageBackend):
    """Saves files to the local filesystem. Served by FastAPI StaticFiles."""

    def __init__(self):
        self.storage_path = Path(settings.LOCAL_STORAGE_PATH)
        self.storage_path.mkdir(parents=True, exist_ok=True)

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        file_path = self.storage_path / filename
        async with aiofiles.open(file_path, "wb") as f:
            await f.write(content)
        return f"/uploads/{filename}"

    async def delete(self, url: str) -> None:
        filename = url.split("/")[-1]
        file_path = self.storage_path / filename
        if file_path.exists():
            file_path.unlink()


class S3StorageBackend(StorageBackend):
    """Saves files to AWS S3. Uses boto3 via run_in_executor for async compat."""

    def __init__(self):
        import concurrent.futures
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        self._s3 = boto3.client(
            "s3",
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            region_name=settings.AWS_REGION,
        )
        self._bucket = settings.AWS_BUCKET_NAME
        self._cdn_url = settings.CDN_URL.rstrip("/") if settings.CDN_URL else None

    def _build_url(self, key: str) -> str:
        if self._cdn_url:
            return f"{self._cdn_url}/{key}"
        return f"https://{self._bucket}.s3.{settings.AWS_REGION}.amazonaws.com/{key}"

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        import asyncio
        loop = asyncio.get_event_loop()

        def _upload():
            self._s3.put_object(
                Bucket=self._bucket,
                Key=filename,
                Body=content,
                ContentType=content_type,
            )

        await loop.run_in_executor(self._executor, _upload)
        return self._build_url(filename)

    async def delete(self, url: str) -> None:
        import asyncio
        key = url.split("/")[-1]
        loop = asyncio.get_event_loop()

        def _delete():
            try:
                self._s3.delete_object(Bucket=self._bucket, Key=key)
            except (BotoCoreError, ClientError) as e:
                logger.warning(f"S3 delete failed for key {key}: {e}")

        await loop.run_in_executor(self._executor, _delete)


class MySQLStorageBackend(StorageBackend):
    """Saves file bytes as LONGBLOB in the file_blobs table.

    Deduplicates by file hash — if a file with the same hash already exists,
    returns its URL without inserting a duplicate row.

    Files are served by GET /api/v1/blobs/{hash}.
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def save(self, content: bytes, filename: str, content_type: str) -> str:
        from sqlalchemy import select
        from app.models.file_blob import FileBlob

        file_hash = hashlib.sha256(content).hexdigest()

        # Check for existing file with same hash (deduplication)
        result = await self.db.execute(
            select(FileBlob).where(FileBlob.file_hash == file_hash)
        )
        existing = result.scalar_one_or_none()
        if existing:
            return f"/api/v1/blobs/{file_hash}"

        blob = FileBlob(
            id=str(uuid.uuid4()),
            file_hash=file_hash,
            content_type=content_type,
            data=content,
        )
        self.db.add(blob)
        await self.db.flush()
        return f"/api/v1/blobs/{file_hash}"

    async def delete(self, url: str) -> None:
        from sqlalchemy import delete as sql_delete
        from app.models.file_blob import FileBlob

        file_hash = url.split("/")[-1]
        await self.db.execute(
            sql_delete(FileBlob).where(FileBlob.file_hash == file_hash)
        )


def get_storage_backend(db: AsyncSession = None) -> StorageBackend:
    """
    Factory function. Returns the configured storage backend.

    Args:
        db: Required only when STORAGE_TYPE=mysql.
    """
    storage_type = settings.STORAGE_TYPE.lower()

    if storage_type == "s3":
        return S3StorageBackend()
    elif storage_type == "mysql":
        if db is None:
            raise ValueError("MySQLStorageBackend requires a db session")
        return MySQLStorageBackend(db)
    else:
        return LocalStorageBackend()
```

---

### 2.6 `app/models/file_blob.py` — MySQL Blob Model

```python
"""FileBlob model for MySQL blob storage backend."""

from datetime import datetime

from sqlalchemy import DateTime, LargeBinary, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class FileBlob(BaseModel):
    """Stores raw file bytes in MySQL when STORAGE_TYPE=mysql."""

    __tablename__ = "file_blobs"

    file_hash: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
    )
    content_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    data: Mapped[bytes] = mapped_column(
        LargeBinary,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
    )

    def __repr__(self) -> str:
        return f"<FileBlob {self.file_hash[:8]}...>"
```

---

### 2.7 `app/api/routes/blobs.py` — Blob Serving Route

```python
"""Route to serve file blobs from MySQL storage.

Only registered when STORAGE_TYPE=mysql (see app/main.py).
No authentication required — URLs are content-addressed (opaque SHA-256 hashes).
"""

from fastapi import APIRouter
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import DBSession
from app.core.exceptions import NotFoundError
from app.models.file_blob import FileBlob

router = APIRouter()


@router.get("/{file_hash}")
async def get_blob(file_hash: str, db: DBSession) -> Response:
    """
    Serve a raw file by its SHA-256 hash.

    Path parameter must be exactly 64 hex characters.
    Returns 404 if the hash is not found in file_blobs.
    """
    result = await db.execute(
        select(FileBlob).where(FileBlob.file_hash == file_hash)
    )
    blob = result.scalar_one_or_none()

    if not blob:
        raise NotFoundError("File not found")

    return Response(
        content=blob.data,
        media_type=blob.content_type,
    )
```

---

### 2.8 `alembic/versions/0002_add_ai_columns.py` — Migration

See [Section 4](#4-database-migrations).

---

## 3. Files to Modify

### 3.1 `app/config.py` — Add New Settings

Add the following fields to the `Settings` class. All have defaults so the app works without a `.env` file in development. Do not remove or rename any existing fields.

```python
# Storage (extend existing section)
STORAGE_TYPE: str = "local"   # "local", "s3", "mysql" — already exists, keep it

# Image Analysis (new)
IMAGE_ANALYSIS_ENABLED: bool = False
REPLICATE_API_TOKEN: str = ""
REPLICATE_DEPTH_MODEL: str = "depth-anything/depth-anything:4e73dcc79c0e67d55c9d71203a51df7b66e21d7a553834a72d1f02deba8af70a"
IMAGE_ANALYSIS_CACHE_TTL: int = 604800  # 7 days in seconds

# AI Pipeline (new + change existing default)
AI_MOCK_MODE: bool = True         # Change existing default from False to True
CONTEXT_WINDOW_MESSAGES: int = 10  # New

# CDN (new)
CDN_URL: str = ""
```

---

### 3.2 `app/services/upload_service.py` — Significant Changes

The existing upload service handles local storage only, with no hashing and no analysis trigger. The changes below add all three missing capabilities while preserving the existing upload response schema.

**Changes required:**

1. **Constructor** — Accept a `StorageBackend` instance instead of managing storage internally. Also accept `RedisClient` (already there).

2. **`upload_image` method** — After reading file content:
   - Compute `file_hash = hashlib.sha256(content).hexdigest()`
   - Save original file via `self.storage_backend.save(content, filename, content_type)` — returns the URL
   - Save thumbnail via `self.storage_backend.save(thumb_bytes, thumb_filename, "image/jpeg")`
   - Add `file_hash` to the Redis metadata hash stored under `upload:{upload_id}`
   - After storing metadata, check `img_analysis:{file_hash}` in Redis. If absent, launch `asyncio.create_task(run_image_analysis(file_hash, file_url, self.redis))`. Do NOT await it.
   - Return `file_hash` as part of the result dict (it will flow into the Redis metadata)

3. **`delete_upload` method** — Use `self.storage_backend.delete(url)` instead of direct `file_path.unlink()` calls.

4. **Do not change** the upload response schema, Redis metadata key format, thumbnail generation logic, or file validation logic.

**Key dependency injection note:**

The `UploadService` must be updated to accept a `StorageBackend`. In `app/api/deps.py`, update `get_upload_service`:

```python
def get_upload_service(db: DBSession) -> UploadService:
    """Get upload service with the configured storage backend."""
    backend = get_storage_backend(db=db)
    return UploadService(redis=redis_client, storage_backend=backend)
```

For `STORAGE_TYPE=local` and `STORAGE_TYPE=s3`, the `db` parameter is passed but not used by the backend. This is acceptable.

---

### 3.3 `app/services/message_service.py` — Fix `_attach_uploads`

**Problem:** The existing `_attach_uploads` method creates placeholder `Attachment` records with a hardcoded `file_url = /uploads/{upload_id}`. It ignores Redis metadata entirely.

**Fix:** Rewrite `_attach_uploads` to:
1. Look up real metadata from Redis
2. Create correct `Attachment` records
3. Populate `analysis` from Redis cache if available
4. Call `mark_upload_used` to persist the upload (remove TTL)

The method needs a `RedisClient` reference. **Add `redis: RedisClient` as a constructor parameter to `MessageService`.** Update `get_message_service` in `deps.py` to inject it:

```python
def get_message_service(db: DBSession) -> MessageService:
    return MessageService(db=db, redis=redis_client)
```

Rewritten `_attach_uploads`:

```python
async def _attach_uploads(
    self,
    message_id: str,
    upload_ids: list[str],
) -> None:
    """
    Attach uploaded files to a message.

    Reads real file metadata from Redis. Creates Attachment records with
    correct URLs, dimensions, MIME types, file hashes, and analysis data.
    Removes the expiry TTL from upload metadata (mark_upload_used).

    IMPORTANT: This is the point where attachments.analysis is populated
    from the Redis image analysis cache. If analysis is not yet ready,
    analysis is left null — it will not be back-filled later. The upload
    service's eager analysis trigger ensures analysis is usually ready
    by the time the user sends a message.
    """
    import json
    from app.models.attachment import Attachment, FileType

    for upload_id in upload_ids:
        metadata = await self.redis.hgetall(f"upload:{upload_id}")
        if not metadata:
            raise ValidationError(
                f"Upload '{upload_id}' has expired or does not exist. "
                "Please re-upload the file and try again."
            )

        file_hash = metadata.get("file_hash")

        # Check Redis for image analysis result
        analysis = None
        if file_hash:
            cached = await self.redis.get(f"img_analysis:{file_hash}")
            if cached:
                try:
                    analysis = json.loads(cached)
                except (json.JSONDecodeError, ValueError):
                    pass

        attachment = Attachment(
            message_id=message_id,
            file_type=FileType.IMAGE.value,
            mime_type=metadata.get("mime_type"),
            original_filename=metadata.get("original_filename"),
            file_url=metadata["url"],
            thumbnail_url=metadata.get("thumbnail_url"),
            file_size=int(metadata.get("file_size", 0)) or None,
            dimensions={
                "width": int(metadata.get("width", 0)),
                "height": int(metadata.get("height", 0)),
            },
            file_hash=file_hash,
            analysis=analysis,
        )
        self.db.add(attachment)

        # Persist the upload (remove Redis TTL so it is not auto-deleted)
        await self.redis.client.persist(f"upload:{upload_id}")

    await self.db.flush()
```

---

### 3.4 `app/services/conversation_service.py` — Add World Model Methods

Add these three methods. Use `update()` with `.values()` — do not load the full `Conversation` row just to update JSON columns.

```python
from sqlalchemy import update, select

async def get_world_model(self, conversation_id: str) -> Optional[dict]:
    """Load world_model JSON from the conversation record. Returns None if not set."""
    result = await self.db.execute(
        select(Conversation.world_model).where(Conversation.id == conversation_id)
    )
    return result.scalar_one_or_none()


async def set_world_model(self, conversation_id: str, world_model: dict) -> None:
    """Write world_model to the conversation record. Also touches updated_at."""
    await self.db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(world_model=world_model, updated_at=func.now())
    )


async def set_session_signals(self, conversation_id: str, signals: dict) -> None:
    """Write session_signals to the conversation record (for debugging/analytics)."""
    await self.db.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(session_signals=signals)
    )
```

---

### 3.5 `app/api/routes/conversations.py` — Wire Background Task

The `POST /{conversation_id}/messages` route already handles auth, rate limiting, user message creation, and assistant message creation correctly. The only missing piece is triggering the background AI task.

**Add to the route function signature:**
```python
background_tasks: BackgroundTasks,
```

**Add after assistant message is created and flushed, before the return:**
```python
from app.ai.pipeline import run_ai_pipeline

# Collect attachment upload IDs
attachment_upload_ids = [a.upload_id for a in (data.attachments or [])]

background_tasks.add_task(
    run_ai_pipeline,
    conversation_id=conversation_id,
    assistant_message_id=assistant_message.id,
    user_message_id=user_message.id,
    user_id=user_id,
    tier=user_ctx.tier,
    message_content=data.content,
    attachment_upload_ids=attachment_upload_ids,
)
```

Do not change anything else in this route.

---

### 3.6 `app/ai/orchestrator.py` — Replace With Thin Adapter

Replace the entire existing file. The old linear engine pipeline (classify → route to search/validate/place → generate) is removed. The new orchestrator is a thin adapter with one responsibility: call the correct pipeline (dummy or real) and persist the result.

```python
"""AI Orchestrator — thin adapter between pipeline and persistence.

Replaces the previous linear engine-based orchestrator.
The orchestrator has no AI logic of its own — it delegates entirely to
the dummy pipeline (Sub-Phase 1) or LangGraph supervisor (Sub-Phase 2).
"""

import dataclasses
import logging
import time
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.state import SupervisorState, WorldModel
from app.config import settings
from app.core.redis import RedisClient
from app.models.message import MessageStatus
from app.models.recommendation import Recommendation
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.stream_manager import StreamingCallback

logger = logging.getLogger(__name__)


class AIOrchestrator:
    """
    Thin adapter that calls the AI pipeline and persists results.

    Does not contain AI logic. Delegates to:
    - run_dummy_pipeline() when AI_MOCK_MODE=True (Sub-Phase 1)
    - LangGraph supervisor when AI_MOCK_MODE=False (Sub-Phase 2, raises NotImplementedError)
    """

    def __init__(self, db: AsyncSession, redis: RedisClient):
        self.db = db
        self.redis = redis

    async def process(
        self,
        state: SupervisorState,
        callback: StreamingCallback,
        conversation_id: str,
        assistant_message_id: str,
    ) -> None:
        """
        Run the AI pipeline and persist all results.

        Args:
            state: Fully assembled SupervisorState from ContextAssembler.
            callback: StreamingCallback for emitting events to the client.
            conversation_id: The conversation this turn belongs to.
            assistant_message_id: The pending assistant DB message to fill in.
        """
        start_time = time.time()

        if settings.AI_MOCK_MODE:
            from app.ai.mock_responses import run_dummy_pipeline
            result = await run_dummy_pipeline(state=state, callback=callback)
        else:
            raise NotImplementedError(
                "Real LangGraph AI pipeline is not implemented in Sub-Phase 1. "
                "Set AI_MOCK_MODE=True in your environment configuration."
            )

        elapsed_ms = int((time.time() - start_time) * 1000)

        await self._persist_result(
            conversation_id=conversation_id,
            assistant_message_id=assistant_message_id,
            result=result,
            state=state,
            processing_time_ms=elapsed_ms,
        )

    async def _persist_result(
        self,
        conversation_id: str,
        assistant_message_id: str,
        result: dict,
        state: SupervisorState,
        processing_time_ms: int,
    ) -> None:
        """Persist pipeline results to DB: message, recommendations, world model."""
        msg_service = MessageService(self.db, self.redis)
        conv_service = ConversationService(self.db)

        # Update assistant message
        await msg_service.mark_completed(
            message_id=assistant_message_id,
            content=result.get("content", ""),
            intent=result.get("intent"),
            metadata={
                "processing_time_ms": processing_time_ms,
                "model": "stub" if settings.AI_MOCK_MODE else "langgraph",
                "mock_mode": settings.AI_MOCK_MODE,
                "engines_used": result.get("engines_used", []),
            },
        )

        # Persist recommendations
        recommendations = result.get("recommendations", [])
        for i, rec in enumerate(recommendations[:10]):  # cap at 10
            recommendation = Recommendation(
                message_id=assistant_message_id,
                plant_id=rec.get("plant_id", f"mock-{i}"),
                rank_position=rec.get("rank_position", i + 1),
                confidence=rec.get("confidence"),
                reasoning=rec.get("reasoning"),
                placement_zone=rec.get("placement_zone"),
                placement_details=rec.get("placement_details"),
            )
            self.db.add(recommendation)

        await self.db.flush()

        # Merge world model updates
        world_model_updates = result.get("world_model_updates", {})
        updated_world_model = self._merge_world_model(
            current=state.world_model,
            updates=world_model_updates,
            state=state,
        )

        # Write world model back to DB
        world_model_dict = dataclasses.asdict(updated_world_model)
        await conv_service.set_world_model(conversation_id, world_model_dict)

        # Write turn signals for debugging
        turn_signals_dict = dataclasses.asdict(state.turn_signals)
        await conv_service.set_session_signals(conversation_id, turn_signals_dict)

    def _merge_world_model(
        self,
        current: WorldModel,
        updates: dict,
        state: SupervisorState,
    ) -> WorldModel:
        """Merge pipeline world_model_updates into the existing WorldModel."""
        import dataclasses
        wm = dataclasses.replace(current)  # shallow copy

        if "current_recommendation" in updates:
            # Push existing recommendation into history before replacing
            if wm.current_recommendation:
                wm.result_history = [*wm.result_history, wm.current_recommendation]
            wm.current_recommendation = updates["current_recommendation"]

        if "entities" in updates:
            wm.entities = {**wm.entities, **updates["entities"]}

        if "constraints" in updates:
            wm.constraints = {**wm.constraints, **updates["constraints"]}

        if "plant_candidates" in updates:
            wm.plant_candidates = updates["plant_candidates"]

        if "detected_spots" in updates:
            wm.detected_spots = updates["detected_spots"]

        # Always update image tracking if a new image was uploaded this turn
        if state.turn_signals.has_new_image and state.current_attachments:
            for att in state.current_attachments:
                if att.get("mime_type", "").startswith("image/"):
                    wm.uploaded_image_url = att.get("file_url")
                    wm.uploaded_image_hash = att.get("file_hash")
                    break

        return wm
```

---

### 3.7 `app/ai/mock_responses.py` — Update Dummy Pipeline

Replace `process_mock_message` and `MockAIProcessor` with a clean `run_dummy_pipeline` function. Keep `MOCK_PLANTS` and `RESPONSE_TEMPLATES` constants — they can stay as-is.

```python
"""Dummy AI pipeline for FloraMind Sub-Phase 1.

Replaces the real LangGraph supervisor when AI_MOCK_MODE=True.
Emits streaming events in the correct format and returns a result dict
compatible with what the real supervisor will return in Sub-Phase 2.
"""

import asyncio
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.ai.state import SupervisorState
from app.services.stream_manager import StreamingCallback


MOCK_PLANTS = [
    {
        "plant_id": "mock-plant-001",
        "common_name": "Snake Plant",
        "scientific_name": "Sansevieria trifasciata",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.95,
        "reasoning": "Thrives in low light and requires minimal watering. Excellent for beginners.",
        "rank_position": 1,
        "placement_zone": "corner",
        "placement_details": {"notes": "Ideal for dark corners — tolerates neglect."},
    },
    {
        "plant_id": "mock-plant-002",
        "common_name": "Pothos",
        "scientific_name": "Epipremnum aureum",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.92,
        "reasoning": "Extremely adaptable trailing plant. Great for shelves and hanging baskets.",
        "rank_position": 2,
        "placement_zone": "shelf",
        "placement_details": {"notes": "Let it trail down from a high shelf."},
    },
    {
        "plant_id": "mock-plant-003",
        "common_name": "ZZ Plant",
        "scientific_name": "Zamioculcas zamiifolia",
        "care_level": "easy",
        "light_needs": "low",
        "confidence": 0.89,
        "reasoning": "Nearly indestructible. Thrives on neglect and tolerates drought.",
        "rank_position": 3,
        "placement_zone": "window_side",
        "placement_details": {"notes": "Works well near a window but doesn't need direct sun."},
    },
]


async def run_dummy_pipeline(
    state: "SupervisorState",
    callback: StreamingCallback,
) -> dict:
    """
    Dummy AI pipeline. Emits streaming events and returns a structured result.

    Accepts a full SupervisorState (same interface the real supervisor will have).
    Uses turn_signals to vary behaviour (e.g. image analysis stage only when
    has_new_image=True).

    Returns a dict with:
        content: str                 — full response text
        intent: str                  — classified intent
        recommendations: list[dict]  — plant recommendations
        world_model_updates: dict    — fields to merge into WorldModel
    """
    has_image = state.turn_signals.has_new_image
    is_followup = state.turn_signals.has_existing_session
    references_prior = state.turn_signals.references_prior_result

    # ── Thinking phase ───────────────────────────────────────────────────────
    await callback.emit_thinking("understanding", "Understanding your request...")
    await asyncio.sleep(0.4)

    if has_image:
        await callback.emit_thinking("analysing_image", "Analysing your room image...")
        await asyncio.sleep(0.6)

    if is_followup and references_prior:
        await callback.emit_thinking(
            "recalling_context",
            "Recalling your previous recommendations..."
        )
        await asyncio.sleep(0.3)

    # ── Tool calls ───────────────────────────────────────────────────────────
    await callback.emit_tool_call(
        "search_plants",
        {"query": state.current_message[:80], "limit": 3}
    )
    await asyncio.sleep(0.4)
    await callback.emit_tool_result(
        "search_plants",
        {
            "count": len(MOCK_PLANTS),
            "plants": [p["common_name"] for p in MOCK_PLANTS],
        }
    )

    if has_image:
        await callback.emit_tool_call("analyse_image", {"image_count": len(state.current_attachments)})
        await asyncio.sleep(0.5)
        await callback.emit_tool_result(
            "analyse_image",
            {
                "light_level": "medium",
                "space_type": "living_room",
                "detected_areas": ["corner", "window_side", "shelf"],
            }
        )

    # ── Response generation ──────────────────────────────────────────────────
    await callback.emit_thinking("generating_response", "Preparing your recommendations...")
    await asyncio.sleep(0.3)

    response_text = _build_response_text(
        content=state.current_message,
        has_image=has_image,
        is_followup=is_followup,
    )

    # Stream tokens word by word
    words = response_text.split(" ")
    for i, word in enumerate(words):
        token = word + (" " if i < len(words) - 1 else "")
        await callback.emit_token(token, index=i)
        await asyncio.sleep(random.uniform(0.03, 0.08))

    # ── Determine intent ─────────────────────────────────────────────────────
    intent = "recommend_place" if has_image else ("qa" if is_followup else "recommend")

    # ── Build world_model_updates ────────────────────────────────────────────
    world_model_updates = {
        "current_recommendation": {
            "plants": MOCK_PLANTS,
            "rendered_image_url": None,  # Sub-Phase 2 will populate this
        },
        "entities": {p["common_name"]: True for p in MOCK_PLANTS},
    }

    return {
        "content": response_text,
        "intent": intent,
        "recommendations": MOCK_PLANTS,
        "world_model_updates": world_model_updates,
        "engines_used": ["dummy_pipeline"],
    }


def _build_response_text(content: str, has_image: bool, is_followup: bool) -> str:
    content_lower = content.lower()

    if is_followup:
        intro = "Building on what we discussed, here are some further thoughts on your plant selection."
    elif "low light" in content_lower or "dark" in content_lower:
        intro = "Great news — there are wonderful plants that thrive in low light conditions."
    elif "pet" in content_lower or "cat" in content_lower or "dog" in content_lower:
        intro = "For pet-friendly options, here are some safe and beautiful choices."
    elif "easy" in content_lower or "beginner" in content_lower:
        intro = "For low-maintenance plants that are hard to kill, these are my top picks."
    else:
        intro = "Based on your space and preferences, here are my top plant recommendations."

    plant_lines = "\n".join([
        f"{p['rank_position']}. {p['common_name']} ({p['scientific_name']}) — "
        f"{p['care_level']} care, {p['light_needs']} light. {p['reasoning']}"
        for p in MOCK_PLANTS
    ])

    placement_note = (
        "\n\nBased on the image you shared, the Snake Plant would look great in the corner, "
        "the Pothos can trail beautifully from a high shelf, and the ZZ Plant suits the window-side area."
        if has_image else ""
    )

    return (
        f"{intro}\n\n{plant_lines}{placement_note}\n\n"
        "Would you like more detail on any of these, or shall I suggest placement options?"
    )
```

---

### 3.8 `app/main.py` — Conditional Blob Route Registration

Add the following block after the existing `app.include_router(api_router, prefix="/api/v1")` call:

```python
# Register blob serving route only when using MySQL storage
if settings.STORAGE_TYPE == "mysql":
    from app.api.routes.blobs import router as blobs_router
    app.include_router(blobs_router, prefix="/api/v1/blobs", tags=["Storage"])
```

No other changes to `main.py`.

---

### 3.9 `app/models/conversation.py` — Add New Columns

Add to the `Conversation` model class:

```python
from sqlalchemy.dialects.mysql import JSON

# Add these two fields to the class body
world_model: Mapped[Optional[dict]] = mapped_column(
    JSON,
    nullable=True,
)
session_signals: Mapped[Optional[dict]] = mapped_column(
    JSON,
    nullable=True,
)
```

---

### 3.10 `app/models/attachment.py` — Add file_hash Column

Add to the `Attachment` model class:

```python
file_hash: Mapped[Optional[str]] = mapped_column(
    String(64),
    nullable=True,
    index=True,
)
```

---

## 4. Database Migrations

### `alembic/versions/0002_add_ai_columns.py`

```python
"""Add AI pipeline columns.

Revision ID: 0002
Revises: 0001
Create Date: 2026-03-02
"""

from typing import Sequence, Union
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # conversations: world model persistence
    op.add_column("conversations", sa.Column("world_model", mysql.JSON, nullable=True))
    op.add_column("conversations", sa.Column("session_signals", mysql.JSON, nullable=True))

    # attachments: file hash for analysis cache lookup
    op.add_column("attachments", sa.Column("file_hash", sa.String(64), nullable=True))
    op.create_index("idx_attachments_file_hash", "attachments", ["file_hash"])

    # file_blobs: MySQL blob storage
    # NOTE: This table is created unconditionally regardless of STORAGE_TYPE.
    # Migrations must not contain runtime conditionals — an unused table is harmless.
    op.create_table(
        "file_blobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("file_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("idx_file_blobs_hash", "file_blobs", ["file_hash"])


def downgrade() -> None:
    op.drop_index("idx_file_blobs_hash", "file_blobs")
    op.drop_table("file_blobs")
    op.drop_index("idx_attachments_file_hash", "attachments")
    op.drop_column("attachments", "file_hash")
    op.drop_column("conversations", "session_signals")
    op.drop_column("conversations", "world_model")
```

---

## 5. Implementation Order

Follow this order exactly. Each phase depends on the previous completing without errors.

```
Phase 1 — Foundation (no moving parts yet)
  1.1  app/config.py          — add all new settings fields
  1.2  app/models/conversation.py  — add world_model, session_signals columns
  1.3  app/models/attachment.py    — add file_hash column
  1.4  app/models/file_blob.py     — create new model
  1.5  app/ai/state.py             — create all dataclasses
  1.6  alembic/versions/0002_...   — create and run migration (alembic upgrade head)
  → Verify: app starts, DB has new columns

Phase 2 — Storage Layer
  2.1  app/services/storage.py     — create all three backends + factory
  2.2  app/api/routes/blobs.py     — create blob serving route
  2.3  app/api/deps.py             — update get_upload_service to inject backend
                                     update get_message_service to inject redis
  2.4  app/services/upload_service.py  — add hashing, use storage backend, trigger analysis
  2.5  app/services/message_service.py — fix _attach_uploads, add redis to constructor
  2.6  app/main.py                     — add conditional blob route registration
  → Verify: POST /api/v1/uploads works, returns file_hash, file accessible at URL

Phase 3 — Image Analysis
  3.1  app/ai/image_analysis.py    — create with stub mode and Replicate mode
  3.2  app/services/upload_service.py  — wire in analysis background task trigger
  → Verify: After upload, img_analysis:{hash} exists in Redis with stub result

Phase 4 — AI Pipeline
  4.1  app/services/conversation_service.py  — add get/set_world_model, set_session_signals
  4.2  app/ai/context_assembler.py            — create full implementation
  4.3  app/ai/mock_responses.py               — replace with run_dummy_pipeline
  4.4  app/ai/orchestrator.py                 — replace with thin adapter
  4.5  app/ai/pipeline.py                     — create background task entry point
  → Verify: pipeline.py imports cleanly, orchestrator imports cleanly

Phase 5 — Integration
  5.1  app/api/routes/conversations.py  — wire BackgroundTasks into POST message route
  → Verify: full end-to-end (see Section 9)
```

---

## 6. Critical Architectural Decisions

These are the decisions that must be followed exactly. Do not interpret them differently.

### 6.1 Background Task Must Open Its Own DB Session

The `run_ai_pipeline` function in `pipeline.py` is called by FastAPI's `BackgroundTasks` mechanism. By the time it executes, the HTTP request's DB session has been closed and committed. Passing the request session into the background task will cause `sqlalchemy.exc.InvalidRequestError`.

**Rule:** `pipeline.py` must call `AsyncSessionLocal()` to open a fresh DB session. It must close it in a `finally` block. This is already shown in the `pipeline.py` implementation above.

### 6.2 Image Analysis Does Not Write to DB at Upload Time

The `run_image_analysis` background task writes only to Redis (`img_analysis:{hash}`). It does not write to `attachments.analysis` because the `Attachment` DB record does not exist yet at upload time — uploads are not yet linked to any message.

The `attachments.analysis` column is populated in `_attach_uploads` when the user sends a message. At that point, `_attach_uploads` reads from the Redis cache and writes the analysis into the `Attachment` record inline.

If analysis is not yet complete when `_attach_uploads` runs, `analysis` is left `null`. There is no back-fill mechanism. The upload service's eager analysis trigger ensures analysis is almost always complete by the time the user sends a message, making this edge case negligible.

### 6.3 file_blobs Table Is Always Created

The migration creates the `file_blobs` table regardless of `STORAGE_TYPE`. This is intentional. Alembic migrations must not contain runtime conditionals — that would make schema history depend on environment variables, which breaks migration reproducibility. An empty unused table has zero operational impact.

### 6.4 Blob Route Is Conditionally Registered

Unlike the table (always created), the `/api/v1/blobs/{hash}` route is only registered when `STORAGE_TYPE=mysql`. Serving a route that has no data to serve is confusing and misleading. The conditional registration happens in `main.py` at startup.

### 6.5 MessageService Gets a Redis Dependency

The `_attach_uploads` fix requires reading from Redis. Rather than passing Redis through method parameters, add it to `MessageService.__init__`. Update `get_message_service` in `deps.py` to inject `redis_client`. Every call site that constructs `MessageService` directly (e.g. in `pipeline.py`) must also pass `redis=redis_client`.

### 6.6 StorageBackend Is Injected Into UploadService

`UploadService` accepts a `StorageBackend` instance in its constructor. The correct backend is determined by `get_storage_backend()` called from `get_upload_service()` in `deps.py`. This keeps storage selection at the composition root and makes `UploadService` testable with any backend.

---

## 7. Redis Key Reference

| Key Pattern | Type | TTL | Purpose |
|-------------|------|-----|---------|
| `anon:{token}` | Hash | `ANON_TOKEN_TTL_DAYS` days | Anonymous session data. Already implemented. |
| `anon_ip:{ip_hash}` | String (counter) | `ANON_TOKEN_TTL_DAYS` days | IP token count for abuse prevention. Already implemented. |
| `ratelimit:daily:{user_id}:{YYYY-MM-DD}` | String (counter) | Until midnight + 1hr | Daily chat counter. Already implemented. |
| `upload:{upload_id}` | Hash | `UPLOAD_EXPIRY_HOURS` hours (removed on attach) | Upload metadata including `file_hash`. Extended in this phase. |
| `img_analysis:{file_hash}` | String (JSON) | `IMAGE_ANALYSIS_CACHE_TTL` seconds | Cached image analysis result. New in this phase. |
| `stream:conv:{conversation_id}` | PubSub channel | N/A | AI streaming events. Already implemented. |
| `events:{message_id}` | Sorted set | 24 hours | Event replay buffer. Already implemented. |

---

## 8. Hard Constraints

Do not modify these components. The frontend depends on their exact behaviour.

| Component | Why frozen |
|-----------|-----------|
| All `app/schemas/` | Frontend depends on response shapes |
| `app/api/routes/auth.py` | Google OAuth flow is live and integrated |
| `app/api/routes/websocket.py` | Frontend expects exact URL and message format |
| `app/services/stream_manager.py` | Interface used across multiple components |
| Streaming event types | `thinking`, `tool_call`, `tool_result`, `token`, `complete`, `error` — shape and field names frozen |
| Redis key patterns for sessions and rate limits | Live data in running system |
| 202 response shape | `{message_id, status, stream_url}` — frontend parses this |
| `app/schemas/streaming.py` | Defines streaming event schemas — frozen |
| Docker configuration | Infrastructure depends on it |
| `alembic/env.py` | Migration infrastructure — do not touch |

---

## 9. Verification Checklist

### 9.1 Upload Flow
- [ ] `POST /api/v1/uploads` with image returns 201: `{id, url, thumbnail_url, mime_type, file_size, dimensions, expires_at}`
- [ ] Redis `upload:{id}` hash contains `file_hash` field (64-char hex string)
- [ ] Redis `img_analysis:{hash}` exists immediately after upload (stub result)
- [ ] `img_analysis` result has correct structure: `light_level`, `room_style`, `furniture`, `windows`, `dimensions_estimate`, `depth_map_url`, `analysed_at`, `model`
- [ ] File is accessible at the returned URL

### 9.2 Single-Turn Conversation (anonymous user, with image)
- [ ] `POST /api/v1/conversations/{id}/messages` returns HTTP 202 within 200ms
- [ ] Response body: `{message_id, status: "processing", stream_url}`
- [ ] WebSocket at `stream_url` receives events in order: `thinking` → `tool_call` → `tool_result` → `token` (many) → `complete`
- [ ] Each event has correct shape: `{type, message_id, data, sequence, timestamp}`
- [ ] After `complete` event: assistant message in DB has `status=completed`, non-empty `content`
- [ ] `recommendations` table has rows linked to the assistant message ID
- [ ] `conversations.world_model` is non-null JSON containing `current_recommendation`
- [ ] `Attachment` record has correct `file_url` (not `/uploads/{upload_id}` placeholder), correct `file_hash`, and non-null `analysis`

### 9.3 Multi-Turn Continuity
- [ ] Send second message in same conversation: `"What about replacing the Snake Plant?"`
- [ ] Context assembler observes `has_existing_session=True` (log it or add debug endpoint)
- [ ] `turn_signals.references_prior_result=True` because "Snake Plant" appears in `world_model.entities`
- [ ] `conversations.world_model` is updated after turn 2 — `result_history` now has 1 entry (from turn 1)

### 9.4 Rate Limiting
- [ ] Anonymous user's 3rd message (past `ANON_CHAT_LIMIT=2`) returns HTTP 429 with clear message
- [ ] Setting `ANON_CHAT_LIMIT=1` in env and restarting causes 429 after 1 message
- [ ] Free user past `FREE_DAILY_LIMIT` returns 429 with `reset_at` timestamp

### 9.5 Storage Backends
- [ ] `STORAGE_TYPE=local`: file at `/uploads/...`, thumbnail at `/uploads/..._thumb...`
- [ ] `STORAGE_TYPE=mysql`: `file_blobs` row exists, `GET /api/v1/blobs/{hash}` returns bytes with correct `Content-Type`
- [ ] `STORAGE_TYPE=s3`: file in S3 bucket (requires credentials), URL uses CDN prefix if `CDN_URL` set

### 9.6 Sub-Phase 2 Readiness
- [ ] `app/ai/state.py` exists with all dataclasses: `SupervisorState`, `WorldModel`, `TurnSignals`, `SessionContext`, `RoomAnalysis`
- [ ] `conversations.world_model` JSON uses exact schema from Section 4 (all 9 top-level keys present or null)
- [ ] `AI_MOCK_MODE=False` raises `NotImplementedError` with descriptive message
- [ ] All new files exist at their specified paths

---

## 10. Out of Scope for Sub-Phase 1

Do not implement:

- LangGraph supervisor, nodes, graph, or checkpointer
- Real intent classification via LLM call
- Real plant search with vector similarity / embeddings
- Image inpainting or visual plant placement rendering
- Real design engine or spatial analysis
- Real placement strategist
- Celery task queue — use FastAPI `BackgroundTasks` only
- Email/password authentication
- Payment or subscription management
- Admin panel or admin routes
- Full-text search across conversation history

---

*FloraMind Backend PRD v2.1 — Sub-Phase 1 — Final*