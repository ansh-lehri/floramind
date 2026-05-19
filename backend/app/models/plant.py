"""Plant catalog model."""

from datetime import datetime
from enum import Enum
from typing import Optional

from sqlalchemy import DateTime, Index, LargeBinary, String, Text, func
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class CareLevel(str, Enum):
    """Plant care difficulty levels."""

    EASY = "easy"
    MODERATE = "moderate"
    EXPERT = "expert"


class LightNeeds(str, Enum):
    """Plant light requirements."""

    LOW = "low"
    MEDIUM = "medium"
    BRIGHT_INDIRECT = "bright_indirect"
    DIRECT = "direct"


class WaterNeeds(str, Enum):
    """Plant water requirements."""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class Humidity(str, Enum):
    """Plant humidity preferences."""

    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class SizeCategory(str, Enum):
    """Plant size categories."""

    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"
    XLARGE = "xlarge"


class GrowthRate(str, Enum):
    """Plant growth rates."""

    SLOW = "slow"
    MODERATE = "moderate"
    FAST = "fast"


class Plant(BaseModel):
    """Plant catalog entry."""

    __tablename__ = "plants"

    # Names
    common_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    scientific_name: Mapped[Optional[str]] = mapped_column(
        String(150),
        nullable=True,
    )

    # Care requirements
    care_level: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    light_needs: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    water_needs: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    humidity: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )

    # Environmental
    temp_range: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Safety
    toxicity: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Physical
    size_category: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )
    growth_rate: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )

    # Media
    image_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
    )

    # Content
    description: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    care_instructions: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # Additional metadata
    message_metadata: Mapped[Optional[dict]] = mapped_column(
        JSON,
        nullable=True,
    )

    # Vector embedding for semantic search
    embedding: Mapped[Optional[bytes]] = mapped_column(
        LargeBinary,
        nullable=True,
    )

    # Timestamps
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=func.now(),
        onupdate=func.now(),
        server_default=func.now(),
    )

    __table_args__ = (
        Index("idx_search", "common_name", "scientific_name"),
    )

    def __repr__(self) -> str:
        return f"<Plant {self.common_name}>"

    @property
    def is_pet_safe(self) -> bool:
        """Check if plant is safe for pets."""
        if self.toxicity:
            return not self.toxicity.get("pets", True)
        return True

    @property
    def is_child_safe(self) -> bool:
        """Check if plant is safe for children."""
        if self.toxicity:
            return not self.toxicity.get("children", True)
        return True

    @property
    def min_temp(self) -> Optional[int]:
        """Get minimum temperature."""
        if self.temp_range:
            return self.temp_range.get("min")
        return None

    @property
    def max_temp(self) -> Optional[int]:
        """Get maximum temperature."""
        if self.temp_range:
            return self.temp_range.get("max")
        return None
