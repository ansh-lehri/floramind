"""Redis pub/sub transport."""

import json
import logging
from typing import Any

try:
    import redis.asyncio as redis
except ImportError:
    redis = None

from agent_event_handler.transport.interface import EventTransport

logger = logging.getLogger(__name__)


class RedisTransport(EventTransport):
    """Transport that publishes events to a Redis pub/sub channel.

    Uses Redis pub/sub for decoupled, resilient event delivery between
    agent server and backend consumers. Events are JSON serialized before
    publishing; non-serializable values (e.g. datetime) are coerced to str.

    Args:
        redis_client: Async Redis client (redis.asyncio.Redis)
        channel:      Redis channel name (e.g. "events:{session_id}")

    Example:
        >>> import redis.asyncio as redis
        >>> client = redis.Redis(host="localhost", port=6379)
        >>> transport = RedisTransport(client, "events:session_123")
        >>> await transport.send({"event": "tool.started", "tool": "search"})
    """

    def __init__(
        self,
        redis_client: Any,  # redis.asyncio.Redis
        channel: str,
    ):
        if redis is None:
            raise ImportError(
                "redis package not installed. "
                "Install with: pip install 'redis[hiredis]>=5.0'"
            )
        self._redis = redis_client
        self._channel = channel

    async def send(self, event: dict[str, Any]) -> None:
        """Publish event to Redis channel.

        Args:
            event: Event dictionary to publish (JSON serialized, datetime → str)
        """
        try:
            message = json.dumps(event, default=str)
            await self._redis.publish(self._channel, message)
        except Exception as e:
            logger.error(f"Failed to publish to Redis channel {self._channel}: {e}")
            raise

    async def close(self) -> None:
        """No-op — Redis client lifecycle is managed externally."""
        pass

    def is_connected(self) -> bool:
        """Always returns True; the Redis client handles reconnection internally."""
        return True

    @property
    def channel(self) -> str:
        """Redis channel name this transport publishes to."""
        return self._channel
