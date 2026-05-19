"""User management service."""

from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.core.security import get_password_hash, verify_password
from app.models.user import AuthProvider, User, UserTier


class UserService:
    """Service for user management operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID."""
        result = await self.db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> Optional[User]:
        """Get user by email."""
        result = await self.db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def get_by_oauth(self, provider: str, oauth_id: str) -> Optional[User]:
        """Get user by OAuth provider and ID."""
        result = await self.db.execute(
            select(User).where(
                User.auth_provider == provider,
                User.oauth_id == oauth_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_user(
        self,
        email: str,
        password: Optional[str] = None,
        name: Optional[str] = None,
        auth_provider: str = AuthProvider.EMAIL.value,
        oauth_id: Optional[str] = None,
        avatar_url: Optional[str] = None,
    ) -> User:
        """Create a new user."""
        # Check if email already exists
        existing = await self.get_by_email(email)
        if existing:
            raise ConflictError("Email already registered")

        user = User(
            email=email,
            name=name,
            auth_provider=auth_provider,
            oauth_id=oauth_id,
            avatar_url=avatar_url,
            password_hash=get_password_hash(password) if password else None,
            tier=UserTier.FREE.value,
        )

        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def find_or_create_oauth_user(
        self,
        provider: str,
        oauth_id: str,
        email: str,
        name: Optional[str] = None,
        avatar_url: Optional[str] = None,
    ) -> User:
        """Find existing OAuth user or create new one."""
        # Try to find by OAuth ID first
        user = await self.get_by_oauth(provider, oauth_id)
        if user:
            # Update profile info if changed
            if name and user.name != name:
                user.name = name
            if avatar_url and user.avatar_url != avatar_url:
                user.avatar_url = avatar_url
            user.last_login_at = datetime.utcnow()
            await self.db.flush()
            return user

        # Try to find by email
        user = await self.get_by_email(email)
        if user:
            # Link existing account to OAuth
            user.auth_provider = provider
            user.oauth_id = oauth_id
            if avatar_url and not user.avatar_url:
                user.avatar_url = avatar_url
            user.last_login_at = datetime.utcnow()
            await self.db.flush()
            return user

        # Create new user
        return await self.create_user(
            email=email,
            name=name,
            auth_provider=provider,
            oauth_id=oauth_id,
            avatar_url=avatar_url,
        )

    async def authenticate(self, email: str, password: str) -> Optional[User]:
        """Authenticate user with email and password."""
        user = await self.get_by_email(email)
        if not user or not user.password_hash:
            return None
        if not verify_password(password, user.password_hash):
            return None

        user.last_login_at = datetime.utcnow()
        await self.db.flush()
        return user

    async def update_user(
        self,
        user_id: str,
        name: Optional[str] = None,
        avatar_url: Optional[str] = None,
        preferences: Optional[dict] = None,
    ) -> User:
        """Update user profile."""
        user = await self.get_by_id(user_id)
        if not user:
            raise NotFoundError("User not found")

        if name is not None:
            user.name = name
        if avatar_url is not None:
            user.avatar_url = avatar_url
        if preferences is not None:
            user.preferences = preferences

        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def upgrade_to_premium(self, user_id: str) -> User:
        """Upgrade user to premium tier."""
        user = await self.get_by_id(user_id)
        if not user:
            raise NotFoundError("User not found")

        user.tier = UserTier.PREMIUM.value
        await self.db.flush()
        await self.db.refresh(user)
        return user

    async def deactivate_user(self, user_id: str) -> None:
        """Deactivate a user account."""
        user = await self.get_by_id(user_id)
        if not user:
            raise NotFoundError("User not found")

        user.is_active = False
        await self.db.flush()

    async def get_or_create_anonymous_user(self, anon_token: str) -> User:
        """Get or create an anonymous user for the given token."""
        # Use token as oauth_id for anonymous users
        user = await self.get_by_oauth("anonymous", anon_token)
        if user:
            return user

        # Create new anonymous user
        user = User(
            email=f"anon_{anon_token[:8]}@anonymous.local",
            name="Anonymous User",
            auth_provider="anonymous",
            oauth_id=anon_token,
            tier=UserTier.FREE.value,  # Anonymous users have free tier limits
        )

        self.db.add(user)
        await self.db.flush()
        await self.db.refresh(user)
        return user
