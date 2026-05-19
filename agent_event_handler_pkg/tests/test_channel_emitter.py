"""Tests for ChannelEmitter — lifecycle, queue, routing, transport."""

import asyncio

import pytest

from agent_event_handler import ChannelEmitter, EventCategory, EventVisibility, LoggingTransport
from tests.conftest import CustomEvent, InternalEvent


# ── matches() predicate ──────────────────────────────────────────────────────


def test_matches_returns_true_when_predicate_matches():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: isinstance(e, CustomEvent))
    assert ch.matches(CustomEvent()) is True


def test_matches_returns_false_when_predicate_fails():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: isinstance(e, CustomEvent))
    assert ch.matches(InternalEvent()) is False


def test_matches_returns_false_when_predicate_raises():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: 1 / 0)
    # Should not raise — returns False with a warning
    assert ch.matches(CustomEvent()) is False


def test_matches_category_predicate():
    transport = LoggingTransport()
    ch = ChannelEmitter(
        transport,
        predicate=lambda e: e.category == EventCategory.CUSTOM,
    )
    assert ch.matches(CustomEvent()) is True
    assert ch.matches(InternalEvent()) is True  # also CUSTOM category


# ── emit() — non-blocking ────────────────────────────────────────────────────


def test_emit_puts_event_in_queue():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    event_dict = {"event": "test.event", "category": "custom"}
    ch.emit(event_dict)
    assert ch.queue_size == 1


def test_emit_multiple_events():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    ch.emit({"event": "a"})
    ch.emit({"event": "b"})
    ch.emit({"event": "c"})
    assert ch.queue_size == 3


def test_emit_drops_when_queue_full():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True, max_queue_size=2)
    ch.emit({"event": "a"})
    ch.emit({"event": "b"})
    ch.emit({"event": "c"})  # should be dropped
    assert ch.queue_size == 2


# ── start / stop lifecycle ───────────────────────────────────────────────────


async def test_start_sets_running():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    assert ch.is_running is False
    await ch.start()
    assert ch.is_running is True
    await ch.stop()


async def test_stop_sets_not_running():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    await ch.start()
    await ch.stop()
    assert ch.is_running is False


async def test_stop_drains_queue():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    await ch.start()
    ch.emit({"event": "a"})
    ch.emit({"event": "b"})
    await ch.stop()
    assert len(transport.get_events()) == 2


async def test_background_sender_delivers_events():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    await ch.start()
    ch.emit({"event": "test.sent"})
    # Give sender a moment to process
    await asyncio.sleep(0.05)
    await ch.stop()
    events = transport.get_events()
    assert any(e["event"] == "test.sent" for e in events)


async def test_queue_size_decreases_after_send():
    transport = LoggingTransport()
    ch = ChannelEmitter(transport, predicate=lambda e: True)
    await ch.start()
    ch.emit({"event": "x"})
    await asyncio.sleep(0.05)
    # Should be processed by now
    assert ch.queue_size == 0
    await ch.stop()
