"""Example 1 — Basic emit with LoggingTransport.

The simplest possible usage. No Redis, no LangGraph graph needed.
Shows how to:
  - Define domain events
  - Wire up an emitter
  - Emit events from a "node" function
  - Inspect what was sent (using LoggingTransport)

Run:
    python examples/01_basic_emit.py
"""

import asyncio
from dataclasses import dataclass
from unittest.mock import patch

from agent_event_handler import (
    AgentEventEmitter,
    BaseEvent,
    EventCategory,
    EventVisibility,
    LoggingTransport,
    UIEventHandler,
)


# ── 1. Define your domain events ────────────────────────────────────────────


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
    result: str = ""
    duration_ms: int = 0


@dataclass
class BudgetWarning(BaseEvent):
    event_name: str = "system.budget_warning"
    category: EventCategory = EventCategory.SYSTEM
    visibility: EventVisibility = EventVisibility.DEBUG
    remaining_calls: int = 0


# ── 2. Simulated agent node ──────────────────────────────────────────────────


def process_task(task_id: str, emitter: AgentEventEmitter) -> str:
    """Simulated agent node that emits events during processing."""
    emitter.emit(
        TaskStarted(task_id=task_id, task_type="analysis"),
        source_node="task_processor",
    )

    # ... do work ...
    result = f"Processed {task_id} successfully"

    emitter.emit(
        TaskCompleted(task_id=task_id, result=result, duration_ms=42),
        source_node="task_processor",
    )

    emitter.emit(
        BudgetWarning(remaining_calls=5),
        source_node="task_processor",
    )

    return result


# ── 3. Wire up and run ───────────────────────────────────────────────────────


async def main():
    session_id = "session_demo_001"

    # LoggingTransport stores events in memory — no external services needed
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()

    # Create emitter — this is what nodes receive (e.g. via graph state)
    emitter = AgentEventEmitter("demo_agent", session_id)

    # Emit events via dispatch_custom_event (mock since we're outside LangGraph)
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as dispatch:
        dispatch.side_effect = lambda name, data: handler._enqueue({"event": name, **data})

        result = process_task("task_001", emitter)

    await handler.stop()

    # ── Inspect what was emitted ──
    print(f"\nResult: {result}\n")
    print(f"Events emitted ({len(transport.get_events())} total):")
    for event in transport.get_events():
        vis = event.get("visibility", "?")
        print(f"  [{vis:8s}] {event['event']}")
        if event["event"] == "task.completed":
            print(f"             task_id={event['task_id']}, duration_ms={event['duration_ms']}")
        if event["event"] == "system.budget_warning":
            print(f"             remaining_calls={event['remaining_calls']}")

    # ── Verify fields were stamped ──
    first = transport.get_events()[0]
    print(f"\nStamped fields on first event:")
    print(f"  source_agent = {first['source_agent']}")
    print(f"  source_node  = {first['source_node']}")
    print(f"  session_id   = {first['session_id']}")
    print(f"  timestamp    = {first['timestamp']}")


if __name__ == "__main__":
    asyncio.run(main())
