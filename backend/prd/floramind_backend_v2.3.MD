# FloraMind Backend PRD — v2.3
## Agent Event Bridge: Redis PubSub → WebSocket Relay Layer

> **Document Version:** 2.3
> **Applies On Top Of:** PRD v2.2 (implement v2.1 + v2.2 first)
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Purpose

This document specifies a new **Agent Event Bridge** service that:
1. Subscribes to the Redis PubSub channel where `AgentEventEmitter` publishes events
2. Translates those events into the backend's existing `StreamEvent` format
3. Forwards them to connected WebSocket clients via the existing streaming infrastructure

The bridge is a standalone consumer service. It does **not** wire into the orchestrator
or modify any existing pipeline code — that integration is out of scope for this PRD.

---

## Background: Two Independent Systems

### System A — Backend Streaming (existing)
The `StreamingCallback` + `StreamManager` pair handles streaming from the mock pipeline:

- **Publish channel**: `stream:conv:{conversation_id}` (Redis PubSub)
- **Persist key**: `events:{message_id}` (Redis sorted set, indexed by sequence)
- **Consumers**: WebSocket handler at `/ws/stream/{conversation_id}` (already implemented)
- **Event format** (`StreamEvent`):
  ```json
  {
    "type": "thinking|token|tool_call|tool_result|complete|error",
    "message_id": "msg-uuid",
    "conversation_id": "conv-uuid",
    "sequence": 3,
    "timestamp": "2025-01-01T00:00:00Z",
    "data": { ... }
  }
  ```

### System B — Agent Event Emitter (external package)
The `agent_event_handler` package allows LangGraph nodes to emit structured events:

- **Publish channel**: `events:{session_id}` (Redis PubSub)
- **session_id**: Set to `conversation_id` by the supervisor (configurable)
- **Event format** (published as JSON):
  ```json
  {
    "event_name": "lifecycle.token",
    "category": "lifecycle",
    "visibility": "user",
    "timestamp": "2025-01-01T00:00:00Z",
    "source_node": "planner_node",
    "source_agent": "floramind_supervisor",
    "session_id": "conv-uuid",
    "metadata": {},
    "token": "Hello"
  }
  ```

### The Gap
The WebSocket handler only reads from `stream:conv:{conversation_id}`. Agent events
land on `events:{conversation_id}`. Nothing currently bridges them. This document
specifies that bridge.

---

## What Is NOT Changing

- All WebSocket route handlers — unchanged
- `StreamingCallback` and `StreamManager` — unchanged
- `stream:conv:{conversation_id}` channel — unchanged (bridge writes to it)
- `events:{message_id}` sorted set schema — unchanged (bridge writes to it)
- All orchestrator / pipeline code — unchanged
- All DB models, auth, rate limiting — unchanged

---

## Change 1 — `app/config.py` — Add Bridge Configuration

Add two settings to the `Settings` class, after the existing `AI_MOCK_MODE` field:

```python
# Agent Event Bridge settings
AGENT_EVENT_CHANNEL_PATTERN: str = "events:{session_id}"
# Pattern for the Redis PubSub channel the LangGraph supervisor publishes to.
# {session_id} is replaced with the conversation_id at runtime.
# Matches what agent_event_handler.RedisTransport uses by default.

AGENT_EVENT_BRIDGE_VISIBILITY: str = "user"
# Only events with this visibility value are forwarded to WebSocket clients.
# agent_event_handler.EventVisibility values: "user", "debug", "internal".
# Set to "user" to match the existing mock pipeline behaviour.
```

No other changes to `config.py`.

---

## Change 2 — `app/services/agent_event_bridge.py` — New File

Create this file. It is the only deliverable of this PRD.

### Overview

`AgentEventBridge` is an async context-manager service. It:
1. Subscribes to `events:{conversation_id}` on Redis PubSub
2. Runs a background listener task
3. Filters events by `visibility == AGENT_EVENT_BRIDGE_VISIBILITY`
4. Translates each agent event to a `StreamEvent` dict
5. Persists the event to the Redis sorted set `events:{message_id}`
6. Re-publishes to `stream:conv:{conversation_id}` (WebSocket consumers read this)

### Implementation

```python
"""Agent Event Bridge — Redis PubSub relay for LangGraph supervisor events.

Subscribes to the agent event channel, translates events into the backend's
StreamEvent format, and forwards them to the WebSocket delivery channel.
"""

import asyncio
import json
import logging
from typing import Optional

from app.config import settings
from app.core.redis import RedisClient

logger = logging.getLogger(__name__)


class AgentEventBridge:
    """
    Bridges LangGraph AgentEventEmitter events to the backend WebSocket stream.

    Lifecycle:
        bridge = AgentEventBridge(redis, conversation_id, message_id)
        async with bridge:
            await run_langgraph_supervisor(...)
        # bridge stops automatically on exit

    The bridge runs a background listener task. Events arriving on the agent
    channel are translated and re-published to the WebSocket delivery channel.
    """

    def __init__(
        self,
        redis: RedisClient,
        conversation_id: str,
        message_id: str,
    ):
        self.redis = redis
        self.conversation_id = conversation_id
        self.message_id = message_id

        # Derive channel names from config pattern
        self._agent_channel = settings.AGENT_EVENT_CHANNEL_PATTERN.replace(
            "{session_id}", conversation_id
        )
        self._stream_channel = f"stream:conv:{conversation_id}"
        self._events_key = f"events:{message_id}"

        self._sequence: int = 0
        self._task: Optional[asyncio.Task] = None

    async def __aenter__(self) -> "AgentEventBridge":
        self._task = asyncio.create_task(
            self._listen(),
            name=f"agent_bridge:{self.conversation_id}",
        )
        logger.info(
            "AgentEventBridge started",
            extra={
                "conversation_id": self.conversation_id,
                "message_id": self.message_id,
                "agent_channel": self._agent_channel,
            },
        )
        return self

    async def __aexit__(self, *_) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info(
            "AgentEventBridge stopped",
            extra={"conversation_id": self.conversation_id},
        )

    async def _listen(self) -> None:
        """Subscribe to the agent channel and process events until cancelled."""
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(self._agent_channel)
        try:
            async for raw in pubsub.listen():
                if raw["type"] != "message":
                    continue
                await self._handle_raw(raw["data"])
        except asyncio.CancelledError:
            pass
        finally:
            try:
                await pubsub.unsubscribe(self._agent_channel)
                await pubsub.close()
            except Exception:
                pass

    async def _handle_raw(self, data: bytes | str) -> None:
        """Parse one raw Redis message and forward it if it passes the filter."""
        try:
            event_dict = json.loads(data)
        except (json.JSONDecodeError, TypeError):
            logger.warning("AgentEventBridge: failed to parse event", extra={"data": data})
            return

        # Visibility filter
        visibility = event_dict.get("visibility", "")
        if visibility != settings.AGENT_EVENT_BRIDGE_VISIBILITY:
            return

        stream_event = self._translate(event_dict)
        if stream_event is None:
            return

        await self._persist(stream_event)
        await self._publish(stream_event)

    def _translate(self, agent_event: dict) -> Optional[dict]:
        """
        Translate an agent event dict into a backend StreamEvent dict.

        Returns None if the event should be silently dropped (no translation
        exists and it is not safe to forward as-is).

        Translation table:
          lifecycle.token        → type=token
          lifecycle.node_started → type=thinking
          lifecycle.node_ended   → (dropped — no corresponding backend type)
          lifecycle.node_error   → type=error
          tool.started           → type=tool_call
          tool.ended             → type=tool_result
          llm.*                  → (dropped — debug-level, not for UI)
          custom.*               → type=agent_event  (pass-through)
          all others             → type=agent_event  (pass-through)
        """
        self._sequence += 1
        event_name: str = agent_event.get("event_name", "")
        timestamp: str = agent_event.get("timestamp", "")

        base = {
            "message_id": self.message_id,
            "conversation_id": self.conversation_id,
            "sequence": self._sequence,
            "timestamp": timestamp,
        }

        if event_name == "lifecycle.token":
            return {
                **base,
                "type": "token",
                "data": {
                    "content": agent_event.get("token", ""),
                    "index": self._sequence,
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
            # Drop — no corresponding UI event type
            self._sequence -= 1  # do not increment for dropped events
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
            # LLM lifecycle events are debug-only; drop even if visibility slipped through
            self._sequence -= 1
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

    async def _persist(self, stream_event: dict) -> None:
        """Persist event to Redis sorted set for replay (24-hour TTL)."""
        try:
            serialised = json.dumps(stream_event, default=str)
            await self.redis.client.zadd(
                self._events_key,
                {serialised: stream_event["sequence"]},
            )
            await self.redis.client.expire(self._events_key, 86400)
        except Exception:
            logger.exception("AgentEventBridge: failed to persist event")

    async def _publish(self, stream_event: dict) -> None:
        """Publish event to the WebSocket delivery channel."""
        try:
            serialised = json.dumps(stream_event, default=str)
            await self.redis.publish(self._stream_channel, serialised)
        except Exception:
            logger.exception("AgentEventBridge: failed to publish event")
```

### Design Notes

- **Zero blocking**: listener runs as a background `asyncio.Task`. Whatever calls the
  bridge runs concurrently; the bridge does not block it.
- **Graceful shutdown**: `__aexit__` cancels the task and unsubscribes from Redis cleanly
  (no leaked pubsub connections).
- **Dropped events** do not increment the sequence counter, keeping sequences dense.
- **Unknown events** forward as `agent_event` type rather than being silently dropped —
  the frontend can choose to ignore unrecognised types.

---

## Change 3 — New `agent_event` Stream Event Type (Documentation)

The bridge introduces a new `type` value (`"agent_event"`) not present in the existing
mock pipeline. The `StreamEvent` schema is extended:

```
type:
  "thinking"    — AI reasoning stage (existing)
  "token"       — LLM token (existing)
  "tool_call"   — Tool invocation (existing)
  "tool_result" — Tool result (existing)
  "complete"    — Final response (existing)
  "error"       — Error condition (existing)
  "agent_event" — Pass-through for custom/unknown agent events (NEW)
```

`agent_event` payload shape:
```json
{
  "type": "agent_event",
  "message_id": "msg-uuid",
  "conversation_id": "conv-uuid",
  "sequence": 7,
  "timestamp": "2025-01-01T00:00:00Z",
  "data": {
    "event_name": "custom.recommendation_ready",
    "category": "custom",
    "source_node": "recommender_node",
    "payload": {
      "plant_ids": ["plant-001", "plant-002"]
    }
  }
}
```

The frontend should treat unknown `type` values as no-ops.

---

## Verification Checklist

```
Unit tests for AgentEventBridge._translate():
- [ ] lifecycle.token → type=token, data.content = token field value
- [ ] lifecycle.node_started → type=thinking, data.stage = node field
- [ ] lifecycle.node_ended → returns None, sequence not incremented
- [ ] lifecycle.node_error → type=error
- [ ] tool.started → type=tool_call
- [ ] tool.ended → type=tool_result
- [ ] llm.* → returns None (dropped), sequence not incremented
- [ ] custom.anything → type=agent_event (pass-through)
- [ ] unknown event_name → type=agent_event (pass-through)
- [ ] Events with visibility != AGENT_EVENT_BRIDGE_VISIBILITY → dropped before _translate

Unit tests for AgentEventBridge lifecycle:
- [ ] __aenter__ creates background asyncio.Task
- [ ] __aexit__ cancels task and unsubscribes from Redis
- [ ] JSON parse errors handled gracefully (logs warning, does not raise)

Integration tests:
- [ ] Publish lifecycle.token to events:{conv_id} → appears on stream:conv:{conv_id} as type=token
- [ ] Stop bridge → publish event → does NOT appear on stream channel
- [ ] AGENT_EVENT_CHANNEL_PATTERN replaces {session_id} correctly at bridge init

Configuration tests:
- [ ] AGENT_EVENT_CHANNEL_PATTERN defaults to "events:{session_id}"
- [ ] AGENT_EVENT_BRIDGE_VISIBILITY defaults to "user"
```

---

## Implementation Order

```
Step 1 — app/config.py
  Add AGENT_EVENT_CHANNEL_PATTERN and AGENT_EVENT_BRIDGE_VISIBILITY.

Step 2 — app/services/agent_event_bridge.py
  Create the file as specified above.
```

---

## Hard Constraints

- Do not modify `StreamManager`, `StreamingCallback`, or any orchestrator code
- Do not modify the WebSocket route handler
- Do not change the `stream:conv:{conversation_id}` or `events:{message_id}` key formats
- The bridge must not block its caller — it runs as a concurrent background task
- The bridge must clean up its Redis subscription on exit
- Do not validate or parse the internal structure of agent events beyond what is
  needed for translation — treat unknown fields as opaque

---

*FloraMind Backend PRD v2.3 — Agent Event Bridge*
