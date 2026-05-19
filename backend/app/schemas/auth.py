"""Authentication schemas."""

from datetime import datetime
from typing import Optional

from pydantic import EmailStr, Field

from app.schemas.common import BaseSchema


class TokenResponse(BaseSchema):
    """JWT token response."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Token expiry in seconds")


class RefreshTokenRequest(BaseSchema):
    """Request to refresh access token."""

    refresh_token: Optional[str] = None


class AccessTokenResponse(BaseSchema):
    """Refreshed access token response."""

    access_token: str
    expires_in: int


class UsageInfo(BaseSchema):
    """User usage information."""

    chats_today: Optional[int] = None
    chats_used: Optional[int] = None
    daily_limit: Optional[int] = None
    limit: Optional[int] = None
    remaining: int
    reset_at: Optional[datetime] = None


class SignupPrompt(BaseSchema):
    """Prompt for anonymous users to sign up."""

    message: str
    url: str = "/signup"


class UserResponse(BaseSchema):
    """Authenticated user response."""

    id: str
    email: EmailStr
    name: Optional[str] = None
    avatar_url: Optional[str] = None
    tier: str = "free"
    auth_provider: str = "email"
    usage: Optional[UsageInfo] = None
    created_at: datetime


class AnonymousUserResponse(BaseSchema):
    """Anonymous user response."""

    is_anonymous: bool = True
    usage: UsageInfo
    signup_prompt: SignupPrompt = SignupPrompt(
        message="Sign up to save your chats and get 5 free chats per day!"
    )


class FeaturesInfo(BaseSchema):
    """User tier features."""

    history_retention: bool = True
    image_uploads: bool = True
    priority_processing: bool = False


class UsageResponse(BaseSchema):
    """Full usage and limits response."""

    tier: str
    daily_limit: Optional[int] = None
    chats_today: int = 0
    remaining: int
    reset_at: Optional[datetime] = None
    features: FeaturesInfo = FeaturesInfo()
