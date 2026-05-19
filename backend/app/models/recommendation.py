"""Recommendation model linking messages to plants."""

from typing import TYPE_CHECKING, Optional

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.message import Message
    from app.models.plant import Plant


class Recommendation(BaseModel):
    """Plant recommendation in a message."""

    __tablename__ = "recommendations"

    # Parent message
    message_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Recommended plant
    plant_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("plants.id"),
        nullable=False,
    )

    # Ranking
    rank_position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    confidence: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
    )

    # Explanation
    reasoning: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # Placement info (if applicable)
    placement_zone: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    placement_details: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Relationships
    message: Mapped["Message"] = relationship(
        "Message",
        back_populates="recommendations",
    )
    plant: Mapped["Plant"] = relationship(
        "Plant",
    )

    __table_args__ = (
        UniqueConstraint("message_id", "plant_id", name="unique_msg_plant"),
        Index("idx_message_rank", "message_id", "rank_position"),
    )

    def __repr__(self) -> str:
        return f"<Recommendation #{self.rank_position} for message {self.message_id[:8]}...>"

    @property
    def placement_x(self) -> Optional[float]:
        """Get X coordinate for placement."""
        if self.placement_details:
            return self.placement_details.get("x")
        return None

    @property
    def placement_y(self) -> Optional[float]:
        """Get Y coordinate for placement."""
        if self.placement_details:
            return self.placement_details.get("y")
        return None
