"""Custom exception classes for PlantGenie."""

from typing import Any, Optional


class PlantGenieError(Exception):
    """Base exception for all PlantGenie errors."""

    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    message: str = "An unexpected error occurred"

    def __init__(
        self,
        message: Optional[str] = None,
        details: Optional[Any] = None,
    ) -> None:
        self.message = message or self.__class__.message
        self.details = details
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Convert exception to dictionary for JSON response."""
        result = {
            "code": self.code,
            "message": self.message,
        }
        if self.details:
            result["details"] = self.details
        return result


class ValidationError(PlantGenieError):
    """Raised when request validation fails."""

    code = "VALIDATION_ERROR"
    status_code = 400
    message = "Invalid request data"


class AuthenticationError(PlantGenieError):
    """Raised when authentication fails."""

    code = "UNAUTHORIZED"
    status_code = 401
    message = "Authentication required"


class AuthorizationError(PlantGenieError):
    """Raised when user lacks permission."""

    code = "FORBIDDEN"
    status_code = 403
    message = "Permission denied"


class NotFoundError(PlantGenieError):
    """Raised when resource is not found."""

    code = "NOT_FOUND"
    status_code = 404
    message = "Resource not found"


class ConflictError(PlantGenieError):
    """Raised when there's a resource conflict."""

    code = "CONFLICT"
    status_code = 409
    message = "Resource already exists"


class RateLimitError(PlantGenieError):
    """Raised when rate limit is exceeded."""

    code = "RATE_LIMITED"
    status_code = 429
    message = "Rate limit exceeded"

    def __init__(
        self,
        message: Optional[str] = None,
        reset_at: Optional[str] = None,
        limit: Optional[int] = None,
        remaining: int = 0,
    ) -> None:
        super().__init__(message)
        self.reset_at = reset_at
        self.limit = limit
        self.remaining = remaining

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        if self.reset_at:
            result["reset_at"] = self.reset_at
        if self.limit:
            result["limit"] = self.limit
        result["remaining"] = self.remaining
        return result


class AIProcessingError(PlantGenieError):
    """Raised when AI processing fails."""

    code = "AI_PROCESSING_ERROR"
    status_code = 500
    message = "AI processing failed"

    def __init__(
        self,
        message: Optional[str] = None,
        recoverable: bool = True,
        details: Optional[Any] = None,
    ) -> None:
        super().__init__(message, details)
        self.recoverable = recoverable

    def to_dict(self) -> dict[str, Any]:
        result = super().to_dict()
        result["recoverable"] = self.recoverable
        return result


class StorageError(PlantGenieError):
    """Raised when file storage operations fail."""

    code = "STORAGE_ERROR"
    status_code = 500
    message = "File storage operation failed"


class ExternalServiceError(PlantGenieError):
    """Raised when external service call fails."""

    code = "EXTERNAL_SERVICE_ERROR"
    status_code = 502
    message = "External service unavailable"
