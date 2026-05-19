"""
Unit tests for recommender/agents/supervisor/nodes/clarification_handler.py

All tests are pure Python — no LangGraph, no graph execution, no LLM.
"""

import pytest
from langchain_core.messages import HumanMessage

from recommender.agents.supervisor.nodes.clarification_handler import (
    AGENT_NAME,
    _activate_zone,
    _build_pending_zones,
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


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


def _make_zone_session(
    zone_id: str,
    status: str = "unstarted",
    zone_request: dict | None = None,
    turn_activated: int | None = None,
    current_recommendation: dict | None = None,
    recommendation_history: list | None = None,
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request or {"zone_id": zone_id},
        turn_activated=turn_activated,
        current_recommendation=current_recommendation,
        recommendation_history=recommendation_history or [],
    )


def _make_state(
    clarification_question: str | None = "zone_selection",
    message_content: str = "",
    zone_sessions: dict | None = None,
    active_zone_id: str | None = None,
    turn_count: int = 2,
) -> dict:
    return {
        "messages": [HumanMessage(content=message_content)],
        "session": SessionContext(),
        "interaction": InteractionState(
            clarification_needed=True,
            clarification_question=clarification_question,
            active_zone_id=active_zone_id,
            turn_count=turn_count,
        ),
        "turn_extraction": None,
        "world_model": WorldModel(
            zone_sessions=zone_sessions or {},
        ),
        "metadata": ExecutionMetadata(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# TestParseZoneIdFromMessage
# ─────────────────────────────────────────────────────────────────────────────


class TestParseZoneIdFromMessage:

    def test_prefix_format_valid(self):
        result = _parse_zone_id_from_message(
            "zone_selected:living_room_1", {"living_room_1"}
        )
        assert result == "living_room_1"

    def test_prefix_format_empty_zone_id_returns_none(self):
        result = _parse_zone_id_from_message("zone_selected:", {"living_room_1"})
        assert result is None

    def test_json_format_valid(self):
        import json
        content = json.dumps({"type": "zone_selected", "zone_id": "office_1"})
        result = _parse_zone_id_from_message(content, {"office_1"})
        assert result == "office_1"

    def test_json_format_missing_zone_id_returns_none(self):
        import json
        content = json.dumps({"type": "zone_selected"})
        result = _parse_zone_id_from_message(content, {"office_1"})
        assert result is None

    def test_bare_zone_id_matches_known(self):
        result = _parse_zone_id_from_message("bedroom_1", {"bedroom_1", "office_1"})
        assert result == "bedroom_1"

    def test_bare_zone_id_unknown_returns_none(self):
        result = _parse_zone_id_from_message("unknown_zone", {"bedroom_1"})
        assert result is None

    def test_empty_content_returns_none(self):
        result = _parse_zone_id_from_message("", {"living_room_1"})
        assert result is None

    def test_whitespace_only_returns_none(self):
        result = _parse_zone_id_from_message("   ", {"living_room_1"})
        assert result is None


# ─────────────────────────────────────────────────────────────────────────────
# TestActivateZone
# ─────────────────────────────────────────────────────────────────────────────


class TestActivateZone:

    def test_unstarted_zone_gets_turn_activated_set(self):
        session = _make_zone_session("living_room_1", status="unstarted", turn_activated=None)
        result = _activate_zone(session, "living_room_1", turn_count=3)
        assert result.turn_activated == 3

    def test_completed_zone_preserves_turn_activated(self):
        session = _make_zone_session("living_room_1", status="complete", turn_activated=1)
        result = _activate_zone(session, "living_room_1", turn_count=5)
        assert result.turn_activated == 1

    def test_status_set_to_active(self):
        session = _make_zone_session("office_1", status="unstarted")
        result = _activate_zone(session, "office_1", turn_count=2)
        assert result.status == "active"

    def test_all_other_fields_preserved(self):
        zr = {"zone_id": "bedroom_1", "light_context": {"brightness": "low"}}
        session = _make_zone_session(
            "bedroom_1",
            status="unstarted",
            zone_request=zr,
            current_recommendation={"plants": ["Pothos"]},
            recommendation_history=[{"plants": ["Snake Plant"]}],
        )
        result = _activate_zone(session, "bedroom_1", turn_count=2)
        assert result.zone_id == "bedroom_1"
        assert result.user_label == session.user_label
        assert result.zone_request == zr
        assert result.current_recommendation == {"plants": ["Pothos"]}
        assert result.recommendation_history == [{"plants": ["Snake Plant"]}]


# ─────────────────────────────────────────────────────────────────────────────
# TestBuildPendingZones
# ─────────────────────────────────────────────────────────────────────────────


class TestBuildPendingZones:

    def test_excludes_activated_zone(self):
        sessions = {
            "living_room_1": _make_zone_session("living_room_1", status="unstarted"),
            "office_1": _make_zone_session("office_1", status="unstarted"),
        }
        result = _build_pending_zones(sessions, "living_room_1")
        assert all(zr["zone_id"] == "office_1" for zr in result)
        assert len(result) == 1

    def test_includes_only_unstarted(self):
        sessions = {
            "living_room_1": _make_zone_session("living_room_1", status="active"),
            "office_1": _make_zone_session("office_1", status="unstarted"),
            "bedroom_1": _make_zone_session("bedroom_1", status="complete"),
        }
        result = _build_pending_zones(sessions, "activated_zone")
        assert len(result) == 1
        assert result[0]["zone_id"] == "office_1"

    def test_excludes_zones_with_no_zone_request(self):
        sessions = {
            "living_room_1": ZoneSession(
                zone_id="living_room_1",
                user_label="Living Room",
                status="unstarted",
                zone_request=None,
            ),
            "office_1": _make_zone_session("office_1", status="unstarted"),
        }
        result = _build_pending_zones(sessions, "activated_zone")
        assert len(result) == 1
        assert result[0]["zone_id"] == "office_1"

    def test_empty_sessions_returns_empty_list(self):
        result = _build_pending_zones({}, "activated_zone")
        assert result == []


# ─────────────────────────────────────────────────────────────────────────────
# TestClarificationHandlerZoneSelection
# ─────────────────────────────────────────────────────────────────────────────


class TestClarificationHandlerZoneSelection:

    def _make_zone_state(self, message: str, zone_ids: list[str], statuses: dict | None = None) -> dict:
        """Build a state with zone selection clarification."""
        statuses = statuses or {}
        sessions = {
            zid: _make_zone_session(zid, status=statuses.get(zid, "unstarted"))
            for zid in zone_ids
        }
        return _make_state(
            clarification_question="zone_selection",
            message_content=message,
            zone_sessions=sessions,
        )

    def test_zone_selection_activates_correct_zone(self):
        state = self._make_zone_state("zone_selected:office_1", ["office_1", "bedroom_1"])
        result = clarification_handler(state, {})
        wm: WorldModel = result["world_model"]
        assert wm.zone_sessions["office_1"].status == "active"

    def test_zone_selection_clears_clarification_needed(self):
        state = self._make_zone_state("zone_selected:office_1", ["office_1"])
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False

    def test_zone_selection_sets_active_zone_id(self):
        state = self._make_zone_state("zone_selected:bedroom_1", ["bedroom_1"])
        result = clarification_handler(state, {})
        assert result["interaction"].active_zone_id == "bedroom_1"

    def test_zone_selection_sets_current_zone(self):
        sessions = {"living_room_1": _make_zone_session("living_room_1", zone_request={"zone_id": "living_room_1", "extra": "data"})}
        state = _make_state("zone_selection", "zone_selected:living_room_1", sessions)
        result = clarification_handler(state, {})
        assert result["interaction"].current_zone == {"zone_id": "living_room_1", "extra": "data"}

    def test_zone_selection_sets_pending_zones(self):
        state = self._make_zone_state(
            "zone_selected:office_1",
            ["office_1", "bedroom_1", "living_room_1"],
        )
        result = clarification_handler(state, {})
        pending = result["interaction"].pending_zones
        pending_ids = {zr["zone_id"] for zr in pending}
        assert "office_1" not in pending_ids
        assert "bedroom_1" in pending_ids
        assert "living_room_1" in pending_ids

    def test_zone_selection_updates_current_extraction(self):
        state = self._make_zone_state("zone_selected:office_1", ["office_1"])
        result = clarification_handler(state, {})
        assert result["world_model"].current_extraction == {"zone_id": "office_1"}

    def test_zone_selection_revisit_sets_zone_reactivated_signal(self):
        state = self._make_zone_state(
            "zone_selected:living_room_1",
            ["living_room_1"],
            statuses={"living_room_1": "complete"},
        )
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_question == "zone_reactivated"
        assert result["interaction"].clarification_needed is False

    def test_zone_selection_has_recommendation_status_sets_revisit(self):
        state = self._make_zone_state(
            "zone_selected:living_room_1",
            ["living_room_1"],
            statuses={"living_room_1": "has_recommendation"},
        )
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_question == "zone_reactivated"

    def test_zone_selection_fresh_zone_clears_question(self):
        state = self._make_zone_state(
            "zone_selected:office_1",
            ["office_1"],
            statuses={"office_1": "unstarted"},
        )
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_question is None

    def test_zone_selection_unknown_zone_id_falls_back(self):
        state = self._make_zone_state("zone_selected:nonexistent", ["living_room_1"])
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False
        assert "world_model" not in result

    def test_zone_selection_empty_messages_falls_back(self):
        sessions = {"living_room_1": _make_zone_session("living_room_1")}
        state = {
            "messages": [],
            "session": SessionContext(),
            "interaction": InteractionState(
                clarification_needed=True,
                clarification_question="zone_selection",
                turn_count=2,
            ),
            "turn_extraction": None,
            "world_model": WorldModel(zone_sessions=sessions),
            "metadata": ExecutionMetadata(),
        }
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False
        assert "world_model" not in result

    def test_zone_selection_empty_zone_sessions_falls_back(self):
        state = _make_state("zone_selection", "zone_selected:living_room_1", zone_sessions={})
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False
        assert "world_model" not in result

    def test_zone_selection_bare_zone_id_format(self):
        state = self._make_zone_state("living_room_1", ["living_room_1"])
        result = clarification_handler(state, {})
        assert result["interaction"].active_zone_id == "living_room_1"
        assert result["interaction"].clarification_needed is False

    def test_zone_selection_json_format(self):
        import json
        msg = json.dumps({"type": "zone_selected", "zone_id": "office_1"})
        state = self._make_zone_state(msg, ["office_1"])
        result = clarification_handler(state, {})
        assert result["interaction"].active_zone_id == "office_1"


# ─────────────────────────────────────────────────────────────────────────────
# TestClarificationHandlerNeedMoreInfo
# ─────────────────────────────────────────────────────────────────────────────


class TestClarificationHandlerNeedMoreInfo:

    def test_need_more_info_clears_clarification_needed(self):
        state = _make_state(clarification_question="need_more_info", message_content="I have a home office with north-facing windows")
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False

    def test_need_more_info_clears_clarification_question(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_question is None

    def test_need_more_info_makes_no_zone_session_changes(self):
        sessions = {"living_room_1": _make_zone_session("living_room_1")}
        state = _make_state(clarification_question="need_more_info", zone_sessions=sessions)
        result = clarification_handler(state, {})
        assert "world_model" not in result

    def test_need_more_info_does_not_set_current_extraction(self):
        state = _make_state(clarification_question="need_more_info")
        result = clarification_handler(state, {})
        assert "world_model" not in result


# ─────────────────────────────────────────────────────────────────────────────
# TestClarificationHandlerFallback
# ─────────────────────────────────────────────────────────────────────────────


class TestClarificationHandlerFallback:

    def test_unknown_question_falls_back_gracefully(self):
        state = _make_state(clarification_question="some_unknown_question")
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
        assert "world_model" not in result

    def test_none_question_falls_back_gracefully(self):
        state = _make_state(clarification_question=None)
        result = clarification_handler(state, {})
        assert result["interaction"].clarification_needed is False
        assert result["interaction"].clarification_question is None
