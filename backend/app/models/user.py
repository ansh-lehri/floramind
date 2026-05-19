"""User model."""

from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Index, String, Text, func
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import BaseModel

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class AuthProvider(str, Enum):
    """Authentication provider types."""

    GOOGLE = "google"
    EMAIL = "email"


class UserTier(str, Enum):
    """User subscription tiers."""

    FREE = "free"
    PREMIUM = "premium"


class User(BaseModel):
    """User account model."""

    __tablename__ = "users"

    # OAuth fields
    auth_provider: Mapped[str] = mapped_column(
        String(20),
        default=AuthProvider.EMAIL.value,
        nullable=False,
    )
    oauth_id: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # Profile
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )
    name: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    avatar_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
    )

    # Local auth (if not OAuth)
    password_hash: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )

    # User tier/subscription
    tier: Mapped[str] = mapped_column(
        String(20),
        default=UserTier.FREE.value,
        nullable=False,
    )

    # Settings
    preferences: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    # Timestamps
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=func.now(),
        onupdate=func.now(),
        server_default=func.now(),
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime,
        nullable=True,
    )

    # Relationships
    conversations: Mapped[list["Conversation"]] = relationship(
        "Conversation",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_oauth", "auth_provider", "oauth_id"),
    )

    def __repr__(self) -> str:
        return f"<User {self.email}>"

    @property
    def is_premium(self) -> bool:
        """Check if user has premium tier."""
        return self.tier == UserTier.PREMIUM.value
