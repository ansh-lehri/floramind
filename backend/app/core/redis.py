"""Redis client configuration and connection management."""

from typing import Optional

import redis.asyncio as redis
from redis.asyncio import Redis

from app.config import settings


class RedisClient:
    """Redis client wrapper with connection pooling."""

    def __init__(self) -> None:
        self._client: Optional[Redis] = None
        self._pubsub_client: Optional[Redis] = None

    async def connect(self) -> None:
        """Initialize Redis connection."""
        self._client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        # Separate connection for pubsub
        self._pubsub_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )

    async def disconnect(self) -> None:
        """Close Redis connections."""
        if self._client:
            await self._client.close()
        if self._pubsub_client:
            await self._pubsub_client.close()

    @property
    def client(self) -> Redis:
        """Get Redis client instance."""
        if not self._client:
            raise RuntimeError("Redis not connected. Call connect() first.")
        return self._client

    @property
    def pubsub_client(self) -> Redis:
        """Get Redis pubsub client instance."""
        if not self._pubsub_client:
            raise RuntimeError("Redis pubsub not connected. Call connect() first.")
        return self._pubsub_client

    # Convenience methods
    async def get(self, key: str) -> Optional[str]:
        """Get value by key."""
        return await self.client.get(key)

    async def set(
        self, key: str, value: str, ex: Optional[int] = None
    ) -> None:
        """Set key-value with optional expiration."""
        await self.client.set(key, value, ex=ex)

    async def delete(self, key: str) -> None:
        """Delete key."""
        await self.client.delete(key)

    async def incr(self, key: str) -> int:
        """Increment key."""
        return await self.client.incr(key)

    async def expire(self, key: str, seconds: int) -> None:
        """Set key expiration."""
        await self.client.expire(key, seconds)

    async def hget(self, name: str, key: str) -> Optional[str]:
        """Get hash field value."""
        return await self.client.hget(name, key)

    async def hset(self, name: str, key: Optional[str] = None, value: Optional[str] = None, mapping: Optional[dict] = None) -> None:
        """Set hash field(s)."""
        if mapping:
            await self.client.hset(name, mapping=mapping)
        elif key and value:
            await self.client.hset(name, key, value)

    async def hgetall(self, name: str) -> dict:
        """Get all hash fields."""
        return await self.client.hgetall(name)

    async def hincrby(self, name: str, key: str, amount: int = 1) -> int:
        """Increment hash field."""
        return await self.client.hincrby(name, key, amount)

    async def publish(self, channel: str, message: str) -> int:
        """Publish message to channel."""
        return await self.client.publish(channel, message)

    def pubsub(self):
        """Get pubsub instance."""
        return self.pubsub_client.pubsub()


# Global Redis client instance
redis_client = RedisClient()


async def get_redis() -> Redis:
    """Dependency to get Redis client."""
    return redis_client.client
