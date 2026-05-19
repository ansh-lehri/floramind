"""ChannelEmitter — generic async channel for specialized event streams.

Provides an alternative delivery path for events that need dedicated routing
outside the main LangGraph callback pipeline. Common use cases:
- High-throughput data streams (chart data, metrics, embeddings)
- Events needing different failure modes (buffering, retry, snapshot replay)
- Domain-specific channels (HITL approvals, plotting, analytics)

The emitter uses an async queue with a background sender task so that emit()
is always non-blocking (microseconds via put_nowait).
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Callable, Optional

if TYPE_CHECKING:
    from agent_event_handler.core.definitions import BaseEvent
    from agent_event_handler.transport.interface import EventTransport

logger = logging.getLogger(__name__)


class ChannelEmitter:
    """Generic async channel emitter with predicate-based event routing.

    Events are routed to this channel only when the predicate returns True.
    The AgentEventEmitter tests channel emitters in order; first match wins.

    The send loop is transport-agnostic — use RedisTransport, WebSocketTransport,
    LoggingTransport, or any custom EventTransport implementation.

    Args:
        transport:      EventTransport to send matched events through
        predicate:      Callable that returns True for events this channel handles.
                        Receives the original BaseEvent instance (before asdict).
        max_queue_size: Maximum queue depth; 0 = unlimited. Events are dropped
                        (with a warning) when the queue is full.

    Example — TA-style chart channel:
        >>> from agent_event_handler import ChannelEmitter, RedisTransport
        >>> chart_channel = ChannelEmitter(
        ...     transport=RedisTransport(redis_client, f"chart:{session_id}"),
        ...     predicate=lambda e: isinstance(e, ChartDataReady),
        ... )
        >>> await chart_channel.start()
        >>> emitter = AgentEventEmitter("agent", session_id, [chart_channel])

    Example — category-based routing:
        >>> internal_channel = ChannelEmitter(
        ...     transport=LoggingTransport(),
        ...     predicate=lambda e: e.visibility.value == "internal",
        ... )
    """

    def __init__(
        self,
        transport: "EventTransport",
        predicate: Callable[["BaseEvent"], bool],
        max_queue_size: int = 0,
    ):
        self.transport = transport
        self.predicate = predicate
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self._sender_task: Optional[asyncio.Task[None]] = None
        self._running: bool = False

    def matches(self, event: "BaseEvent") -> bool:
        """Test whether this channel handles the given event.

        Args:
            event: BaseEvent instance (before serialization)

        Returns:
            True if this channel should handle the event
        """
        try:
            return self.predicate(event)
        except Exception as e:
            logger.warning(f"ChannelEmitter predicate raised: {e}")
            return False

    def emit(self, event_dict: dict[str, Any]) -> None:
        """Queue an event dict for async delivery. Never blocks.

        Args:
            event_dict: Already-serialized event (from asdict(event))

        Note:
            If the queue is full (when max_queue_size > 0), the event
            is dropped and a warning is logged.
        """
        try:
            self.queue.put_nowait(event_dict)
        except asyncio.QueueFull:
            logger.warning("ChannelEmitter queue full, dropping event")

    async def start(self) -> None:
        """Start the background sender task.

        Must be called before the channel will process events.
        """
        self._running = True
        self._sender_task = asyncio.create_task(self._send_loop())
        logger.debug(f"ChannelEmitter started (transport={type(self.transport).__name__})")

    async def _send_loop(self) -> None:
        """Background sender loop.

        Continuously pulls events from the queue and sends them via transport.
        Uses a timeout to allow periodic checks of the running flag.
        """
        while self._running:
            try:
                event = await asyncio.wait_for(self.queue.get(), timeout=5.0)
                await self.transport.send(event)
                self.queue.task_done()
            except asyncio.TimeoutError:
                # Idle — loop back to check running flag
                continue
            except Exception as e:
                logger.error(f"ChannelEmitter send error: {e}")
                # Event is lost on error — no retry

    async def stop(self) -> None:
        """Stop the emitter, drain remaining events, and close transport.

        Attempts to send all queued events before stopping. If sending
        fails during shutdown, events are dropped with a warning.
        """
        self._running = False

        # Drain remaining events
        while not self.queue.empty():
            try:
                event = self.queue.get_nowait()
                await self.transport.send(event)
                self.queue.task_done()
            except Exception as e:
                logger.warning(f"ChannelEmitter failed to drain event: {e}")

        # Cancel sender task
        if self._sender_task:
            self._sender_task.cancel()
            try:
                await self._sender_task
            except asyncio.CancelledError:
                pass

        await self.transport.close()
        logger.debug("ChannelEmitter stopped")

    @property
    def is_running(self) -> bool:
        """Check if the emitter is running."""
        return self._running

    @property
    def queue_size(self) -> int:
        """Current number of events waiting in the queue."""
        return self.queue.qsize()
