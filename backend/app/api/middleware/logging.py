"""Request logging middleware."""

import logging
import time
import uuid
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for logging requests and adding request IDs."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Generate request ID
        request_id = str(uuid.uuid4())[:8]
        request.state.request_id = request_id

        # Log request
        start_time = time.time()

        # Skip logging for health checks
        if request.url.path not in ("/health", "/healthz", "/ready"):
            logger.info(
                f"[{request_id}] {request.method} {request.url.path} - Started"
            )

        # Process request
        try:
            response = await call_next(request)
        except Exception as e:
            logger.exception(f"[{request_id}] Unhandled exception: {e}")
            raise

        # Calculate duration
        duration_ms = (time.time() - start_time) * 1000

        # Log response
        if request.url.path not in ("/health", "/healthz", "/ready"):
            logger.info(
                f"[{request_id}] {request.method} {request.url.path} - "
                f"{response.status_code} ({duration_ms:.2f}ms)"
            )

        # Add request ID to response headers
        response.headers["X-Request-ID"] = request_id

        return response
