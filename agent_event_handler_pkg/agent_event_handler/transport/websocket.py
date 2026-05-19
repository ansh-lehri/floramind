"""WebSocket transport — client mode or passthrough mode."""

import asyncio
import json
import logging
from typing import Any, Optional

try:
    import websockets
except ImportError:
    websockets = None

from agent_event_handler.transport.interface import EventTransport

logger = logging.getLogger(__name__)


class WebSocketTransport(EventTransport):
    """Transport that sends events over a WebSocket connection.

    Supports two modes:

    **Client mode** (provides `url`): Connects to a WebSocket server.
        Optionally reconnects on failure.

    **Passthrough mode** (provides `websocket`): Wraps an existing
        WebSocket connection (e.g., an incoming FastAPI WebSocket).
        Useful when the agent is embedded in the same process as the server.

    Args:
        url:              WebSocket server URL (client mode)
        websocket:        Existing WebSocket connection (passthrough mode)
        reconnect:        Attempt reconnection on send failure (client mode only)
        reconnect_delay:  Seconds to wait before reconnecting

    Example — client mode:
        >>> transport = WebSocketTransport(url="ws://localhost:8000/events")
        >>> await transport.send({"event": "tool.started"})

    Example — passthrough mode (FastAPI):
        >>> @app.websocket("/ws")
        ... async def ws(websocket: WebSocket):
        ...     await websocket.accept()
        ...     transport = WebSocketTransport(websocket=websocket)
        ...     handler = UIEventHandler(transport)
        ...     await handler.start()
    """

    def __init__(
        self,
        url: Optional[str] = None,
        websocket: Optional[Any] = None,
        reconnect: bool = True,
        reconnect_delay: float = 1.0,
    ):
        if url is None and websocket is None:
            raise ValueError("Must provide either url or websocket")

        self._url = url
        self._websocket = websocket
        self._reconnect = reconnect
        self._reconnect_delay = reconnect_delay
        self._connected = websocket is not None
        self._lock = asyncio.Lock()

    async def _connect(self) -> None:
        """Establish WebSocket connection (client mode)."""
        if websockets is None:
            raise ImportError(
                "websockets package not installed. "
                "Install with: pip install 'websockets>=12.0'"
            )
        if self._url is None:
            raise ValueError("Cannot connect without URL")

        try:
            self._websocket = await websockets.connect(self._url)
            self._connected = True
            logger.info(f"Connected to WebSocket: {self._url}")
        except Exception as e:
            logger.error(f"Failed to connect to WebSocket: {e}")
            self._connected = False
            raise

    async def send(self, event: dict[str, Any]) -> None:
        """Send event over WebSocket.

        Args:
            event: Event dictionary to send (JSON serialized)
        """
        async with self._lock:
            if not self._connected and self._url:
                await self._connect()

            if self._websocket is None:
                raise RuntimeError("WebSocket not connected")

            try:
                message = json.dumps(event)
                await self._websocket.send(message)
            except Exception as e:
                logger.error(f"Failed to send event over WebSocket: {e}")
                self._connected = False

                if self._reconnect and self._url:
                    await asyncio.sleep(self._reconnect_delay)
                    await self._connect()
                    await self._websocket.send(json.dumps(event))
                else:
                    raise

    async def close(self) -> None:
        """Close the WebSocket connection."""
        if self._websocket is not None:
            try:
                await self._websocket.close()
            except Exception as e:
                logger.warning(f"Error closing WebSocket: {e}")
            finally:
                self._websocket = None
                self._connected = False

    def is_connected(self) -> bool:
        """Check if WebSocket is connected and ready."""
        return self._connected and self._websocket is not None
