"""agent_event_handler — Generic event handler infrastructure for AI agents.

Provides all building blocks for a production-grade event system in LangGraph
(or any langchain-core) based agents. Domain-specific events are defined in
consuming projects by subclassing BaseEvent.

Quick start:

    from agent_event_handler import (
        BaseEvent, EventCategory, EventVisibility,
        AgentEventEmitter, ChannelEmitter,
        UIEventHandler, LoggingTransport, RedisTransport,
    )
    from dataclasses import dataclass

    @dataclass
    class MyEvent(BaseEvent):
        event_name: str = "my_domain.thing_happened"
        category: EventCategory = EventCategory.CUSTOM
        visibility: EventVisibility = EventVisibility.USER
        detail: str = ""

    emitter = AgentEventEmitter("my_agent", session_id="abc")
    emitter.emit(MyEvent(detail="hello"), source_node="my_node")
"""

from agent_event_handler.core.definitions import BaseEvent, EventCategory, EventVisibility
from agent_event_handler.core.emitter import AgentEventEmitter
from agent_event_handler.channels.channel_emitter import ChannelEmitter
from agent_event_handler.handlers.base import BaseQueueHandler
from agent_event_handler.handlers.observability import ObservabilityHandler
from agent_event_handler.handlers.ui import UIEventHandler
from agent_event_handler.transport.interface import EventTransport
from agent_event_handler.transport.logging import LoggingTransport
from agent_event_handler.transport.redis import RedisTransport
from agent_event_handler.transport.websocket import WebSocketTransport

__all__ = [
    # Core event contract
    "BaseEvent",
    "EventCategory",
    "EventVisibility",
    # Emission
    "AgentEventEmitter",
    "ChannelEmitter",
    # Handlers (LangGraph callback-based)
    "BaseQueueHandler",
    "ObservabilityHandler",
    "UIEventHandler",
    # Transports
    "EventTransport",
    "LoggingTransport",
    "RedisTransport",
    "WebSocketTransport",
]
