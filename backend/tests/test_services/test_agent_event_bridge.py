"""Tests for shared agent event bridge manager."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from app.services.agent_event_bridge import AgentEventBridge, get_agent_event_bridge_manager


class _FakePubSub:
    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        self.subscribed = []
        self.unsubscribed = []
        self.closed = False

    async def subscribe(self, channel):
        self.subscribed.append(channel)

    async def unsubscribe(self, channel):
        self.unsubscribed.append(channel)

    async def close(self):
        self.closed = True

    async def listen(self):
        while True:
            item = await self.queue.get()
            yield item


class _FakeRedis:
    def __init__(self):
        self._pubsub = _FakePubSub()
        self.client = AsyncMock()
        self.publish = AsyncMock(return_value=1)

    def pubsub(self):
        return self._pubsub


@pytest.mark.asyncio
async def test_reuses_single_listener_per_conversation():
    redis = _FakeRedis()
    manager = get_agent_event_bridge_manager(redis)

    await manager.acquire("conv-1", "msg-1")
    await manager.acquire("conv-1", "msg-2")
    await asyncio.sleep(0.01)

    assert len(manager._states) == 1
    state = manager._states["conv-1"]
    assert state.ref_count == 2
    assert state.pubsub_task is not None
    assert not state.pubsub_task.done()

    await manager.release("conv-1", "msg-2")
    assert "conv-1" in manager._states
    await manager.release("conv-1", "msg-1")
    await asyncio.sleep(0.01)
    assert "conv-1" not in manager._states


@pytest.mark.asyncio
async def test_forwards_and_persists_events_for_active_message():
    redis = _FakeRedis()
    manager = get_agent_event_bridge_manager(redis)

    await manager.acquire("conv-2", "msg-10")
    await asyncio.sleep(0.01)

    await redis._pubsub.queue.put(
        {
            "type": "message",
            "data": json.dumps(
                {
                    "event_name": "lifecycle.token",
                    "visibility": "user",
                    "timestamp": "2026-01-01T00:00:00Z",
                    "token": "Hello",
                }
            ),
        }
    )
    await asyncio.sleep(0.05)

    assert redis.publish.await_count >= 1
    assert redis.client.zadd.await_count >= 1
    zadd_call = redis.client.zadd.await_args_list[0]
    assert zadd_call.args[0] == "events:msg-10"

    await manager.release("conv-2", "msg-10")


@pytest.mark.asyncio
async def test_context_manager_api_works():
    redis = _FakeRedis()
    async with AgentEventBridge(redis=redis, conversation_id="conv-3", message_id="msg-22"):
        manager = get_agent_event_bridge_manager(redis)
        assert "conv-3" in manager._states
        assert manager._states["conv-3"].ref_count == 1
    await asyncio.sleep(0.01)
    manager = get_agent_event_bridge_manager(redis)
    assert "conv-3" not in manager._states

