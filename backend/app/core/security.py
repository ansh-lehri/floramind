"""Security utilities - JWT tokens, password hashing, etc."""

from datetime import datetime, timedelta
from typing import Any, Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.config import settings


# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def get_password_hash(password: str) -> str:
    """Hash a password."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


class AuthService:
    """Authentication service for JWT token management."""

    def __init__(
        self,
        secret: str = settings.JWT_SECRET,
        algorithm: str = settings.JWT_ALGORITHM,
        access_expire_minutes: int = settings.JWT_EXPIRE_MINUTES,
        refresh_expire_days: int = settings.JWT_REFRESH_EXPIRE_DAYS,
    ):
        self.secret = secret
        self.algorithm = algorithm
        self.access_expire = timedelta(minutes=access_expire_minutes)
        self.refresh_expire = timedelta(days=refresh_expire_days)

    def create_access_token(
        self,
        user_id: str,
        tier: str = "free",
        extra_claims: Optional[dict[str, Any]] = None,
    ) -> str:
        """Create an access token."""
        payload = {
            "sub": user_id,
            "type": "access",
            "tier": tier,
            "exp": datetime.utcnow() + self.access_expire,
            "iat": datetime.utcnow(),
        }
        if extra_claims:
            payload.update(extra_claims)
        return jwt.encode(payload, self.secret, algorithm=self.algorithm)

    def create_refresh_token(self, user_id: str) -> str:
        """Create a refresh token."""
        payload = {
            "sub": user_id,
            "type": "refresh",
            "exp": datetime.utcnow() + self.refresh_expire,
            "iat": datetime.utcnow(),
        }
        return jwt.encode(payload, self.secret, algorithm=self.algorithm)

    def verify_token(self, token: str) -> dict[str, Any]:
        """Verify and decode a token."""
        try:
            payload = jwt.decode(token, self.secret, algorithms=[self.algorithm])
            return payload
        except JWTError as e:
            raise ValueError(f"Invalid token: {e}") from e

    def decode_token(self, token: str) -> Optional[dict[str, Any]]:
        """Decode a token without raising exceptions."""
        try:
            return self.verify_token(token)
        except ValueError:
            return None

    def get_user_id_from_token(self, token: str) -> Optional[str]:
        """Extract user ID from token."""
        payload = self.decode_token(token)
        if payload:
            return payload.get("sub")
        return None

    def is_access_token(self, token: str) -> bool:
        """Check if token is an access token."""
        payload = self.decode_token(token)
        return payload is not None and payload.get("type") == "access"

    def is_refresh_token(self, token: str) -> bool:
        """Check if token is a refresh token."""
        payload = self.decode_token(token)
        return payload is not None and payload.get("type") == "refresh"


# Global auth service instance
auth_service = AuthService()
