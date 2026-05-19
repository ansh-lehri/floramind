"""Authentication routes."""

from fastapi import APIRouter, Cookie, Request, Response
from fastapi.responses import RedirectResponse

from app.api.deps import (
    AnonymousServiceDep,
    CurrentUser,
    CurrentUserOptional,
    RateLimiterDep,
    UserServiceDep,
)
from app.config import settings
from app.core.exceptions import AuthenticationError
from app.schemas.auth import (
    AccessTokenResponse,
    AnonymousUserResponse,
    RefreshTokenRequest,
    TokenResponse,
    UsageInfo,
    UsageResponse,
    UserResponse,
)
from app.services.auth_service import auth_service

router = APIRouter()

def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        max_age=settings.JWT_REFRESH_EXPIRE_DAYS * 24 * 60 * 60,
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(settings.ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path="/")


@router.get("/google")
async def google_login(request: Request):
    """Initiate Google OAuth login flow."""
    if not settings.GOOGLE_CLIENT_ID:
        raise AuthenticationError("Google OAuth not configured")
    return await auth_service.get_google_redirect_url(request)


@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request, user_service: UserServiceDep):
    """Handle Google OAuth callback."""
    try:
        user_info = await auth_service.handle_google_callback(request)
    except Exception as e:
        # Redirect to frontend with error
        return RedirectResponse(f"{settings.FRONTEND_URL}/auth/error?message={str(e)}")

    # Find or create user
    user = await user_service.find_or_create_oauth_user(
        provider="google",
        oauth_id=user_info["oauth_id"],
        email=user_info["email"],
        name=user_info.get("name"),
        avatar_url=user_info.get("avatar_url"),
    )

    # Generate tokens
    tokens = auth_service.create_token_pair(user.id, user.tier)

    # Redirect to frontend without exposing tokens in query params.
    response = RedirectResponse(f"{settings.FRONTEND_URL}/auth/callback?status=success")
    _set_auth_cookies(response, tokens["access_token"], tokens["refresh_token"])
    return response


@router.post("/refresh", response_model=AccessTokenResponse)
async def refresh_token(
    response: Response,
    payload: RefreshTokenRequest | None = None,
    refresh_cookie: str | None = Cookie(default=None, alias=settings.REFRESH_COOKIE_NAME),
):
    """Refresh access token using refresh token."""
    refresh_token_value = (payload.refresh_token if payload else None) or refresh_cookie
    if not refresh_token_value:
        raise AuthenticationError("Refresh token is required")

    result = auth_service.refresh_access_token(refresh_token_value)
    if not result:
        raise AuthenticationError("Invalid or expired refresh token")
    response.set_cookie(
        key=settings.ACCESS_COOKIE_NAME,
        value=result["access_token"],
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite=settings.AUTH_COOKIE_SAMESITE,
        max_age=settings.JWT_EXPIRE_MINUTES * 60,
        path="/",
    )
    return AccessTokenResponse(**result)


@router.post("/logout")
async def logout(response: Response, user: CurrentUserOptional):
    """Logout user (invalidate tokens on client side)."""
    _clear_auth_cookies(response)
    return {"message": "Logged out successfully"}


@router.get("/me")
async def get_current_user_info(
    request: Request,
    response: Response,
    user_ctx: CurrentUserOptional,
    rate_limiter: RateLimiterDep,
    anon_service: AnonymousServiceDep,
):
    """Get current user info (works for both authenticated and anonymous)."""
    if not user_ctx.is_anonymous and user_ctx.user:
        # Authenticated user
        usage = await rate_limiter.get_usage(user_ctx.user_id, user_ctx.tier)

        return UserResponse(
            id=user_ctx.user.id,
            email=user_ctx.user.email,
            name=user_ctx.user.name,
            avatar_url=user_ctx.user.avatar_url,
            tier=user_ctx.user.tier,
            auth_provider=user_ctx.user.auth_provider,
            usage=UsageInfo(
                chats_today=usage.get("chats_today", 0),
                daily_limit=usage.get("daily_limit"),
                remaining=usage.get("remaining", 0),
                reset_at=usage.get("reset_at"),
            ),
            created_at=user_ctx.user.created_at,
        )

    # Anonymous user - get or create session
    client_ip = request.client.host if request.client else "unknown"
    anon_token, _ = await anon_service.get_or_create_anon_session(
        user_ctx.anon_token, response, client_ip
    )

    usage = await anon_service.get_anon_usage(anon_token)

    return AnonymousUserResponse(
        is_anonymous=True,
        usage=UsageInfo(
            chats_used=usage.get("chats_used", 0),
            limit=usage.get("limit"),
            remaining=usage.get("remaining", 0),
        ),
    )


@router.get("/usage", response_model=UsageResponse)
async def get_usage(
    user_ctx: CurrentUserOptional,
    rate_limiter: RateLimiterDep,
    anon_service: AnonymousServiceDep,
):
    """Get current usage limits and remaining quota."""
    if not user_ctx.is_anonymous and user_ctx.user:
        usage = await rate_limiter.get_usage(user_ctx.user_id, user_ctx.tier)
        return UsageResponse(
            tier=user_ctx.tier,
            daily_limit=usage.get("daily_limit"),
            chats_today=usage.get("chats_today", 0),
            remaining=usage.get("remaining", 0),
            reset_at=usage.get("reset_at"),
        )

    # Anonymous user
    if user_ctx.anon_token:
        usage = await anon_service.get_anon_usage(user_ctx.anon_token)
        return UsageResponse(
            tier="anonymous",
            daily_limit=usage.get("limit"),
            chats_today=usage.get("chats_used", 0),
            remaining=usage.get("remaining", 0),
        )

    # No session yet
    return UsageResponse(
        tier="anonymous",
        daily_limit=settings.rate_limits.ANON_CHAT_LIMIT,
        chats_today=0,
        remaining=settings.rate_limits.ANON_CHAT_LIMIT,
    )
