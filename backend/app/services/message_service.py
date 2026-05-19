"""Message management service."""

import json
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError, ValidationError
from app.core.redis import RedisClient
from app.models.attachment import Attachment, FileType
from app.models.message import ContentType, Message, MessageRole, MessageStatus
from app.models.message_event import MessageEvent


class MessageService:
    """Service for managing messages."""

    def __init__(self, db: AsyncSession, redis: RedisClient = None):
        self.db = db
        self.redis = redis

    async def get_by_id(self, message_id: str) -> Message:
        """Get message by ID with all relationships."""
        query = (
            select(Message)
            .where(Message.id == message_id)
            .options(
                selectinload(Message.attachments),
                selectinload(Message.recommendations),
            )
        )
        result = await self.db.execute(query)
        message = result.scalar_one_or_none()

        if not message:
            raise NotFoundError("Message not found")

        return message

    async def list_for_conversation(
        self,
        conversation_id: str,
        before: Optional[str] = None,
        after: Optional[str] = None,
        limit: int = 50,
    ) -> tuple[list[Message], bool]:
        """List messages in a conversation with cursor pagination."""
        query = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .options(selectinload(Message.attachments))
            .order_by(Message.created_at.desc())
        )

        if before:
            # Get messages before the specified message
            before_msg = await self.db.execute(
                select(Message.created_at).where(Message.id == before)
            )
            before_time = before_msg.scalar_one_or_none()
            if before_time:
                query = query.where(Message.created_at < before_time)

        if after:
            # Get messages after the specified message
            after_msg = await self.db.execute(
                select(Message.created_at).where(Message.id == after)
            )
            after_time = after_msg.scalar_one_or_none()
            if after_time:
                query = query.where(Message.created_at > after_time)

        # Get one extra to check if there are more
        query = query.limit(limit + 1)

        result = await self.db.execute(query)
        messages = list(result.scalars().all())

        has_more = len(messages) > limit
        if has_more:
            messages = messages[:limit]

        # Reverse to chronological order
        messages.reverse()

        return messages, has_more

    async def create_user_message(
        self,
        conversation_id: str,
        content: str,
        attachment_ids: Optional[list[str]] = None,
    ) -> Message:
        """Create a user message."""
        # Determine content type
        content_type = ContentType.TEXT.value
        if attachment_ids:
            content_type = ContentType.MIXED.value if content else ContentType.IMAGE_ONLY.value

        message = Message(
            conversation_id=conversation_id,
            role=MessageRole.USER.value,
            content=content,
            content_type=content_type,
            status=MessageStatus.COMPLETED.value,
        )

        self.db.add(message)
        await self.db.flush()
        await self.db.refresh(message)

        # Attach any uploads
        if attachment_ids:
            await self._attach_uploads(message.id, attachment_ids)
            await self.db.refresh(message)

        return message

    async def create_assistant_message(
        self,
        conversation_id: str,
        parent_message_id: Optional[str] = None,
    ) -> Message:
        """Create a pending assistant message."""
        message = Message(
            conversation_id=conversation_id,
            parent_message_id=parent_message_id,
            role=MessageRole.ASSISTANT.value,
            content="",
            content_type=ContentType.TEXT.value,
            status=MessageStatus.PENDING.value,
        )

        self.db.add(message)
        await self.db.flush()
        await self.db.refresh(message)
        return message

    async def update_message(
        self,
        message_id: str,
        content: Optional[str] = None,
        status: Optional[str] = None,
        intent: Optional[str] = None,
        intent_confidence: Optional[float] = None,
        metadata: Optional[dict] = None,
    ) -> Message:
        """Update a message."""
        message = await self.get_by_id(message_id)

        if content is not None:
            message.content = content
        if status is not None:
            message.status = status
        if intent is not None:
            message.intent = intent
        if intent_confidence is not None:
            message.intent_confidence = intent_confidence
        if metadata is not None:
            message.metadata = metadata

        await self.db.flush()
        await self.db.refresh(message)
        return message

    async def append_content(self, message_id: str, token: str) -> None:
        """Append a token to message content (for streaming)."""
        message = await self.get_by_id(message_id)
        message.content = (message.content or "") + token
        await self.db.flush()

    async def mark_processing(self, message_id: str) -> None:
        """Mark message as processing."""
        await self.update_message(message_id, status=MessageStatus.PROCESSING.value)

    async def mark_completed(
        self,
        message_id: str,
        content: str,
        intent: Optional[str] = None,
        metadata: Optional[dict] = None,
    ) -> Message:
        """Mark message as completed."""
        return await self.update_message(
            message_id,
            content=content,
            status=MessageStatus.COMPLETED.value,
            intent=intent,
            metadata=metadata,
        )

    async def mark_failed(self, message_id: str, error: str) -> Message:
        """Mark message as failed."""
        return await self.update_message(
            message_id,
            content=f"Error: {error}",
            status=MessageStatus.FAILED.value,
        )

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
        if not self.redis:
            raise ValidationError("Redis client required for attachment handling")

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
            storage_metadata = {
                "image_source": metadata.get("image_source") or "local",
                "image_path": metadata.get("image_path") or metadata.get("url"),
                "bucket": metadata.get("bucket") or None,
                "object_key": metadata.get("object_key") or None,
            }
            analysis = analysis or {}
            analysis.setdefault("storage", storage_metadata)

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

    async def add_event(
        self,
        message_id: str,
        event_type: str,
        event_data: dict,
        sequence: int,
    ) -> MessageEvent:
        """Add a streaming event to a message."""
        event = MessageEvent(
            message_id=message_id,
            event_type=event_type,
            event_data=event_data,
            sequence=sequence,
        )
        self.db.add(event)
        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def get_events(self, message_id: str) -> list[MessageEvent]:
        """Get all events for a message."""
        result = await self.db.execute(
            select(MessageEvent)
            .where(MessageEvent.message_id == message_id)
            .order_by(MessageEvent.sequence)
        )
        return list(result.scalars().all())
