# agent-event-handler — Product Requirements Document

**Version:** 0.1.0
**Status:** Implemented

---

## 1. Problem Statement

Every agentic project built on LangGraph needs the same event infrastructure:

- Non-blocking emission from graph nodes to downstream consumers (UI, backend, observability)
- LangGraph callback integration (`on_chain_start`, `on_llm_new_token`, `on_tool_start`, etc.)
- Transport abstraction so the same handler works with Redis, WebSocket, or in-memory
- Dedicated channels for high-throughput or specialized event streams
- Correlation metadata (session_id, source_agent, source_node) on every event

Without a shared package, each project reimplements this infrastructure independently — leading to maintenance overhead, inconsistency, and domain logic leaking into generic code. Domain-specific event dataclasses (e.g. `ChartDataReady`, `OrderPlaced`, `ApprovalRequired`) are coupled to the same file as the infrastructure, making it impossible to reuse just the infrastructure layer.

---

## 2. Goals

1. **Zero domain logic** — package contains no domain-specific event types; all domain events live in consuming projects
2. **LangGraph/langchain-core compatible** — works as `AsyncCallbackHandler` in the LangGraph callback system
3. **Pip installable** — standard Python package, isolated venv, editable install for development
4. **Extensible by design** — consuming projects define events by subclassing `BaseEvent`; no fork required
5. **Transport agnostic** — Redis, WebSocket, and logging transports provided; custom transports via `EventTransport` ABC
6. **Non-blocking emission** — `emit()` completes in microseconds; all I/O happens in background tasks
7. **Separate channels** — specialized event streams (chart data, HITL, metrics) can bypass the main callback pipeline

---

## 3. Non-Goals

- Not a message broker (no persistence, no acknowledgment, no replay)
- Not a replacement for Langfuse or LangSmith (use `ObservabilityHandler` to forward to those systems)
- Not opinionated about domain event schemas (define them in your own package)
- Does not manage Redis connection lifecycle (caller manages the Redis client)

---

## 4. Architecture Overview

```
Agent Node
  │
  └─ AgentEventEmitter.emit(event, source_node="node_name")
       │
       ├─ Stamps: source_agent, source_node, session_id, timestamp
       │
       ├─ [For each ChannelEmitter in channel_emitters]
       │   ├─ if channel.matches(event):
       │   │   └─ channel.emit(event_dict)  → queue.put_nowait()
       │   │       └─ _send_loop() → transport.send()  [background task]
       │   │                            └─ Redis / WS / Logging
       │   └─ (first match wins, returns)
       │
       └─ [Fallback] dispatch_custom_event(name, event_dict)
               └─ LangGraph callback system
                   ├─ UIEventHandler → queue → RedisTransport → Redis pub/sub
                   └─ ObservabilityHandler → queue → LoggingTransport → Langfuse/LangSmith
```

---

## 5. Component Reference

### Core Events

| Class | Location | Purpose |
|-------|----------|---------|
| `BaseEvent` | `core/definitions.py` | Base dataclass all events inherit from |
| `EventCategory` | `core/definitions.py` | Enum: LIFECYCLE, TOOL, LLM, SYSTEM, CUSTOM |
| `EventVisibility` | `core/definitions.py` | Enum: USER, DEBUG, INTERNAL |

**`BaseEvent` fields:**

| Field | Type | Description |
|-------|------|-------------|
| `event_name` | str | Dot-separated name, e.g. `"tool.started"` |
| `category` | EventCategory | Broad category for filtering |
| `visibility` | EventVisibility | Who should see this event |
| `timestamp` | str | UTC ISO-8601, auto-populated |
| `source_agent` | str | Stamped by AgentEventEmitter at emit time |
| `source_node` | str | Stamped by AgentEventEmitter at emit time |
| `session_id` | str | Stamped by AgentEventEmitter at emit time |
| `metadata` | dict | Arbitrary extra data |

### Emission

| Class | Location | Purpose |
|-------|----------|---------|
| `AgentEventEmitter` | `core/emitter.py` | Primary interface for nodes to emit events |
| `ChannelEmitter` | `channels/channel_emitter.py` | Async channel for specialized streams |

### Handlers (LangGraph callbacks)

| Class | Location | Purpose |
|-------|----------|---------|
| `BaseQueueHandler` | `handlers/base.py` | Abstract base for queue-backed handlers |
| `UIEventHandler` | `handlers/ui.py` | Delivers events to Redis for UI/backend |
| `ObservabilityHandler` | `handlers/observability.py` | Sends all events to observability backends |

### Transports

| Class | Location | Best for |
|-------|----------|----------|
| `LoggingTransport` | `transport/logging.py` | Testing, local development |
| `RedisTransport` | `transport/redis.py` | Server-to-server via Redis pub/sub |
| `WebSocketTransport` | `transport/websocket.py` | Direct-to-browser or agent-embedded server |

---

## 6. Event Extension Pattern

Define domain events in your own package:

```python
# myproject/events.py
from dataclasses import dataclass, field
from agent_event_handler import BaseEvent, EventCategory, EventVisibility

@dataclass
class TaskStarted(BaseEvent):
    event_name: str = "task.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    task_id: str = ""
    task_type: str = ""

@dataclass
class TaskCompleted(BaseEvent):
    event_name: str = "task.completed"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    task_id: str = ""
    result_summary: str = ""
    duration_ms: int = 0

@dataclass
class StreamData(BaseEvent):
    """High-throughput event for a dedicated channel."""
    event_name: str = "stream.data_chunk"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.INTERNAL
    chunk: bytes = field(default_factory=bytes)
```

---

## 7. ChannelEmitter Pattern

`ChannelEmitter` is for event streams that need dedicated delivery outside the main callback pipeline.

**When to use:**
- High-throughput / large payload data (charts, embeddings, binary streams)
- Different failure modes required (e.g. need buffering or replay)
- Events that should not be seen by observability/tracing handlers
- Domain-specific routing to specialized services

**Configuration:**

```python
from agent_event_handler import ChannelEmitter, RedisTransport

# Route by type
stream_channel = ChannelEmitter(
    transport=RedisTransport(redis_client, f"stream:{session_id}"),
    predicate=lambda e: isinstance(e, StreamData),
    max_queue_size=1000,
)

# Route by visibility
internal_channel = ChannelEmitter(
    transport=RedisTransport(redis_client, f"internal:{session_id}"),
    predicate=lambda e: e.visibility.value == "internal",
)

# Route by category
custom_channel = ChannelEmitter(
    transport=WebSocketTransport(websocket=ws_conn),
    predicate=lambda e: e.category == EventCategory.CUSTOM,
)
```

**Lifecycle (required):**

```python
await stream_channel.start()      # start background sender task

emitter = AgentEventEmitter(
    "my_agent",
    session_id,
    channel_emitters=[stream_channel, internal_channel],
)
# ... run agent ...

await stream_channel.stop()       # drain queue, close transport
```

---

## 8. Transport Guide

### `LoggingTransport` — Testing and development

```python
from agent_event_handler import LoggingTransport

transport = LoggingTransport()
handler = UIEventHandler(transport)
await handler.start()
# ... run tests ...
events = transport.get_events()
assert any(e["event"] == "tool.started" for e in events)
```

### `RedisTransport` — Server-to-server event delivery

```python
import redis.asyncio as redis
from agent_event_handler import RedisTransport, UIEventHandler

redis_client = redis.Redis(host="localhost", port=6379, decode_responses=True)
transport = RedisTransport(redis_client, f"events:{session_id}")
handler = UIEventHandler(transport)
await handler.start()
```

Backend subscribes:
```python
pubsub = redis_client.pubsub()
await pubsub.subscribe(f"events:{session_id}")
async for message in pubsub.listen():
    event = json.loads(message["data"])
    await websocket.send_json(event)
```

### `WebSocketTransport` — Direct-to-browser or embedded server

Client mode (agent connects out):
```python
transport = WebSocketTransport(url="ws://backend:8000/agent-events", reconnect=True)
```

Passthrough mode (agent inside FastAPI):
```python
@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    transport = WebSocketTransport(websocket=ws)
    handler = UIEventHandler(transport)
    await handler.start()
    await graph.ainvoke(state, {"callbacks": [handler]})
    await handler.stop()
```

---

## 9. Handler Guide

### `UIEventHandler` — Primary UI delivery

Handles both:
- Custom events from `AgentEventEmitter` (already structured dicts)
- Built-in LangGraph events (on_chain_start, on_llm_new_token, on_tool_start, etc.) — normalized to same dict format

Filters noisy internal nodes: LangGraph, RunnableSequence, RunnableLambda.

```python
transport = RedisTransport(redis_client, f"events:{session_id}")
handler = UIEventHandler(transport)
await handler.start()
result = await graph.ainvoke(state, {"callbacks": [handler]})
await handler.stop()
```

### `ObservabilityHandler` — Tracing and debugging

Same event coverage as UIEventHandler but includes full inputs/outputs for tracing.
Use with `LoggingTransport` locally, or with a custom transport for Langfuse/LangSmith.

```python
transport = LoggingTransport()  # or your Langfuse transport
obs_handler = ObservabilityHandler(transport, include_inputs=True, include_outputs=True)
await obs_handler.start()
result = await graph.ainvoke(state, {"callbacks": [obs_handler]})
await obs_handler.stop()
```

### `BaseQueueHandler` — Custom handlers

Extend to create custom handlers:

```python
from agent_event_handler import BaseQueueHandler

class MetricsHandler(BaseQueueHandler):
    async def on_custom_event(self, name, data, *, run_id, **kwargs):
        if name == "task.completed":
            self._enqueue({
                "metric": "task_duration_ms",
                "value": data.get("duration_ms", 0),
            })
```

---

## 10. Wiring Example (Full Stack)

```python
import redis.asyncio as redis
from agent_event_handler import (
    AgentEventEmitter, ChannelEmitter, UIEventHandler, ObservabilityHandler,
    RedisTransport, LoggingTransport,
)
from myproject.events import TaskStarted, StreamData

async def run_agent(session_id: str, user_input: str):
    redis_client = redis.Redis(host="localhost", port=6379, decode_responses=True)

    # Channel for high-throughput stream data
    stream_channel = ChannelEmitter(
        transport=RedisTransport(redis_client, f"stream:{session_id}"),
        predicate=lambda e: isinstance(e, StreamData),
    )

    # Handler for all events → UI
    event_handler = UIEventHandler(
        RedisTransport(redis_client, f"events:{session_id}")
    )

    # Handler for observability
    obs_handler = ObservabilityHandler(LoggingTransport())

    # Emitter for nodes
    emitter = AgentEventEmitter("my_agent", session_id, [stream_channel])

    await stream_channel.start()
    await event_handler.start()
    await obs_handler.start()

    result = await graph.ainvoke(
        {"input": user_input, "emitter": emitter},
        {"callbacks": [event_handler, obs_handler]},
    )

    await event_handler.stop()
    await obs_handler.stop()
    await stream_channel.stop()

    return result
```

---

## 11. Migrating an Existing Project

If you have a project with a custom event handler tightly coupled to domain logic, follow these steps to migrate to `agent-event-handler`.

### Step 1 — Add the dependency

```toml
# pyproject.toml
[project]
dependencies = [
    "agent-event-handler>=0.1.0",
]
```

### Step 2 — Move domain events into your project

Keep all project-specific event dataclasses in your own package, inheriting from `BaseEvent`:

```python
# myproject/events.py
from dataclasses import dataclass
from agent_event_handler import BaseEvent, EventCategory, EventVisibility

@dataclass
class OrderPlaced(BaseEvent):
    event_name: str = "order.placed"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    order_id: str = ""
    total: float = 0.0

@dataclass
class StreamChunk(BaseEvent):
    """High-throughput — route via ChannelEmitter, not LangGraph callbacks."""
    event_name: str = "stream.chunk"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    chunk: str = ""
```

### Step 3 — Replace custom emitter with `AgentEventEmitter`

```python
# Before (custom emitter with hardcoded channel)
from myproject.internal.emitter import CustomEmitter
emitter = CustomEmitter(redis_client, session_id, stream_channel="stream:...")

# After
from agent_event_handler import AgentEventEmitter, ChannelEmitter, RedisTransport
from myproject.events import StreamChunk

stream_channel = ChannelEmitter(
    transport=RedisTransport(redis_client, f"stream:{session_id}"),
    predicate=lambda e: isinstance(e, StreamChunk),
)
emitter = AgentEventEmitter("my_agent", session_id, channel_emitters=[stream_channel])
```

### Step 4 — Replace custom handler with `UIEventHandler`

```python
# Before
from myproject.internal.handlers import CustomEventHandler
handler = CustomEventHandler(redis_client, session_id)

# After
from agent_event_handler import UIEventHandler, RedisTransport
handler = UIEventHandler(RedisTransport(redis_client, f"events:{session_id}"))
await handler.start()
result = await graph.ainvoke(state, {"callbacks": [handler]})
await handler.stop()
```

### Step 5 — Delete infrastructure, keep domain logic

After migrating, your project should only contain:
- Domain event dataclasses (inheriting `BaseEvent`)
- Graph nodes and state definitions
- Project-specific handlers if needed (extending `BaseQueueHandler`)

The infrastructure (emitter, transports, handlers) comes entirely from `agent-event-handler`.

---

## 12. Package Details

**Location:** `/Users/ansh/Desktop/tools/agent_event_handler_pkg/`

**Install:**
```bash
cd agent_event_handler_pkg
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

**Run tests:**
```bash
pytest tests/ -v
```

**Dependencies:**
- `langchain-core>=0.3.0` — `AsyncCallbackHandler` base class, `dispatch_custom_event`
- `redis[hiredis]>=5.0` — async Redis client for `RedisTransport`
- `websockets>=12.0` — WebSocket client for `WebSocketTransport`
