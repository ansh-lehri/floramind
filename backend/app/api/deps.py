"""FastAPI dependencies for dependency injection."""

from typing import Annotated, Optional

from fastapi import Cookie, Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, RateLimitError
from app.core.redis import redis_client
from app.models.user import User
from app.services.anonymous_service import AnonymousService
from app.services.auth_service import auth_service
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.plant_service import PlantService
from app.services.rate_limiter import APIRateLimiter, DailyRateLimiter
from app.services.storage import get_storage_backend
from app.services.stream_manager import StreamManager
from app.services.upload_service import UploadService
from app.services.user_service import UserService


# Security scheme
bearer_scheme = HTTPBearer(auto_error=False)


# Database dependency
async def get_db_session() -> AsyncSession:
    """Get database session."""
    async for session in get_db():
        yield session


DBSession = Annotated[AsyncSession, Depends(get_db_session)]


# Service dependencies
def get_user_service(db: DBSession) -> UserService:
    """Get user service."""
    return UserService(db)


def get_conversation_service(db: DBSession) -> ConversationService:
    """Get conversation service."""
    return ConversationService(db)


def get_message_service(db: DBSession) -> MessageService:
    """Get message service with Redis for attachment handling."""
    return MessageService(db=db, redis=redis_client)


def get_plant_service(db: DBSession) -> PlantService:
    """Get plant service."""
    return PlantService(db)


def get_upload_service(db: DBSession) -> UploadService:
    """Get upload service with the configured storage backend."""
    backend = get_storage_backend(db=db)
    return UploadService(redis=redis_client, storage_backend=backend)


def get_anonymous_service() -> AnonymousService:
    """Get anonymous service."""
    return AnonymousService(redis_client)


def get_rate_limiter() -> DailyRateLimiter:
    """Get rate limiter."""
    return DailyRateLimiter(redis_client)


def get_api_rate_limiter() -> APIRateLimiter:
    """Get API rate limiter."""
    return APIRateLimiter(redis_client)


def get_stream_manager() -> StreamManager:
    """Get stream manager."""
    return StreamManager(redis_client)


# Typed dependencies
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]
MessageServiceDep = Annotated[MessageService, Depends(get_message_service)]
PlantServiceDep = Annotated[PlantService, Depends(get_plant_service)]
UploadServiceDep = Annotated[UploadService, Depends(get_upload_service)]
AnonymousServiceDep = Annotated[AnonymousService, Depends(get_anonymous_service)]
RateLimiterDep = Annotated[DailyRateLimiter, Depends(get_rate_limiter)]
StreamManagerDep = Annotated[StreamManager, Depends(get_stream_manager)]


# User context for requests
class UserContext:
    """Context for the current request's user."""

    def __init__(
        self,
        user: Optional[User] = None,
        is_anonymous: bool = True,
        anon_token: Optional[str] = None,
    ):
        self.user = user
        self.is_anonymous = is_anonymous
        self.anon_token = anon_token

    @property
    def user_id(self) -> Optional[str]:
        return self.user.id if self.user else None

    @property
    def tier(self) -> str:
        if self.user:
            return self.user.tier
        return "anonymous"


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    user_service: UserService = Depends(get_user_service),
    anon_token: Optional[str] = Cookie(None),
    access_token: Optional[str] = Cookie(None, alias=settings.ACCESS_COOKIE_NAME),
) -> UserContext:
    """Get current user if authenticated, otherwise return anonymous context."""
    token = credentials.credentials if credentials else access_token
    if token:
        try:
            payload = auth_service.verify_token(token)
            user_id = payload.get("sub")
            if user_id:
                user = await user_service.get_by_id(user_id)
                if user and user.is_active:
                    return UserContext(user=user, is_anonymous=False)
        except Exception:
            pass

    # Anonymous user
    return UserContext(is_anonymous=True, anon_token=anon_token)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    user_service: UserService = Depends(get_user_service),
    access_token: Optional[str] = Cookie(None, alias=settings.ACCESS_COOKIE_NAME),
) -> User:
    """Get current authenticated user (required)."""
    token = credentials.credentials if credentials else access_token
    if not token:
        raise AuthenticationError("Authentication required")

    try:
        payload = auth_service.verify_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise AuthenticationError("Invalid token")

        user = await user_service.get_by_id(user_id)
        if not user:
            raise AuthenticationError("User not found")
        if not user.is_active:
            raise AuthenticationError("Account is deactivated")

        return user
    except ValueError as e:
        raise AuthenticationError(str(e))


# Typed user dependencies
CurrentUserOptional = Annotated[UserContext, Depends(get_current_user_optional)]
CurrentUser = Annotated[User, Depends(get_current_user)]


async def check_rate_limit(
    request: Request,
    user_ctx: CurrentUserOptional,
    rate_limiter: RateLimiterDep,
    anon_service: AnonymousServiceDep,
) -> None:
    """Check rate limits for the current request."""
    if user_ctx.is_anonymous:
        if user_ctx.anon_token:
            allowed, remaining = await anon_service.check_anon_limit(user_ctx.anon_token)
            if not allowed:
                raise RateLimitError(
                    "Anonymous chat limit reached. Sign up to continue!",
                    limit=settings.rate_limits.ANON_CHAT_LIMIT,
                    remaining=0,
                )
    else:
        allowed, used, limit = await rate_limiter.check_limit(
            user_ctx.user_id, user_ctx.tier
        )
        if not allowed:
            usage = await rate_limiter.get_usage(user_ctx.user_id, user_ctx.tier)
            raise RateLimitError(
                f"Daily limit of {limit} chats reached",
                reset_at=usage.get("reset_at"),
                limit=limit,
                remaining=0,
            )


RateLimitCheck = Annotated[None, Depends(check_rate_limit)]
