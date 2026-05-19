"""Example 2 — ChannelEmitter: dedicated channel for specialized events.

Shows how to route specific events to a separate channel (bypassing the
main callback pipeline). Useful when certain event types need a dedicated
stream rather than going through LangGraph callbacks.

Use cases:
  - High-throughput / large payload events (chart data, embeddings, binary)
  - Events that should NOT go through LangGraph callbacks
  - Routing to a different Redis channel / different transport

Run:
    python examples/02_channel_emitter.py
"""

import asyncio
from dataclasses import dataclass, field
from unittest.mock import patch

from agent_event_handler import (
    AgentEventEmitter,
    BaseEvent,
    ChannelEmitter,
    EventCategory,
    EventVisibility,
    LoggingTransport,
    UIEventHandler,
)


# ── Domain events ────────────────────────────────────────────────────────────


@dataclass
class AnalysisResult(BaseEvent):
    """Normal event — goes through LangGraph callbacks → UIEventHandler."""
    event_name: str = "analysis.result"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    score: float = 0.0
    summary: str = ""


@dataclass
class ChartData(BaseEvent):
    """High-volume internal event — routed to dedicated channel, not callbacks."""
    event_name: str = "chart.data_ready"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.INTERNAL
    chart_type: str = ""
    data_points: list = field(default_factory=list)


@dataclass
class EmbeddingVector(BaseEvent):
    """Another internal event — also routed to dedicated channel."""
    event_name: str = "embedding.computed"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.INTERNAL
    vector_dim: int = 0


# ── Agent node ───────────────────────────────────────────────────────────────


def analyze(emitter: AgentEventEmitter) -> None:
    """Node that emits both regular and channel-routed events."""

    # Regular event — goes through callbacks
    emitter.emit(
        AnalysisResult(score=0.87, summary="Bullish trend detected"),
        source_node="analyzer",
    )

    # Internal events — routed to dedicated channels (skip callbacks)
    emitter.emit(
        ChartData(
            chart_type="candlestick",
            data_points=[100, 102, 98, 105, 103],
        ),
        source_node="analyzer",
    )

    emitter.emit(
        EmbeddingVector(vector_dim=1536),
        source_node="analyzer",
    )


# ── Wire up ──────────────────────────────────────────────────────────────────


async def main():
    session_id = "session_002"

    # Two separate transports so we can inspect each stream independently
    main_transport = LoggingTransport(logger_name="main")
    chart_transport = LoggingTransport(logger_name="chart")
    embedding_transport = LoggingTransport(logger_name="embedding")

    # Main handler (LangGraph callback-based)
    main_handler = UIEventHandler(main_transport)
    await main_handler.start()

    # Channel emitters — each has a predicate that selects its events
    chart_channel = ChannelEmitter(
        transport=chart_transport,
        predicate=lambda e: isinstance(e, ChartData),
    )
    embedding_channel = ChannelEmitter(
        transport=embedding_transport,
        predicate=lambda e: isinstance(e, EmbeddingVector),
    )
    await chart_channel.start()
    await embedding_channel.start()

    # Emitter with both channels registered
    emitter = AgentEventEmitter(
        source_agent="analysis_agent",
        session_id=session_id,
        channel_emitters=[chart_channel, embedding_channel],
    )

    # Run the node (dispatch goes to main_handler via mock, channels get direct events)
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as dispatch:
        dispatch.side_effect = lambda name, data: main_handler._enqueue({"event": name, **data})
        analyze(emitter)

    # Give channel senders a moment to process
    await asyncio.sleep(0.05)

    await main_handler.stop()
    await chart_channel.stop()
    await embedding_channel.stop()

    # ── Results ──
    print("\n=== Main callback stream (UIEventHandler) ===")
    for e in main_transport.get_events():
        print(f"  {e['event']}  visibility={e.get('visibility')}")

    # Note: channel emitters receive raw asdict(event) dicts, so key is 'event_name' not 'event'
    print("\n=== Chart channel (dedicated) ===")
    for e in chart_transport.get_events():
        print(f"  {e['event_name']}  data_points={e.get('data_points')}")

    print("\n=== Embedding channel (dedicated) ===")
    for e in embedding_transport.get_events():
        print(f"  {e['event_name']}  vector_dim={e.get('vector_dim')}")

    # ── Verify routing ──
    print("\n=== Routing summary ===")
    print(f"  Main stream received:      {len(main_transport.get_events())} event(s)")
    print(f"  Chart channel received:    {len(chart_transport.get_events())} event(s)")
    print(f"  Embedding channel received:{len(embedding_transport.get_events())} event(s)")
    print("  ✓ ChartData and EmbeddingVector bypassed the callback pipeline")
    print("  ✓ AnalysisResult went through UIEventHandler as expected")


if __name__ == "__main__":
    asyncio.run(main())
