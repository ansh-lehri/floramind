"""Abstract base class for event transports.

Transport implementations handle the actual delivery of events to their
destinations (Redis, WebSocket, Kafka, HTTP, etc.). All transports implement
this interface to allow easy swapping at wiring time.
"""

from abc import ABC, abstractmethod
from typing import Any


class EventTransport(ABC):
    """Abstract base class for event transports.

    Transports are responsible for:
    - Establishing and maintaining connections
    - Serializing and sending events
    - Handling connection failures gracefully
    """

    @abstractmethod
    async def send(self, event: dict[str, Any]) -> None:
        """Send an event to the destination.

        Args:
            event: Event dictionary to send

        Raises:
            Exception: If sending fails and cannot be retried
        """
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close the transport connection.

        Should be called during cleanup to release resources.
        """
        pass

    @abstractmethod
    def is_connected(self) -> bool:
        """Check if the transport is currently connected.

        Returns:
            True if connected and ready to send, False otherwise
        """
        pass
