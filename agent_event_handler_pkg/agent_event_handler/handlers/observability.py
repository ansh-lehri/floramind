"""Observability handler for tracing and logging.

Captures all events (custom + built-in LangGraph callbacks) and sends them
to observability backends like Langfuse, LangSmith, or custom logging systems.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional
from uuid import UUID

from agent_event_handler.handlers.base import BaseQueueHandler

if TYPE_CHECKING:
    from agent_event_handler.transport.interface import EventTransport


class ObservabilityHandler(BaseQueueHandler):
    """Handler for observability and tracing systems.

    Captures:
    - Custom events (from AgentEventEmitter via dispatch_custom_event)
    - Chain lifecycle events (on_chain_start, on_chain_end, on_chain_error)
    - LLM events (on_llm_start, on_llm_end, on_llm_error)
    - Tool events (on_tool_start, on_tool_end, on_tool_error)

    Built-in events are normalized to the same structured format as custom
    events before being sent through the transport.

    Args:
        transport:       EventTransport for sending to observability backend
        include_inputs:  Whether to include full inputs in events (default: True)
        include_outputs: Whether to include full outputs in events (default: True)
        max_queue_size:  Queue depth limit (0 = unlimited)

    Example:
        >>> transport = LoggingTransport()
        >>> handler = ObservabilityHandler(transport)
        >>> await handler.start()
        >>> # Pass to graph: config={"callbacks": [handler]}
        >>> await handler.stop()
    """

    def __init__(
        self,
        transport: "EventTransport",
        include_inputs: bool = True,
        include_outputs: bool = True,
        max_queue_size: int = 0,
    ):
        super().__init__(transport, max_queue_size)
        self.include_inputs = include_inputs
        self.include_outputs = include_outputs

    # ── Custom Events ──

    async def on_custom_event(
        self,
        name: str,
        data: Any,
        *,
        run_id: UUID,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle custom events from AgentEventEmitter."""
        event = {
            "event": name,
            "run_id": str(run_id),
            "tags": tags or [],
            **data,
        }
        self._enqueue(event)

    # ── Chain Events ──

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
        name = serialized.get("name", "unknown") if serialized else "unknown"
        event = {
            "event": "lifecycle.node_started",
            "node": name,
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
        }
        if self.include_inputs:
            event["inputs"] = inputs
        self._enqueue(event)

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
        event = {
            "event": "lifecycle.node_ended",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
        }
        if self.include_outputs:
            event["outputs"] = outputs
        self._enqueue(event)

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
        event = {
            "event": "lifecycle.node_error",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
            "error_type": type(error).__name__,
            "error_message": str(error),
        }
        self._enqueue(event)

    # ── LLM Events ──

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
        name = serialized.get("name", "unknown") if serialized else "unknown"
        event = {
            "event": "llm.started",
            "model": name,
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
            "prompt_count": len(prompts),
        }
        if self.include_inputs:
            event["prompts"] = prompts
        self._enqueue(event)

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
        event = {
            "event": "llm.ended",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
        }
        if self.include_outputs and hasattr(response, "generations"):
            event["generation_count"] = len(response.generations)
        self._enqueue(event)

    async def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle LLM error events."""
        event = {
            "event": "llm.error",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
            "error_type": type(error).__name__,
            "error_message": str(error),
        }
        self._enqueue(event)

    # ── Tool Events ──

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
        name = serialized.get("name", "unknown") if serialized else "unknown"
        event = {
            "event": "tool.started",
            "tool": name,
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
        }
        if self.include_inputs:
            event["input"] = input_str
        self._enqueue(event)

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
        event = {
            "event": "tool.ended",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
        }
        if self.include_outputs:
            event["output"] = str(output)[:1000]  # Truncate long outputs
        self._enqueue(event)

    async def on_tool_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """Handle tool error events."""
        event = {
            "event": "tool.error",
            "run_id": str(run_id),
            "parent_run_id": str(parent_run_id) if parent_run_id else None,
            "tags": tags or [],
            "error_type": type(error).__name__,
            "error_message": str(error),
        }
        self._enqueue(event)
