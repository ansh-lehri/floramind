"""Example 4 — Child emitters for subagents.

Shows how a parent agent creates child emitters for subagents.
All children share the same session_id and channel_emitters as the parent,
but stamp their own source_agent name on every event.

Use case: Multi-agent system where a supervisor spawns specialized subagents,
and all events from every subagent are correlated by session_id.

Run:
    python examples/04_child_emitter_subagents.py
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


# ── Domain events ────────────────────────────────────────────────────────────


@dataclass
class SubtaskAssigned(BaseEvent):
    event_name: str = "supervisor.subtask_assigned"
    category: EventCategory = EventCategory.LIFECYCLE
    visibility: EventVisibility = EventVisibility.USER
    subtask_id: str = ""
    assigned_to: str = ""


@dataclass
class SubtaskResult(BaseEvent):
    event_name: str = "subtask.result"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    subtask_id: str = ""
    result: str = ""


# ── Agent nodes ──────────────────────────────────────────────────────────────


def supervisor_node(emitter: AgentEventEmitter) -> list[str]:
    """Supervisor assigns work to subagents."""
    subtasks = ["research", "summarize", "validate"]

    for task in subtasks:
        emitter.emit(
            SubtaskAssigned(subtask_id=task, assigned_to=f"{task}_agent"),
            source_node="supervisor",
        )

    return subtasks


def subagent_node(task_id: str, emitter: AgentEventEmitter) -> str:
    """Subagent processes its task. Uses a child emitter for its own source_agent."""
    result = f"{task_id} completed by {emitter.source_agent}"
    emitter.emit(
        SubtaskResult(subtask_id=task_id, result=result),
        source_node=f"{task_id}_worker",
    )
    return result


# ── Run ──────────────────────────────────────────────────────────────────────


async def main():
    session_id = "session_multiagent_001"

    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()

    # Parent emitter for the supervisor
    supervisor_emitter = AgentEventEmitter("supervisor", session_id)

    dispatched = []
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as dispatch:
        dispatch.side_effect = lambda name, data: (
            handler._enqueue({"event": name, **data}),
            dispatched.append(data),
        )

        # Supervisor runs
        subtasks = supervisor_node(supervisor_emitter)

        # Each subagent gets a child emitter — inherits session_id, new source_agent
        for task in subtasks:
            child_emitter = supervisor_emitter.child(f"{task}_agent")
            subagent_node(task, child_emitter)

    await handler.stop()

    # ── Output ──
    print("=== All events (correlated by session_id) ===")
    for e in transport.get_events():
        print(f"  [{e.get('source_agent', '?'):20s}] [{e.get('source_node', '?'):20s}] {e['event']}")

    print("\n=== Verify all share the same session_id ===")
    session_ids = {e.get("session_id") for e in transport.get_events()}
    print(f"  Unique session_ids: {session_ids}")
    assert session_ids == {session_id}, "All events must share the same session_id"
    print("  ✓ All events correlated by session_id")

    print("\n=== Verify each agent stamped its own source_agent ===")
    agent_names = {e.get("source_agent") for e in transport.get_events()}
    print(f"  Agents seen: {sorted(agent_names)}")
    assert "supervisor" in agent_names
    assert "research_agent" in agent_names
    assert "summarize_agent" in agent_names
    assert "validate_agent" in agent_names
    print("  ✓ Each subagent stamped its own name")


if __name__ == "__main__":
    asyncio.run(main())
