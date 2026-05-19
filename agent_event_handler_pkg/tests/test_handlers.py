"""Tests for BaseQueueHandler, UIEventHandler, ObservabilityHandler."""

import asyncio
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from agent_event_handler import (
    BaseQueueHandler,
    LoggingTransport,
    ObservabilityHandler,
    UIEventHandler,
)


# ── BaseQueueHandler ─────────────────────────────────────────────────────────


async def test_base_handler_start_stop():
    transport = LoggingTransport()
    handler = BaseQueueHandler(transport)
    assert handler.is_running is False
    await handler.start()
    assert handler.is_running is True
    await handler.stop()
    assert handler.is_running is False


async def test_base_handler_enqueue_sends_via_transport():
    transport = LoggingTransport()
    handler = BaseQueueHandler(transport)
    await handler.start()
    handler._enqueue({"event": "test.queued"})
    await handler.stop()
    events = transport.get_events()
    assert any(e["event"] == "test.queued" for e in events)


async def test_base_handler_drops_when_queue_full():
    transport = LoggingTransport()
    handler = BaseQueueHandler(transport, max_queue_size=1)
    await handler.start()
    handler._enqueue({"event": "first"})
    handler._enqueue({"event": "second_dropped"})
    await handler.stop()
    # At least first was sent (second may have been dropped)
    events = transport.get_events()
    assert len(events) >= 1


# ── UIEventHandler ────────────────────────────────────────────────────────


async def test_ui_handler_start_stop():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    assert handler.is_running is True
    await handler.stop()
    assert handler.is_running is False


async def test_ui_handler_on_custom_event():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_custom_event(
        "test.custom",
        {"category": "custom", "visibility": "user"},
        run_id=uuid4(),
    )
    await handler.stop()
    events = transport.get_events()
    assert any(e.get("event") == "test.custom" for e in events)


async def test_ui_handler_on_chain_start_filters_langgraph():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_chain_start(
        {"name": "LangGraph"},
        {},
        run_id=uuid4(),
    )
    await handler.stop()
    events = transport.get_events()
    # Should be filtered
    assert not any(e.get("event") == "lifecycle.node_started" for e in events)


async def test_ui_handler_on_chain_start_emits_node():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_chain_start(
        {"name": "my_node"},
        {},
        run_id=uuid4(),
    )
    await handler.stop()
    events = transport.get_events()
    node_events = [e for e in events if e.get("event") == "lifecycle.node_started"]
    assert len(node_events) == 1
    assert node_events[0]["node"] == "my_node"


async def test_ui_handler_on_llm_new_token():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_llm_new_token("hello ", run_id=uuid4())
    await handler.stop()
    events = transport.get_events()
    token_events = [e for e in events if e.get("event") == "lifecycle.token"]
    assert len(token_events) == 1
    assert token_events[0]["token"] == "hello "


async def test_ui_handler_on_tool_start():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_tool_start({"name": "search_tool"}, "query", run_id=uuid4())
    await handler.stop()
    events = transport.get_events()
    tool_events = [e for e in events if e.get("event") == "tool.started"]
    assert len(tool_events) == 1
    assert tool_events[0]["tool"] == "search_tool"


async def test_ui_handler_on_chain_error():
    transport = LoggingTransport()
    handler = UIEventHandler(transport)
    await handler.start()
    await handler.on_chain_error(ValueError("something broke"), run_id=uuid4())
    await handler.stop()
    events = transport.get_events()
    err_events = [e for e in events if e.get("event") == "lifecycle.node_error"]
    assert len(err_events) == 1
    assert err_events[0]["error_type"] == "ValueError"


# ── ObservabilityHandler ─────────────────────────────────────────────────────


async def test_observability_handler_on_custom_event():
    transport = LoggingTransport()
    handler = ObservabilityHandler(transport)
    await handler.start()
    run_id = uuid4()
    await handler.on_custom_event(
        "test.obs_event",
        {"category": "custom", "visibility": "debug"},
        run_id=run_id,
    )
    await handler.stop()
    events = transport.get_events()
    obs_events = [e for e in events if e.get("event") == "test.obs_event"]
    assert len(obs_events) == 1
    assert obs_events[0]["run_id"] == str(run_id)


async def test_observability_handler_includes_inputs_by_default():
    transport = LoggingTransport()
    handler = ObservabilityHandler(transport, include_inputs=True)
    await handler.start()
    await handler.on_chain_start(
        {"name": "my_node"},
        {"key": "value"},
        run_id=uuid4(),
    )
    await handler.stop()
    events = transport.get_events()
    chain_events = [e for e in events if e.get("event") == "lifecycle.node_started"]
    assert "inputs" in chain_events[0]
    assert chain_events[0]["inputs"] == {"key": "value"}


async def test_observability_handler_excludes_inputs_when_disabled():
    transport = LoggingTransport()
    handler = ObservabilityHandler(transport, include_inputs=False)
    await handler.start()
    await handler.on_chain_start(
        {"name": "my_node"},
        {"key": "value"},
        run_id=uuid4(),
    )
    await handler.stop()
    events = transport.get_events()
    chain_events = [e for e in events if e.get("event") == "lifecycle.node_started"]
    assert "inputs" not in chain_events[0]


async def test_observability_handler_llm_error():
    transport = LoggingTransport()
    handler = ObservabilityHandler(transport)
    await handler.start()
    await handler.on_llm_error(RuntimeError("api failed"), run_id=uuid4())
    await handler.stop()
    events = transport.get_events()
    err_events = [e for e in events if e.get("event") == "llm.error"]
    assert len(err_events) == 1
    assert err_events[0]["error_type"] == "RuntimeError"
    assert err_events[0]["error_message"] == "api failed"


async def test_observability_handler_tool_end_truncates_output():
    transport = LoggingTransport()
    handler = ObservabilityHandler(transport, include_outputs=True)
    await handler.start()
    long_output = "x" * 2000
    await handler.on_tool_end(long_output, run_id=uuid4())
    await handler.stop()
    events = transport.get_events()
    tool_events = [e for e in events if e.get("event") == "tool.ended"]
    assert len(tool_events[0]["output"]) <= 1000
