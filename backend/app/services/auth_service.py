"""Authentication service with Google OAuth support."""

from datetime import datetime, timedelta
from typing import Optional

from authlib.integrations.starlette_client import OAuth
from starlette.requests import Request

from app.config import settings
from app.core.security import AuthService


class AuthServiceImpl(AuthService):
    """Extended authentication service with OAuth support."""

    def __init__(self):
        super().__init__()
        self.oauth = OAuth()
        self._configure_oauth()

    def _configure_oauth(self) -> None:
        """Configure OAuth providers."""
        if settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET:
            self.oauth.register(
                name="google",
                client_id=settings.GOOGLE_CLIENT_ID,
                client_secret=settings.GOOGLE_CLIENT_SECRET,
                server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
                client_kwargs={"scope": "openid email profile"},
            )

    async def get_google_redirect_url(self, request: Request) -> str:
        """Get Google OAuth redirect URL."""
        redirect_uri = settings.GOOGLE_REDIRECT_URI or str(request.url_for("google_callback"))
        return await self.oauth.google.authorize_redirect(request, redirect_uri)

    async def handle_google_callback(self, request: Request) -> dict:
        """Handle Google OAuth callback and return user info."""
        token = await self.oauth.google.authorize_access_token(request)
        user_info = token.get("userinfo")

        if not user_info:
            raise ValueError("Failed to get user info from Google")

        return {
            "oauth_id": user_info.get("sub"),
            "email": user_info.get("email"),
            "name": user_info.get("name"),
            "avatar_url": user_info.get("picture"),
        }

    def create_token_pair(self, user_id: str, tier: str = "free") -> dict:
        """Create access and refresh token pair."""
        access_token = self.create_access_token(user_id, tier)
        refresh_token = self.create_refresh_token(user_id)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": int(self.access_expire.total_seconds()),
        }

    def refresh_access_token(self, refresh_token: str) -> Optional[dict]:
        """Refresh access token using refresh token."""
        payload = self.decode_token(refresh_token)
        if not payload or payload.get("type") != "refresh":
            return None

        user_id = payload.get("sub")
        tier = payload.get("tier", "free")

        if not user_id:
            return None

        access_token = self.create_access_token(user_id, tier)
        return {
            "access_token": access_token,
            "expires_in": int(self.access_expire.total_seconds()),
        }


# Global auth service instance
auth_service = AuthServiceImpl()
