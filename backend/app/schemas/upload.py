"""Upload schemas."""

from datetime import datetime
from typing import Optional

from app.schemas.common import BaseSchema


class UploadResponse(BaseSchema):
    """File upload response."""

    id: str
    url: str
    thumbnail_url: Optional[str] = None
    mime_type: str
    file_size: int
    dimensions: Optional[dict[str, int]] = None
    expires_at: Optional[datetime] = None
