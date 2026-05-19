"""Tests for all transport implementations."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent_event_handler import LoggingTransport, RedisTransport, WebSocketTransport


# ── LoggingTransport ─────────────────────────────────────────────────────────


async def test_logging_transport_stores_events():
    transport = LoggingTransport()
    await transport.send({"event": "test.a"})
    await transport.send({"event": "test.b"})
    events = transport.get_events()
    assert len(events) == 2
    assert events[0]["event"] == "test.a"
    assert events[1]["event"] == "test.b"


async def test_logging_transport_get_events_returns_copy():
    transport = LoggingTransport()
    await transport.send({"event": "x"})
    copy1 = transport.get_events()
    copy1.append({"event": "injected"})
    copy2 = transport.get_events()
    assert len(copy2) == 1  # original unmodified


async def test_logging_transport_clear_events():
    transport = LoggingTransport()
    await transport.send({"event": "x"})
    transport.clear_events()
    assert transport.get_events() == []


async def test_logging_transport_is_connected():
    transport = LoggingTransport()
    assert transport.is_connected() is True


async def test_logging_transport_close_disconnects():
    transport = LoggingTransport()
    await transport.close()
    assert transport.is_connected() is False


# ── RedisTransport ────────────────────────────────────────────────────────────


async def test_redis_transport_publishes_json():
    mock_redis = AsyncMock()
    transport = RedisTransport(mock_redis, "events:session_123")
    event = {"event": "test.event", "category": "custom"}
    await transport.send(event)
    mock_redis.publish.assert_called_once()
    call_args = mock_redis.publish.call_args
    channel, message = call_args[0]
    assert channel == "events:session_123"
    parsed = json.loads(message)
    assert parsed["event"] == "test.event"


async def test_redis_transport_channel_property():
    mock_redis = AsyncMock()
    transport = RedisTransport(mock_redis, "events:abc")
    assert transport.channel == "events:abc"


async def test_redis_transport_is_always_connected():
    mock_redis = AsyncMock()
    transport = RedisTransport(mock_redis, "events:x")
    assert transport.is_connected() is True


async def test_redis_transport_close_is_noop():
    mock_redis = AsyncMock()
    transport = RedisTransport(mock_redis, "events:x")
    await transport.close()  # Should not raise


async def test_redis_transport_raises_on_publish_failure():
    mock_redis = AsyncMock()
    mock_redis.publish.side_effect = Exception("connection refused")
    transport = RedisTransport(mock_redis, "events:x")
    with pytest.raises(Exception, match="connection refused"):
        await transport.send({"event": "x"})


async def test_redis_transport_serializes_non_json_values():
    mock_redis = AsyncMock()
    transport = RedisTransport(mock_redis, "events:x")
    from datetime import datetime
    event = {"event": "x", "ts": datetime(2024, 1, 1)}
    await transport.send(event)  # Should not raise (datetime coerced to str)
    mock_redis.publish.assert_called_once()


# ── WebSocketTransport ────────────────────────────────────────────────────────


async def test_websocket_transport_requires_url_or_websocket():
    with pytest.raises(ValueError, match="Must provide either url or websocket"):
        WebSocketTransport()


async def test_websocket_transport_passthrough_mode_is_connected():
    mock_ws = AsyncMock()
    transport = WebSocketTransport(websocket=mock_ws)
    assert transport.is_connected() is True


async def test_websocket_transport_passthrough_sends_json():
    mock_ws = AsyncMock()
    transport = WebSocketTransport(websocket=mock_ws)
    event = {"event": "test.ws", "category": "custom"}
    await transport.send(event)
    mock_ws.send.assert_called_once()
    sent = json.loads(mock_ws.send.call_args[0][0])
    assert sent["event"] == "test.ws"


async def test_websocket_transport_close():
    mock_ws = AsyncMock()
    transport = WebSocketTransport(websocket=mock_ws)
    await transport.close()
    mock_ws.close.assert_called_once()
    assert transport.is_connected() is False


async def test_websocket_transport_url_mode_not_connected_initially():
    transport = WebSocketTransport(url="ws://localhost:9999/ws")
    assert transport.is_connected() is False
