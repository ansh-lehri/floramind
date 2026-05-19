"""Base handler with queue-based architecture.

Provides the foundational pattern for all callback handlers:
- Handler methods do queue.put_nowait() and return instantly
- Background sender task handles actual I/O
- Transport abstraction for pluggable delivery
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Optional

from langchain_core.callbacks import AsyncCallbackHandler

if TYPE_CHECKING:
    from agent_event_handler.transport.interface import EventTransport

logger = logging.getLogger(__name__)


class BaseQueueHandler(AsyncCallbackHandler):
    """Base class for queue-based callback handlers.

    All handler methods enqueue events for asynchronous processing.
    A background sender task handles actual I/O through the transport.

    Subclasses should:
    1. Override event methods (on_custom_event, on_chain_start, etc.)
    2. Call self._enqueue() with normalized event data
    3. Let the base class handle queue management and sending

    Args:
        transport:      EventTransport implementation for sending events
        max_queue_size: Maximum queue size before dropping (0 = unlimited)

    Example:
        >>> class MyHandler(BaseQueueHandler):
        ...     async def on_custom_event(self, name, data, **kwargs):
        ...         self._enqueue({"event": name, **data})
    """

    def __init__(
        self,
        transport: "EventTransport",
        max_queue_size: int = 0,
    ):
        super().__init__()
        self.queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue(
            maxsize=max_queue_size
        )
        self.transport = transport
        self._sender_task: Optional[asyncio.Task[None]] = None
        self._running: bool = False

    async def start(self) -> None:
        """Start the background sender task.

        Must be called before the handler will process events.
        """
        self._running = True
        self._sender_task = asyncio.create_task(self._send_loop())
        logger.debug(f"{self.__class__.__name__} started")

    def _enqueue(self, event: dict[str, Any]) -> None:
        """Enqueue an event for asynchronous sending.

        This method is non-blocking (uses put_nowait). If the queue
        is full, the event will be dropped with a warning.

        Args:
            event: Event dictionary to send
        """
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning(f"{self.__class__.__name__} queue full, dropping event")

    async def _send_loop(self) -> None:
        """Background loop that sends events via transport."""
        while True:
            event = await self.queue.get()

            # None is the shutdown signal
            if event is None:
                self.queue.task_done()
                break

            if self.transport.is_connected():
                try:
                    await self.transport.send(event)
                except Exception as e:
                    logger.error(f"Failed to send event: {e}")

            self.queue.task_done()

    async def stop(self) -> None:
        """Stop the handler and clean up.

        Waits for all queued events to be processed, then signals
        the sender task to stop and closes the transport.
        """
        # Wait for queue to drain
        await self.queue.join()

        # Signal sender to stop
        self.queue.put_nowait(None)

        # Wait for sender task
        if self._sender_task:
            await self._sender_task

        # Close transport
        await self.transport.close()
        self._running = False

        logger.debug(f"{self.__class__.__name__} stopped")

    @property
    def is_running(self) -> bool:
        """Check if the handler is running."""
        return self._running
