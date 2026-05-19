"""Attachment model for file uploads."""

from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.message import Message


class FileType(str, Enum):
    """Attachment file types."""

    IMAGE = "image"
    DOCUMENT = "document"


class Attachment(BaseModel):
    """File attachment for messages."""

    __tablename__ = "attachments"

    # Parent message
    message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # File info
    file_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    mime_type: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    original_filename: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # Storage
    file_url: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    thumbnail_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
    )

    # Metadata
    file_size: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
    )
    dimensions: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # File hash for deduplication and analysis cache lookup
    file_hash: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )

    # AI analysis results
    analysis: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Relationship
    message: Mapped["Message"] = relationship(
        "Message",
        back_populates="attachments",
    )

    def __repr__(self) -> str:
        return f"<Attachment {self.id[:8]}... [{self.file_type}]>"

    @property
    def is_image(self) -> bool:
        return self.file_type == FileType.IMAGE.value

    @property
    def width(self) -> Optional[int]:
        if self.dimensions:
            return self.dimensions.get("width")
        return None

    @property
    def height(self) -> Optional[int]:
        if self.dimensions:
            return self.dimensions.get("height")
        return None
