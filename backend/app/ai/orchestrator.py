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
from app.ai.state_translator import BackendToIntelligenceTranslator
from app.config import settings
from app.core.redis import RedisClient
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
            from app.services.agent_event_bridge import AgentEventBridge
            from app.ai.langgraph_supervisor import run_langgraph_supervisor  # Sub-Phase 2 placeholder

            translator = BackendToIntelligenceTranslator()
            langgraph_state = await translator.translate(state)

            async with AgentEventBridge(
                redis=self.redis,
                conversation_id=conversation_id,
                message_id=assistant_message_id,
            ):
                result = await run_langgraph_supervisor(
                    langgraph_state,
                    session_id=conversation_id,
                )

        elapsed_ms = int((time.time() - start_time) * 1000)

        await self._persist_result(
            conversation_id=conversation_id,
            assistant_message_id=assistant_message_id,
            result=result,
            state=state,
            processing_time_ms=elapsed_ms,
        )

        # Emit complete event
        await callback.emit_complete(
            content=result.get("content", ""),
            intent=result.get("intent"),
            recommendations=[
                {
                    "plant_id": r.get("plant_id"),
                    "common_name": r.get("common_name"),
                    "confidence": r.get("confidence"),
                    "placement_zone": r.get("placement_zone"),
                }
                for r in result.get("recommendations", [])[:5]
            ],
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
        """Merge pipeline world_model_updates into the existing WorldModel.

        current_extraction and extraction_history are managed exclusively by the
        Sub-Phase 2 supervisor agent. This method never modifies them — it only
        preserves whatever is already in the WorldModel. The dummy pipeline in
        Sub-Phase 1 leaves them null/empty, which is correct.
        """
        wm = dataclasses.replace(current)  # shallow copy — preserves all fields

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

        # current_extraction and extraction_history: never touched here.
        # Sub-Phase 2 supervisor manages these directly via LangGraph state.
        # dataclasses.replace() already copied them from current — they are preserved.

        return wm
