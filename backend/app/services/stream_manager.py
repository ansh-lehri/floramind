"""Stream manager for WebSocket real-time updates."""

import asyncio
import json
from datetime import datetime
from typing import Any, Callable, Optional

from app.core.redis import RedisClient
from app.schemas.streaming import StreamEvent, StreamEventType


class StreamingCallback:
    """Callback handler for AI streaming events."""

    def __init__(
        self,
        stream_manager: "StreamManager",
        message_id: str,
        conversation_id: str,
    ):
        self.stream_manager = stream_manager
        self.message_id = message_id
        self.conversation_id = conversation_id
        self.sequence = 0

    async def emit(self, event_type: str, data: dict) -> None:
        """Emit a streaming event."""
        self.sequence += 1

        event = StreamEvent(
            type=StreamEventType(event_type),
            message_id=self.message_id,
            data=data,
            sequence=self.sequence,
            timestamp=datetime.utcnow(),
        )

        # Broadcast to clients
        await self.stream_manager.broadcast(self.conversation_id, event)

        # Persist for replay
        await self.stream_manager.persist(self.message_id, event)

    async def emit_thinking(self, stage: str, content: Optional[str] = None) -> None:
        """Emit a thinking event."""
        await self.emit("thinking", {"stage": stage, "content": content})

    async def emit_token(self, token: str, index: int = 0) -> None:
        """Emit a token event."""
        await self.emit("token", {"content": token, "index": index})

    async def emit_tool_call(self, tool: str, input_data: Optional[dict] = None) -> None:
        """Emit a tool call event."""
        await self.emit("tool_call", {"tool": tool, "input": input_data})

    async def emit_tool_result(self, tool: str, result: Any) -> None:
        """Emit a tool result event."""
        await self.emit("tool_result", {"tool": tool, "result": result})

    async def emit_complete(
        self,
        content: str,
        intent: Optional[str] = None,
        recommendations: Optional[list] = None,
        attachments: Optional[list] = None,
    ) -> None:
        """Emit a completion event."""
        await self.emit(
            "complete",
            {
                "content": content,
                "intent": intent,
                "recommendations": recommendations or [],
                "attachments": attachments or [],
            },
        )

    async def emit_error(
        self, code: str, message: str, recoverable: bool = True
    ) -> None:
        """Emit an error event."""
        await self.emit(
            "error",
            {"code": code, "message": message, "recoverable": recoverable},
        )


class StreamManager:
    """Manager for WebSocket streaming via Redis PubSub."""

    def __init__(self, redis: RedisClient):
        self.redis = redis
        self._subscribers: dict[str, set[Callable]] = {}

    def get_channel_name(self, conversation_id: str) -> str:
        """Get Redis channel name for a conversation."""
        return f"stream:conv:{conversation_id}"

    async def broadcast(self, conversation_id: str, event: StreamEvent) -> None:
        """Broadcast an event to all subscribers of a conversation."""
        channel = self.get_channel_name(conversation_id)
        message = event.model_dump_json()
        await self.redis.publish(channel, message)

    async def persist(self, message_id: str, event: StreamEvent) -> None:
        """Persist an event for replay capability."""
        key = f"events:{message_id}"
        event_json = event.model_dump_json()

        # Store event in a sorted set by sequence
        await self.redis.client.zadd(key, {event_json: event.sequence or 0})

        # Expire after 24 hours
        await self.redis.expire(key, 86400)

    async def get_events(self, message_id: str, after_sequence: int = 0) -> list[dict]:
        """Get persisted events for replay."""
        key = f"events:{message_id}"

        # Get events after the specified sequence
        events = await self.redis.client.zrangebyscore(
            key, after_sequence + 1, "+inf"
        )

        return [json.loads(e) for e in events]

    async def subscribe(
        self, conversation_id: str, callback: Callable[[dict], Any]
    ) -> None:
        """Subscribe to a conversation's events."""
        channel = self.get_channel_name(conversation_id)

        if channel not in self._subscribers:
            self._subscribers[channel] = set()
            # Start listening in background
            asyncio.create_task(self._listen(channel))

        self._subscribers[channel].add(callback)

    async def unsubscribe(
        self, conversation_id: str, callback: Callable[[dict], Any]
    ) -> None:
        """Unsubscribe from a conversation's events."""
        channel = self.get_channel_name(conversation_id)

        if channel in self._subscribers:
            self._subscribers[channel].discard(callback)

            if not self._subscribers[channel]:
                del self._subscribers[channel]

    async def _listen(self, channel: str) -> None:
        """Listen for events on a Redis channel."""
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(channel)

        try:
            async for message in pubsub.listen():
                if message["type"] == "message":
                    data = json.loads(message["data"])

                    # Notify all subscribers
                    if channel in self._subscribers:
                        for callback in self._subscribers[channel]:
                            try:
                                await callback(data)
                            except Exception:
                                pass  # Don't let one subscriber break others
        finally:
            await pubsub.unsubscribe(channel)

    def create_callback(
        self, message_id: str, conversation_id: str
    ) -> StreamingCallback:
        """Create a streaming callback for AI processing."""
        return StreamingCallback(self, message_id, conversation_id)
