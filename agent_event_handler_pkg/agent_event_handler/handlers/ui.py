"""UIEventHandler — primary handler for UI/backend event delivery.

Normalizes LangGraph built-in callbacks (chain, LLM, tool) and custom
AgentEventEmitter events into a unified dict format, then delivers them
via the injected transport (Redis, WebSocket, Logging, or any custom).

The transport is swappable — the handler itself has no dependency on Redis.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Optional
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler

if TYPE_CHECKING:
    from agent_event_handler.transport.interface import EventTransport

logger = logging.getLogger(__name__)


class UIEventHandler(AsyncCallbackHandler):
    """Handler that delivers agent events to downstream consumers (UI, backend).

    Listens to all LangGraph callbacks and normalizes them into a consistent
    event dict format. Filters out noisy internal LangGraph nodes. Uses a
    queue-based design so handler methods never block the graph execution.

    The transport determines *where* events go — swap it without changing
    this handler:
        UIEventHandler(RedisTransport(...))     → Redis pub/sub
        UIEventHandler(WebSocketTransport(...)) → direct WebSocket
        UIEventHandler(LoggingTransport())      → in-memory (testing)

    Differences from ObservabilityHandler:
        - Filters internal nodes (LangGraph, RunnableSequence, RunnableLambda)
        - Does not include full inputs/outputs (keeps payloads small for UI)
        - Designed for user-facing event streams, not tracing

    Args:
        transport: EventTransport to deliver events through

    Example:
        >>> transport = RedisTransport(redis_client, f"events:{session_id}")
        >>> handler = UIEventHandler(transport)
        >>> await handler.start()
        >>> await graph.ainvoke(state, {"callbacks": [handler]})
        >>> await handler.stop()
    """

    def __init__(self, transport: "EventTransport"):
        super().__init__()
        self.queue: asyncio.Queue[Optional[dict[str, Any]]] = asyncio.Queue()
        self.transport = transport
        self._sender_task: Optional[asyncio.Task[None]] = None
        self._running: bool = False

    async def start(self) -> None:
        """Start the background sender task."""
        self._running = True
        self._sender_task = asyncio.create_task(self._send_loop())
        logger.debug("UIEventHandler started")

    async def _send_loop(self) -> None:
        """Background sender loop."""
        while True:
            event = await self.queue.get()
            if event is None:
                self.queue.task_done()
                break
            if self.transport.is_connected():
                try:
                    await self.transport.send(event)
                except Exception as e:
                    logger.error(f"Failed to send event: {e}")
            self.queue.task_done()

    def _enqueue(self, event: dict[str, Any]) -> None:
        """Add event to the queue (non-blocking)."""
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning("UIEventHandler queue full, dropping event")

    # ── Custom events (from AgentEventEmitter) — already structured ──

    async def on_custom_event(
        self,
        name: str,
        data: Any,
        *,
        run_id: UUID,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle custom events dispatched by AgentEventEmitter."""
        self._enqueue({"event": name, **data})

    # ── Built-in events — normalize into same structure ──

    async def on_chain_start(
        self,
        serialized: dict[str, Any],
        inputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle chain/node start events."""
        name = serialized.get("name") if serialized else "unknown"
        # Filter out noisy internal LangGraph nodes
        if name in ("LangGraph", "RunnableSequence", "RunnableLambda"):
            return
        self._enqueue({
            "event": "lifecycle.node_started",
            "category": "lifecycle",
            "visibility": "user",
            "node": name,
            "run_id": str(run_id),
        })

    async def on_chain_end(
        self,
        outputs: dict[str, Any],
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle chain/node end events."""
        self._enqueue({
            "event": "lifecycle.node_ended",
            "category": "lifecycle",
            "visibility": "user",
            "output_keys": list(outputs.keys()) if isinstance(outputs, dict) else None,
            "run_id": str(run_id),
        })

    async def on_chain_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle chain/node error events."""
        self._enqueue({
            "event": "lifecycle.node_error",
            "category": "lifecycle",
            "visibility": "user",
            "error_type": type(error).__name__,
            "error_message": str(error),
            "run_id": str(run_id),
        })

    async def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle LLM start events."""
        name = serialized.get("name") if serialized else "unknown"
        self._enqueue({
            "event": "llm.started",
            "category": "lifecycle",
            "visibility": "debug",
            "model": name,
            "run_id": str(run_id),
        })

    async def on_llm_new_token(
        self,
        token: str,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle LLM token streaming events."""
        self._enqueue({
            "event": "lifecycle.token",
            "category": "lifecycle",
            "visibility": "user",
            "token": token,
            "run_id": str(run_id),
        })

    async def on_llm_end(
        self,
        response: Any,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle LLM end events."""
        self._enqueue({
            "event": "llm.ended",
            "category": "lifecycle",
            "visibility": "debug",
            "run_id": str(run_id),
        })

    async def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle tool start events."""
        name = serialized.get("name") if serialized else "unknown"
        self._enqueue({
            "event": "tool.started",
            "category": "tool",
            "visibility": "debug",
            "tool": name,
            "run_id": str(run_id),
        })

    async def on_tool_end(
        self,
        output: Any,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle tool end events."""
        self._enqueue({
            "event": "tool.ended",
            "category": "tool",
            "visibility": "debug",
            "run_id": str(run_id),
        })

    # ── Cleanup ──

    async def stop(self) -> None:
        """Stop handler, drain queue, and close transport."""
        self._running = False
        await self.queue.join()
        self.queue.put_nowait(None)
        if self._sender_task:
            await self._sender_task
        await self.transport.close()
        logger.debug("UIEventHandler stopped")

    @property
    def is_running(self) -> bool:
        """Check if the handler is running."""
        return self._running
