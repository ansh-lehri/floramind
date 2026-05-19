"""Base engine interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from app.models.attachment import Attachment
from app.models.plant import Plant
from app.services.stream_manager import StreamingCallback


@dataclass
class ConversationContext:
    """Context passed to engines from previous processing."""

    plants: list[Plant] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)
    space_analysis: Optional[dict] = None
    validation_result: Optional[dict] = None
    placement_result: Optional[dict] = None

    def get(self, key: str, default: Any = None) -> Any:
        """Get a value from context."""
        return getattr(self, key, default)


@dataclass
class EngineResult:
    """Result from an engine execution."""

    plants: list[Plant] = field(default_factory=list)
    constraints: dict[str, Any] = field(default_factory=dict)
    validation: Optional[dict] = None
    placement: Optional[dict] = None
    raw_output: Optional[str] = None


class BaseEngine(ABC):
    """Abstract base class for AI engines."""

    name: str = "base"

    @abstractmethod
    async def process(
        self,
        content: str,
        attachments: list[Attachment],
        context: ConversationContext,
        callback: StreamingCallback,
    ) -> EngineResult:
        """
        Process the user's request.

        Args:
            content: User message content
            attachments: Any attached files (images)
            context: Context from previous engine processing
            callback: Callback for streaming events

        Returns:
            EngineResult with processing output
        """
        pass

    async def analyze_image(self, attachment: Attachment) -> dict:
        """Analyze an image attachment."""
        # This would use vision API in production
        return {
            "lighting": "medium",
            "space_type": "living_room",
            "detected_objects": [],
        }

    async def extract_constraints(self, content: str) -> dict:
        """Extract constraints from user message."""
        constraints = {}

        content_lower = content.lower()

        # Light constraints
        if "low light" in content_lower or "dark" in content_lower:
            constraints["light"] = "low"
        elif "bright" in content_lower or "sunny" in content_lower:
            constraints["light"] = "bright_indirect"

        # Care level
        if "easy" in content_lower or "beginner" in content_lower or "low maintenance" in content_lower:
            constraints["care"] = "easy"

        # Pet safety
        if "pet" in content_lower or "cat" in content_lower or "dog" in content_lower:
            constraints["pet_safe"] = True

        # Size
        if "small" in content_lower or "desk" in content_lower:
            constraints["size"] = "small"
        elif "large" in content_lower or "floor" in content_lower:
            constraints["size"] = "large"

        return constraints
