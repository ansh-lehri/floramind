"""Conversation management service."""

from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import AuthorizationError, NotFoundError
from app.models.conversation import Conversation
from app.models.message import Message


class ConversationService:
    """Service for managing conversations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(
        self, conversation_id: str, user_id: str, include_messages: bool = False
    ) -> Conversation:
        """Get conversation by ID, ensuring user owns it."""
        query = select(Conversation).where(Conversation.id == conversation_id)

        if include_messages:
            query = query.options(
                selectinload(Conversation.messages).selectinload(Message.attachments)
            )

        result = await self.db.execute(query)
        conversation = result.scalar_one_or_none()

        if not conversation:
            raise NotFoundError("Conversation not found")

        if conversation.user_id != user_id:
            raise AuthorizationError("You don't have access to this conversation")

        return conversation

    async def list_for_user(
        self,
        user_id: str,
        page: int = 1,
        limit: int = 20,
        archived: bool = False,
    ) -> tuple[list[Conversation], int]:
        """List conversations for a user with pagination."""
        # Build query
        query = (
            select(Conversation)
            .where(
                Conversation.user_id == user_id,
                Conversation.is_archived == archived,
            )
            .order_by(Conversation.updated_at.desc())
        )

        # Count total
        count_query = select(func.count()).select_from(
            query.subquery()
        )
        total_result = await self.db.execute(count_query)
        total = total_result.scalar() or 0

        # Apply pagination
        offset = (page - 1) * limit
        query = query.offset(offset).limit(limit)

        # Execute
        result = await self.db.execute(query)
        conversations = list(result.scalars().all())

        return conversations, total

    async def create(
        self, user_id: str, title: Optional[str] = None
    ) -> Conversation:
        """Create a new conversation."""
        conversation = Conversation(
            user_id=user_id,
            title=title or "New conversation",
        )

        self.db.add(conversation)
        await self.db.flush()
        await self.db.refresh(conversation)
        return conversation

    async def update(
        self,
        conversation_id: str,
        user_id: str,
        title: Optional[str] = None,
        is_archived: Optional[bool] = None,
        summary: Optional[str] = None,
        thumbnail_url: Optional[str] = None,
    ) -> Conversation:
        """Update a conversation."""
        conversation = await self.get_by_id(conversation_id, user_id)

        if title is not None:
            conversation.title = title
        if is_archived is not None:
            conversation.is_archived = is_archived
        if summary is not None:
            conversation.summary = summary
        if thumbnail_url is not None:
            conversation.thumbnail_url = thumbnail_url

        await self.db.flush()
        await self.db.refresh(conversation)
        return conversation

    async def delete(self, conversation_id: str, user_id: str) -> None:
        """Delete a conversation."""
        conversation = await self.get_by_id(conversation_id, user_id)
        await self.db.delete(conversation)
        await self.db.flush()

    async def archive(self, conversation_id: str, user_id: str) -> Conversation:
        """Archive a conversation."""
        return await self.update(conversation_id, user_id, is_archived=True)

    async def unarchive(self, conversation_id: str, user_id: str) -> Conversation:
        """Unarchive a conversation."""
        return await self.update(conversation_id, user_id, is_archived=False)

    async def generate_title(self, conversation_id: str, user_id: str) -> str:
        """Generate a title based on the first message."""
        conversation = await self.get_by_id(
            conversation_id, user_id, include_messages=True
        )

        if not conversation.messages:
            return "New conversation"

        # Get first user message
        first_message = next(
            (m for m in conversation.messages if m.role == "user"),
            conversation.messages[0],
        )

        # Truncate to create title
        content = first_message.content or ""
        title = content[:50].strip()
        if len(content) > 50:
            title += "..."

        return title or "New conversation"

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
