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
from app.services.image_path_resolver import ImagePathResolver
from app.services.message_service import MessageService
from app.services.storage import infer_image_source_from_path, parse_cloud_uri
from app.services.user_service import UserService

logger = logging.getLogger(__name__)


class ContextAssembler:
    """Assembles SupervisorState from DB and Redis before AI pipeline runs."""

    def __init__(self, db: AsyncSession, redis: RedisClient):
        self.db = db
        self.redis = redis
        self._image_resolver = ImagePathResolver()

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
        msg_service = MessageService(self.db, self.redis)
        user_service = UserService(self.db)

        # Step 1: Load world model from DB
        world_model_dict = await conv_service.get_world_model(conversation_id)
        # Store raw dict BEFORE processing — translator needs the _prefixed keys
        raw_world_model_json = world_model_dict or {}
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
            if m.status == "completed"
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
                "image_path": metadata.get("image_path") or metadata.get("url"),
                "thumbnail_url": metadata.get("thumbnail_url"),
                "mime_type": metadata.get("mime_type"),
                "file_hash": metadata.get("file_hash"),
                "dimensions": {
                    "width": int(metadata.get("width", 0)),
                    "height": int(metadata.get("height", 0)),
                },
                "analysis": None,
            }
            image_path = attachment_info["image_path"] or ""
            source = metadata.get("image_source") or infer_image_source_from_path(image_path)
            bucket, object_key = parse_cloud_uri(image_path)
            attachment_info["image_source"] = source
            attachment_info["bucket"] = metadata.get("bucket") or bucket
            attachment_info["object_key"] = metadata.get("object_key") or object_key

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

            # Resolve local filesystem path for intelligence layer
            local_image_path: Optional[str] = None
            file_url = metadata.get("url", "")
            if file_url and metadata.get("mime_type", "").startswith("image/"):
                local_image_path = await self._image_resolver.resolve(
                    file_url=file_url,
                    file_hash=file_hash,
                )
                if local_image_path is None:
                    logger.warning(
                        "ContextAssembler: could not resolve local path for upload '%s' "
                        "(url='%s') — intelligence layer will skip this image",
                        upload_id,
                        file_url[:80],
                    )

            attachment_info["local_image_path"] = local_image_path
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
            raw_world_model_json=raw_world_model_json,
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
            # New fields — default to None/empty if absent (backward compatible)
            current_extraction=data.get("current_extraction"),
            extraction_history=data.get("extraction_history", {}),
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
