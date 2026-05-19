"""Anonymous user session management service."""

import hashlib
import secrets
from datetime import datetime
from typing import Optional

from starlette.responses import Response

from app.config import settings
from app.core.exceptions import RateLimitError
from app.core.redis import RedisClient


class AnonymousService:
    """Service for managing anonymous user sessions."""

    def __init__(self, redis: RedisClient):
        self.redis = redis
        # Load from config
        self.chat_limit = settings.rate_limits.ANON_CHAT_LIMIT
        self.token_ttl = settings.rate_limits.ANON_TOKEN_TTL_DAYS * 86400  # days to seconds
        self.max_tokens_per_ip = settings.rate_limits.ANON_MAX_TOKENS_PER_IP

    async def get_or_create_anon_session(
        self,
        anon_token: Optional[str],
        response: Response,
        client_ip: str,
    ) -> tuple[str, dict]:
        """Get existing anon session or create new one."""

        if anon_token:
            # Check if valid
            session = await self.redis.hgetall(f"anon:{anon_token}")
            if session:
                # Update last active
                await self.redis.hset(
                    f"anon:{anon_token}",
                    "last_active",
                    datetime.utcnow().isoformat(),
                )
                return anon_token, session

        # Abuse prevention: check tokens per IP
        ip_hash = hashlib.sha256(client_ip.encode()).hexdigest()[:16]
        ip_token_count = await self.redis.get(f"anon_ip:{ip_hash}")
        if ip_token_count and int(ip_token_count) >= self.max_tokens_per_ip:
            raise RateLimitError("Too many sessions from this IP")

        # Create new anonymous session
        new_token = secrets.token_urlsafe(16)
        session_data = {
            "chats_used": "0",
            "created_at": datetime.utcnow().isoformat(),
            "last_active": datetime.utcnow().isoformat(),
            "ip_hash": ip_hash,
        }

        await self.redis.hset(f"anon:{new_token}", mapping=session_data)
        await self.redis.expire(f"anon:{new_token}", self.token_ttl)

        # Track tokens per IP
        await self.redis.incr(f"anon_ip:{ip_hash}")
        await self.redis.expire(f"anon_ip:{ip_hash}", self.token_ttl)

        # Set cookie
        response.set_cookie(
            key="anon_token",
            value=new_token,
            max_age=self.token_ttl,
            httponly=True,
            secure=not settings.DEBUG,  # Secure in production
            samesite="lax",
        )

        return new_token, session_data

    async def check_anon_limit(self, anon_token: str) -> tuple[bool, int]:
        """Check if anonymous user has chats remaining."""
        chats_used = await self.redis.hget(f"anon:{anon_token}", "chats_used")
        chats_used = int(chats_used or 0)

        remaining = max(0, self.chat_limit - chats_used)
        allowed = remaining > 0

        return allowed, remaining

    async def increment_anon_usage(self, anon_token: str) -> int:
        """Increment chat count for anonymous user."""
        await self.redis.hincrby(f"anon:{anon_token}", "chats_used", 1)
        await self.redis.hset(
            f"anon:{anon_token}",
            "last_active",
            datetime.utcnow().isoformat(),
        )
        chats_used = await self.redis.hget(f"anon:{anon_token}", "chats_used")
        return int(chats_used or 0)

    async def get_anon_usage(self, anon_token: str) -> dict:
        """Get anonymous user usage info."""
        session = await self.redis.hgetall(f"anon:{anon_token}")
        chats_used = int(session.get("chats_used", 0)) if session else 0
        remaining = max(0, self.chat_limit - chats_used)

        return {
            "chats_used": chats_used,
            "limit": self.chat_limit,
            "remaining": remaining,
        }

    async def delete_anon_session(self, anon_token: str) -> None:
        """Delete an anonymous session."""
        await self.redis.delete(f"anon:{anon_token}")
