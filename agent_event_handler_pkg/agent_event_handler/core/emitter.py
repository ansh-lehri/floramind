"""AgentEventEmitter — standardized event emission for agent nodes.

Nodes use this emitter instead of calling dispatch_custom_event directly.
It handles:
- Stamping common fields (source_agent, source_node, session_id) at emit time
- Routing: events matching a ChannelEmitter predicate go to that channel
- Fallback: all other events go through LangGraph's callback system
"""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Optional

from langchain_core.callbacks import dispatch_custom_event

from agent_event_handler.core.definitions import BaseEvent

if TYPE_CHECKING:
    from agent_event_handler.channels.channel_emitter import ChannelEmitter


class AgentEventEmitter:
    """Standardized interface for emitting events from agent nodes.

    This is the primary way nodes emit events. It handles field stamping
    and routes events to channel emitters or the LangGraph callback system.

    Args:
        source_agent: Name of the agent emitting events (e.g. "thought_analysis")
        session_id:   Session identifier for event correlation
        channel_emitters: Optional list of ChannelEmitter instances.
            Events are tested against each emitter's predicate in order;
            the first match short-circuits and routes to that channel.
            Non-matching events fall through to dispatch_custom_event.

    Example:
        >>> from agent_event_handler import AgentEventEmitter, ChannelEmitter, LoggingTransport
        >>> channel = ChannelEmitter(
        ...     transport=LoggingTransport(),
        ...     predicate=lambda e: e.category.value == "custom",
        ... )
        >>> await channel.start()
        >>> emitter = AgentEventEmitter("my_agent", "session_abc", [channel])
        >>> emitter.emit(my_event, source_node="my_node")
    """

    def __init__(
        self,
        source_agent: str,
        session_id: str,
        channel_emitters: Optional[list["ChannelEmitter"]] = None,
    ):
        self.source_agent = source_agent
        self.session_id = session_id
        self.channel_emitters: list["ChannelEmitter"] = channel_emitters or []

    def emit(self, event: BaseEvent, source_node: str = "") -> None:
        """Emit an event with automatic field stamping and routing.

        This method is non-blocking:
        - asdict(event) is CPU-only, takes microseconds
        - Channel path: ChannelEmitter.emit() does queue.put_nowait() — microseconds
        - Callback path: dispatch_custom_event calls handlers that do put_nowait()

        The actual I/O happens in background sender tasks.

        Args:
            event:       Event to emit (must inherit from BaseEvent)
            source_node: Name of the node emitting this event
        """
        # Stamp common fields at emission time
        event.source_agent = self.source_agent
        event.source_node = source_node
        event.session_id = self.session_id

        # Convert to dict for transmission
        event_dict = asdict(event)

        # Try channel emitters (first match wins)
        for ch in self.channel_emitters:
            if ch.matches(event):
                ch.emit(event_dict)
                return

        # Default: LangGraph callback system
        dispatch_custom_event(event.event_name, event_dict)

    def child(self, source_agent: str) -> "AgentEventEmitter":
        """Create a child emitter for a subagent.

        Preserves session_id and channel_emitters from the parent while
        allowing the child to have its own source_agent identifier.

        Args:
            source_agent: Name of the subagent

        Returns:
            New AgentEventEmitter with inherited session and channels
        """
        return AgentEventEmitter(
            source_agent=source_agent,
            session_id=self.session_id,
            channel_emitters=self.channel_emitters,
        )
