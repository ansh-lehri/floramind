"""Shared fixtures for agent_event_handler tests."""

from dataclasses import dataclass

import pytest

from agent_event_handler import (
    BaseEvent,
    ChannelEmitter,
    EventCategory,
    EventVisibility,
    LoggingTransport,
)


# ── Minimal domain events for testing ──────────────────────────────────────


@dataclass
class CustomEvent(BaseEvent):
    """Generic custom event for test routing."""
    event_name: str = "test.custom_event"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.USER
    payload: str = ""


@dataclass
class InternalEvent(BaseEvent):
    """Internal event for channel routing tests."""
    event_name: str = "test.internal_event"
    category: EventCategory = EventCategory.CUSTOM
    visibility: EventVisibility = EventVisibility.INTERNAL
    data: str = ""


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def logging_transport():
    return LoggingTransport()


@pytest.fixture
def custom_event():
    return CustomEvent(payload="hello")


@pytest.fixture
def internal_event():
    return InternalEvent(data="chart_data")


@pytest.fixture
async def channel_emitter(logging_transport):
    """A started ChannelEmitter that matches CustomEvent."""
    emitter = ChannelEmitter(
        transport=logging_transport,
        predicate=lambda e: isinstance(e, CustomEvent),
    )
    await emitter.start()
    yield emitter
    await emitter.stop()
