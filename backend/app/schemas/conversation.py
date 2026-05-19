"""Conversation schemas."""

from datetime import datetime
from typing import Optional

from pydantic import Field

from app.schemas.common import BaseSchema, PaginatedResponse


class ConversationCreate(BaseSchema):
    """Create conversation request."""

    title: Optional[str] = Field(None, max_length=255)


class ConversationUpdate(BaseSchema):
    """Update conversation request."""

    title: Optional[str] = Field(None, max_length=255)
    is_archived: Optional[bool] = None


class ConversationSummary(BaseSchema):
    """Conversation summary for list views."""

    id: str
    title: Optional[str] = None
    summary: Optional[str] = None
    thumbnail_url: Optional[str] = None
    message_count: int = 0
    last_message_at: Optional[datetime] = None
    created_at: datetime


class ConversationResponse(BaseSchema):
    """Full conversation response."""

    id: str
    title: Optional[str] = None
    summary: Optional[str] = None
    thumbnail_url: Optional[str] = None
    is_archived: bool = False
    created_at: datetime
    updated_at: datetime
    messages: list["MessageSummary"] = []


class ConversationListResponse(PaginatedResponse[ConversationSummary]):
    """Paginated list of conversations."""

    pass


# Forward reference for MessageSummary
from app.schemas.message import MessageSummary

ConversationResponse.model_rebuild()
