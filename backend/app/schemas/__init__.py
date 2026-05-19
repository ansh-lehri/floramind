"""Pydantic schemas for request/response validation."""

from app.schemas.common import PaginatedResponse, ErrorResponse
from app.schemas.auth import (
    TokenResponse,
    RefreshTokenRequest,
    UserResponse,
    AnonymousUserResponse,
    UsageResponse,
)
from app.schemas.conversation import (
    ConversationCreate,
    ConversationUpdate,
    ConversationResponse,
    ConversationListResponse,
)
from app.schemas.message import (
    MessageCreate,
    MessageResponse,
    MessageListResponse,
    AttachmentResponse,
    RecommendationResponse,
)
from app.schemas.upload import UploadResponse
from app.schemas.plant import PlantResponse, PlantListResponse, PlantSearchParams
from app.schemas.streaming import StreamEvent, StreamEventType

__all__ = [
    # Common
    "PaginatedResponse",
    "ErrorResponse",
    # Auth
    "TokenResponse",
    "RefreshTokenRequest",
    "UserResponse",
    "AnonymousUserResponse",
    "UsageResponse",
    # Conversation
    "ConversationCreate",
    "ConversationUpdate",
    "ConversationResponse",
    "ConversationListResponse",
    # Message
    "MessageCreate",
    "MessageResponse",
    "MessageListResponse",
    "AttachmentResponse",
    "RecommendationResponse",
    # Upload
    "UploadResponse",
    # Plant
    "PlantResponse",
    "PlantListResponse",
    "PlantSearchParams",
    # Streaming
    "StreamEvent",
    "StreamEventType",
]
