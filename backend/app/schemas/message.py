"""Message schemas."""

from datetime import datetime
from typing import Any, Optional

from pydantic import Field

from app.schemas.common import BaseSchema


class AttachmentInput(BaseSchema):
    """Attachment reference in message creation."""

    upload_id: str
    type: str = "image"


class MessagePreferences(BaseSchema):
    """User preferences for plant recommendations."""

    pet_friendly: Optional[bool] = None
    low_maintenance: Optional[bool] = None
    max_budget: Optional[float] = None
    size_preference: Optional[str] = None


class MessageCreate(BaseSchema):
    """Create message request."""

    content: str = Field(..., min_length=1, max_length=10000)
    attachments: list[AttachmentInput] = []
    preferences: Optional[MessagePreferences] = None


class AttachmentAnalysis(BaseSchema):
    """AI analysis of an attachment."""

    lighting: Optional[str] = None
    space_type: Optional[str] = None
    detected_objects: list[str] = []


class AttachmentResponse(BaseSchema):
    """Attachment in response."""

    id: str
    type: str
    url: str
    thumbnail_url: Optional[str] = None
    file_size: Optional[int] = None
    dimensions: Optional[dict[str, int]] = None
    analysis: Optional[AttachmentAnalysis] = None


class PlacementDetails(BaseSchema):
    """Placement details for a recommendation."""

    x: Optional[float] = None
    y: Optional[float] = None
    distance_from_window: Optional[str] = None
    notes: Optional[str] = None


class RecommendationResponse(BaseSchema):
    """Plant recommendation in response."""

    plant_id: str
    common_name: str
    scientific_name: Optional[str] = None
    image_url: Optional[str] = None
    care_level: str
    confidence: Optional[float] = None
    reasoning: Optional[str] = None
    placement_zone: Optional[str] = None
    placement_details: Optional[PlacementDetails] = None


class MessageMetadata(BaseSchema):
    """Message processing metadata."""

    model: Optional[str] = None
    tokens_used: Optional[int] = None
    processing_time_ms: Optional[int] = None
    engines_used: list[str] = []


class MessageSummary(BaseSchema):
    """Message summary for conversation views."""

    id: str
    role: str
    content: Optional[str] = None
    attachments: list[AttachmentResponse] = []
    created_at: datetime


class MessageResponse(BaseSchema):
    """Full message response."""

    id: str
    conversation_id: str
    role: str
    content: Optional[str] = None
    content_type: str = "text"
    intent: Optional[str] = None
    intent_confidence: Optional[float] = None
    status: str = "completed"
    attachments: list[AttachmentResponse] = []
    recommendations: list[RecommendationResponse] = []
    metadata: Optional[MessageMetadata] = None
    created_at: datetime


class MessageAcceptedResponse(BaseSchema):
    """Response when message is accepted for processing."""

    message_id: str
    status: str = "processing"
    stream_url: str


class MessageListResponse(BaseSchema):
    """List of messages response."""

    items: list[MessageSummary]
    has_more: bool = False


class MessageEventResponse(BaseSchema):
    """Message event for replay."""

    type: str
    data: dict[str, Any]
    sequence: int


class MessageEventsResponse(BaseSchema):
    """All events for a message."""

    message_id: str
    events: list[MessageEventResponse]
