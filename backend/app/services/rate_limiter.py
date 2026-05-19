"""Rate limiting service."""

from datetime import datetime, timedelta
from typing import Optional

from app.config import settings
from app.core.redis import RedisClient


class DailyRateLimiter:
    """Daily rate limiter for registered users."""

    def __init__(self, redis: RedisClient):
        self.redis = redis
        # Load limits from config
        self.limits = {
            "anonymous": settings.rate_limits.ANON_CHAT_LIMIT,
            "free": settings.rate_limits.FREE_DAILY_LIMIT,
            "premium": settings.rate_limits.PREMIUM_DAILY_LIMIT,
        }

    async def check_limit(self, user_id: str, user_tier: str) -> tuple[bool, int, Optional[int]]:
        """
        Check if user can make a request.
        Returns: (allowed, used, limit)
        """
        limit = self.limits.get(user_tier)

        if limit is None:
            return True, 0, None  # Unlimited

        today = datetime.utcnow().strftime("%Y-%m-%d")
        key = f"ratelimit:daily:{user_id}:{today}"

        current = await self.redis.get(key)
        used = int(current) if current else 0

        remaining = max(0, limit - used)
        allowed = remaining > 0

        return allowed, used, limit

    async def check_and_increment(
        self, user_id: str, user_tier: str
    ) -> tuple[bool, int, Optional[int]]:
        """
        Check if user can make a request, increment if allowed.
        Returns: (allowed, used, limit)
        """
        limit = self.limits.get(user_tier)

        if limit is None:
            return True, 0, None  # Unlimited

        today = datetime.utcnow().strftime("%Y-%m-%d")
        key = f"ratelimit:daily:{user_id}:{today}"

        # Atomic increment and check
        current = await self.redis.incr(key)

        if current == 1:
            # First request today, set expiry to midnight + buffer
            seconds_until_midnight = self._seconds_until_midnight()
            await self.redis.expire(key, seconds_until_midnight + 3600)

        if current > limit:
            # Decrement (we over-counted)
            await self.redis.client.decr(key)
            return False, limit, limit

        return True, current, limit

    async def get_usage(self, user_id: str, user_tier: str) -> dict:
        """Get current usage info for a user."""
        limit = self.limits.get(user_tier)

        if limit is None:
            return {
                "tier": user_tier,
                "daily_limit": None,
                "chats_today": 0,
                "remaining": -1,  # -1 indicates unlimited
                "reset_at": None,
            }

        today = datetime.utcnow().strftime("%Y-%m-%d")
        key = f"ratelimit:daily:{user_id}:{today}"

        current = await self.redis.get(key)
        used = int(current) if current else 0
        remaining = max(0, limit - used)

        # Calculate reset time (midnight UTC)
        reset_at = (datetime.utcnow() + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

        return {
            "tier": user_tier,
            "daily_limit": limit,
            "chats_today": used,
            "remaining": remaining,
            "reset_at": reset_at.isoformat() + "Z",
        }

    def _seconds_until_midnight(self) -> int:
        """Calculate seconds until midnight UTC."""
        now = datetime.utcnow()
        midnight = (now + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return int((midnight - now).total_seconds())


class APIRateLimiter:
    """API rate limiter (requests per minute)."""

    def __init__(self, redis: RedisClient):
        self.redis = redis
        self.requests = settings.rate_limits.API_RATE_LIMIT_REQUESTS
        self.window = settings.rate_limits.API_RATE_LIMIT_WINDOW

    async def check(self, key: str) -> bool:
        """Check if request is allowed."""
        rate_key = f"rate:{key}"
        current = await self.redis.incr(rate_key)

        if current == 1:
            await self.redis.expire(rate_key, self.window)

        return current <= self.requests

    async def get_remaining(self, key: str) -> int:
        """Get remaining requests in window."""
        rate_key = f"rate:{key}"
        current = await self.redis.get(rate_key)
        used = int(current) if current else 0
        return max(0, self.requests - used)
