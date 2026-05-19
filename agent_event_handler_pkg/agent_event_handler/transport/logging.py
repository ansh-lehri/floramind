"""Logging transport — for testing, debugging, and development."""

import json
import logging
from typing import Any

from agent_event_handler.transport.interface import EventTransport


class LoggingTransport(EventTransport):
    """Transport that logs events instead of sending them over the network.

    Useful for testing and local development. Events are logged at the
    configured level and also stored in memory for assertion in tests.

    Args:
        logger_name: Name of the Python logger to use (default: "agent_event_handler")
        level:       Log level (default: INFO)
        format_json: Format events as pretty-printed JSON (default: True)

    Example — test assertion:
        >>> transport = LoggingTransport()
        >>> handler = UIEventHandler(transport)
        >>> await handler.start()
        >>> # ... run agent ...
        >>> events = transport.get_events()
        >>> assert any(e["event"] == "tool.started" for e in events)
    """

    def __init__(
        self,
        logger_name: str = "agent_event_handler",
        level: int = logging.INFO,
        format_json: bool = True,
    ):
        self._logger = logging.getLogger(logger_name)
        self._level = level
        self._format_json = format_json
        self._connected = True
        self._events: list[dict[str, Any]] = []

    async def send(self, event: dict[str, Any]) -> None:
        """Log the event and store it in memory.

        Args:
            event: Event dictionary to log
        """
        self._events.append(event)

        if self._format_json:
            message = json.dumps(event, indent=2, default=str)
        else:
            message = str(event)

        self._logger.log(self._level, f"Event: {message}")

    async def close(self) -> None:
        """Mark transport as disconnected."""
        self._connected = False

    def is_connected(self) -> bool:
        """Always returns True while open (logging always works)."""
        return self._connected

    def get_events(self) -> list[dict[str, Any]]:
        """Return a copy of all events logged so far.

        Returns:
            List of event dicts in emission order
        """
        return self._events.copy()

    def clear_events(self) -> None:
        """Clear stored events (useful between test cases)."""
        self._events.clear()
