"""MessageEvent model for streaming events."""

from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.message import Message


class EventType(str, Enum):
    """Streaming event types."""

    THINKING = "thinking"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    TOKEN = "token"
    ERROR = "error"
    COMPLETE = "complete"


class MessageEvent(BaseModel):
    """Streaming event for a message (for replay/debugging)."""

    __tablename__ = "message_events"

    # Parent message
    message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Event data
    event_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    event_data: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )
    sequence: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Timestamp for ordering
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=func.now(),
    )

    # Relationship
    message: Mapped["Message"] = relationship(
        "Message",
        back_populates="events",
    )

    __table_args__ = (
        Index("idx_message_seq", "message_id", "sequence"),
    )

    def __repr__(self) -> str:
        return f"<MessageEvent {self.event_type} #{self.sequence}>"

    def to_stream_dict(self) -> dict:
        """Convert to streaming event format."""
        return {
            "type": self.event_type,
            "message_id": self.message_id,
            "data": self.event_data,
            "sequence": self.sequence,
            "timestamp": self.created_at.isoformat() if self.created_at else None,
        }
