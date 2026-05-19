"""Tests for core event definitions: BaseEvent, EventCategory, EventVisibility."""

from dataclasses import asdict, dataclass

from agent_event_handler import BaseEvent, EventCategory, EventVisibility


def test_base_event_requires_name_category_visibility():
    event = BaseEvent(
        event_name="test.event",
        category=EventCategory.CUSTOM,
        visibility=EventVisibility.USER,
    )
    assert event.event_name == "test.event"
    assert event.category == EventCategory.CUSTOM
    assert event.visibility == EventVisibility.USER


def test_base_event_default_fields():
    event = BaseEvent(
        event_name="test.event",
        category=EventCategory.SYSTEM,
        visibility=EventVisibility.DEBUG,
    )
    assert event.source_node == ""
    assert event.source_agent == ""
    assert event.session_id == ""
    assert event.metadata == {}
    assert event.timestamp != ""  # auto-populated


def test_base_event_timestamp_is_iso():
    from datetime import datetime
    event = BaseEvent(
        event_name="test.event",
        category=EventCategory.LIFECYCLE,
        visibility=EventVisibility.USER,
    )
    # Should parse without error
    dt = datetime.fromisoformat(event.timestamp)
    assert dt is not None


def test_base_event_asdict_serializable():
    event = BaseEvent(
        event_name="test.event",
        category=EventCategory.TOOL,
        visibility=EventVisibility.USER,
    )
    d = asdict(event)
    assert d["event_name"] == "test.event"
    assert d["category"] == "tool"
    assert d["visibility"] == "user"


def test_event_category_values():
    assert EventCategory.LIFECYCLE == "lifecycle"
    assert EventCategory.TOOL == "tool"
    assert EventCategory.LLM == "llm"
    assert EventCategory.SYSTEM == "system"
    assert EventCategory.CUSTOM == "custom"


def test_event_visibility_values():
    assert EventVisibility.USER == "user"
    assert EventVisibility.DEBUG == "debug"
    assert EventVisibility.INTERNAL == "internal"


def test_custom_event_inherits_base():
    @dataclass
    class MyEvent(BaseEvent):
        event_name: str = "my.event"
        category: EventCategory = EventCategory.CUSTOM
        visibility: EventVisibility = EventVisibility.USER
        my_field: str = ""

    event = MyEvent(my_field="test_value")
    assert event.event_name == "my.event"
    assert event.my_field == "test_value"
    assert event.source_agent == ""  # inherited default

    d = asdict(event)
    assert "my_field" in d
    assert d["my_field"] == "test_value"


def test_base_event_metadata_default_is_independent():
    e1 = BaseEvent("a", EventCategory.CUSTOM, EventVisibility.USER)
    e2 = BaseEvent("b", EventCategory.CUSTOM, EventVisibility.USER)
    e1.metadata["key"] = "value"
    assert "key" not in e2.metadata
