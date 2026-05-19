# agent-event-handler

Generic event handler infrastructure for LangGraph-based AI agents.

## Install

```bash
pip install -e ".[dev]"
```

## Quick Start

```python
from dataclasses import dataclass
from agent_event_handler import (
    BaseEvent, EventCategory, EventVisibility,
    AgentEventEmitter, ChannelEmitter,
    UIEventHandler, RedisTransport, LoggingTransport,
)

# 1. Define domain events in your project
@dataclass
class TaskStarted(BaseEvent):
    event_name: str = "task.started"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    task_id: str = ""

# 2. Wire up handlers and emitter
transport = RedisTransport(redis_client, f"events:{session_id}")
handler = UIEventHandler(transport)
await handler.start()

emitter = AgentEventEmitter("my_agent", session_id)

# 3. Emit events from nodes
emitter.emit(TaskStarted(task_id="t1"), source_node="start_node")

# 4. Pass handler to LangGraph
result = await graph.ainvoke(state, {"callbacks": [handler]})
await handler.stop()
```

## Optional: Dedicated Channels

Route specific events (chart data, high-throughput streams) to a separate transport:

```python
stream_channel = ChannelEmitter(
    transport=RedisTransport(redis_client, f"stream:{session_id}"),
    predicate=lambda e: e.visibility.value == "internal",
)
await stream_channel.start()

emitter = AgentEventEmitter("agent", session_id, channel_emitters=[stream_channel])
```

## See Also

- [prd.md](prd.md) — full architecture and implementation details
