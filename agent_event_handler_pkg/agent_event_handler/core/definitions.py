"""Generic event definitions for AI agent event systems.

Central definitions for the event contract shared across all agents.
Domain-specific events should inherit from BaseEvent in their own packages.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class EventCategory(str, Enum):
    """Generic categories for agent events.

    LIFECYCLE: Graph/node execution lifecycle (start, end, error, token streaming)
    TOOL:      Tool invocation lifecycle (started, completed, error)
    LLM:       LLM call lifecycle (started, ended, error, streaming)
    SYSTEM:    System-level events (budget warnings, health checks, config changes)
    CUSTOM:    Domain-specific events defined by consuming projects
    """

    LIFECYCLE = "lifecycle"
    TOOL = "tool"
    LLM = "llm"
    SYSTEM = "system"
    CUSTOM = "custom"


class EventVisibility(str, Enum):
    """Visibility levels that determine where events are delivered.

    USER:     Show in UI — delivered to frontend consumers
    DEBUG:    Observability/logging only — for tracing backends (Langfuse, LangSmith)
    INTERNAL: Inter-service only — for specialized channels (e.g. chart data pipeline)
    """

    USER = "user"
    DEBUG = "debug"
    INTERNAL = "internal"


@dataclass
class BaseEvent:
    """Base class for all agent events.

    Provides common fields present in every event. All domain-specific events
    should inherit from this class and add their own fields.

    Fields stamped automatically by AgentEventEmitter at emit time:
        source_agent, source_node, session_id

    Example:
        >>> @dataclass
        ... class MyEvent(BaseEvent):
        ...     event_name: str = "my_domain.something_happened"
        ...     category: EventCategory = EventCategory.CUSTOM
        ...     visibility: EventVisibility = EventVisibility.USER
        ...     my_field: str = ""
    """

    event_name: str
    category: EventCategory
    visibility: EventVisibility
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    source_node: str = ""
    source_agent: str = ""
    session_id: str = ""
    metadata: dict = field(default_factory=dict)
