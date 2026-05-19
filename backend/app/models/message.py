"""Message model."""

from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Float, ForeignKey, Index, String, Text
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.attachment import Attachment
    from app.models.conversation import Conversation
    from app.models.message_event import MessageEvent
    from app.models.recommendation import Recommendation


class MessageRole(str, Enum):
    """Message sender role."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ContentType(str, Enum):
    """Message content type."""

    TEXT = "text"
    MIXED = "mixed"
    IMAGE_ONLY = "image_only"


class MessageIntent(str, Enum):
    """AI-classified intent."""

    RECOMMEND = "recommend"
    RECOMMEND_PLACE = "recommend_place"
    VALIDATE = "validate"
    PLACEMENT = "placement"
    STYLING = "styling"
    QA = "qa"
    UNKNOWN = "unknown"


class MessageStatus(str, Enum):
    """Message processing status."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Message(BaseModel):
    """Message in a conversation."""

    __tablename__ = "messages"

    # Parent conversation
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Threading
    parent_message_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Content
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    content: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    content_type: Mapped[str] = mapped_column(
        String(20),
        default=ContentType.TEXT.value,
        nullable=False,
    )

    # AI classification
    intent: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )
    intent_confidence: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )

    # Processing status
    status: Mapped[str] = mapped_column(
        String(20),
        default=MessageStatus.COMPLETED.value,
        nullable=False,
        index=True,
    )

    # Metadata
    message_metadata: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Relationships
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        back_populates="messages",
    )
    parent_message: Mapped[Optional["Message"]] = relationship(
        "Message",
        remote_side="Message.id",
        backref="replies",
    )
    attachments: Mapped[list["Attachment"]] = relationship(
        "Attachment",
        back_populates="message",
        cascade="all, delete-orphan",
    )
    events: Mapped[list["MessageEvent"]] = relationship(
        "MessageEvent",
        back_populates="message",
        cascade="all, delete-orphan",
        order_by="MessageEvent.sequence",
    )
    recommendations: Mapped[list["Recommendation"]] = relationship(
        "Recommendation",
        back_populates="message",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_conversation_created", "conversation_id", "created_at"),
    )

    def __repr__(self) -> str:
        content_preview = (self.content or "")[:50]
        return f"<Message {self.id[:8]}... [{self.role}] {content_preview}...>"

    @property
    def is_user_message(self) -> bool:
        return self.role == MessageRole.USER.value

    @property
    def is_assistant_message(self) -> bool:
        return self.role == MessageRole.ASSISTANT.value

    @property
    def is_processing(self) -> bool:
        return self.status in (MessageStatus.PENDING.value, MessageStatus.PROCESSING.value)

    @property
    def is_completed(self) -> bool:
        return self.status == MessageStatus.COMPLETED.value

    @property
    def has_attachments(self) -> bool:
        return bool(self.attachments)
