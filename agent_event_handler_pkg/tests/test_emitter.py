"""Tests for AgentEventEmitter — field stamping and channel routing."""

from dataclasses import asdict
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agent_event_handler import (
    AgentEventEmitter,
    BaseEvent,
    ChannelEmitter,
    EventCategory,
    EventVisibility,
    LoggingTransport,
)
from tests.conftest import CustomEvent, InternalEvent


# ── Field stamping ──────────────────────────────────────────────────────────


def test_emit_stamps_source_agent():
    emitter = AgentEventEmitter("my_agent", "sess_1")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event)
    assert event.source_agent == "my_agent"


def test_emit_stamps_session_id():
    emitter = AgentEventEmitter("agent", "sess_abc")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event)
    assert event.session_id == "sess_abc"


def test_emit_stamps_source_node():
    emitter = AgentEventEmitter("agent", "sess")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event, source_node="node_x")
    assert event.source_node == "node_x"


def test_emit_stamps_empty_source_node_by_default():
    emitter = AgentEventEmitter("agent", "sess")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event)
    assert event.source_node == ""


# ── Default routing (dispatch_custom_event) ─────────────────────────────────


def test_emit_dispatches_when_no_channel_emitters():
    emitter = AgentEventEmitter("agent", "sess")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as mock_dispatch:
        emitter.emit(event)
    mock_dispatch.assert_called_once_with(event.event_name, asdict(event))


def test_emit_dispatches_when_no_channel_matches():
    channel = MagicMock(spec=ChannelEmitter)
    channel.matches.return_value = False

    emitter = AgentEventEmitter("agent", "sess", channel_emitters=[channel])
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as mock_dispatch:
        emitter.emit(event)
    mock_dispatch.assert_called_once()
    channel.emit.assert_not_called()


# ── Channel routing ──────────────────────────────────────────────────────────


def test_emit_routes_to_matching_channel_emitter():
    channel = MagicMock(spec=ChannelEmitter)
    channel.matches.return_value = True

    emitter = AgentEventEmitter("agent", "sess", channel_emitters=[channel])
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event") as mock_dispatch:
        emitter.emit(event)

    channel.emit.assert_called_once()
    mock_dispatch.assert_not_called()


def test_emit_first_matching_channel_wins():
    channel1 = MagicMock(spec=ChannelEmitter)
    channel1.matches.return_value = True
    channel2 = MagicMock(spec=ChannelEmitter)
    channel2.matches.return_value = True

    emitter = AgentEventEmitter("agent", "sess", channel_emitters=[channel1, channel2])
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event)

    channel1.emit.assert_called_once()
    channel2.emit.assert_not_called()


def test_emit_skips_non_matching_channels():
    channel1 = MagicMock(spec=ChannelEmitter)
    channel1.matches.return_value = False
    channel2 = MagicMock(spec=ChannelEmitter)
    channel2.matches.return_value = True

    emitter = AgentEventEmitter("agent", "sess", channel_emitters=[channel1, channel2])
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        emitter.emit(event)

    channel1.emit.assert_not_called()
    channel2.emit.assert_called_once()


# ── Predicate-based routing ──────────────────────────────────────────────────


def test_real_channel_emitter_predicate_routing():
    transport = LoggingTransport()
    channel = ChannelEmitter(
        transport=transport,
        predicate=lambda e: isinstance(e, InternalEvent),
    )
    emitter = AgentEventEmitter("agent", "sess", channel_emitters=[channel])

    internal = InternalEvent()
    custom = CustomEvent()

    dispatched = []
    with patch("agent_event_handler.core.emitter.dispatch_custom_event",
               side_effect=lambda name, data: dispatched.append(name)):
        emitter.emit(internal)  # should go to channel
        emitter.emit(custom)    # should dispatch

    assert channel.queue_size == 1  # internal event queued
    assert len(dispatched) == 1     # custom event dispatched
    assert dispatched[0] == custom.event_name


# ── child() ─────────────────────────────────────────────────────────────────


def test_child_emitter_inherits_session_id():
    parent = AgentEventEmitter("parent", "sess_123")
    child = parent.child("child_agent")
    assert child.session_id == "sess_123"


def test_child_emitter_has_own_source_agent():
    parent = AgentEventEmitter("parent", "sess")
    child = parent.child("child_agent")
    assert child.source_agent == "child_agent"


def test_child_emitter_shares_channel_emitters():
    channel = MagicMock(spec=ChannelEmitter)
    channel.matches.return_value = False
    parent = AgentEventEmitter("parent", "sess", channel_emitters=[channel])
    child = parent.child("child")
    assert child.channel_emitters is parent.channel_emitters


def test_child_emitter_stamps_own_source_agent():
    parent = AgentEventEmitter("parent", "sess")
    child = parent.child("child_agent")
    event = CustomEvent()
    with patch("agent_event_handler.core.emitter.dispatch_custom_event"):
        child.emit(event)
    assert event.source_agent == "child_agent"
