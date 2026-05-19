"""Common schema types."""

from datetime import datetime
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, ConfigDict


T = TypeVar("T")


class BaseSchema(BaseModel):
    """Base schema with common configuration."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
    )


class PaginatedResponse(BaseSchema, Generic[T]):
    """Paginated list response."""

    items: list[T]
    total: int
    page: int
    pages: int
    has_more: bool = False


class ErrorDetail(BaseSchema):
    """Error detail for validation errors."""

    field: str
    message: str


class ErrorResponse(BaseSchema):
    """Standard error response."""

    error: dict[str, Any]
    request_id: Optional[str] = None

    @classmethod
    def create(
        cls,
        code: str,
        message: str,
        details: Optional[list[ErrorDetail]] = None,
        request_id: Optional[str] = None,
    ) -> "ErrorResponse":
        error_dict: dict[str, Any] = {
            "code": code,
            "message": message,
        }
        if details:
            error_dict["details"] = [d.model_dump() for d in details]
        return cls(error=error_dict, request_id=request_id)


class HealthResponse(BaseSchema):
    """Health check response."""

    status: str = "healthy"
    version: str
    timestamp: datetime
