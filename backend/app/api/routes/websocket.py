"""WebSocket routes for real-time streaming."""

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.core.redis import redis_client
from app.services.auth_service import auth_service
from app.services.stream_manager import StreamManager

router = APIRouter()


class ConnectionManager:
    """Manages WebSocket connections."""

    def __init__(self):
        # Map of conversation_id -> set of WebSocket connections
        self.connections: dict[str, set[WebSocket]] = {}
        self.stream_manager = StreamManager(redis_client)

    async def connect(self, websocket: WebSocket, conversation_id: str) -> None:
        """Accept and register a WebSocket connection."""
        await websocket.accept()

        if conversation_id not in self.connections:
            self.connections[conversation_id] = set()

        self.connections[conversation_id].add(websocket)

    def disconnect(self, websocket: WebSocket, conversation_id: str) -> None:
        """Remove a WebSocket connection."""
        if conversation_id in self.connections:
            self.connections[conversation_id].discard(websocket)
            if not self.connections[conversation_id]:
                del self.connections[conversation_id]

    async def broadcast_to_conversation(
        self, conversation_id: str, message: dict
    ) -> None:
        """Send a message to all connections for a conversation."""
        if conversation_id not in self.connections:
            return

        dead_connections = set()

        for connection in self.connections[conversation_id]:
            try:
                await connection.send_json(message)
            except Exception:
                dead_connections.add(connection)

        # Clean up dead connections
        for conn in dead_connections:
            self.connections[conversation_id].discard(conn)


# Global connection manager
manager = ConnectionManager()


@router.websocket("/ws/stream/{conversation_id}")
async def websocket_stream(
    websocket: WebSocket,
    conversation_id: str,
    token: Optional[str] = Query(None),
):
    """WebSocket endpoint for streaming AI responses."""
    # Validate token
    if token:
        try:
            payload = auth_service.verify_token(token)
            user_id = payload.get("sub")
            if not user_id:
                await websocket.close(code=4001, reason="Invalid token")
                return
        except Exception:
            await websocket.close(code=4001, reason="Invalid token")
            return
    else:
        # Allow anonymous connections with limited access
        pass

    # Accept connection
    await manager.connect(websocket, conversation_id)

    # Subscribe to Redis channel for this conversation
    channel = f"stream:conv:{conversation_id}"
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)

    try:
        # Create tasks for both WebSocket messages and Redis messages
        async def handle_redis():
            """Handle messages from Redis pubsub."""
            async for message in pubsub.listen():
                if message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        await websocket.send_json(data)
                    except Exception:
                        pass

        async def handle_websocket():
            """Handle messages from WebSocket client."""
            while True:
                try:
                    data = await websocket.receive_json()

                    # Handle replay request
                    if data.get("type") == "replay":
                        last_sequence = data.get("last_sequence", 0)
                        events = await manager.stream_manager.get_events(
                            data.get("message_id", ""),
                            after_sequence=last_sequence,
                        )
                        for event in events:
                            await websocket.send_json(event)

                except WebSocketDisconnect:
                    break
                except Exception:
                    break

        # Run both handlers concurrently
        redis_task = asyncio.create_task(handle_redis())
        ws_task = asyncio.create_task(handle_websocket())

        # Wait for either to complete (usually the websocket task on disconnect)
        done, pending = await asyncio.wait(
            [redis_task, ws_task],
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Cancel pending tasks
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    except WebSocketDisconnect:
        pass
    finally:
        # Clean up
        manager.disconnect(websocket, conversation_id)
        await pubsub.unsubscribe(channel)
