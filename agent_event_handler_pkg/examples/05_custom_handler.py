"""Example 5 — Custom handler by extending BaseQueueHandler.

Shows how to build a domain-specific handler that:
  - Listens only to events it cares about
  - Transforms events before forwarding
  - Can be used alongside UIEventHandler and ObservabilityHandler

Use case: A metrics aggregator that tracks tool call counts and durations,
or a HITL handler that intercepts approval-needed events.

Run:
    python examples/05_custom_handler.py
"""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Optional
from uuid import UUID
from unittest.mock import patch

from agent_event_handler import (
    AgentEventEmitter,
    BaseEvent,
    BaseQueueHandler,
    EventCategory,
    EventVisibility,
    LoggingTransport,
)


# ── Domain events ────────────────────────────────────────────────────────────


@dataclass
class ToolStarted(BaseEvent):
    event_name: str = "tool.started"
    category: EventCategory = EventCategory.TOOL
    visibility: EventVisibility = EventVisibility.DEBUG
    tool_name: str = ""


@dataclass
class ToolCompleted(BaseEvent):
    event_name: str = "tool.completed"
    category: EventCategory = EventCategory.TOOL
    visibility: EventVisibility = EventVisibility.DEBUG
    tool_name: str = ""
    duration_ms: int = 0
    success: bool = True


@dataclass
class HITLRequired(BaseEvent):
    event_name: str = "hitl.approval_needed"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    approval_id: str = ""
    prompt: str = ""
    options: list = None

    def __post_init__(self):
        if self.options is None:
            self.options = []


# ── Custom handler 1: Tool metrics aggregator ────────────────────────────────


class ToolMetricsHandler(BaseQueueHandler):
    """Aggregates tool usage metrics from events.

    Intercepts tool.started and tool.completed events and computes
    per-tool call counts and average durations. Forwards a summary
    event to the transport after each completion.
    """

    def __init__(self, transport, **kwargs):
        super().__init__(transport, **kwargs)
        self.call_counts: dict[str, int] = defaultdict(int)
        self.total_durations: dict[str, int] = defaultdict(int)

    async def on_custom_event(
        self,
        name: str,
        data: Any,
        *,
        run_id: UUID,
        tags: Optional[list] = None,
        **kwargs,
    ) -> None:
        if name == "tool.started":
            tool = data.get("tool_name", "unknown")
            self.call_counts[tool] += 1

        elif name == "tool.completed":
            tool = data.get("tool_name", "unknown")
            duration = data.get("duration_ms", 0)
            self.total_durations[tool] += duration

            avg = self.total_durations[tool] / self.call_counts[tool]
            self._enqueue({
                "event": "metrics.tool_summary",
                "tool": tool,
                "total_calls": self.call_counts[tool],
                "avg_duration_ms": round(avg, 1),
            })

    def get_summary(self) -> dict:
        return {
            tool: {
                "calls": self.call_counts[tool],
                "avg_ms": round(self.total_durations[tool] / self.call_counts[tool], 1),
            }
            for tool in self.call_counts
        }


# ── Custom handler 2: HITL interceptor ────────────────────────────────────────


class HITLHandler(BaseQueueHandler):
    """Intercepts HITL approval events and queues them for human review.

    In production this would block graph execution and wait for a human
    response. Here it just forwards the event with added metadata.
    """

    async def on_custom_event(
        self,
        name: str,
        data: Any,
        *,
        run_id: UUID,
        tags: Optional[list] = None,
        **kwargs,
    ) -> None:
        if name == "hitl.approval_needed":
            self._enqueue({
                **data,
                "event": name,
                "handler": "HITLHandler",
                "requires_human_action": True,
                "run_id": str(run_id),
            })
        # Non-HITL events are ignored


# ── Simulated agent node ──────────────────────────────────────────────────────


def agent_node(emitter: AgentEventEmitter) -> None:
    """Node that uses tools and requires HITL approval."""

    for tool, duration in [("web_search", 120), ("calculator", 8), ("web_search", 95)]:
        emitter.emit(ToolStarted(tool_name=tool), source_node="agent")
        emitter.emit(ToolCompleted(tool_name=tool, duration_ms=duration), source_node="agent")

    emitter.emit(
        HITLRequired(
            approval_id="appr_001",
            prompt="Should I proceed with the analysis?",
            options=["yes", "no", "modify"],
        ),
        source_node="agent",
    )


# ── Wire up ──────────────────────────────────────────────────────────────────


async def main():
    session_id = "session_custom_handlers"

    metrics_transport = LoggingTransport(logger_name="metrics")
    hitl_transport = LoggingTransport(logger_name="hitl")

    metrics_handler = ToolMetricsHandler(metrics_transport)
    hitl_handler = HITLHandler(hitl_transport)

    await metrics_handler.start()
    await hitl_handler.start()

    emitter = AgentEventEmitter("agent", session_id)

    # Route all custom events through both handlers
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as dispatch:
        def route(name, data):
            # In a real graph, LangGraph does this routing via callbacks=[...]
            asyncio.get_event_loop().call_soon(
                lambda: asyncio.ensure_future(
                    metrics_handler.on_custom_event(name, data, run_id=__import__('uuid').uuid4())
                )
            )
            asyncio.get_event_loop().call_soon(
                lambda: asyncio.ensure_future(
                    hitl_handler.on_custom_event(name, data, run_id=__import__('uuid').uuid4())
                )
            )

        dispatch.side_effect = route
        agent_node(emitter)

    await asyncio.sleep(0.1)  # Let async handlers process

    await metrics_handler.stop()
    await hitl_handler.stop()

    # ── Output ──
    print("=== ToolMetricsHandler — per-tool summaries ===")
    for e in metrics_transport.get_events():
        print(f"  {e['tool']:15s} calls={e['total_calls']}  avg={e['avg_duration_ms']}ms")

    print(f"\n=== ToolMetricsHandler — aggregated summary ===")
    for tool, stats in metrics_handler.get_summary().items():
        print(f"  {tool}: {stats['calls']} calls, avg {stats['avg_ms']}ms")

    print(f"\n=== HITLHandler — intercepted approvals ===")
    for e in hitl_transport.get_events():
        print(f"  approval_id={e['approval_id']}")
        print(f"  prompt:     {e['prompt']}")
        print(f"  options:    {e['options']}")
        print(f"  requires_human_action: {e['requires_human_action']}")


if __name__ == "__main__":
    asyncio.run(main())
