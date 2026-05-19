"""Agent Event Bridge — shared Redis PubSub relay for supervisor events."""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Optional

from app.config import settings
from app.core.redis import RedisClient

logger = logging.getLogger(__name__)


@dataclass
class ConversationBridgeState:
    conversation_id: str
    agent_channel: str
    stream_channel: str
    pubsub_task: Optional[asyncio.Task] = None
    ref_count: int = 0
    message_ids: set[str] = field(default_factory=set)
    sequence_by_message: dict[str, int] = field(default_factory=dict)


class AgentEventBridgeManager:
    """Manages one bridge listener per active conversation."""

    def __init__(self, redis: RedisClient):
        self.redis = redis
        self._lock = asyncio.Lock()
        self._states: dict[str, ConversationBridgeState] = {}

    async def acquire(self, conversation_id: str, message_id: str) -> None:
        async with self._lock:
            state = self._states.get(conversation_id)
            if state is None:
                state = ConversationBridgeState(
                    conversation_id=conversation_id,
                    agent_channel=settings.AGENT_EVENT_CHANNEL_PATTERN.replace(
                        "{session_id}", conversation_id
                    ),
                    stream_channel=f"stream:conv:{conversation_id}",
                )
                self._states[conversation_id] = state
                state.pubsub_task = asyncio.create_task(
                    self._listen(state),
                    name=f"agent_bridge:{conversation_id}",
                )
            state.ref_count += 1
            state.message_ids.add(message_id)
            state.sequence_by_message.setdefault(message_id, 0)

    async def release(self, conversation_id: str, message_id: str) -> None:
        task_to_cancel = None
        async with self._lock:
            state = self._states.get(conversation_id)
            if state is None:
                return
            state.ref_count = max(0, state.ref_count - 1)
            state.message_ids.discard(message_id)
            state.sequence_by_message.pop(message_id, None)
            if state.ref_count == 0:
                task_to_cancel = state.pubsub_task
                self._states.pop(conversation_id, None)

        if task_to_cancel and not task_to_cancel.done():
            task_to_cancel.cancel()
            try:
                await task_to_cancel
            except asyncio.CancelledError:
                pass

    async def close(self) -> None:
        async with self._lock:
            tasks = [
                state.pubsub_task
                for state in self._states.values()
                if state.pubsub_task and not state.pubsub_task.done()
            ]
            self._states.clear()
        for task in tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _listen(self, state: ConversationBridgeState) -> None:
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(state.agent_channel)
        try:
            async for raw in pubsub.listen():
                if raw["type"] != "message":
                    continue
                await self._handle_raw(state, raw["data"])
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await pubsub.unsubscribe(state.agent_channel)
                await pubsub.close()
            except Exception:
                logger.exception("AgentEventBridge: failed closing pubsub")

    async def _handle_raw(self, state: ConversationBridgeState, data: bytes | str) -> None:
        try:
            event_dict = json.loads(data)
        except (json.JSONDecodeError, TypeError):
            logger.warning("AgentEventBridge: failed to parse event", extra={"data": data})
            return

        visibility = event_dict.get("visibility", "")
        if visibility != settings.AGENT_EVENT_BRIDGE_VISIBILITY:
            return

        translated = self._translate(event_dict)
        if translated is None:
            return

        async with self._lock:
            active_message_ids = list(state.message_ids)
        for message_id in active_message_ids:
            sequence = await self._next_sequence(state.conversation_id, message_id)
            stream_event = {
                **translated,
                "message_id": message_id,
                "conversation_id": state.conversation_id,
                "sequence": sequence,
            }
            await self._persist(message_id, stream_event)
            await self._publish(state.stream_channel, stream_event)

    async def _next_sequence(self, conversation_id: str, message_id: str) -> int:
        async with self._lock:
            state = self._states.get(conversation_id)
            if state is None:
                return 1
            current = state.sequence_by_message.get(message_id, 0) + 1
            state.sequence_by_message[message_id] = current
            return current

    def _translate(self, agent_event: dict) -> Optional[dict]:
        """
        Translate an agent event dict into a backend StreamEvent dict.

        Returns None for events that should be silently dropped.

        Translation table:
          lifecycle.token        → type=token
          lifecycle.node_started → type=thinking
          lifecycle.node_ended   → dropped (no corresponding backend type)
          lifecycle.node_error   → type=error
          tool.started           → type=tool_call
          tool.ended             → type=tool_result
          llm.*                  → dropped (debug-level)
          custom.* / unknown     → type=agent_event (pass-through)
        """
        event_name: str = agent_event.get("event_name", "")
        timestamp: str = agent_event.get("timestamp", "")

        base = {
            "timestamp": timestamp,
        }

        if event_name == "lifecycle.token":
            return {
                **base,
                "type": "token",
                "data": {
                    "content": agent_event.get("token", ""),
                    "index": 0,
                },
            }

        if event_name == "lifecycle.node_started":
            return {
                **base,
                "type": "thinking",
                "data": {
                    "stage": agent_event.get("node", agent_event.get("source_node", "")),
                    "content": None,
                },
            }

        if event_name == "lifecycle.node_ended":
            return None

        if event_name == "lifecycle.node_error":
            return {
                **base,
                "type": "error",
                "data": {
                    "code": "node_error",
                    "message": agent_event.get("error_message", "An error occurred"),
                    "recoverable": False,
                },
            }

        if event_name == "tool.started":
            return {
                **base,
                "type": "tool_call",
                "data": {
                    "tool": agent_event.get("tool", ""),
                    "input": None,
                },
            }

        if event_name == "tool.ended":
            return {
                **base,
                "type": "tool_result",
                "data": {
                    "tool": agent_event.get("tool", ""),
                    "result": None,
                },
            }

        if event_name.startswith("llm."):
            return None

        # Custom or unknown events: pass through as agent_event type
        return {
            **base,
            "type": "agent_event",
            "data": {
                "event_name": event_name,
                "category": agent_event.get("category", ""),
                "source_node": agent_event.get("source_node", ""),
                "payload": {
                    k: v for k, v in agent_event.items()
                    if k not in {
                        "event_name", "category", "visibility",
                        "timestamp", "source_node", "source_agent",
                        "session_id", "metadata",
                    }
                },
            },
        }

    async def _persist(self, message_id: str, stream_event: dict) -> None:
        """Persist event to Redis sorted set for replay (24-hour TTL)."""
        try:
            events_key = f"events:{message_id}"
            serialised = json.dumps(stream_event, default=str)
            await self.redis.client.zadd(
                events_key,
                {serialised: stream_event["sequence"]},
            )
            await self.redis.client.expire(events_key, 86400)
        except Exception:
            logger.exception("AgentEventBridge: failed to persist event")

    async def _publish(self, stream_channel: str, stream_event: dict) -> None:
        """Publish event to the WebSocket delivery channel."""
        try:
            serialised = json.dumps(stream_event, default=str)
            await self.redis.publish(stream_channel, serialised)
        except Exception:
            logger.exception("AgentEventBridge: failed to publish event")


_bridge_managers: dict[int, AgentEventBridgeManager] = {}


def get_agent_event_bridge_manager(redis: RedisClient) -> AgentEventBridgeManager:
    """Get a bridge manager instance scoped to a RedisClient object."""
    manager = _bridge_managers.get(id(redis))
    if manager is None:
        manager = AgentEventBridgeManager(redis)
        _bridge_managers[id(redis)] = manager
    return manager


async def close_all_agent_event_bridge_managers() -> None:
    for manager in list(_bridge_managers.values()):
        await manager.close()
    _bridge_managers.clear()


class AgentEventBridge:
    """Context manager API used by orchestrator; backed by shared manager."""

    def __init__(self, redis: RedisClient, conversation_id: str, message_id: str):
        self.redis = redis
        self.conversation_id = conversation_id
        self.message_id = message_id
        self.manager = get_agent_event_bridge_manager(redis)

    async def __aenter__(self) -> "AgentEventBridge":
        await self.manager.acquire(self.conversation_id, self.message_id)
        return self

    async def __aexit__(self, *_) -> None:
        await self.manager.release(self.conversation_id, self.message_id)
