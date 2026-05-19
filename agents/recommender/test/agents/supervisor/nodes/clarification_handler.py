"""
test_clarification_handler.py — Comprehensive pytest test suite for
clarification_handler.py

Covers:
    A.  _parse_zone_id_from_message — Format 1 (prefix string)
    B.  _parse_zone_id_from_message — Format 2 (JSON)
    C.  _parse_zone_id_from_message — Format 3 (bare zone_id fallback)
    D.  _parse_zone_id_from_message — failures and edge cases
    E.  _activate_zone — field preservation and turn_activated logic
    F.  _build_pending_zones — filtering logic
    G.  _handle_need_more_info — return structure
    H.  clarification_handler — zone_selection happy path (all field updates)
    I.  clarification_handler — zone_selection revisit detection
    J.  clarification_handler — zone_selection all three message formats
    K.  clarification_handler — zone_selection fallback / error paths
    L.  clarification_handler — need_more_info path
    M.  clarification_handler — unknown / fallback path
    N.  State immutability
    O.  Return structure and metadata
    P.  Logging behaviour
    Q.  Re-entrancy and repeated calls
    R.  Integration: end-to-end traces from PRD

All tests pure Python. No LangGraph graph execution. No LLM calls.
"""

from __future__ import annotations

import copy
import json
import logging
from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.nodes.clarification_handler import (
    AGENT_NAME,
    _activate_zone,
    _build_pending_zones,
    _handle_need_more_info,
    _parse_zone_id_from_message,
    clarification_handler,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SessionContext,
    WorldModel,
    ZoneSession,
)


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures & helpers
# ══════════════════════════════════════════════════════════════════════════════


def _zs(
    zone_id: str,
    status: str = "unstarted",
    zone_request: dict | None = None,
    turn_activated: int | None = None,
    image_index: int | None = None,
    current_recommendation: dict | None = None,
    recommendation_history: list | None = None,
    user_label: str | None = None,
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=user_label or zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request or {"zone_id": zone_id, "user_label": zone_id},
        turn_activated=turn_activated,
        image_index=image_index,
        current_recommendation=current_recommendation,
        recommendation_history=recommendation_history or [],
    )


def _make_state(
    clarification_question: str | None = "zone_selection",
    message_content: str = "",
    zone_sessions: dict | None = None,
    active_zone_id: str | None = None,
    turn_count: int = 2,
    clarification_needed: bool = True,
    messages: list | None = None,
    intent: str | None = None,
) -> dict:
    if messages is None:
        messages = [HumanMessage(content=message_content)]
    return {
        "messages": messages,
        "session": SessionContext(),
        "interaction": InteractionState(
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
            active_zone_id=active_zone_id,
            turn_count=turn_count,
            intent=intent,
        ),
        "turn_extraction": None,
        "world_model": WorldModel(
            zone_sessions=zone_sessions if zone_sessions is not None else {},
        ),
        "metadata": ExecutionMetadata(),
        "last_tool_agent_error": None,
    }


def _make_config(**kwargs) -> RunnableConfig:
    base = {"configurable": {"thread_id": "test-thread", "user_id": "u1"}}
    base.update(kwargs)
    return base  # type: ignore[return-value]


KNOWN_ZONES = {"living_room_1", "bedroom_1", "office_1"}


# ══════════════════════════════════════════════════════════════════════════════
# Group A — _parse_zone_id_from_message: Format 1 (prefix string)
# ══════════════════════════════════════════════════════════════════════════════


class TestParseZoneIdFormat1Prefix:
    """Format 1: 'zone_selected:<zone_id>' — primary wire format."""

    def test_basic_prefix_format(self):
        assert _parse_zone_id_from_message("zone_selected:living_room_1", KNOWN_ZONES) == "living_room_1"

    def test_prefix_format_office(self):
        assert _parse_zone_id_from_message("zone_selected:office_1", KNOWN_ZONES) == "office_1"

    def test_prefix_format_bedroom(self):
        assert _parse_zone_id_from_message("zone_selected:bedroom_1", KNOWN_ZONES) == "bedroom_1"

    def test_prefix_format_with_leading_whitespace(self):
        """Leading whitespace on the full message is stripped."""
        assert _parse_zone_id_from_message("  zone_selected:living_room_1", KNOWN_ZONES) == "living_room_1"

    def test_prefix_format_with_trailing_whitespace(self):
        assert _parse_zone_id_from_message("zone_selected:living_room_1  ", KNOWN_ZONES) == "living_room_1"

    def test_prefix_format_with_space_after_colon(self):
        """Space after colon is stripped from zone_id."""
        assert _parse_zone_id_from_message("zone_selected: living_room_1", KNOWN_ZONES) == "living_room_1"

    def test_prefix_format_empty_zone_id_returns_none(self):
        """'zone_selected:' with nothing after colon → None."""
        assert _parse_zone_id_from_message("zone_selected:", KNOWN_ZONES) is None

    def test_prefix_format_whitespace_only_zone_id_returns_none(self):
        """'zone_selected:  ' with only spaces → None."""
        assert _parse_zone_id_from_message("zone_selected:   ", KNOWN_ZONES) is None

    def test_prefix_format_unknown_zone_still_returned(self):
        """
        Format 1 parsing does NOT validate against known_zone_ids.
        Returns the parsed string — caller validates against zone_sessions.
        """
        result = _parse_zone_id_from_message("zone_selected:nonexistent_zone", KNOWN_ZONES)
        assert result == "nonexistent_zone"

    def test_prefix_format_complex_zone_id(self):
        """Zone IDs with underscores, numbers, hyphens."""
        known = {"bathroom_2nd_floor", "guest-room-3"}
        assert _parse_zone_id_from_message("zone_selected:bathroom_2nd_floor", known) == "bathroom_2nd_floor"

    def test_prefix_format_does_not_fall_through_to_other_formats(self):
        """Once Format 1 matches, result returned without trying JSON or bare."""
        result = _parse_zone_id_from_message("zone_selected:living_room_1", set())
        assert result == "living_room_1"

    def test_prefix_format_case_sensitive_prefix(self):
        """Prefix match is case-sensitive — 'Zone_Selected:' won't match."""
        result = _parse_zone_id_from_message("Zone_Selected:living_room_1", KNOWN_ZONES)
        # Does not start with "zone_selected:" — falls through to Format 3 check
        # "Zone_Selected:living_room_1" is not in KNOWN_ZONES → returns None
        assert result is None


# ══════════════════════════════════════════════════════════════════════════════
# Group B — _parse_zone_id_from_message: Format 2 (JSON)
# ══════════════════════════════════════════════════════════════════════════════


class TestParseZoneIdFormat2Json:
    """Format 2: JSON object {"type": "zone_selected", "zone_id": "<id>"}"""

    def test_valid_json_format(self):
        content = json.dumps({"type": "zone_selected", "zone_id": "living_room_1"})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) == "living_room_1"

    def test_valid_json_office(self):
        content = json.dumps({"type": "zone_selected", "zone_id": "office_1"})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) == "office_1"

    def test_json_with_extra_fields(self):
        """Extra fields in JSON are ignored."""
        content = json.dumps({
            "type": "zone_selected",
            "zone_id": "bedroom_1",
            "timestamp": 1234567890,
            "user_id": "u1",
        })
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) == "bedroom_1"

    def test_json_wrong_type_field_returns_none(self):
        """type != "zone_selected" → no match → falls through to Format 3."""
        content = json.dumps({"type": "zone_hover", "zone_id": "living_room_1"})
        # Falls through to Format 3: "{"type": ...}" not in KNOWN_ZONES → None
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_missing_type_field_returns_none(self):
        content = json.dumps({"zone_id": "living_room_1"})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_missing_zone_id_field_returns_none(self):
        content = json.dumps({"type": "zone_selected"})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_empty_zone_id_returns_none(self):
        content = json.dumps({"type": "zone_selected", "zone_id": ""})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_whitespace_zone_id_returns_none(self):
        content = json.dumps({"type": "zone_selected", "zone_id": "   "})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_zone_id_trimmed(self):
        """zone_id value is stripped of surrounding whitespace."""
        content = json.dumps({"type": "zone_selected", "zone_id": "  living_room_1  "})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) == "living_room_1"

    def test_invalid_json_falls_through(self):
        """Malformed JSON doesn't crash — falls through to Format 3."""
        assert _parse_zone_id_from_message("{not valid json}", KNOWN_ZONES) is None

    def test_json_array_not_dict_returns_none(self):
        content = json.dumps(["zone_selected", "living_room_1"])
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_json_null_returns_none(self):
        assert _parse_zone_id_from_message("null", KNOWN_ZONES) is None

    def test_json_integer_returns_none(self):
        assert _parse_zone_id_from_message("42", KNOWN_ZONES) is None

    def test_json_unknown_zone_id_still_returned(self):
        """JSON format also does not validate against known_zone_ids."""
        content = json.dumps({"type": "zone_selected", "zone_id": "unknown_zone"})
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) == "unknown_zone"


# ══════════════════════════════════════════════════════════════════════════════
# Group C — _parse_zone_id_from_message: Format 3 (bare zone_id)
# ══════════════════════════════════════════════════════════════════════════════


class TestParseZoneIdFormat3Bare:
    """Format 3: raw zone_id string that matches a known zone exactly."""

    def test_bare_zone_id_exact_match(self):
        assert _parse_zone_id_from_message("living_room_1", KNOWN_ZONES) == "living_room_1"

    def test_bare_zone_id_office(self):
        assert _parse_zone_id_from_message("office_1", KNOWN_ZONES) == "office_1"

    def test_bare_zone_id_not_in_known_returns_none(self):
        assert _parse_zone_id_from_message("nonexistent_zone", KNOWN_ZONES) is None

    def test_bare_zone_id_case_sensitive(self):
        """Exact string match — case matters."""
        assert _parse_zone_id_from_message("Living_Room_1", KNOWN_ZONES) is None

    def test_bare_zone_id_with_surrounding_whitespace(self):
        """Whitespace stripped before bare match check."""
        assert _parse_zone_id_from_message("  living_room_1  ", KNOWN_ZONES) == "living_room_1"

    def test_bare_zone_id_partial_match_returns_none(self):
        """'living_room' does not match 'living_room_1'."""
        assert _parse_zone_id_from_message("living_room", KNOWN_ZONES) is None

    def test_bare_zone_id_superset_returns_none(self):
        """'living_room_1_extra' does not match 'living_room_1'."""
        assert _parse_zone_id_from_message("living_room_1_extra", KNOWN_ZONES) is None

    def test_bare_zone_id_empty_known_zones_returns_none(self):
        assert _parse_zone_id_from_message("living_room_1", set()) is None

    def test_bare_zone_id_with_single_known_zone(self):
        assert _parse_zone_id_from_message("only_zone", {"only_zone"}) == "only_zone"


# ══════════════════════════════════════════════════════════════════════════════
# Group D — _parse_zone_id_from_message: failures and edge cases
# ══════════════════════════════════════════════════════════════════════════════


class TestParseZoneIdEdgeCases:
    """All three formats fail — function must return None cleanly."""

    def test_empty_string_returns_none(self):
        assert _parse_zone_id_from_message("", KNOWN_ZONES) is None

    def test_whitespace_only_returns_none(self):
        assert _parse_zone_id_from_message("   ", KNOWN_ZONES) is None

    def test_newline_only_returns_none(self):
        assert _parse_zone_id_from_message("\n", KNOWN_ZONES) is None

    def test_arbitrary_prose_returns_none(self):
        assert _parse_zone_id_from_message("I'd like to start with the living room please", KNOWN_ZONES) is None

    def test_very_long_content_returns_none(self):
        assert _parse_zone_id_from_message("x" * 10_000, KNOWN_ZONES) is None

    def test_none_known_zones_returns_none_for_bare(self):
        """No known zones → bare format can never match."""
        assert _parse_zone_id_from_message("living_room_1", set()) is None

    def test_multiline_content_returns_none(self):
        content = "I want to work on\nmy living room\nplease"
        assert _parse_zone_id_from_message(content, KNOWN_ZONES) is None

    def test_prefix_with_emoji_zone_id(self):
        """Emoji in zone_id — parsed and returned as-is."""
        result = _parse_zone_id_from_message("zone_selected:🌿_room", KNOWN_ZONES)
        assert result == "🌿_room"

    def test_returns_none_not_raises(self):
        """All failure paths return None — never raise."""
        cases = [
            "",
            "   ",
            "totally random text",
            "{broken json",
            "zone_selected:",
        ]
        for content in cases:
            result = _parse_zone_id_from_message(content, KNOWN_ZONES)
            assert result is None, f"Expected None for: {content!r}"


# ══════════════════════════════════════════════════════════════════════════════
# Group E — _activate_zone: field preservation and turn_activated logic
# ══════════════════════════════════════════════════════════════════════════════


class TestActivateZone:
    """_activate_zone builds a new ZoneSession with status='active'."""

    def test_status_set_to_active(self):
        session = _zs("lr", status="unstarted")
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.status == "active"

    def test_status_overrides_any_prior_status(self):
        for prior in ("unstarted", "has_recommendation", "complete", "dismissed", "active"):
            session = _zs("lr", status=prior)
            result = _activate_zone(session, "lr", turn_count=3)
            assert result.status == "active"

    def test_turn_activated_set_on_first_activation(self):
        """turn_activated is None → should be set to turn_count."""
        session = _zs("lr", turn_activated=None)
        result = _activate_zone(session, "lr", turn_count=4)
        assert result.turn_activated == 4

    def test_turn_activated_preserved_on_revisit(self):
        """turn_activated already set → must not be overwritten."""
        session = _zs("lr", turn_activated=1)
        result = _activate_zone(session, "lr", turn_count=7)
        assert result.turn_activated == 1

    def test_turn_activated_preserved_regardless_of_turn_count(self):
        """Even if turn_count is very different, prior turn_activated wins."""
        session = _zs("lr", turn_activated=2)
        result = _activate_zone(session, "lr", turn_count=99)
        assert result.turn_activated == 2

    def test_zone_id_preserved(self):
        session = _zs("office_1")
        result = _activate_zone(session, "office_1", turn_count=3)
        assert result.zone_id == "office_1"

    def test_user_label_preserved(self):
        session = _zs("lr", user_label="My Cosy Living Room")
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.user_label == "My Cosy Living Room"

    def test_zone_request_preserved(self):
        zr = {"zone_id": "lr", "lighting": "bright", "size": "large"}
        session = _zs("lr", zone_request=zr)
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.zone_request == zr

    def test_image_index_preserved(self):
        session = _zs("lr", image_index=0)
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.image_index == 0

    def test_image_index_none_preserved(self):
        session = _zs("lr", image_index=None)
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.image_index is None

    def test_current_recommendation_preserved(self):
        rec = {"plants": ["Snake Plant"], "placement": "corner"}
        session = _zs("lr", current_recommendation=rec)
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.current_recommendation == rec

    def test_recommendation_history_preserved(self):
        hist = [{"plants": ["Pothos"]}, {"plants": ["ZZ Plant"]}]
        session = _zs("lr", recommendation_history=hist)
        result = _activate_zone(session, "lr", turn_count=2)
        assert result.recommendation_history == hist

    def test_returns_zone_session_instance(self):
        session = _zs("lr")
        result = _activate_zone(session, "lr", turn_count=2)
        assert isinstance(result, ZoneSession)

    def test_does_not_mutate_original_session(self):
        session = _zs("lr", status="unstarted", turn_activated=None)
        original_status = session.status
        original_turn = session.turn_activated
        _activate_zone(session, "lr", turn_count=3)
        assert session.status == original_status
        assert session.turn_activated == original_turn


# ══════════════════════════════════════════════════════════════════════════════
# Group F — _build_pending_zones: filtering logic
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildPendingZones:
    """Only unstarted zones with zone_request, excluding activated zone."""

    def test_excludes_activated_zone(self):
        sessions = {
            "lr": _zs("lr", status="active"),
            "br": _zs("br", status="unstarted"),
        }
        result = _build_pending_zones(sessions, "lr")
        zone_ids = [z["zone_id"] for z in result]
        assert "lr" not in zone_ids
        assert "br" in zone_ids

    def test_includes_only_unstarted(self):
        sessions = {
            "lr": _zs("lr", status="active"),
            "br": _zs("br", status="unstarted"),
            "kitchen": _zs("kitchen", status="has_recommendation"),
            "office": _zs("office", status="complete"),
            "bath": _zs("bath", status="dismissed"),
        }
        result = _build_pending_zones(sessions, "lr")
        zone_ids = [z["zone_id"] for z in result]
        assert zone_ids == ["br"]

    def test_excludes_zones_without_zone_request(self):
        sessions = {
            "lr": _zs("lr", status="active"),
            "br": ZoneSession(zone_id="br", status="unstarted", zone_request=None),
        }
        result = _build_pending_zones(sessions, "lr")
        assert result == []

    def test_empty_sessions_returns_empty_list(self):
        assert _build_pending_zones({}, "lr") == []

    def test_all_unstarted_except_activated(self):
        sessions = {
            "z1": _zs("z1", status="unstarted"),
            "z2": _zs("z2", status="unstarted"),
            "z3": _zs("z3", status="unstarted"),
        }
        result = _build_pending_zones(sessions, "z1")
        zone_ids = [z["zone_id"] for z in result]
        assert set(zone_ids) == {"z2", "z3"}
        assert len(result) == 2

    def test_returns_zone_request_dicts(self):
        zr = {"zone_id": "br", "user_label": "Bedroom", "lighting": "dim"}
        sessions = {
            "lr": _zs("lr", status="active"),
            "br": _zs("br", status="unstarted", zone_request=zr),
        }
        result = _build_pending_zones(sessions, "lr")
        assert result == [zr]

    def test_activated_zone_unstarted_status_still_excluded(self):
        """Activated zone is excluded by ID match, regardless of its status."""
        sessions = {
            "lr": _zs("lr", status="unstarted"),  # activated zone has unstarted status
            "br": _zs("br", status="unstarted"),
        }
        result = _build_pending_zones(sessions, "lr")
        zone_ids = [z["zone_id"] for z in result]
        assert "lr" not in zone_ids

    def test_single_zone_activated_returns_empty(self):
        sessions = {"lr": _zs("lr", status="unstarted")}
        result = _build_pending_zones(sessions, "lr")
        assert result == []


# ══════════════════════════════════════════════════════════════════════════════
# Group G — _handle_need_more_info: return structure
# ══════════════════════════════════════════════════════════════════════════════


class TestHandleNeedMoreInfo:
    """_handle_need_more_info clears clarification state, no zone changes."""

    def _call(self, clarification_question="need_more_info", turn_count=2,
              clarification_needed=True, **kwargs):
        interaction = InteractionState(
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
            turn_count=turn_count,
            **kwargs,
        )
        world_model = WorldModel()
        return _handle_need_more_info(interaction, world_model), interaction

    def test_clears_clarification_needed(self):
        result, _ = self._call(clarification_needed=True)
        assert result["interaction"].clarification_needed is False

    def test_clears_clarification_question(self):
        result, _ = self._call(clarification_question="need_more_info")
        assert result["interaction"].clarification_question is None

    def test_no_world_model_in_return(self):
        """world_model key must NOT be present — preserves all zone state."""
        result, _ = self._call()
        assert "world_model" not in result

    def test_metadata_in_return(self):
        result, _ = self._call()
        assert "metadata" in result

    def test_metadata_has_agent_name(self):
        result, _ = self._call()
        assert AGENT_NAME in result["metadata"].tools_called

    def test_interaction_in_return(self):
        result, _ = self._call()
        assert "interaction" in result

    def test_other_interaction_fields_preserved(self):
        """Fields not explicitly changed by _handle_need_more_info are kept."""
        result, original = self._call(
            turn_count=5,
            intent="recommend",
            active_zone_id="living_room_1",
        )
        assert result["interaction"].turn_count == 5
        assert result["interaction"].intent == "recommend"
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_return_has_exactly_two_keys(self):
        """Only interaction and metadata — nothing else."""
        result, _ = self._call()
        assert set(result.keys()) == {"interaction", "metadata"}

    def test_can_handle_none_clarification_question(self):
        result, _ = self._call(clarification_question=None)
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None


# ══════════════════════════════════════════════════════════════════════════════
# Group H — clarification_handler: zone_selection happy path
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerZoneSelectionHappyPath:
    """Full field-by-field verification of zone_selection success case."""

    def _happy_state(self, zone_id="living_room_1", extra_zones=None):
        sessions = {"living_room_1": _zs("living_room_1", status="unstarted")}
        if extra_zones:
            sessions.update(extra_zones)
        return _make_state(
            clarification_question="zone_selection",
            message_content=f"zone_selected:{zone_id}",
            zone_sessions=sessions,
            turn_count=2,
        )

    def test_activates_correct_zone(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        wm = result["world_model"]
        assert "living_room_1" in wm.zone_sessions
        assert wm.zone_sessions["living_room_1"].status == "active"

    def test_sets_active_zone_id(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_clears_clarification_needed(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_needed is False

    def test_clears_clarification_question_for_fresh_zone(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_question is None

    def test_sets_current_zone_to_zone_request(self):
        zr = {"zone_id": "living_room_1", "lighting": "bright"}
        sessions = {"living_room_1": _zs("living_room_1", zone_request=zr)}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert result["interaction"].current_zone == zr

    def test_sets_active_zone_ids(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_ids == ["living_room_1"]

    def test_updates_current_extraction(self):
        zr = {"zone_id": "living_room_1", "style": "minimalist"}
        sessions = {"living_room_1": _zs("living_room_1", zone_request=zr)}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert result["world_model"].current_extraction == zr

    def test_sets_pending_zones_correctly(self):
        extra = {
            "bedroom_1": _zs("bedroom_1", status="unstarted"),
            "office_1": _zs("office_1", status="unstarted"),
        }
        state = self._happy_state(extra_zones=extra)
        result = clarification_handler(state, _make_config())
        pending_ids = {z["zone_id"] for z in result["interaction"].pending_zones}
        assert "bedroom_1" in pending_ids
        assert "office_1" in pending_ids
        assert "living_room_1" not in pending_ids

    def test_world_model_only_contains_activated_zone(self):
        """Only the activated zone appears in the sparse world_model update."""
        state = self._happy_state(
            extra_zones={"bedroom_1": _zs("bedroom_1", status="unstarted")}
        )
        result = clarification_handler(state, _make_config())
        assert set(result["world_model"].zone_sessions.keys()) == {"living_room_1"}

    def test_turn_activated_set_on_fresh_zone(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert result["world_model"].zone_sessions["living_room_1"].turn_activated == 2

    def test_return_has_three_keys(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert set(result.keys()) == {"interaction", "world_model", "metadata"}

    def test_metadata_records_agent_name(self):
        state = self._happy_state()
        result = clarification_handler(state, _make_config())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_no_pending_zones_when_all_non_unstarted(self):
        sessions = {
            "living_room_1": _zs("living_room_1", status="unstarted"),
            "bedroom_1": _zs("bedroom_1", status="complete"),
            "office_1": _zs("office_1", status="has_recommendation"),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert result["interaction"].pending_zones == []


# ══════════════════════════════════════════════════════════════════════════════
# Group I — clarification_handler: zone_selection revisit detection
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerRevisitDetection:
    """Revisit signal set correctly based on prior zone status."""

    def _revisit_state(self, prior_status: str):
        sessions = {
            "living_room_1": _zs("living_room_1", status=prior_status, turn_activated=1)
        }
        return _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
            turn_count=4,
        )

    def test_complete_status_triggers_zone_reactivated(self):
        result = clarification_handler(self._revisit_state("complete"), _make_config())
        assert result["interaction"].clarification_question == "zone_reactivated"

    def test_has_recommendation_triggers_zone_reactivated(self):
        result = clarification_handler(self._revisit_state("has_recommendation"), _make_config())
        assert result["interaction"].clarification_question == "zone_reactivated"

    def test_dismissed_triggers_zone_reactivated(self):
        result = clarification_handler(self._revisit_state("dismissed"), _make_config())
        assert result["interaction"].clarification_question == "zone_reactivated"

    def test_unstarted_clears_clarification_question(self):
        result = clarification_handler(self._revisit_state("unstarted"), _make_config())
        assert result["interaction"].clarification_question is None

    def test_already_active_clears_clarification_question(self):
        """Re-activating an already-active zone is NOT a revisit."""
        result = clarification_handler(self._revisit_state("active"), _make_config())
        assert result["interaction"].clarification_question is None

    def test_revisit_preserves_turn_activated(self):
        """On revisit, turn_activated from first activation is preserved."""
        sessions = {
            "living_room_1": _zs("living_room_1", status="complete", turn_activated=1)
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
            turn_count=5,
        )
        result = clarification_handler(state, _make_config())
        assert result["world_model"].zone_sessions["living_room_1"].turn_activated == 1

    def test_revisit_still_sets_status_active(self):
        result = clarification_handler(self._revisit_state("complete"), _make_config())
        assert result["world_model"].zone_sessions["living_room_1"].status == "active"

    def test_revisit_still_clears_clarification_needed(self):
        result = clarification_handler(self._revisit_state("complete"), _make_config())
        assert result["interaction"].clarification_needed is False

    def test_revisit_preserves_current_recommendation(self):
        """Prior recommendation preserved so supervisor can reference it on revisit."""
        rec = {"plants": ["Snake Plant"], "placement": "corner shelf"}
        sessions = {
            "living_room_1": _zs(
                "living_room_1",
                status="complete",
                current_recommendation=rec,
                turn_activated=1,
            )
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert result["world_model"].zone_sessions["living_room_1"].current_recommendation == rec


# ══════════════════════════════════════════════════════════════════════════════
# Group J — clarification_handler: all three message formats
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerMessageFormats:
    """Zone_id correctly parsed from all three wire formats."""

    def _state_with_msg(self, msg: str):
        sessions = {"living_room_1": _zs("living_room_1", status="unstarted")}
        return _make_state(
            clarification_question="zone_selection",
            message_content=msg,
            zone_sessions=sessions,
        )

    def test_format1_prefix_activates_zone(self):
        state = self._state_with_msg("zone_selected:living_room_1")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format2_json_activates_zone(self):
        msg = json.dumps({"type": "zone_selected", "zone_id": "living_room_1"})
        state = self._state_with_msg(msg)
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format3_bare_activates_zone(self):
        state = self._state_with_msg("living_room_1")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format1_with_whitespace_around_zone_id(self):
        state = self._state_with_msg("zone_selected: living_room_1 ")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format1_with_leading_whitespace_on_message(self):
        state = self._state_with_msg("  zone_selected:living_room_1")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format2_json_with_extra_fields(self):
        msg = json.dumps({
            "type": "zone_selected",
            "zone_id": "living_room_1",
            "session_id": "abc",
            "ts": 1234,
        })
        state = self._state_with_msg(msg)
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format3_bare_with_surrounding_whitespace(self):
        state = self._state_with_msg("  living_room_1  ")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_format1_priority_over_format3(self):
        """
        If message starts with 'zone_selected:', Format 1 wins even if the
        parsed zone_id also happens to be in known_zone_ids.
        """
        sessions = {
            "living_room_1": _zs("living_room_1"),
            "bedroom_1": _zs("bedroom_1"),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:bedroom_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "bedroom_1"


# ══════════════════════════════════════════════════════════════════════════════
# Group K — clarification_handler: zone_selection fallback / error paths
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerZoneSelectionFallbacks:
    """All zone_selection failure paths fall back to need_more_info behaviour."""

    def _assert_need_more_info_fallback(self, result: dict):
        """Helper: verify result looks like a need_more_info fallback."""
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert "world_model" not in result

    def test_empty_messages_list_falls_back(self):
        state = _make_state(
            clarification_question="zone_selection",
            zone_sessions={"lr": _zs("lr")},
            messages=[],
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_none_zone_sessions_falls_back(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=None,
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_empty_zone_sessions_falls_back(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_unparseable_message_falls_back(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="I want to work on the living room",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_empty_message_content_falls_back(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_zone_id_not_in_zone_sessions_falls_back(self):
        """Parsed zone_id exists but isn't in zone_sessions → fallback."""
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:nonexistent_zone",
            zone_sessions={"living_room_1": _zs("living_room_1")},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_prefix_empty_zone_id_falls_back(self):
        """'zone_selected:' → parse returns None → fallback."""
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_json_missing_zone_id_falls_back(self):
        msg = json.dumps({"type": "zone_selected"})  # no zone_id key
        state = _make_state(
            clarification_question="zone_selection",
            message_content=msg,
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        self._assert_need_more_info_fallback(result)

    def test_fallback_still_records_metadata(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="",
            zone_sessions={},
        )
        result = clarification_handler(state, _make_config())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_fallback_does_not_raise(self):
        """All fallback paths must never raise exceptions."""
        bad_states = [
            _make_state(clarification_question="zone_selection", messages=[]),
            _make_state(clarification_question="zone_selection", message_content="zone_selected:", zone_sessions={}),
            _make_state(clarification_question="zone_selection", message_content="garbage text", zone_sessions={"lr": _zs("lr")}),
        ]
        for state in bad_states:
            result = clarification_handler(state, _make_config())
            assert result is not None


# ══════════════════════════════════════════════════════════════════════════════
# Group L — clarification_handler: need_more_info path
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerNeedMoreInfo:
    """need_more_info clears clarification state, zero zone changes."""

    def test_clears_clarification_needed(self):
        state = _make_state(clarification_question="need_more_info", message_content="It's a north-facing office")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_needed is False

    def test_clears_clarification_question(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_question is None

    def test_no_world_model_in_return(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert "world_model" not in result

    def test_zone_sessions_not_modified(self):
        """need_more_info never touches zone_sessions."""
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="need_more_info",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())
        assert "world_model" not in result  # no zone update returned at all

    def test_metadata_records_agent_name(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_active_zone_id_preserved(self):
        """Other interaction fields not touched."""
        state = _make_state(
            clarification_question="need_more_info",
            active_zone_id="living_room_1",
        )
        result = clarification_handler(state, _make_config())
        assert result["interaction"].active_zone_id == "living_room_1"

    def test_turn_count_preserved(self):
        state = _make_state(clarification_question="need_more_info", turn_count=7)
        result = clarification_handler(state, _make_config())
        assert result["interaction"].turn_count == 7

    def test_empty_message_handled_gracefully(self):
        """Empty user response to need_more_info — no crash, just clear flags."""
        state = _make_state(clarification_question="need_more_info", message_content="")
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_needed is False

    def test_long_descriptive_message_handled(self):
        msg = ("It's my home office, north-facing window with blinds, "
               "about 3x4 metres, I have a wooden desk, one plant shelf, "
               "and the walls are painted pale grey.")
        state = _make_state(clarification_question="need_more_info", message_content=msg)
        result = clarification_handler(state, _make_config())
        assert result["interaction"].clarification_needed is False

    def test_return_has_exactly_two_keys(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert set(result.keys()) == {"interaction", "metadata"}


# ══════════════════════════════════════════════════════════════════════════════
# Group M — clarification_handler: unknown / fallback path
# ══════════════════════════════════════════════════════════════════════════════


class TestClarificationHandlerUnknownFallback:
    """Any unrecognised clarification_question safely falls back."""

    def _assert_safe_fallback(self, result):
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert "world_model" not in result
        assert AGENT_NAME in result["metadata"].tools_called

    def test_none_question_falls_back(self):
        state = _make_state(clarification_question=None)
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_empty_string_question_falls_back(self):
        state = _make_state(clarification_question="")
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_arbitrary_string_question_falls_back(self):
        state = _make_state(clarification_question="some_future_question_type")
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_zone_reactivated_as_question_falls_back(self):
        """
        'zone_reactivated' is set with clarification_needed=False so it never
        reaches this handler — but if it somehow did, it should fall back safely.
        """
        state = _make_state(clarification_question="zone_reactivated")
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_compliance_note_string_as_question_falls_back(self):
        """Compliance notes are set with clarification_needed=False. Same guard."""
        note = "⚠ Peace Lily is toxic to cats — place only in rooms your cat cannot access."
        state = _make_state(clarification_question=note)
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_numeric_string_question_falls_back(self):
        state = _make_state(clarification_question="42")
        self._assert_safe_fallback(clarification_handler(state, _make_config()))

    def test_does_not_raise_for_any_unknown_value(self):
        unknown_values = [
            "future_feature",
            "ZONE_SELECTION",       # wrong case
            "need_more_info_v2",
            "   ",
            "\n",
            "null",
        ]
        for val in unknown_values:
            state = _make_state(clarification_question=val)
            result = clarification_handler(state, _make_config())
            assert result["interaction"].clarification_needed is False


# ══════════════════════════════════════════════════════════════════════════════
# Group N — State immutability
# ══════════════════════════════════════════════════════════════════════════════


class TestStateImmutability:
    """clarification_handler must not mutate the state dict it receives."""

    def test_zone_selection_does_not_mutate_interaction(self):
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        original_needed = state["interaction"].clarification_needed
        original_question = state["interaction"].clarification_question
        clarification_handler(state, _make_config())
        assert state["interaction"].clarification_needed == original_needed
        assert state["interaction"].clarification_question == original_question

    def test_zone_selection_does_not_mutate_zone_sessions(self):
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        original_status = state["world_model"].zone_sessions["lr"].status
        clarification_handler(state, _make_config())
        assert state["world_model"].zone_sessions["lr"].status == original_status

    def test_need_more_info_does_not_mutate_interaction(self):
        state = _make_state(clarification_question="need_more_info", turn_count=3)
        original_turn = state["interaction"].turn_count
        clarification_handler(state, _make_config())
        assert state["interaction"].turn_count == original_turn

    def test_does_not_add_keys_to_state(self):
        state = _make_state(clarification_question="need_more_info")
        keys_before = set(state.keys())
        clarification_handler(state, _make_config())
        assert set(state.keys()) == keys_before

    def test_messages_list_not_modified(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        msgs_before = len(state["messages"])
        clarification_handler(state, _make_config())
        assert len(state["messages"]) == msgs_before


# ══════════════════════════════════════════════════════════════════════════════
# Group O — Return structure and metadata
# ══════════════════════════════════════════════════════════════════════════════


class TestReturnStructure:
    """Return dict keys and types are correct for all paths."""

    def test_zone_selection_return_keys(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert set(result.keys()) == {"interaction", "world_model", "metadata"}

    def test_need_more_info_return_keys(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert set(result.keys()) == {"interaction", "metadata"}

    def test_unknown_fallback_return_keys(self):
        state = _make_state(clarification_question="something_random")
        result = clarification_handler(state, _make_config())
        assert set(result.keys()) == {"interaction", "metadata"}

    def test_zone_selection_interaction_is_interaction_state(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["interaction"], InteractionState)

    def test_zone_selection_world_model_is_world_model(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["world_model"], WorldModel)

    def test_metadata_is_execution_metadata(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert isinstance(result["metadata"], ExecutionMetadata)

    def test_metadata_tools_called_is_list(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, _make_config())
        assert isinstance(result["metadata"].tools_called, list)

    def test_world_model_zone_sessions_is_dict(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["world_model"].zone_sessions, dict)

    def test_world_model_zone_session_is_zone_session_instance(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["world_model"].zone_sessions["lr"], ZoneSession)

    def test_interaction_active_zone_ids_is_list(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["interaction"].active_zone_ids, list)

    def test_interaction_pending_zones_is_list(self):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        result = clarification_handler(state, _make_config())
        assert isinstance(result["interaction"].pending_zones, list)


# ══════════════════════════════════════════════════════════════════════════════
# Group P — Logging behaviour
# ══════════════════════════════════════════════════════════════════════════════

LOGGER_NAME = "recommender.agents.supervisor.nodes.clarification_handler"


class TestLoggingBehaviour:
    """Correct log levels on each path."""

    def test_zone_already_active_logs_info(self, caplog):
        sessions = {"lr": _zs("lr", status="active")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
        assert any("already active" in m for m in info_msgs)

    def test_revisit_logs_info(self, caplog):
        sessions = {"lr": _zs("lr", status="complete", turn_activated=1)}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
        assert any("reactivating" in m.lower() for m in info_msgs)

    def test_empty_messages_logs_warning(self, caplog):
        state = _make_state(
            clarification_question="zone_selection",
            zone_sessions={"lr": _zs("lr")},
            messages=[],
        )
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_empty_zone_sessions_logs_error(self, caplog):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={},
        )
        with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert any(r.levelno == logging.ERROR for r in caplog.records)

    def test_parse_fail_logs_warning(self, caplog):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="completely unparseable random text",
            zone_sessions={"lr": _zs("lr")},
        )
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_zone_id_not_in_sessions_logs_error(self, caplog):
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:nonexistent",
            zone_sessions={"lr": _zs("lr")},
        )
        with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert any(r.levelno == logging.ERROR for r in caplog.records)

    def test_unknown_question_logs_warning(self, caplog):
        state = _make_state(clarification_question="totally_unknown")
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert any(r.levelno == logging.WARNING for r in caplog.records)

    def test_happy_path_no_warning_or_above(self, caplog):
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert not any(r.levelno >= logging.WARNING for r in caplog.records)

    def test_need_more_info_no_warning_or_above(self, caplog):
        state = _make_state(clarification_question="need_more_info", message_content="north-facing room")
        with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
            clarification_handler(state, _make_config())
        assert not any(r.levelno >= logging.WARNING for r in caplog.records)


# ══════════════════════════════════════════════════════════════════════════════
# Group Q — Re-entrancy and repeated calls
# ══════════════════════════════════════════════════════════════════════════════


class TestReentrancy:
    """Handler is stateless — repeated calls on same input give same result."""

    def test_zone_selection_repeated_same_result(self):
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions=sessions,
        )
        results = [clarification_handler(state, _make_config()) for _ in range(5)]
        for r in results:
            assert r["interaction"].active_zone_id == "lr"
            assert r["interaction"].clarification_needed is False

    def test_need_more_info_repeated_same_result(self):
        state = _make_state(clarification_question="need_more_info")
        results = [clarification_handler(state, _make_config()) for _ in range(5)]
        for r in results:
            assert r["interaction"].clarification_needed is False
            assert r["interaction"].clarification_question is None

    def test_independent_states_do_not_affect_each_other(self):
        state_a = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:lr",
            zone_sessions={"lr": _zs("lr")},
        )
        state_b = _make_state(clarification_question="need_more_info")
        for _ in range(5):
            ra = clarification_handler(state_a, _make_config())
            rb = clarification_handler(state_b, _make_config())
            assert ra["interaction"].active_zone_id == "lr"
            assert "world_model" not in rb


# ══════════════════════════════════════════════════════════════════════════════
# Group R — Integration: end-to-end traces from PRD
# ══════════════════════════════════════════════════════════════════════════════


class TestIntegrationPrdTraces:
    """
    Exact scenarios from the PRD verification section.
    Each test mirrors a manual trace verbatim.
    """

    def test_prd_trace_1_fresh_zone_selection(self):
        """
        PRD Manual trace 1 — zone selection (fresh zone):
            clarification_question = "zone_selection"
            message = "zone_selected:office_1"
            zone_sessions = {
                "living_room_1": {status: "has_recommendation"},
                "office_1":      {status: "unstarted"},
            }
            Expected:
            → active_zone_id = "office_1"
            → clarification_needed = False
            → clarification_question = None
            → zone_sessions["office_1"].status = "active"
            → zone_sessions["living_room_1"] UNCHANGED (sparse update)
            → current_extraction = office_1.zone_request
            → pending_zones = []  (living_room already has_recommendation)
        """
        lr_zr = {"zone_id": "living_room_1", "user_label": "living room"}
        office_zr = {"zone_id": "office_1", "user_label": "office"}
        sessions = {
            "living_room_1": _zs("living_room_1", status="has_recommendation", zone_request=lr_zr),
            "office_1": _zs("office_1", status="unstarted", zone_request=office_zr),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:office_1",
            zone_sessions=sessions,
            turn_count=3,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].active_zone_id == "office_1"
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert result["world_model"].zone_sessions["office_1"].status == "active"
        # Only office_1 in sparse update — living_room_1 not touched
        assert "living_room_1" not in result["world_model"].zone_sessions
        assert result["world_model"].current_extraction == office_zr
        assert result["interaction"].pending_zones == []

    def test_prd_trace_2_revisit_complete_zone(self):
        """
        PRD Manual trace 2 — zone selection (revisit):
            clarification_question = "zone_selection"
            message = "zone_selected:living_room_1"
            zone_sessions = {
                "living_room_1": {status: "complete"},
                "office_1":      {status: "has_recommendation"},
            }
            Expected:
            → active_zone_id = "living_room_1"
            → clarification_needed = False
            → clarification_question = "zone_reactivated"
            → zone_sessions["living_room_1"].status = "active"
            → turn_activated preserved
        """
        sessions = {
            "living_room_1": _zs("living_room_1", status="complete", turn_activated=1),
            "office_1": _zs("office_1", status="has_recommendation"),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:living_room_1",
            zone_sessions=sessions,
            turn_count=5,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].active_zone_id == "living_room_1"
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question == "zone_reactivated"
        assert result["world_model"].zone_sessions["living_room_1"].status == "active"
        assert result["world_model"].zone_sessions["living_room_1"].turn_activated == 1

    def test_prd_trace_3_need_more_info(self):
        """
        PRD Manual trace 3 — need_more_info:
            clarification_question = "need_more_info"
            message = "It's my home office, north-facing window"
            Expected:
            → clarification_needed = False
            → clarification_question = None
            → zone_sessions UNCHANGED (no world_model in return)
            → current_extraction UNCHANGED
        """
        sessions = {"lr": _zs("lr", status="unstarted")}
        state = _make_state(
            clarification_question="need_more_info",
            message_content="It's my home office, north-facing window",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert "world_model" not in result

    def test_prd_trace_4_bare_zone_id_fallback(self):
        """
        PRD Manual trace 4 — parse fallback (bare zone_id):
            message = "living_room_1"   (bare zone_id, no prefix)
            known_zone_ids = {"living_room_1", "office_1"}
            → _parse_zone_id_from_message returns "living_room_1" (Format 3)
            → zone activated normally
        """
        sessions = {
            "living_room_1": _zs("living_room_1", status="unstarted"),
            "office_1": _zs("office_1", status="unstarted"),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="living_room_1",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].active_zone_id == "living_room_1"
        assert result["world_model"].zone_sessions["living_room_1"].status == "active"
        assert result["interaction"].clarification_needed is False

    def test_prd_trace_5_unknown_zone_id_no_crash(self):
        """
        PRD Manual trace 5 — unknown zone_id:
            message = "zone_selected:nonexistent_zone"
            zone_sessions = {"living_room_1": {...}}
            → parse returns "nonexistent_zone"
            → "nonexistent_zone" not in zone_sessions
            → log error, fall back to need_more_info
            → clarification_needed = False, no crash
        """
        sessions = {"living_room_1": _zs("living_room_1")}
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:nonexistent_zone",
            zone_sessions=sessions,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert "world_model" not in result

    def test_multi_zone_full_pipeline_simulation(self):
        """
        Realistic scenario: 3 zones extracted on turn 1.
        Supervisor emits zone_selection UI.
        Turn 2: user selects second zone.
        Verify all pending/active/state is correct.
        """
        zr_lr = {"zone_id": "living_room_1", "user_label": "living room"}
        zr_br = {"zone_id": "bedroom_1", "user_label": "bedroom"}
        zr_of = {"zone_id": "office_1", "user_label": "office"}
        sessions = {
            "living_room_1": _zs("living_room_1", status="unstarted", zone_request=zr_lr),
            "bedroom_1": _zs("bedroom_1", status="unstarted", zone_request=zr_br),
            "office_1": _zs("office_1", status="unstarted", zone_request=zr_of),
        }
        state = _make_state(
            clarification_question="zone_selection",
            message_content="zone_selected:bedroom_1",
            zone_sessions=sessions,
            turn_count=2,
        )
        result = clarification_handler(state, _make_config())

        assert result["interaction"].active_zone_id == "bedroom_1"
        assert result["interaction"].active_zone_ids == ["bedroom_1"]
        pending_ids = {z["zone_id"] for z in result["interaction"].pending_zones}
        assert pending_ids == {"living_room_1", "office_1"}
        assert result["world_model"].zone_sessions["bedroom_1"].status == "active"
        assert result["world_model"].zone_sessions["bedroom_1"].turn_activated == 2
        assert result["world_model"].current_extraction == zr_br