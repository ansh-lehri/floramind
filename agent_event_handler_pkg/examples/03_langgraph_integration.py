"""Example 3 — Full LangGraph integration.

Shows the complete real-world wiring:
  - LangGraph StateGraph with nodes that emit events
  - UIEventHandler wired in via callbacks
  - ObservabilityHandler alongside for tracing
  - ChannelEmitter for a dedicated internal stream
  - emitter passed through graph state (configurable key)

This is the pattern to follow for any new agentic project.

Run (requires: pip install langgraph):
    python examples/03_langgraph_integration.py
"""

import asyncio
from dataclasses import dataclass, field
from typing import TypedDict
from unittest.mock import AsyncMock, patch

from agent_event_handler import (
    AgentEventEmitter,
    BaseEvent,
    ChannelEmitter,
    EventCategory,
    EventVisibility,
    LoggingTransport,
    ObservabilityHandler,
    UIEventHandler,
)


# ── Domain events ────────────────────────────────────────────────────────────


@dataclass
class StepStarted(BaseEvent):
    event_name: str = "workflow.step_started"
    category: EventCategory = EventCategory.LIFECYCLE
    visibility: EventVisibility = EventVisibility.USER
    step_name: str = ""


@dataclass
class StepCompleted(BaseEvent):
    event_name: str = "workflow.step_completed"
    category: EventCategory = EventCategory.LIFECYCLE
    visibility: EventVisibility = EventVisibility.USER
    step_name: str = ""
    output_preview: str = ""


@dataclass
class MetricUpdate(BaseEvent):
    """Internal metric — routed to dedicated channel."""
    event_name: str = "metrics.update"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.INTERNAL
    metric_name: str = ""
    value: float = 0.0


# ── Graph state ──────────────────────────────────────────────────────────────


class WorkflowState(TypedDict):
    input: str
    emitter: AgentEventEmitter
    results: list[str]


# ── Graph nodes ──────────────────────────────────────────────────────────────


def fetch_data(state: WorkflowState) -> WorkflowState:
    emitter = state["emitter"]

    emitter.emit(StepStarted(step_name="fetch_data"), source_node="fetch_data")
    # ... actual fetch logic here ...
    result = f"fetched: {state['input']}"
    emitter.emit(MetricUpdate(metric_name="fetch_latency_ms", value=45.2), source_node="fetch_data")
    emitter.emit(StepCompleted(step_name="fetch_data", output_preview=result[:50]), source_node="fetch_data")

    return {**state, "results": [result]}


def process_data(state: WorkflowState) -> WorkflowState:
    emitter = state["emitter"]

    emitter.emit(StepStarted(step_name="process_data"), source_node="process_data")
    # ... actual processing here ...
    processed = [r.upper() for r in state["results"]]
    emitter.emit(MetricUpdate(metric_name="items_processed", value=len(processed)), source_node="process_data")
    emitter.emit(StepCompleted(step_name="process_data", output_preview=str(processed)[:50]), source_node="process_data")

    return {**state, "results": processed}


# ── Wiring ───────────────────────────────────────────────────────────────────


async def run_workflow(user_input: str, session_id: str):
    """Full wiring: emitter + handlers + graph."""

    # ── Transports (swap LoggingTransport with RedisTransport in production) ──
    event_transport = LoggingTransport(logger_name="events")
    obs_transport = LoggingTransport(logger_name="observability")
    metrics_transport = LoggingTransport(logger_name="metrics")

    # ── Handlers ──
    event_handler = UIEventHandler(event_transport)
    obs_handler = ObservabilityHandler(obs_transport, include_inputs=False, include_outputs=False)

    await event_handler.start()
    await obs_handler.start()

    # ── Dedicated channel for internal metrics ──
    metrics_channel = ChannelEmitter(
        transport=metrics_transport,
        predicate=lambda e: isinstance(e, MetricUpdate),
    )
    await metrics_channel.start()

    # ── Emitter — passed through state to every node ──
    emitter = AgentEventEmitter(
        source_agent="workflow_agent",
        session_id=session_id,
        channel_emitters=[metrics_channel],
    )

    # ── Build and run graph ──
    try:
        from langgraph.graph import StateGraph, END

        builder = StateGraph(WorkflowState)
        builder.add_node("fetch_data", fetch_data)
        builder.add_node("process_data", process_data)
        builder.set_entry_point("fetch_data")
        builder.add_edge("fetch_data", "process_data")
        builder.add_edge("process_data", END)
        graph = builder.compile()

        initial_state: WorkflowState = {
            "input": user_input,
            "emitter": emitter,
            "results": [],
        }

        result = await graph.ainvoke(
            initial_state,
            config={"callbacks": [event_handler, obs_handler]},
        )

    except ImportError:
        # langgraph not installed — simulate by calling nodes directly
        print("(langgraph not installed — running nodes directly)\n")
        state: WorkflowState = {"input": user_input, "emitter": emitter, "results": []}
        with patch("agent_event_handler.core.emitter.dispatch_custom_event") as dispatch:
            dispatch.side_effect = lambda name, data: event_handler._enqueue({"event": name, **data})
            state = fetch_data(state)
            state = process_data(state)
        result = state

    # ── Drain and stop ──
    await asyncio.sleep(0.05)
    await event_handler.stop()
    await obs_handler.stop()
    await metrics_channel.stop()

    # ── Output ──
    print("=== Workflow result ===")
    print(f"  output: {result['results']}\n")

    print(f"=== Events stream ({len(event_transport.get_events())} events) ===")
    for e in event_transport.get_events():
        print(f"  [{e.get('visibility', '?'):8s}] {e['event']}")

    print(f"\n=== Metrics channel ({len(metrics_transport.get_events())} metrics) ===")
    for e in metrics_transport.get_events():
        print(f"  {e['metric_name']} = {e['value']}")

    print(f"\n=== Observability stream ({len(obs_transport.get_events())} events) ===")
    for e in obs_transport.get_events():
        print(f"  {e['event']}")

    return result


if __name__ == "__main__":
    asyncio.run(run_workflow("hello world", session_id="session_003"))
