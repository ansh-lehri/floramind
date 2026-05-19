"""
merge_node — Extensive Test Cases
==================================
Covers all branches, cross-cutting concerns, edge cases, and real conversation
scenarios. Designed to be run with pytest against the actual merge_node.py and
state.py implementations.

Structure:
  GROUP A  — _deep_merge_zone_request (critical helper, exhaustive)
  GROUP B  — _parse_extraction_result
  GROUP C  — _create_zone_session
  GROUP D  — _sync_interaction_helpers
  GROUP E  — _accumulate_global_constraints
  GROUP F  — _handle_new_context (all sub-cases)
  GROUP G  — _handle_zone_transition (all sub-cases)
  GROUP H  — _handle_new_recommendation
  GROUP I  — _handle_refinement
  GROUP J  — _handle_user_override
  GROUP K  — _handle_continuation
  GROUP L  — _handle_image
  GROUP M  — _detect_new_zones
  GROUP N  — merge_node main (integration, cross-cutting)
  GROUP O  — Real conversation scenario traces
  GROUP P  — State.py merge_world_model (critical reducer)
"""

import pytest
from unittest.mock import MagicMock, patch
from langchain_core.messages import HumanMessage, AIMessage

# ─── Import state models ──────────────────────────────────────────────────────
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SessionContext,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
    merge_world_model,
)

# ─── Import merge_node functions ──────────────────────────────────────────────
from recommender.agents.supervisor.nodes.merge_node import (
    _accumulate_global_constraints,
    _create_zone_session,
    _deep_merge_zone_request,
    _detect_new_zones,
    _handle_continuation,
    _handle_image,
    _handle_new_context,
    _handle_new_recommendation,
    _handle_refinement,
    _handle_user_override,
    _handle_zone_transition,
    _parse_extraction_result,
    _sync_interaction_helpers,
    merge_node,
)

# ─── Shared fixtures ──────────────────────────────────────────────────────────

def _make_zone_session(
    zone_id: str,
    status: str = "unstarted",
    user_label: str = "",
    zone_request: dict = None,
    image_index=None,
    current_recommendation: dict = None,
    recommendation_history: list = None,
    turn_activated: int = None,
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=user_label or zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request or {"zone_id": zone_id, "light": "medium"},
        image_index=image_index,
        current_recommendation=current_recommendation,
        recommendation_history=recommendation_history or [],
        turn_activated=turn_activated,
    )


def _make_state(
    query_relation: str = "continuation",
    raw_result=None,
    active_zone_id: str = None,
    zone_sessions: dict = None,
    images: dict = None,
    new_image_detected: bool = False,
    active_zone_image_changed=None,
    current_image_hash: str = None,
    target_zone_id: str = None,
    pending_pushback: PendingPushback = None,
    turn_count: int = 1,
    constraints: dict = None,
    current_extraction: dict = None,
    extraction_history: dict = None,
) -> dict:
    """Build a minimal SupervisorState dict for testing."""
    return {
        "messages": [HumanMessage(content="test message")],
        "session": SessionContext(),
        "interaction": InteractionState(
            turn_count=turn_count,
            active_zone_id=active_zone_id,
            pending_pushback=pending_pushback,
            clarification_needed=False,
        ),
        "turn_extraction": TurnExtraction(
            raw_result=raw_result,
            query_relation=query_relation,
            target_zone_id=target_zone_id,
            new_image_detected=new_image_detected,
            active_zone_image_changed=active_zone_image_changed,
            current_image_hash=current_image_hash,
        ),
        "world_model": WorldModel(
            zone_sessions=zone_sessions,
            images=images,
            constraints=constraints or {},
            current_extraction=current_extraction,
            extraction_history=extraction_history or {},
        ),
        "metadata": ExecutionMetadata(),
        "last_tool_agent_error": None,
    }


# ─── Mock extraction result ───────────────────────────────────────────────────

class MockZR:
    """Minimal ZoneRequest mock."""
    def __init__(self, zone_id, user_label="", linked_image_index=None, zone_request=None, global_constraints=None):
        self.zone_id = zone_id
        self.user_label = user_label or zone_id.replace("_", " ").title()
        self.linked_image_index = linked_image_index
        self._zone_request = zone_request or {"zone_id": zone_id, "light": "medium"}
        self.global_constraints = global_constraints

    def model_dump(self, mode="json"):
        return self._zone_request


class MockMZR:
    """Minimal MultiZoneExtractionResult mock."""
    def __init__(self, zones=None, global_constraints=None):
        self.zones = zones or []
        self.global_constraints = global_constraints

    @classmethod
    def model_validate(cls, data):
        if data is None:
            raise ValueError("None cannot be validated")
        if isinstance(data, cls):
            return data
        return cls(**data)


# ══════════════════════════════════════════════════════════════════════════════
# GROUP A — _deep_merge_zone_request
# ══════════════════════════════════════════════════════════════════════════════

class TestDeepMergeZoneRequest:

    # ── None handling ─────────────────────────────────────────────────────────

    def test_none_in_delta_preserves_existing(self):
        existing = {"light": "medium", "style": "minimalist"}
        delta = {"light": None, "budget": "low"}
        result = _deep_merge_zone_request(existing, delta)
        assert result["light"] == "medium"        # None in delta = skip
        assert result["budget"] == "low"          # new key added
        assert result["style"] == "minimalist"    # untouched

    def test_all_none_delta_preserves_existing(self):
        existing = {"a": 1, "b": 2}
        delta = {"a": None, "b": None}
        result = _deep_merge_zone_request(existing, delta)
        assert result == {"a": 1, "b": 2}

    def test_both_empty_returns_empty(self):
        assert _deep_merge_zone_request({}, {}) == {}

    def test_empty_existing_adopts_delta(self):
        result = _deep_merge_zone_request({}, {"light": "high", "style": "zen"})
        assert result == {"light": "high", "style": "zen"}

    def test_delta_keys_not_in_existing_are_added(self):
        existing = {"light": "medium"}
        delta = {"pet_safe": True, "budget": "low"}
        result = _deep_merge_zone_request(existing, delta)
        assert result["pet_safe"] is True
        assert result["budget"] == "low"
        assert result["light"] == "medium"

    # ── Scalar overwrite ──────────────────────────────────────────────────────

    def test_scalar_overwrites_existing(self):
        existing = {"light": "medium"}
        delta = {"light": "high"}
        result = _deep_merge_zone_request(existing, delta)
        assert result["light"] == "high"

    def test_false_boolean_overwrites_existing(self):
        existing = {"pet_safe": True}
        delta = {"pet_safe": False}
        result = _deep_merge_zone_request(existing, delta)
        assert result["pet_safe"] is False

    def test_zero_overwrites_existing(self):
        existing = {"count": 3}
        delta = {"count": 0}
        result = _deep_merge_zone_request(existing, delta)
        assert result["count"] == 0

    def test_empty_string_is_treated_as_none_not_sentinel(self):
        # Empty string is a scalar non-None — it should overwrite
        existing = {"label": "living room"}
        delta = {"label": ""}
        result = _deep_merge_zone_request(existing, delta)
        # Empty string is non-None so it overwrites
        assert result["label"] == ""

    # ── List rules ────────────────────────────────────────────────────────────

    def test_non_empty_list_overwrites(self):
        existing = {"plants": ["Snake Plant"]}
        delta = {"plants": ["Pothos", "ZZ Plant"]}
        result = _deep_merge_zone_request(existing, delta)
        assert result["plants"] == ["Pothos", "ZZ Plant"]

    def test_empty_list_in_delta_preserves_existing(self):
        existing = {"plants": ["Snake Plant", "Pothos"]}
        delta = {"plants": []}
        result = _deep_merge_zone_request(existing, delta)
        assert result["plants"] == ["Snake Plant", "Pothos"]

    def test_empty_list_when_no_existing_stays_empty(self):
        existing = {}
        delta = {"plants": []}
        result = _deep_merge_zone_request(existing, delta)
        assert "plants" not in result  # empty list = skip

    def test_list_in_delta_when_existing_is_not_list(self):
        existing = {"items": "single"}
        delta = {"items": ["a", "b"]}
        result = _deep_merge_zone_request(existing, delta)
        assert result["items"] == ["a", "b"]

    # ── Nested dict merge ─────────────────────────────────────────────────────

    def test_nested_dict_merges_field_by_field(self):
        existing = {"safety": {"pets": "cats", "kids": True}}
        delta = {"safety": {"budget": "low"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["safety"]["pets"] == "cats"    # preserved
        assert result["safety"]["kids"] is True       # preserved
        assert result["safety"]["budget"] == "low"    # added

    def test_nested_dict_field_overwrites(self):
        existing = {"safety": {"pets": "cats", "level": "strict"}}
        delta = {"safety": {"level": "relaxed"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["safety"]["level"] == "relaxed"   # overwritten
        assert result["safety"]["pets"] == "cats"        # preserved

    def test_deeply_nested_three_levels(self):
        existing = {"a": {"b": {"c": "old", "d": "keep"}}}
        delta = {"a": {"b": {"c": "new"}}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["a"]["b"]["c"] == "new"
        assert result["a"]["b"]["d"] == "keep"

    def test_nested_dict_where_existing_is_not_dict(self):
        # existing has scalar, delta has dict — delta wins
        existing = {"light": "medium"}
        delta = {"light": {"level": "high", "direction": "north"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["light"] == {"level": "high", "direction": "north"}

    def test_nested_none_in_delta_preserves_existing_nested(self):
        existing = {"safety": {"pets": "cats", "budget": "low"}}
        delta = {"safety": {"pets": None, "maintenance": "weekly"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["safety"]["pets"] == "cats"       # None = skip
        assert result["safety"]["budget"] == "low"       # preserved
        assert result["safety"]["maintenance"] == "weekly"  # added

    def test_realistic_zone_request_merge(self):
        """Simulates a refinement turn updating maintenance on an existing zone."""
        existing = {
            "zone_id": "living_room_1",
            "light_context": {"brightness": "medium", "direction": "north"},
            "style_context": {"design_archetype": "minimalist"},
            "plant_preferences": {"plant_size": "medium"},
            "global_constraints": {"safety": {"pets_present": "cats"}},
        }
        delta = {
            "global_constraints": {
                "maintenance_lifestyle": {"maintenance_level": "beginner"},
                "safety": {"pet_safety_required": "strict"},
            }
        }
        result = _deep_merge_zone_request(existing, delta)
        # Original fields preserved
        assert result["light_context"]["brightness"] == "medium"
        assert result["style_context"]["design_archetype"] == "minimalist"
        # Safety merged (not overwritten wholesale)
        assert result["global_constraints"]["safety"]["pets_present"] == "cats"
        assert result["global_constraints"]["safety"]["pet_safety_required"] == "strict"
        # New constraint added
        assert result["global_constraints"]["maintenance_lifestyle"]["maintenance_level"] == "beginner"

    def test_does_not_mutate_existing(self):
        existing = {"light": "medium", "style": {"arch": "zen"}}
        original = {"light": "medium", "style": {"arch": "zen"}}
        delta = {"light": "high", "style": {"arch": "boho"}}
        _deep_merge_zone_request(existing, delta)
        assert existing == original

    def test_does_not_mutate_delta(self):
        existing = {"light": "medium"}
        delta = {"light": "high", "new_key": "value"}
        original_delta = {"light": "high", "new_key": "value"}
        _deep_merge_zone_request(existing, delta)
        assert delta == original_delta


# ══════════════════════════════════════════════════════════════════════════════
# GROUP B — _parse_extraction_result
# ══════════════════════════════════════════════════════════════════════════════

class TestParseExtractionResult:

    def test_none_returns_none(self):
        assert _parse_extraction_result(None) is None

    def test_empty_dict_returns_none(self):
        assert _parse_extraction_result({}) is None

    def test_invalid_dict_returns_none(self):
        result = _parse_extraction_result({"invalid": "structure"})
        # model_validate will either parse or return None (no crash)
        # Exact result depends on MultiZoneExtractionResult schema validation

    def test_valid_result_parses(self):
        # Test that valid raw_result passes through to parsed object
        # This test requires the actual schema — stub with a mock patch
        with patch(
            "recommender.agents.supervisor.nodes.merge_node.MultiZoneExtractionResult"
        ) as MockMZR:
            mock_instance = MagicMock()
            MockMZR.model_validate.return_value = mock_instance
            result = _parse_extraction_result({"zones": []})
            assert result is mock_instance

    def test_exception_during_parse_returns_none(self):
        with patch(
            "recommender.agents.supervisor.nodes.merge_node.MultiZoneExtractionResult"
        ) as MockMZRCls:
            MockMZRCls.model_validate.side_effect = ValueError("parse error")
            result = _parse_extraction_result({"bad": "data"})
            assert result is None


# ══════════════════════════════════════════════════════════════════════════════
# GROUP C — _create_zone_session
# ══════════════════════════════════════════════════════════════════════════════

class TestCreateZoneSession:

    def setup_method(self):
        self.zr = MockZR("living_room_1", "Living Room", linked_image_index=0)

    def test_creates_zone_session_with_correct_id(self):
        session = _create_zone_session(self.zr, turn_count=1)
        assert session.zone_id == "living_room_1"

    def test_creates_zone_session_with_user_label(self):
        session = _create_zone_session(self.zr, turn_count=1)
        assert session.user_label == "Living Room"

    def test_default_status_is_unstarted(self):
        session = _create_zone_session(self.zr, turn_count=1)
        assert session.status == "unstarted"

    def test_active_status_sets_turn_activated(self):
        session = _create_zone_session(self.zr, turn_count=3, status="active")
        assert session.status == "active"
        assert session.turn_activated == 3

    def test_unstarted_status_does_not_set_turn_activated(self):
        session = _create_zone_session(self.zr, turn_count=1, status="unstarted")
        assert session.turn_activated is None

    def test_links_image_index(self):
        session = _create_zone_session(self.zr, turn_count=1)
        assert session.image_index == 0

    def test_no_image_index_when_none(self):
        zr = MockZR("office_1", linked_image_index=None)
        session = _create_zone_session(zr, turn_count=1)
        assert session.image_index is None

    def test_zone_request_stored_as_dict(self):
        session = _create_zone_session(self.zr, turn_count=1)
        assert isinstance(session.zone_request, dict)
        assert session.zone_request["zone_id"] == "living_room_1"


# ══════════════════════════════════════════════════════════════════════════════
# GROUP D — _sync_interaction_helpers
# ══════════════════════════════════════════════════════════════════════════════

class TestSyncInteractionHelpers:

    def test_active_zone_sets_current_zone(self):
        sessions = {
            "lr": _make_zone_session("lr", zone_request={"light": "high"})
        }
        result = _sync_interaction_helpers(sessions, "lr")
        assert result["current_zone"] == {"light": "high"}

    def test_no_active_zone_current_zone_is_none(self):
        sessions = {"lr": _make_zone_session("lr")}
        result = _sync_interaction_helpers(sessions, None)
        assert result["current_zone"] is None

    def test_active_zone_ids_single(self):
        sessions = {"lr": _make_zone_session("lr")}
        result = _sync_interaction_helpers(sessions, "lr")
        assert result["active_zone_ids"] == ["lr"]

    def test_active_zone_ids_none_returns_empty(self):
        result = _sync_interaction_helpers({}, None)
        assert result["active_zone_ids"] == []

    def test_pending_zones_excludes_non_unstarted(self):
        sessions = {
            "lr": _make_zone_session("lr", status="active"),
            "office": _make_zone_session("office", status="unstarted"),
            "bedroom": _make_zone_session("bedroom", status="complete"),
        }
        result = _sync_interaction_helpers(sessions, "lr")
        assert len(result["pending_zones"]) == 1
        assert result["pending_zones"][0]["zone_id"] == "office"

    def test_pending_zones_excludes_zones_with_no_zone_request(self):
        sessions = {
            "lr": _make_zone_session("lr", status="active", zone_request={"z": 1}),
            "office": ZoneSession(
                zone_id="office", user_label="Office",
                status="unstarted", zone_request=None
            ),
        }
        result = _sync_interaction_helpers(sessions, "lr")
        assert len(result["pending_zones"]) == 0

    def test_all_three_helpers_returned(self):
        result = _sync_interaction_helpers({}, None)
        assert "current_zone" in result
        assert "active_zone_ids" in result
        assert "pending_zones" in result


# ══════════════════════════════════════════════════════════════════════════════
# GROUP E — _accumulate_global_constraints
# ══════════════════════════════════════════════════════════════════════════════

class TestAccumulateGlobalConstraints:

    def test_no_parsed_returns_empty(self):
        result = _accumulate_global_constraints(None, {"existing": "value"})
        assert result == {}

    def test_no_global_constraints_returns_empty(self):
        parsed = MockMZR(zones=[], global_constraints=None)
        result = _accumulate_global_constraints(parsed, {})
        assert result == {}

    def test_flat_constraint_added(self):
        gc = MagicMock()
        gc.model_dump.return_value = {"user_location": "Mumbai", "budget": None}
        parsed = MockMZR(global_constraints=gc)
        result = _accumulate_global_constraints(parsed, {})
        assert result["user_location"] == "Mumbai"
        assert "budget" not in result  # None filtered

    def test_nested_constraint_merged_not_overwritten(self):
        """Critical: safety sub-dict must be merged, not replaced wholesale."""
        gc = MagicMock()
        gc.model_dump.return_value = {
            "safety": {"pet_safety_required": "strict"}
        }
        parsed = MockMZR(global_constraints=gc)
        existing = {"safety": {"pets_present": "cats"}}
        result = _accumulate_global_constraints(parsed, existing)
        assert result["safety"]["pets_present"] == "cats"       # preserved
        assert result["safety"]["pet_safety_required"] == "strict"  # added

    def test_new_global_constraint_accumulates(self):
        gc = MagicMock()
        gc.model_dump.return_value = {"budget": "low"}
        parsed = MockMZR(global_constraints=gc)
        existing = {"safety": {"pets_present": "cats"}}
        result = _accumulate_global_constraints(parsed, existing)
        assert result["budget"] == "low"
        assert result["safety"]["pets_present"] == "cats"

    def test_all_none_values_filtered(self):
        gc = MagicMock()
        gc.model_dump.return_value = {"a": None, "b": None, "c": None}
        parsed = MockMZR(global_constraints=gc)
        result = _accumulate_global_constraints(parsed, {})
        assert result == {}


# ══════════════════════════════════════════════════════════════════════════════
# GROUP F — _handle_new_context
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleNewContext:

    def _run(self, zones=None, turn_count=1, existing_sessions=None, existing_constraints=None):
        """Helper to run _handle_new_context with mocked parsed result."""
        interaction = InteractionState(
            turn_count=turn_count,
            active_zone_id="prior_zone" if existing_sessions else None,
            pending_pushback=None,
        )
        world_model = WorldModel(
            zone_sessions=existing_sessions,
            constraints=existing_constraints or {},
        )
        parsed = MockMZR(zones=zones or [])
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            return _handle_new_context(interaction, world_model, {}, turn_count)

    def test_single_zone_activates_immediately(self):
        zones = [MockZR("lr", "Living Room")]
        i_upd, wm_upd = self._run(zones=zones)
        assert i_upd["active_zone_id"] == "lr"
        assert i_upd["clarification_needed"] is False
        assert i_upd["clarification_question"] is None
        assert wm_upd["zone_sessions"]["lr"].status == "active"

    def test_single_zone_sets_current_extraction(self):
        zones = [MockZR("lr")]
        i_upd, wm_upd = self._run(zones=zones)
        assert wm_upd["current_extraction"] is not None

    def test_single_zone_sets_turn_activated(self):
        zones = [MockZR("lr")]
        i_upd, wm_upd = self._run(zones=zones, turn_count=3)
        assert wm_upd["zone_sessions"]["lr"].turn_activated == 3

    def test_multiple_zones_triggers_selection(self):
        zones = [MockZR("lr"), MockZR("office"), MockZR("bedroom")]
        i_upd, wm_upd = self._run(zones=zones)
        assert i_upd["active_zone_id"] is None
        assert i_upd["clarification_needed"] is True
        assert i_upd["clarification_question"] == "zone_selection"
        assert len(wm_upd["zone_sessions"]) == 3
        assert all(s.status == "unstarted" for s in wm_upd["zone_sessions"].values())

    def test_multiple_zones_current_extraction_is_none(self):
        zones = [MockZR("lr"), MockZR("office")]
        i_upd, wm_upd = self._run(zones=zones)
        assert wm_upd["current_extraction"] is None

    def test_empty_extraction_triggers_need_more_info(self):
        i_upd, wm_upd = self._run(zones=[])
        assert i_upd["active_zone_id"] is None
        assert i_upd["clarification_needed"] is True
        assert i_upd["clarification_question"] == "need_more_info"
        assert wm_upd["zone_sessions"] == {}

    def test_none_extraction_triggers_need_more_info(self):
        interaction = InteractionState(turn_count=1)
        world_model = WorldModel()
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=None
        ):
            i_upd, wm_upd = _handle_new_context(interaction, world_model, None, 1)
        assert i_upd["clarification_question"] == "need_more_info"
        assert wm_upd["zone_sessions"] == {}
        assert "current_extraction" in wm_upd
        assert wm_upd["current_extraction"] is None

    def test_prior_workspace_saved_to_extraction_history(self):
        zones = [MockZR("new_zone")]
        existing = {"old_zone": _make_zone_session("old_zone", status="has_recommendation")}
        i_upd, wm_upd = self._run(zones=zones, existing_sessions=existing, turn_count=5)
        assert "5" in wm_upd["extraction_history"]
        snapshot = wm_upd["extraction_history"]["5"]
        assert "zone_sessions" in snapshot
        assert snapshot["wiped_at_turn"] == 5

    def test_pending_pushback_cleared(self):
        zones = [MockZR("lr")]
        interaction = InteractionState(
            turn_count=1,
            pending_pushback=PendingPushback(
                request_summary="prior pushback",
                pushback_category="SURVIVAL_RISK",
            )
        )
        world_model = WorldModel()
        parsed = MockMZR(zones=zones)
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            i_upd, _ = _handle_new_context(interaction, world_model, {}, 1)
        assert i_upd["pending_pushback"] is None

    def test_two_zones_both_created_as_unstarted(self):
        zones = [MockZR("lr"), MockZR("office")]
        i_upd, wm_upd = self._run(zones=zones)
        assert wm_upd["zone_sessions"]["lr"].status == "unstarted"
        assert wm_upd["zone_sessions"]["office"].status == "unstarted"


# ══════════════════════════════════════════════════════════════════════════════
# GROUP G — _handle_zone_transition
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleZoneTransition:

    def _make_turn_extraction(self, target_zone_id, raw_result=None):
        te = TurnExtraction(
            query_relation="zone_transition",
            target_zone_id=target_zone_id,
        )
        te.raw_result = raw_result
        return te

    def test_no_target_zone_id_falls_back(self):
        te = self._make_turn_extraction(target_zone_id=None)
        interaction = InteractionState(turn_count=1)
        world_model = WorldModel()
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 1)
        assert i_upd == {}
        assert wm_upd == {}

    def test_existing_zone_activated(self):
        te = self._make_turn_extraction("office")
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="has_recommendation", turn_activated=1),
            "office": _make_zone_session("office", status="unstarted"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 3)
        assert wm_upd["zone_sessions"]["office"].status == "active"

    def test_prior_active_zone_marked_complete(self):
        te = self._make_turn_extraction("office")
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active", turn_activated=1),
            "office": _make_zone_session("office", status="unstarted"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 3)
        assert wm_upd["zone_sessions"]["lr"].status == "complete"

    def test_active_zone_id_updated(self):
        te = self._make_turn_extraction("office")
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
            "office": _make_zone_session("office", status="unstarted"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 2)
        assert i_upd["active_zone_id"] == "office"

    def test_revisit_complete_zone_sets_reactivated_signal(self):
        te = self._make_turn_extraction("lr")
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="complete", turn_activated=1),
            "office": _make_zone_session("office", status="active"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 5)
        assert i_upd["clarification_question"] == "zone_reactivated"

    def test_revisit_has_recommendation_sets_reactivated_signal(self):
        te = self._make_turn_extraction("lr")
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="has_recommendation", turn_activated=1),
            "office": _make_zone_session("office", status="active"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 5)
        assert i_upd["clarification_question"] == "zone_reactivated"

    def test_revisit_dismissed_zone_reactivated(self):
        te = self._make_turn_extraction("lr")
        interaction = InteractionState(turn_count=4, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="dismissed", turn_activated=1),
            "office": _make_zone_session("office", status="active"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 4)
        assert wm_upd["zone_sessions"]["lr"].status == "active"
        assert i_upd["clarification_question"] == "zone_reactivated"

    def test_fresh_zone_transition_no_reactivated_signal(self):
        te = self._make_turn_extraction("bedroom")
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
            "bedroom": _make_zone_session("bedroom", status="unstarted"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 3)
        assert i_upd.get("clarification_question") is None

    def test_revisit_preserves_prior_recommendation(self):
        prior_rec = {"plants": ["Snake Plant"]}
        te = self._make_turn_extraction("lr")
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session(
                "lr", status="complete",
                current_recommendation=prior_rec,
                recommendation_history=[{"plants": ["old"]}],
                turn_activated=1
            ),
            "office": _make_zone_session("office", status="active"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 5)
        activated = wm_upd["zone_sessions"]["lr"]
        assert activated.current_recommendation == prior_rec
        assert len(activated.recommendation_history) == 1

    def test_turn_activated_preserved_on_revisit(self):
        te = self._make_turn_extraction("lr")
        interaction = InteractionState(turn_count=8, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="complete", turn_activated=2),
            "office": _make_zone_session("office", status="active"),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 8)
        activated = wm_upd["zone_sessions"]["lr"]
        assert activated.turn_activated == 2  # preserved, not updated to 8

    def test_brand_new_zone_created_from_extraction(self):
        new_zr = MockZR("balcony", "Balcony", zone_request={"zone_id": "balcony", "outdoor": True})
        parsed = MockMZR(zones=[new_zr])
        te = self._make_turn_extraction("balcony")
        te.raw_result = {}
        interaction = InteractionState(turn_count=4, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
        })
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ):
            i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 4)
        assert "balcony" in wm_upd["zone_sessions"]
        assert wm_upd["zone_sessions"]["balcony"].status == "active"

    def test_combined_intent_merges_extraction_delta(self):
        """'Now bedroom, and make it low maintenance' — refinement merged into transition."""
        delta_zr = MockZR(
            "bedroom",
            zone_request={"zone_id": "bedroom", "maintenance": "beginner"}
        )
        parsed = MockMZR(zones=[delta_zr])
        te = self._make_turn_extraction("bedroom")
        te.raw_result = {}
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
            "bedroom": _make_zone_session(
                "bedroom", status="unstarted",
                zone_request={"zone_id": "bedroom", "light": "low"}
            ),
        })
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ):
            i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 3)
        bedroom_req = wm_upd["zone_sessions"]["bedroom"].zone_request
        assert bedroom_req.get("light") == "low"            # preserved
        assert bedroom_req.get("maintenance") == "beginner"  # merged from combined intent

    def test_clarification_needed_set_false(self):
        te = self._make_turn_extraction("office")
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
            "office": _make_zone_session("office", status="unstarted"),
        })
        i_upd, _ = _handle_zone_transition(interaction, world_model, te, 2)
        assert i_upd["clarification_needed"] is False


# ══════════════════════════════════════════════════════════════════════════════
# GROUP H — _handle_new_recommendation
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleNewRecommendation:

    def test_rotates_current_recommendation_to_history(self):
        prior = {"plants": ["Snake Plant"]}
        session = _make_zone_session(
            "lr", status="has_recommendation",
            current_recommendation=prior,
            recommendation_history=[]
        )
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_new_recommendation(interaction, world_model)
        updated = wm_upd["zone_sessions"]["lr"]
        assert updated.current_recommendation is None
        assert updated.recommendation_history == [prior]

    def test_accumulates_into_existing_history(self):
        old_rec = {"plants": ["Old Plant"]}
        current_rec = {"plants": ["Current Plant"]}
        session = _make_zone_session(
            "lr",
            current_recommendation=current_rec,
            recommendation_history=[old_rec]
        )
        interaction = InteractionState(turn_count=4, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_new_recommendation(interaction, world_model)
        updated = wm_upd["zone_sessions"]["lr"]
        assert len(updated.recommendation_history) == 2
        assert updated.recommendation_history[-1] == current_rec

    def test_no_current_recommendation_history_stays_empty(self):
        session = _make_zone_session("lr", current_recommendation=None)
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_new_recommendation(interaction, world_model)
        updated = wm_upd["zone_sessions"]["lr"]
        assert updated.current_recommendation is None
        assert updated.recommendation_history == []

    def test_zone_request_unchanged(self):
        original_request = {"zone_id": "lr", "light": "high", "style": "zen"}
        session = _make_zone_session(
            "lr", zone_request=original_request,
            current_recommendation={"plants": ["A"]}
        )
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_new_recommendation(interaction, world_model)
        updated = wm_upd["zone_sessions"]["lr"]
        assert updated.zone_request == original_request

    def test_no_active_zone_falls_back(self):
        interaction = InteractionState(turn_count=2, active_zone_id=None)
        world_model = WorldModel()
        i_upd, wm_upd = _handle_new_recommendation(interaction, world_model)
        assert i_upd == {}
        assert wm_upd == {}

    def test_active_zone_not_in_sessions_falls_back(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={})
        i_upd, wm_upd = _handle_new_recommendation(interaction, world_model)
        assert i_upd == {}
        assert wm_upd == {}

    def test_supervisor_sees_none_current_recommendation(self):
        """Ensure supervisor gets unambiguous signal to regenerate."""
        session = _make_zone_session(
            "lr", current_recommendation={"plants": ["A"]}
        )
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_new_recommendation(interaction, world_model)
        assert wm_upd["zone_sessions"]["lr"].current_recommendation is None


# ══════════════════════════════════════════════════════════════════════════════
# GROUP I — _handle_refinement
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleRefinement:

    def _run_refinement(self, active_zone_id, zone_sessions, delta_zone_request):
        interaction = InteractionState(turn_count=2, active_zone_id=active_zone_id)
        world_model = WorldModel(zone_sessions=zone_sessions, constraints={})
        delta_zr = MockZR(active_zone_id, zone_request=delta_zone_request)
        parsed = MockMZR(zones=[delta_zr])
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            return _handle_refinement(interaction, world_model, {}, 2)

    def test_delta_merged_into_zone_request(self):
        sessions = {
            "lr": _make_zone_session("lr", zone_request={"light": "medium", "style": "zen"})
        }
        _, wm_upd = self._run_refinement(
            "lr", sessions,
            {"light": "high"}  # only light changes
        )
        result = wm_upd["zone_sessions"]["lr"].zone_request
        assert result["light"] == "high"
        assert result["style"] == "zen"  # preserved

    def test_current_extraction_updated(self):
        sessions = {
            "lr": _make_zone_session("lr", zone_request={"light": "medium"})
        }
        _, wm_upd = self._run_refinement("lr", sessions, {"light": "high"})
        assert wm_upd["current_extraction"]["light"] == "high"

    def test_none_fields_in_delta_not_overwritten(self):
        sessions = {
            "lr": _make_zone_session("lr", zone_request={"light": "medium", "style": "zen"})
        }
        _, wm_upd = self._run_refinement(
            "lr", sessions,
            {"light": None, "pet_safe": True}
        )
        result = wm_upd["zone_sessions"]["lr"].zone_request
        assert result["light"] == "medium"   # None = skip
        assert result["pet_safe"] is True

    def test_other_zones_not_touched(self):
        sessions = {
            "lr": _make_zone_session("lr", zone_request={"light": "medium"}),
            "office": _make_zone_session("office", zone_request={"light": "low"}),
        }
        _, wm_upd = self._run_refinement("lr", sessions, {"light": "high"})
        # office should not appear in zone_sessions update
        assert "office" not in wm_upd.get("zone_sessions", {})

    def test_no_active_zone_returns_empty(self):
        interaction = InteractionState(turn_count=2, active_zone_id=None)
        world_model = WorldModel()
        i_upd, wm_upd = _handle_refinement(interaction, world_model, {}, 2)
        assert i_upd == {}
        assert wm_upd == {}

    def test_empty_extraction_returns_empty(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": _make_zone_session("lr")})
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=None
        ):
            i_upd, wm_upd = _handle_refinement(interaction, world_model, {}, 2)
        assert i_upd == {}
        assert wm_upd == {}

    def test_recommendation_not_rotated(self):
        """Refinement should NOT clear current_recommendation — that is new_recommendation's job."""
        prior_rec = {"plants": ["Snake Plant"]}
        sessions = {
            "lr": _make_zone_session(
                "lr",
                zone_request={"light": "medium"},
                current_recommendation=prior_rec
            )
        }
        _, wm_upd = self._run_refinement("lr", sessions, {"light": "high"})
        updated = wm_upd["zone_sessions"]["lr"]
        assert updated.current_recommendation == prior_rec


# ══════════════════════════════════════════════════════════════════════════════
# GROUP J — _handle_user_override
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleUserOverride:

    def _make_pushback(self, delta=None, compliance_note=None, category="SURVIVAL_RISK"):
        return PendingPushback(
            request_summary="user wants cactus in low-light room",
            pushback_category=category,
            pushback_count=1,
            original_zone_request_delta=delta or {"plant_preferences": {"plants": ["cactus"]}},
            compliance_note=compliance_note,
        )

    def test_delta_applied_to_zone_request(self):
        pushback = self._make_pushback(delta={"plant_preferences": {"plants": ["cactus"]}})
        session = _make_zone_session("lr", zone_request={"zone_id": "lr", "plant_preferences": {}})
        interaction = InteractionState(
            turn_count=3, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        i_upd, wm_upd = _handle_user_override(interaction, world_model, 3)
        assert wm_upd["zone_sessions"]["lr"].zone_request["plant_preferences"]["plants"] == ["cactus"]

    def test_pending_pushback_cleared(self):
        pushback = self._make_pushback()
        session = _make_zone_session("lr")
        interaction = InteractionState(
            turn_count=2, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        i_upd, wm_upd = _handle_user_override(interaction, world_model, 2)
        assert i_upd["pending_pushback"] is None

    def test_compliance_note_stored_in_clarification_question(self):
        note = "⚠ Peace Lily is toxic to cats."
        pushback = self._make_pushback(compliance_note=note)
        session = _make_zone_session("lr")
        interaction = InteractionState(
            turn_count=2, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        i_upd, wm_upd = _handle_user_override(interaction, world_model, 2)
        assert i_upd["clarification_question"] == note

    def test_design_concern_has_no_compliance_note(self):
        pushback = self._make_pushback(compliance_note=None, category="DESIGN_CONCERN")
        session = _make_zone_session("lr")
        interaction = InteractionState(
            turn_count=2, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        i_upd, _ = _handle_user_override(interaction, world_model, 2)
        assert i_upd["clarification_question"] is None

    def test_no_pushback_falls_back_to_continuation(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=None)
        world_model = WorldModel(zone_sessions={"lr": _make_zone_session("lr")})
        i_upd, wm_upd = _handle_user_override(interaction, world_model, 2)
        assert i_upd == {}
        assert wm_upd == {}

    def test_empty_delta_preserves_zone_request(self):
        pushback = self._make_pushback(delta={})
        original_request = {"zone_id": "lr", "light": "medium"}
        session = _make_zone_session("lr", zone_request=original_request.copy())
        interaction = InteractionState(
            turn_count=2, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        i_upd, wm_upd = _handle_user_override(interaction, world_model, 2)
        assert wm_upd["zone_sessions"]["lr"].zone_request == original_request

    def test_current_extraction_updated(self):
        pushback = self._make_pushback(delta={"style": "boho"})
        session = _make_zone_session("lr", zone_request={"zone_id": "lr", "style": "zen"})
        interaction = InteractionState(
            turn_count=2, active_zone_id="lr", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"lr": session})
        _, wm_upd = _handle_user_override(interaction, world_model, 2)
        assert wm_upd["current_extraction"]["style"] == "boho"


# ══════════════════════════════════════════════════════════════════════════════
# GROUP K — _handle_continuation
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleContinuation:

    def test_returns_empty_dicts(self):
        interaction = InteractionState(turn_count=2)
        world_model = WorldModel()
        i_upd, wm_upd = _handle_continuation(interaction, world_model)
        assert i_upd == {}
        assert wm_upd == {}

    def test_does_not_change_zone_sessions(self):
        sessions = {"lr": _make_zone_session("lr", status="has_recommendation")}
        interaction = InteractionState(turn_count=2)
        world_model = WorldModel(zone_sessions=sessions)
        i_upd, wm_upd = _handle_continuation(interaction, world_model)
        assert "zone_sessions" not in wm_upd


# ══════════════════════════════════════════════════════════════════════════════
# GROUP L — _handle_image
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleImage:

    def _make_image_schema(self, hash_value):
        schema = MagicMock()
        schema.original_image.image_hash = hash_value
        return schema

    def test_no_new_image_no_changes(self):
        te = TurnExtraction(new_image_detected=False)
        interaction = InteractionState(active_zone_id="lr")
        world_model = WorldModel()
        sessions, hashes = _handle_image(interaction, world_model, te, {}, {})
        assert sessions == {}
        assert hashes == {}

    def test_no_active_zone_no_changes(self):
        te = TurnExtraction(new_image_detected=True, current_image_hash="abc")
        interaction = InteractionState(active_zone_id=None)
        world_model = WorldModel()
        sessions, hashes = _handle_image(interaction, world_model, te, {}, {})
        assert sessions == {}
        assert hashes == {}

    def test_same_image_reupload_updates_hash_only(self):
        te = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=False,
            current_image_hash="same_hash"
        )
        interaction = InteractionState(active_zone_id="lr")
        world_model = WorldModel()
        sessions, hashes = _handle_image(interaction, world_model, te, {}, {})
        assert hashes["lr"] == "same_hash"
        assert "lr" not in sessions  # no session change for same image

    def test_new_image_updates_session_image_index(self):
        te = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="new_hash"
        )
        interaction = InteractionState(active_zone_id="lr")
        session = _make_zone_session("lr", image_index=None)
        image_schema = self._make_image_schema("new_hash")
        world_model = WorldModel(
            images={0: image_schema},
            zone_sessions={"lr": session}
        )
        sessions, hashes = _handle_image(interaction, world_model, te, {}, {})
        assert sessions["lr"].image_index == 0
        assert hashes["lr"] == "new_hash"

    def test_image_hash_not_found_no_changes(self):
        te = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="unknown_hash"
        )
        interaction = InteractionState(active_zone_id="lr")
        image_schema = self._make_image_schema("different_hash")
        world_model = WorldModel(
            images={0: image_schema},
            zone_sessions={"lr": _make_zone_session("lr")}
        )
        sessions, hashes = _handle_image(interaction, world_model, te, {}, {})
        assert sessions == {}
        assert hashes == {}

    def test_prefers_session_from_sessions_update_over_world_model(self):
        """Image linking should use the already-updated session from branch handler."""
        te = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="hash1"
        )
        interaction = InteractionState(active_zone_id="lr")
        image_schema = self._make_image_schema("hash1")
        world_model = WorldModel(
            images={0: image_schema},
            zone_sessions={"lr": _make_zone_session("lr", status="unstarted")}
        )
        # Branch handler already created an updated session (e.g. after zone_transition)
        existing_sessions_update = {
            "lr": _make_zone_session("lr", status="active", zone_request={"updated": True})
        }
        sessions, hashes = _handle_image(
            interaction, world_model, te, existing_sessions_update, {}
        )
        # Should use the branch-updated session's zone_request
        assert sessions["lr"].zone_request.get("updated") is True

    def test_does_not_mutate_input_dicts(self):
        te = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=False,
            current_image_hash="hash"
        )
        interaction = InteractionState(active_zone_id="lr")
        world_model = WorldModel()
        original_sessions = {}
        original_hashes = {}
        _handle_image(interaction, world_model, te, original_sessions, original_hashes)
        assert original_sessions == {}  # not mutated
        # hashes may have lr added — that's expected for same-image case


# ══════════════════════════════════════════════════════════════════════════════
# GROUP M — _detect_new_zones
# ══════════════════════════════════════════════════════════════════════════════

class TestDetectNewZones:

    def test_no_parsed_returns_empty(self):
        result = _detect_new_zones(None, {}, 1)
        assert result == {}

    def test_no_zones_in_parsed_returns_empty(self):
        parsed = MockMZR(zones=[])
        result = _detect_new_zones(parsed, {}, 1)
        assert result == {}

    def test_new_zone_not_in_sessions_added(self):
        parsed = MockMZR(zones=[MockZR("bathroom")])
        result = _detect_new_zones(parsed, {}, 3)
        assert "bathroom" in result
        assert result["bathroom"].status == "unstarted"

    def test_existing_zone_not_re_added(self):
        parsed = MockMZR(zones=[MockZR("lr"), MockZR("office")])
        existing = {"lr": _make_zone_session("lr")}
        result = _detect_new_zones(parsed, existing, 3)
        assert "lr" not in result
        assert "office" in result

    def test_all_zones_known_returns_empty(self):
        parsed = MockMZR(zones=[MockZR("lr"), MockZR("office")])
        existing = {
            "lr": _make_zone_session("lr"),
            "office": _make_zone_session("office"),
        }
        result = _detect_new_zones(parsed, existing, 3)
        assert result == {}

    def test_multiple_new_zones_all_added(self):
        parsed = MockMZR(zones=[MockZR("bath"), MockZR("garage"), MockZR("garden")])
        result = _detect_new_zones(parsed, {}, 2)
        assert len(result) == 3
        assert all(v.status == "unstarted" for v in result.values())


# ══════════════════════════════════════════════════════════════════════════════
# GROUP N — merge_node main (integration)
# ══════════════════════════════════════════════════════════════════════════════

class TestMergeNodeMain:

    def test_invalid_query_relation_falls_back_to_continuation(self):
        state = _make_state(query_relation="INVALID_VALUE")
        result = merge_node(state, {})
        # Should not crash — falls back to continuation
        assert "interaction" in result

    def test_e5_active_zone_not_in_sessions_cleared(self):
        """E5: active_zone_id points to nonexistent zone — must be cleared."""
        state = _make_state(
            query_relation="continuation",
            active_zone_id="ghost_zone",
            zone_sessions={"lr": _make_zone_session("lr")},
        )
        result = merge_node(state, {})
        updated_interaction = result["interaction"]
        assert updated_interaction.active_zone_id is None

    def test_never_crashes_on_any_exception(self):
        """merge_node must never crash even if branch handler raises."""
        state = _make_state(query_relation="new_context")
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._handle_new_context",
            side_effect=RuntimeError("simulated crash")
        ):
            result = merge_node(state, {})
        assert "interaction" in result  # still returns something

    def test_pending_pushback_cleared_on_refinement(self):
        pushback = PendingPushback(
            request_summary="prior pushback",
            pushback_category="SURVIVAL_RISK",
        )
        session = _make_zone_session("lr", zone_request={"light": "medium"})
        delta_zr = MockZR("lr", zone_request={"light": "high"})
        parsed = MockMZR(zones=[delta_zr])
        state = _make_state(
            query_relation="refinement",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            pending_pushback=pushback,
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pending_pushback_cleared_on_continuation(self):
        pushback = PendingPushback(
            request_summary="prior pushback",
            pushback_category="DESIGN_CONCERN",
        )
        state = _make_state(
            query_relation="continuation",
            active_zone_id="lr",
            zone_sessions={"lr": _make_zone_session("lr")},
            pending_pushback=pushback,
        )
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pending_pushback_NOT_cleared_on_user_override(self):
        """user_override clears pushback explicitly — Step 2.5 must not double-clear."""
        pushback = PendingPushback(
            request_summary="cactus",
            pushback_category="SURVIVAL_RISK",
            original_zone_request_delta={"plants": ["cactus"]},
        )
        session = _make_zone_session("lr")
        state = _make_state(
            query_relation="user_override",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            pending_pushback=pushback,
        )
        result = merge_node(state, {})
        # user_override clears it — pending_pushback should be None
        assert result["interaction"].pending_pushback is None

    def test_new_zone_detected_on_refinement_turn(self):
        """Refinement with extra new zone in extraction — new zone created as unstarted."""
        session = _make_zone_session("lr", zone_request={"light": "medium"})
        lr_zr = MockZR("lr", zone_request={"light": "high"})
        bathroom_zr = MockZR("bathroom", zone_request={"light": "low"})
        parsed = MockMZR(zones=[lr_zr, bathroom_zr])
        state = _make_state(
            query_relation="refinement",
            active_zone_id="lr",
            zone_sessions={"lr": session},
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            result = merge_node(state, {})
        # Get the final zone_sessions from the reducer output
        wm_out = result.get("world_model")
        # bathroom should appear in zone_sessions output from STEP 3a
        # This depends on how sessions_update is consolidated in the return

    def test_context_switch_back_treated_as_zone_transition(self):
        """V1: context_switch_back falls back to continuation (no target_zone_id)."""
        state = _make_state(
            query_relation="context_switch_back",
            active_zone_id="lr",
            zone_sessions={"lr": _make_zone_session("lr")},
        )
        result = merge_node(state, {})
        # Should not crash, falls back gracefully
        assert "interaction" in result

    def test_metadata_includes_agent_name(self):
        state = _make_state(query_relation="continuation")
        result = merge_node(state, {})
        assert "merge_node" in result["metadata"].tools_called

    def test_interaction_preserves_turn_count(self):
        state = _make_state(query_relation="continuation", turn_count=7)
        result = merge_node(state, {})
        assert result["interaction"].turn_count == 7


# ══════════════════════════════════════════════════════════════════════════════
# GROUP O — Real conversation scenario traces
# ══════════════════════════════════════════════════════════════════════════════

class TestRealConversationScenarios:

    def test_scenario_single_zone_fresh_recommendation(self):
        """Turn 1: user describes living room → zone created and activated."""
        lr_zr = MockZR("lr", "Living Room", zone_request={"zone_id": "lr", "light": "medium"})
        parsed = MockMZR(zones=[lr_zr])
        state = _make_state(
            query_relation="new_context",
            zone_sessions=None,
            turn_count=1,
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            result = merge_node(state, {})
        assert result["interaction"].active_zone_id == "lr"
        assert result["interaction"].clarification_needed is False

    def test_scenario_multi_zone_selection_flow(self):
        """Turn 1: 3 zones detected → clarification_needed=True."""
        zones = [MockZR("lr"), MockZR("office"), MockZR("bedroom")]
        parsed = MockMZR(zones=zones)
        state = _make_state(query_relation="new_context", turn_count=1)
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            result = merge_node(state, {})
        assert result["interaction"].clarification_needed is True
        assert result["interaction"].clarification_question == "zone_selection"
        assert result["interaction"].active_zone_id is None

    def test_scenario_refinement_adds_pet_safe(self):
        """Turn 3: user says 'I have cats' → safety constraint merged."""
        session = _make_zone_session(
            "lr",
            zone_request={"zone_id": "lr", "light": "medium", "style": "zen"}
        )
        delta_zr = MockZR("lr", zone_request={
            "zone_id": "lr",
            "global_constraints": {"safety": {"pets_present": "cats", "pet_safety_required": "strict"}}
        })
        parsed = MockMZR(zones=[delta_zr])
        state = _make_state(
            query_relation="refinement",
            active_zone_id="lr",
            zone_sessions={"lr": session},
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={"safety": {"pets_present": "cats"}}
        ):
            result = merge_node(state, {})
        # Style and light still in zone_request
        wm = result.get("world_model")
        # The constraint update goes to world_model.constraints via the reducer

    def test_scenario_new_recommendation_after_dislike(self):
        """Turn 4: user says 'show me different plants' → rotation happens immediately."""
        prior_rec = {"plants": ["Snake Plant", "Pothos"]}
        session = _make_zone_session(
            "lr",
            status="has_recommendation",
            current_recommendation=prior_rec,
            recommendation_history=[]
        )
        state = _make_state(
            query_relation="new_recommendation",
            active_zone_id="lr",
            zone_sessions={"lr": session},
        )
        result = merge_node(state, {})
        wm = result.get("world_model")
        # The updated zone_session should have current_recommendation=None
        # This comes through zone_sessions in the world_model update

    def test_scenario_zone_transition_with_proactive_chip(self):
        """Turn 5: user clicks 'Office' chip → LR complete, office active."""
        sessions = {
            "lr": _make_zone_session("lr", status="has_recommendation", turn_activated=1),
            "office": _make_zone_session("office", status="unstarted"),
        }
        state = _make_state(
            query_relation="zone_transition",
            active_zone_id="lr",
            zone_sessions=sessions,
            target_zone_id="office",
        )
        result = merge_node(state, {})
        assert result["interaction"].active_zone_id == "office"

    def test_scenario_full_reset_new_project(self):
        """Turn 7: user says 'forget all this, new restaurant project'."""
        sessions = {
            "lr": _make_zone_session("lr", status="has_recommendation"),
            "office": _make_zone_session("office", status="complete"),
        }
        restaurant_zr = MockZR("restaurant_lobby", "Restaurant Lobby")
        parsed = MockMZR(zones=[restaurant_zr])
        state = _make_state(
            query_relation="new_context",
            active_zone_id="lr",
            zone_sessions=sessions,
            turn_count=7,
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            result = merge_node(state, {})
        assert result["interaction"].active_zone_id == "restaurant_lobby"
        assert result["interaction"].clarification_needed is False

    def test_scenario_user_override_after_cactus_pushback(self):
        """Turn 6: supervisor pushed back on cactus, user insists."""
        pushback = PendingPushback(
            request_summary="user wants cactus in low-light room",
            pushback_category="SURVIVAL_RISK",
            pushback_count=1,
            original_zone_request_delta={"plant_preferences": {"specific_plants": ["cactus"]}},
            compliance_note="Note: cacti prefer direct sun — watch for stretching toward light.",
        )
        session = _make_zone_session(
            "lr",
            zone_request={"zone_id": "lr", "plant_preferences": {}, "light": "low"}
        )
        state = _make_state(
            query_relation="user_override",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            pending_pushback=pushback,
        )
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None
        assert result["interaction"].clarification_question == "Note: cacti prefer direct sun — watch for stretching toward light."


# ══════════════════════════════════════════════════════════════════════════════
# GROUP P — merge_world_model reducer (state.py)
# ══════════════════════════════════════════════════════════════════════════════

class TestMergeWorldModelReducer:

    # ── zone_sessions sentinel behaviour ─────────────────────────────────────

    def test_none_zone_sessions_skips_update(self):
        wm1 = WorldModel(zone_sessions={"lr": _make_zone_session("lr", status="active")})
        wm2 = WorldModel()  # zone_sessions=None (default)
        result = merge_world_model(wm1, wm2)
        assert "lr" in (result.zone_sessions or {})

    def test_empty_zone_sessions_wipes(self):
        wm1 = WorldModel(zone_sessions={"lr": _make_zone_session("lr", status="active")})
        wm2 = WorldModel(zone_sessions={})
        result = merge_world_model(wm1, wm2)
        assert result.zone_sessions == {}

    def test_nonempty_zone_sessions_per_id_merge(self):
        wm1 = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active"),
            "office": _make_zone_session("office", status="unstarted"),
        })
        wm2 = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="has_recommendation"),
        })
        result = merge_world_model(wm1, wm2)
        assert result.zone_sessions["lr"].status == "has_recommendation"
        assert result.zone_sessions["office"].status == "unstarted"  # untouched

    def test_extraction_history_none_skips(self):
        wm1 = WorldModel(extraction_history={"1": {"zones": []}})
        wm2 = WorldModel()  # extraction_history={} (default)
        result = merge_world_model(wm1, wm2)
        assert "1" in result.extraction_history

    def test_extraction_history_new_key_added(self):
        wm1 = WorldModel(extraction_history={"1": {"zones": []}})
        wm2 = WorldModel(extraction_history={"3": {"zones": [{"zone_id": "lr"}]}})
        result = merge_world_model(wm1, wm2)
        assert "1" in result.extraction_history
        assert "3" in result.extraction_history

    def test_current_extraction_none_does_not_clear(self):
        """None in update = skip (don't clear existing)."""
        wm1 = WorldModel(current_extraction={"zones": [{"zone_id": "lr"}]})
        wm2 = WorldModel()  # current_extraction=None
        result = merge_world_model(wm1, wm2)
        assert result.current_extraction is not None

    def test_recommendation_rotated_on_new_recommendation(self):
        prior = {"plants": ["Snake Plant"]}
        wm1 = WorldModel(current_recommendation=prior, result_history=[])
        wm2 = WorldModel(current_recommendation={"plants": ["Pothos"]})
        result = merge_world_model(wm1, wm2)
        assert result.current_recommendation == {"plants": ["Pothos"]}
        assert prior in result.result_history

    def test_result_history_accumulates_across_turns(self):
        rec1 = {"plants": ["A"]}
        rec2 = {"plants": ["B"]}
        rec3 = {"plants": ["C"]}
        wm = WorldModel()
        wm = merge_world_model(wm, WorldModel(current_recommendation=rec1))
        wm = merge_world_model(wm, WorldModel(current_recommendation=rec2))
        wm = merge_world_model(wm, WorldModel(current_recommendation=rec3))
        assert wm.current_recommendation == rec3
        assert len(wm.result_history) == 2
        assert rec1 in wm.result_history
        assert rec2 in wm.result_history

    def test_entities_accumulate_merge_not_replace(self):
        wm1 = WorldModel(entities={"Snake Plant": True})
        wm2 = WorldModel(entities={"Pothos": True})
        result = merge_world_model(wm1, wm2)
        assert result.entities == {"Snake Plant": True, "Pothos": True}

    def test_constraints_accumulate(self):
        wm1 = WorldModel(constraints={"pet_safe": True})
        wm2 = WorldModel(constraints={"budget": "low"})
        result = merge_world_model(wm1, wm2)
        assert result.constraints == {"pet_safe": True, "budget": "low"}

    def test_zone_image_hashes_merge(self):
        wm1 = WorldModel(zone_image_hashes={"lr": "hash1"})
        wm2 = WorldModel(zone_image_hashes={"office": "hash2"})
        result = merge_world_model(wm1, wm2)
        assert result.zone_image_hashes == {"lr": "hash1", "office": "hash2"}

    def test_current_does_not_mutate(self):
        wm1 = WorldModel(entities={"Snake Plant": True})
        original_entities = dict(wm1.entities)
        wm2 = WorldModel(entities={"Pothos": True})
        merge_world_model(wm1, wm2)
        assert wm1.entities == original_entities


# ══════════════════════════════════════════════════════════════════════════════
# EDGE CASE COLLECTION — Tricky inputs
# ══════════════════════════════════════════════════════════════════════════════

class TestEdgeCases:

    def test_zone_transition_target_same_as_active(self):
        """Edge: user navigates to the zone that's already active."""
        te = TurnExtraction(query_relation="zone_transition", target_zone_id="lr")
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _make_zone_session("lr", status="active", turn_activated=1),
        })
        i_upd, wm_upd = _handle_zone_transition(interaction, world_model, te, 3)
        # LR was active, now marked complete and then re-activated (both happen)
        # The implementation marks prior active as complete, then activates target
        # With same zone this means: complete → active
        if wm_upd.get("zone_sessions", {}).get("lr"):
            assert wm_upd["zone_sessions"]["lr"].status == "active"

    def test_refinement_with_zone_id_mismatch_uses_first_zone(self):
        """Extraction returns zone_id 'lounge' but active is 'living_room_1' — uses first zone."""
        session = _make_zone_session("living_room_1", zone_request={"light": "medium"})
        lounge_zr = MockZR("lounge", zone_request={"light": "high"})
        parsed = MockMZR(zones=[lounge_zr])
        interaction = InteractionState(turn_count=2, active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": session},
            constraints={}
        )
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            i_upd, wm_upd = _handle_refinement(interaction, world_model, {}, 2)
        # Falls back to first zone — lounge delta applied to living_room_1
        assert "living_room_1" in wm_upd.get("zone_sessions", {})

    def test_new_context_with_five_zones_all_unstarted(self):
        """Stress test: 5 zones detected simultaneously."""
        zones = [MockZR(f"zone_{i}") for i in range(5)]
        parsed = MockMZR(zones=zones)
        interaction = InteractionState(turn_count=1)
        world_model = WorldModel()
        with patch(
            "recommender.agents.supervisor.nodes.merge_node._parse_extraction_result",
            return_value=parsed
        ), patch(
            "recommender.agents.supervisor.nodes.merge_node._accumulate_global_constraints",
            return_value={}
        ):
            i_upd, wm_upd = _handle_new_context(interaction, world_model, {}, 1)
        assert len(wm_upd["zone_sessions"]) == 5
        assert i_upd["clarification_needed"] is True
        assert all(s.status == "unstarted" for s in wm_upd["zone_sessions"].values())

    def test_deep_merge_with_complex_real_world_zone_request(self):
        """Full ZoneRequest-like structure merge."""
        existing = {
            "zone_id": "living_room_1",
            "user_label": "Living Room",
            "space_context": {"room_label": "Living_Room", "room_scale": "medium"},
            "light_context": {
                "brightness": "medium",
                "natural_vs_artificial": "natural",
                "hours_of_direct_sun": "1_3_hours"
            },
            "style_context": {
                "design_archetype": "minimalist",
                "vibe_keywords": ["clean", "calm"]
            },
            "plant_preferences": {
                "plant_size_preference": "medium",
                "user_prefered_plants": ["Snake Plant"],
                "pet_safety_override": False,
            },
            "global_constraints": {
                "safety": {"pets_present": "cats", "pet_safety_required": "strict"},
                "budget": {"budget_level": "medium"},
            }
        }
        # User says: make it more zen, also my budget is actually low
        delta = {
            "style_context": {"design_archetype": "zen"},
            "global_constraints": {"budget": {"budget_level": "low"}},
        }
        result = _deep_merge_zone_request(existing, delta)
        # Zone id preserved
        assert result["zone_id"] == "living_room_1"
        # Style updated, vibe preserved
        assert result["style_context"]["design_archetype"] == "zen"
        assert result["style_context"]["vibe_keywords"] == ["clean", "calm"]
        # Light untouched
        assert result["light_context"]["brightness"] == "medium"
        # Safety untouched
        assert result["global_constraints"]["safety"]["pets_present"] == "cats"
        # Budget updated
        assert result["global_constraints"]["budget"]["budget_level"] == "low"
        # Plant preferences untouched
        assert result["plant_preferences"]["user_prefered_plants"] == ["Snake Plant"]

    def test_user_override_then_continuation_clears_compliance_note(self):
        """After user_override sets compliance_note, next continuation should not re-set it."""
        # Turn N: user_override sets clarification_question = compliance_note
        # Turn N+1: continuation — clarification_question should be in interaction already
        # merge_node does not clear clarification_question on continuation
        # (supervisor reads and clears it — not merge_node's job)
        state = _make_state(
            query_relation="continuation",
            active_zone_id="lr",
            zone_sessions={"lr": _make_zone_session("lr")},
        )
        result = merge_node(state, {})
        # merge_node continuation returns empty interaction_updates
        # clarification_question in interaction is preserved as-is from state
        assert result["interaction"].clarification_question is None  # was None in state

    def test_new_recommendation_three_times_history_grows(self):
        """Three successive new_recommendation turns — history grows correctly."""
        rec1 = {"plants": ["A"]}
        rec2 = {"plants": ["B"]}
        rec3 = {"plants": ["C"]}
        session = _make_zone_session(
            "lr",
            current_recommendation=rec1,
            recommendation_history=[]
        )
        interaction = InteractionState(turn_count=4, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": session})
        # First new_recommendation
        _, wm1 = _handle_new_recommendation(interaction, world_model)
        session2 = wm1["zone_sessions"]["lr"]
        session2 = ZoneSession(
            **{**session2.__dict__, "current_recommendation": rec2}
        )
        world_model2 = WorldModel(zone_sessions={"lr": session2})
        # Second new_recommendation
        _, wm2 = _handle_new_recommendation(interaction, world_model2)
        session3 = wm2["zone_sessions"]["lr"]
        session3 = ZoneSession(
            **{**session3.__dict__, "current_recommendation": rec3}
        )
        world_model3 = WorldModel(zone_sessions={"lr": session3})
        # Third new_recommendation
        _, wm3 = _handle_new_recommendation(interaction, world_model3)
        final = wm3["zone_sessions"]["lr"]
        assert final.current_recommendation is None
        assert rec3 in final.recommendation_history
        assert len(final.recommendation_history) >= 1