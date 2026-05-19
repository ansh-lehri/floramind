"""Background AI pipeline for FloraMind.

This module is the entry point for async AI processing triggered by the
conversations route. It runs after the HTTP response has been sent.

CRITICAL: This function opens its own DB session. The session from the
HTTP request lifecycle is closed before this function runs. Do not pass
a DB session in from the route handler.
"""

import logging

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
        msg_service = MessageService(db, redis_client)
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
            msg_service = MessageService(db, redis_client)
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
