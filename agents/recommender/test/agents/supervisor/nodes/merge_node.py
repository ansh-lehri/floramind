"""
test_merge_node_extensive.py
============================
Extensive tests for merge_node.py and its helpers.
Written against the exact current state.py and merge_node.py.

Key facts about the current state.py that tests rely on:
  - WorldModel.zone_sessions: Optional[dict[str, ZoneSession]] = None
      None   = skip (node didn't touch this field)
      {}     = intentional wipe (new_context full reset)
      {...}  = per-id merge
  - TurnExtraction.active_zone_image_changed: Optional[bool] = None
      None  = no active zone
      False = same image re-uploaded
      True  = new/different image
  - image_hash_changed field is REMOVED
  - ExecutionMetadata has errors_log: list[dict], NOT last_error: str

Structure:
  GROUP A — _deep_merge_zone_request           (22 tests)
  GROUP B — _parse_extraction_result           ( 5 tests)
  GROUP C — _create_zone_session               ( 8 tests)
  GROUP D — _sync_interaction_helpers          ( 8 tests)
  GROUP E — _accumulate_global_constraints     ( 6 tests)
  GROUP F — _handle_new_context                (11 tests)
  GROUP G — _handle_zone_transition            (13 tests)
  GROUP H — _handle_new_recommendation         ( 7 tests)
  GROUP I — _handle_refinement                 ( 8 tests)
  GROUP J — _handle_user_override              ( 8 tests)
  GROUP K — _handle_continuation               ( 2 tests)
  GROUP L — _handle_image                      ( 7 tests)
  GROUP M — _detect_new_zones                  ( 6 tests)
  GROUP N — merge_node main integration        (12 tests)
  GROUP O — Real conversation scenario traces  ( 9 tests)
  GROUP P — merge_world_model reducer          (13 tests)
"""

import pytest
from unittest.mock import MagicMock, patch
from langchain_core.messages import HumanMessage

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SessionContext,
    TurnExtraction,
    WorldModel,
    ZoneSession,
    merge_world_model,
)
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

MN = "recommender.agents.supervisor.nodes.merge_node"


# ══════════════════════════════════════════════════════════════════════════════
# Shared helpers
# ══════════════════════════════════════════════════════════════════════════════

def _zs(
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


def _state(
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
    """
    Build a minimal SupervisorState dict for testing.

    zone_sessions=None → WorldModel() with no zone_sessions kwarg (field stays None).
    zone_sessions={}   → WorldModel(zone_sessions={}) — intentional wipe.
    zone_sessions={..} → normal per-id merge.
    """
    te_kwargs: dict = dict(
        raw_result=raw_result,
        query_relation=query_relation,
        target_zone_id=target_zone_id,
        new_image_detected=new_image_detected,
        current_image_hash=current_image_hash,
    )
    if active_zone_image_changed is not None:
        te_kwargs["active_zone_image_changed"] = active_zone_image_changed

    wm_kwargs: dict = dict(
        constraints=constraints or {},
        extraction_history=extraction_history or {},
    )
    if zone_sessions is not None:
        wm_kwargs["zone_sessions"] = zone_sessions
    if current_extraction is not None:
        wm_kwargs["current_extraction"] = current_extraction
    if images is not None:
        wm_kwargs["images"] = images

    return {
        "messages": [HumanMessage(content="test message")],
        "session": SessionContext(),
        "interaction": InteractionState(
            turn_count=turn_count,
            active_zone_id=active_zone_id,
            pending_pushback=pending_pushback,
            clarification_needed=False,
        ),
        "turn_extraction": TurnExtraction(**te_kwargs),
        "world_model": WorldModel(**wm_kwargs),
        "metadata": ExecutionMetadata(),
        "last_tool_agent_error": None,
    }


def _pb(delta=None, compliance_note=None, category="SURVIVAL_RISK", count=1):
    # return PendingPushback(
    #     request_summary="user wants cactus in low-light room",
    #     pushback_category=category,
    #     pushback_count=count,
    #     original_zone_request_delta=delta or {"plant_preferences": {"plants": ["cactus"]}},
    #     compliance_note=compliance_note,
    # )

    return PendingPushback(
        request_summary="user wants cactus in low-light room",
        pushback_category=category,
        pushback_count=count,
        original_zone_request_delta=delta if delta is not None else {"plant_preferences": {"plants": ["cactus"]}},
        compliance_note=compliance_note,
    )


class MockZR:
    def __init__(self, zone_id, user_label="", linked_image_index=None, zone_request=None):
        self.zone_id = zone_id
        self.user_label = user_label or zone_id.replace("_", " ").title()
        self.linked_image_index = linked_image_index
        self._zr = zone_request or {"zone_id": zone_id, "light": "medium"}

    def model_dump(self, mode="json"):
        return dict(self._zr)


class MockGC:
    def __init__(self, data: dict):
        self._data = data

    def model_dump(self, mode="json"):
        return dict(self._data)


class MockMZR:
    def __init__(self, zones=None, global_constraints=None):
        self.zones = zones or []
        self.global_constraints = global_constraints

    @classmethod
    def model_validate(cls, data):
        if data is None:
            raise ValueError("None is not valid")
        return cls()


def _img_schema(hash_val: str):
    s = MagicMock()
    s.original_image.image_hash = hash_val
    return s


# ══════════════════════════════════════════════════════════════════════════════
# GROUP A — _deep_merge_zone_request
# ══════════════════════════════════════════════════════════════════════════════

class TestDeepMergeZoneRequest:

    def test_none_in_delta_preserves_existing(self):
        r = _deep_merge_zone_request({"light": "medium"}, {"light": None, "style": "zen"})
        assert r["light"] == "medium"
        assert r["style"] == "zen"

    def test_all_none_delta_is_no_op(self):
        existing = {"a": 1, "b": 2}
        assert _deep_merge_zone_request(existing, {"a": None, "b": None}) == existing

    def test_both_empty_gives_empty(self):
        assert _deep_merge_zone_request({}, {}) == {}

    def test_empty_existing_adopts_delta(self):
        delta = {"light": "high", "style": "zen"}
        assert _deep_merge_zone_request({}, delta) == delta

    def test_scalar_overwrites(self):
        assert _deep_merge_zone_request({"light": "medium"}, {"light": "high"})["light"] == "high"

    def test_false_overwrites_true(self):
        assert _deep_merge_zone_request({"flag": True}, {"flag": False})["flag"] is False

    def test_zero_overwrites_nonzero(self):
        assert _deep_merge_zone_request({"count": 5}, {"count": 0})["count"] == 0

    def test_new_key_added(self):
        r = _deep_merge_zone_request({"a": 1}, {"b": 2})
        assert r["a"] == 1 and r["b"] == 2

    def test_nonempty_list_overwrites(self):
        r = _deep_merge_zone_request({"plants": ["A"]}, {"plants": ["B", "C"]})
        assert r["plants"] == ["B", "C"]

    def test_empty_list_preserves_existing(self):
        r = _deep_merge_zone_request({"plants": ["A", "B"]}, {"plants": []})
        assert r["plants"] == ["A", "B"]

    def test_empty_list_on_missing_key_not_added(self):
        assert "plants" not in _deep_merge_zone_request({}, {"plants": []})

    def test_list_overwrites_scalar(self):
        assert _deep_merge_zone_request({"x": "s"}, {"x": ["a"]})["x"] == ["a"]

    def test_nested_dicts_merge_field_by_field(self):
        r = _deep_merge_zone_request(
            {"safety": {"pets": "cats", "kids": True}},
            {"safety": {"budget": "low"}}
        )
        assert r["safety"]["pets"] == "cats"
        assert r["safety"]["kids"] is True
        assert r["safety"]["budget"] == "low"

    def test_nested_field_overwrite(self):
        r = _deep_merge_zone_request(
            {"safety": {"level": "strict", "pets": "cats"}},
            {"safety": {"level": "relaxed"}}
        )
        assert r["safety"]["level"] == "relaxed"
        assert r["safety"]["pets"] == "cats"

    def test_three_levels_deep(self):
        r = _deep_merge_zone_request(
            {"a": {"b": {"c": "old", "d": "keep"}}},
            {"a": {"b": {"c": "new"}}}
        )
        assert r["a"]["b"]["c"] == "new"
        assert r["a"]["b"]["d"] == "keep"

    def test_nested_dict_overwrites_scalar(self):
        r = _deep_merge_zone_request({"light": "medium"}, {"light": {"level": "high"}})
        assert r["light"] == {"level": "high"}

    def test_nested_none_preserves_sibling(self):
        r = _deep_merge_zone_request(
            {"safety": {"pets": "cats", "budget": "low"}},
            {"safety": {"pets": None, "maintenance": "weekly"}}
        )
        assert r["safety"]["pets"] == "cats"
        assert r["safety"]["budget"] == "low"
        assert r["safety"]["maintenance"] == "weekly"

    def test_does_not_mutate_existing(self):
        existing = {"light": "medium", "style": {"arch": "zen"}}
        snap = {"light": "medium", "style": {"arch": "zen"}}
        _deep_merge_zone_request(existing, {"light": "high"})
        assert existing == snap

    def test_does_not_mutate_delta(self):
        delta = {"light": "high"}
        snap = dict(delta)
        _deep_merge_zone_request({}, delta)
        assert delta == snap

    def test_realistic_refinement_scenario(self):
        existing = {
            "zone_id": "lr_1",
            "light_context": {"brightness": "medium", "direction": "north"},
            "style_context": {"design_archetype": "minimalist"},
            "global_constraints": {"safety": {"pets_present": "cats"}},
        }
        delta = {
            "global_constraints": {
                "maintenance_lifestyle": {"maintenance_level": "beginner"},
                "safety": {"pet_safety_required": "strict"},
            }
        }
        r = _deep_merge_zone_request(existing, delta)
        assert r["light_context"]["brightness"] == "medium"
        assert r["style_context"]["design_archetype"] == "minimalist"
        assert r["global_constraints"]["safety"]["pets_present"] == "cats"
        assert r["global_constraints"]["safety"]["pet_safety_required"] == "strict"
        assert r["global_constraints"]["maintenance_lifestyle"]["maintenance_level"] == "beginner"

    def test_empty_string_is_scalar_overwrites(self):
        r = _deep_merge_zone_request({"label": "lr"}, {"label": ""})
        assert r["label"] == ""


# ══════════════════════════════════════════════════════════════════════════════
# GROUP B — _parse_extraction_result
# ══════════════════════════════════════════════════════════════════════════════

class TestParseExtractionResult:

    def test_none_returns_none(self):
        assert _parse_extraction_result(None) is None

    def test_empty_dict_returns_none(self):
        assert _parse_extraction_result({}) is None

    def test_validation_error_returns_none(self):
        with patch(f"{MN}.MultiZoneExtractionResult") as M:
            M.model_validate.side_effect = ValueError("bad")
            assert _parse_extraction_result({"bad": "data"}) is None

    def test_runtime_error_returns_none(self):
        with patch(f"{MN}.MultiZoneExtractionResult") as M:
            M.model_validate.side_effect = RuntimeError("unexpected")
            assert _parse_extraction_result({"x": 1}) is None

    def test_valid_dict_passes_to_model_validate(self):
        mock_obj = MagicMock()
        with patch(f"{MN}.MultiZoneExtractionResult") as M:
            M.model_validate.return_value = mock_obj
            assert _parse_extraction_result({"zones": []}) is mock_obj


# ══════════════════════════════════════════════════════════════════════════════
# GROUP C — _create_zone_session
# ══════════════════════════════════════════════════════════════════════════════

class TestCreateZoneSession:

    def setup_method(self):
        self.zr = MockZR("lr_1", "Living Room", linked_image_index=0,
                         zone_request={"zone_id": "lr_1", "light": "medium"})

    def test_zone_id_copied(self):
        assert _create_zone_session(self.zr, 1).zone_id == "lr_1"

    def test_user_label_copied(self):
        assert _create_zone_session(self.zr, 1).user_label == "Living Room"

    def test_default_status_unstarted(self):
        assert _create_zone_session(self.zr, 1).status == "unstarted"

    def test_active_sets_turn_activated(self):
        s = _create_zone_session(self.zr, 3, status="active")
        assert s.status == "active" and s.turn_activated == 3

    def test_unstarted_turn_activated_none(self):
        assert _create_zone_session(self.zr, 1).turn_activated is None

    def test_image_index_linked(self):
        assert _create_zone_session(self.zr, 1).image_index == 0

    def test_no_image_index_when_none(self):
        assert _create_zone_session(MockZR("x", linked_image_index=None), 1).image_index is None

    def test_zone_request_stored_as_dict(self):
        s = _create_zone_session(self.zr, 1)
        assert isinstance(s.zone_request, dict) and s.zone_request["zone_id"] == "lr_1"


# ══════════════════════════════════════════════════════════════════════════════
# GROUP D — _sync_interaction_helpers
# ══════════════════════════════════════════════════════════════════════════════

class TestSyncInteractionHelpers:

    def test_active_zone_populates_current_zone(self):
        sessions = {"lr": _zs("lr", zone_request={"zone_id": "lr", "light": "high"})}
        r = _sync_interaction_helpers(sessions, "lr")
        assert r["current_zone"] == {"zone_id": "lr", "light": "high"}

    def test_no_active_zone_current_zone_none(self):
        assert _sync_interaction_helpers({"lr": _zs("lr")}, None)["current_zone"] is None

    def test_active_zone_ids_single(self):
        assert _sync_interaction_helpers({"lr": _zs("lr")}, "lr")["active_zone_ids"] == ["lr"]

    def test_no_active_zone_ids_empty(self):
        assert _sync_interaction_helpers({}, None)["active_zone_ids"] == []

    def test_pending_zones_only_unstarted_with_zone_request(self):
        sessions = {
            "lr": _zs("lr", status="active"),
            "office": _zs("office", status="unstarted"),
            "bedroom": _zs("bedroom", status="complete"),
            "bath": _zs("bath", status="has_recommendation"),
            "hall": _zs("hall", status="dismissed"),
        }
        r = _sync_interaction_helpers(sessions, "lr")
        assert len(r["pending_zones"]) == 1
        assert r["pending_zones"][0]["zone_id"] == "office"

    def test_pending_zones_excludes_none_zone_request(self):
        sessions = {
            "lr": _zs("lr", status="active"),
            "office": ZoneSession(zone_id="office", user_label="Office",
                                  status="unstarted", zone_request=None),
        }
        assert _sync_interaction_helpers(sessions, "lr")["pending_zones"] == []

    def test_all_three_keys_always_returned(self):
        r = _sync_interaction_helpers({}, None)
        assert {"current_zone", "active_zone_ids", "pending_zones"} <= r.keys()

    def test_missing_active_zone_gives_none_current_zone(self):
        r = _sync_interaction_helpers({"lr": _zs("lr")}, "nonexistent")
        assert r["current_zone"] is None


# ══════════════════════════════════════════════════════════════════════════════
# GROUP E — _accumulate_global_constraints
# ══════════════════════════════════════════════════════════════════════════════

class TestAccumulateGlobalConstraints:

    def test_none_parsed_returns_empty(self):
        assert _accumulate_global_constraints(None, {"x": 1}) == {}

    def test_no_global_constraints_returns_empty(self):
        assert _accumulate_global_constraints(MockMZR(global_constraints=None), {}) == {}

    def test_flat_constraint_added_none_filtered(self):
        gc = MockGC({"user_location": "Mumbai", "budget": None})
        r = _accumulate_global_constraints(MockMZR(global_constraints=gc), {})
        assert r["user_location"] == "Mumbai" and "budget" not in r

    def test_nested_merged_not_overwritten(self):
        gc = MockGC({"safety": {"pet_safety_required": "strict"}})
        r = _accumulate_global_constraints(
            MockMZR(global_constraints=gc),
            {"safety": {"pets_present": "cats"}}
        )
        assert r["safety"]["pets_present"] == "cats"
        assert r["safety"]["pet_safety_required"] == "strict"

    def test_new_key_alongside_existing_nested(self):
        gc = MockGC({"budget": "low"})
        r = _accumulate_global_constraints(
            MockMZR(global_constraints=gc),
            {"safety": {"pets_present": "cats"}}
        )
        assert r["budget"] == "low" and r["safety"]["pets_present"] == "cats"

    def test_all_none_produces_empty(self):
        gc = MockGC({"a": None, "b": None})
        assert _accumulate_global_constraints(MockMZR(global_constraints=gc), {}) == {}


# ══════════════════════════════════════════════════════════════════════════════
# GROUP F — _handle_new_context
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleNewContext:

    def _run(self, zones=None, turn=1, existing_sessions=None, constraints=None):
        interaction = InteractionState(
            turn_count=turn,
            active_zone_id="prior" if existing_sessions else None,
        )
        wm_kwargs = dict(constraints=constraints or {})
        if existing_sessions is not None:
            wm_kwargs["zone_sessions"] = existing_sessions
        world_model = WorldModel(**wm_kwargs)
        parsed = MockMZR(zones=zones or [])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            return _handle_new_context(interaction, world_model, {}, turn)

    def test_single_zone_activates(self):
        i, w = self._run(zones=[MockZR("lr", "Living Room")])
        assert i["active_zone_id"] == "lr"
        assert i["clarification_needed"] is False
        assert i["clarification_question"] is None
        assert w["zone_sessions"]["lr"].status == "active"

    def test_single_zone_current_extraction_set(self):
        _, w = self._run(zones=[MockZR("lr")])
        assert w["current_extraction"] is not None

    def test_single_zone_turn_activated_correct(self):
        _, w = self._run(zones=[MockZR("lr")], turn=4)
        assert w["zone_sessions"]["lr"].turn_activated == 4

    def test_multi_zone_triggers_selection(self):
        i, w = self._run(zones=[MockZR("lr"), MockZR("office"), MockZR("bedroom")])
        assert i["active_zone_id"] is None
        assert i["clarification_needed"] is True
        assert i["clarification_question"] == "zone_selection"
        assert len(w["zone_sessions"]) == 3

    def test_multi_zone_all_unstarted(self):
        _, w = self._run(zones=[MockZR("lr"), MockZR("office")])
        assert all(s.status == "unstarted" for s in w["zone_sessions"].values())

    def test_multi_zone_current_extraction_none(self):
        _, w = self._run(zones=[MockZR("lr"), MockZR("office")])
        assert w["current_extraction"] is None

    def test_empty_zones_need_more_info(self):
        i, w = self._run(zones=[])
        assert i["clarification_question"] == "need_more_info"
        assert w["zone_sessions"] == {}
        assert w["current_extraction"] is None

    def test_none_parsed_need_more_info(self):
        interaction = InteractionState(turn_count=1)
        with patch(f"{MN}._parse_extraction_result", return_value=None):
            i, w = _handle_new_context(interaction, WorldModel(), None, 1)
        assert i["clarification_question"] == "need_more_info"
        assert w["zone_sessions"] == {}
        assert "current_extraction" in w and w["current_extraction"] is None

    def test_prior_workspace_saved_to_history(self):
        existing = {"old": _zs("old", status="has_recommendation")}
        _, w = self._run(zones=[MockZR("new")], turn=5, existing_sessions=existing)
        assert "5" in w["extraction_history"]
        assert w["extraction_history"]["5"]["wiped_at_turn"] == 5

    def test_pending_pushback_cleared(self):
        pushback = _pb()
        interaction = InteractionState(turn_count=1, pending_pushback=pushback)
        parsed = MockMZR(zones=[MockZR("lr")])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            i, _ = _handle_new_context(interaction, WorldModel(), {}, 1)
        assert i["pending_pushback"] is None

    def test_five_zones_all_unstarted_selection(self):
        _, w = self._run(zones=[MockZR(f"z{i}") for i in range(5)])
        assert len(w["zone_sessions"]) == 5
        assert all(s.status == "unstarted" for s in w["zone_sessions"].values())


# ══════════════════════════════════════════════════════════════════════════════
# GROUP G — _handle_zone_transition
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleZoneTransition:

    def _te(self, target=None, raw=None):
        te = TurnExtraction(query_relation="zone_transition", target_zone_id=target)
        te.raw_result = raw
        return te

    def test_no_target_returns_empty(self):
        i, w = _handle_zone_transition(InteractionState(), WorldModel(), self._te(None), 1)
        assert i == {} and w == {}

    def test_target_zone_activated(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active", turn_activated=1),
            "office": _zs("office", status="unstarted"),
        })
        _, w = _handle_zone_transition(interaction, world_model, self._te("office"), 2)
        assert w["zone_sessions"]["office"].status == "active"

    def test_prior_active_marked_complete(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active", turn_activated=1),
            "office": _zs("office", status="unstarted"),
        })
        _, w = _handle_zone_transition(interaction, world_model, self._te("office"), 2)
        assert w["zone_sessions"]["lr"].status == "complete"

    def test_active_zone_id_updated(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active"),
            "office": _zs("office", status="unstarted"),
        })
        i, _ = _handle_zone_transition(interaction, world_model, self._te("office"), 2)
        assert i["active_zone_id"] == "office"

    def test_revisit_complete_sets_reactivated(self):
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="complete", turn_activated=1),
            "office": _zs("office", status="active"),
        })
        i, _ = _handle_zone_transition(interaction, world_model, self._te("lr"), 5)
        assert i["clarification_question"] == "zone_reactivated"

    def test_revisit_has_recommendation_sets_reactivated(self):
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="has_recommendation", turn_activated=1),
            "office": _zs("office", status="active"),
        })
        i, _ = _handle_zone_transition(interaction, world_model, self._te("lr"), 5)
        assert i["clarification_question"] == "zone_reactivated"

    def test_revisit_dismissed_sets_reactivated(self):
        interaction = InteractionState(turn_count=4, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="dismissed", turn_activated=1),
            "office": _zs("office", status="active"),
        })
        i, w = _handle_zone_transition(interaction, world_model, self._te("lr"), 4)
        assert w["zone_sessions"]["lr"].status == "active"
        assert i["clarification_question"] == "zone_reactivated"

    def test_fresh_unstarted_no_reactivated(self):
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active"),
            "bedroom": _zs("bedroom", status="unstarted"),
        })
        i, _ = _handle_zone_transition(interaction, world_model, self._te("bedroom"), 3)
        assert i.get("clarification_question") is None

    def test_turn_activated_preserved_on_revisit(self):
        interaction = InteractionState(turn_count=8, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="complete", turn_activated=2),
            "office": _zs("office", status="active"),
        })
        _, w = _handle_zone_transition(interaction, world_model, self._te("lr"), 8)
        assert w["zone_sessions"]["lr"].turn_activated == 2

    def test_revisit_preserves_recommendation(self):
        prior = {"plants": ["Snake Plant"]}
        interaction = InteractionState(turn_count=5, active_zone_id="office")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="complete",
                      current_recommendation=prior,
                      recommendation_history=[{"plants": ["old"]}],
                      turn_activated=1),
            "office": _zs("office", status="active"),
        })
        _, w = _handle_zone_transition(interaction, world_model, self._te("lr"), 5)
        assert w["zone_sessions"]["lr"].current_recommendation == prior
        assert len(w["zone_sessions"]["lr"].recommendation_history) == 1

    def test_brand_new_target_created_from_extraction(self):
        balcony_zr = MockZR("balcony", "Balcony", zone_request={"zone_id": "balcony"})
        te = self._te("balcony", raw={})
        interaction = InteractionState(turn_count=4, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": _zs("lr", status="active")})
        with patch(f"{MN}._parse_extraction_result", return_value=MockMZR(zones=[balcony_zr])):
            _, w = _handle_zone_transition(interaction, world_model, te, 4)
        assert "balcony" in w["zone_sessions"]
        assert w["zone_sessions"]["balcony"].status == "active"

    def test_combined_intent_merges_delta(self):
        delta_zr = MockZR("bedroom", zone_request={"zone_id": "bedroom", "maintenance": "beginner"})
        te = self._te("bedroom", raw={})
        interaction = InteractionState(turn_count=3, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active"),
            "bedroom": _zs("bedroom", status="unstarted",
                           zone_request={"zone_id": "bedroom", "light": "low"}),
        })
        with patch(f"{MN}._parse_extraction_result", return_value=MockMZR(zones=[delta_zr])):
            _, w = _handle_zone_transition(interaction, world_model, te, 3)
        req = w["zone_sessions"]["bedroom"].zone_request
        assert req.get("light") == "low"
        assert req.get("maintenance") == "beginner"

    def test_clarification_needed_false(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active"),
            "office": _zs("office", status="unstarted"),
        })
        i, _ = _handle_zone_transition(interaction, world_model, self._te("office"), 2)
        assert i["clarification_needed"] is False


# ══════════════════════════════════════════════════════════════════════════════
# GROUP H — _handle_new_recommendation
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleNewRecommendation:

    def test_rotates_current_to_history_clears_slot(self):
        prior = {"plants": ["Snake Plant"]}
        session = _zs("lr", status="has_recommendation",
                      current_recommendation=prior, recommendation_history=[])
        _, w = _handle_new_recommendation(
            InteractionState(turn_count=3, active_zone_id="lr"),
            WorldModel(zone_sessions={"lr": session})
        )
        u = w["zone_sessions"]["lr"]
        assert u.current_recommendation is None
        assert u.recommendation_history == [prior]

    def test_appends_to_existing_history(self):
        old, cur = {"p": "old"}, {"p": "current"}
        session = _zs("lr", current_recommendation=cur, recommendation_history=[old])
        _, w = _handle_new_recommendation(
            InteractionState(turn_count=4, active_zone_id="lr"),
            WorldModel(zone_sessions={"lr": session})
        )
        u = w["zone_sessions"]["lr"]
        assert len(u.recommendation_history) == 2
        assert u.recommendation_history[-1] == cur

    def test_no_current_rec_history_stays_empty(self):
        session = _zs("lr", current_recommendation=None)
        _, w = _handle_new_recommendation(
            InteractionState(turn_count=2, active_zone_id="lr"),
            WorldModel(zone_sessions={"lr": session})
        )
        assert w["zone_sessions"]["lr"].recommendation_history == []

    def test_zone_request_unchanged(self):
        original = {"zone_id": "lr", "light": "high", "style": "zen"}
        session = _zs("lr", zone_request=original.copy(), current_recommendation={"p": "A"})
        _, w = _handle_new_recommendation(
            InteractionState(turn_count=3, active_zone_id="lr"),
            WorldModel(zone_sessions={"lr": session})
        )
        assert w["zone_sessions"]["lr"].zone_request == original

    def test_no_active_zone_returns_empty(self):
        i, w = _handle_new_recommendation(InteractionState(active_zone_id=None), WorldModel())
        assert i == {} and w == {}

    def test_active_zone_not_in_sessions_returns_empty(self):
        i, w = _handle_new_recommendation(
            InteractionState(active_zone_id="lr"),
            WorldModel(zone_sessions={})
        )
        assert i == {} and w == {}

    def test_current_recommendation_none_after_rotation(self):
        session = _zs("lr", current_recommendation={"p": "A"})
        _, w = _handle_new_recommendation(
            InteractionState(turn_count=3, active_zone_id="lr"),
            WorldModel(zone_sessions={"lr": session})
        )
        assert w["zone_sessions"]["lr"].current_recommendation is None


# ══════════════════════════════════════════════════════════════════════════════
# GROUP I — _handle_refinement
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleRefinement:

    def _run(self, active_zone_id, sessions, delta_zr):
        interaction = InteractionState(turn_count=2, active_zone_id=active_zone_id)
        world_model = WorldModel(zone_sessions=sessions, constraints={})
        with patch(f"{MN}._parse_extraction_result", return_value=MockMZR(zones=[delta_zr])), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            return _handle_refinement(interaction, world_model, {}, 2)

    def test_delta_merged_into_zone_request(self):
        sessions = {"lr": _zs("lr", zone_request={"light": "medium", "style": "zen"})}
        _, w = self._run("lr", sessions, MockZR("lr", zone_request={"light": "high"}))
        r = w["zone_sessions"]["lr"].zone_request
        assert r["light"] == "high" and r["style"] == "zen"

    def test_current_extraction_updated(self):
        sessions = {"lr": _zs("lr", zone_request={"light": "medium"})}
        _, w = self._run("lr", sessions, MockZR("lr", zone_request={"light": "high"}))
        assert w["current_extraction"]["light"] == "high"

    def test_none_fields_in_delta_not_overwritten(self):
        sessions = {"lr": _zs("lr", zone_request={"light": "medium", "style": "zen"})}
        _, w = self._run("lr", sessions, MockZR("lr", zone_request={"light": None, "pet_safe": True}))
        r = w["zone_sessions"]["lr"].zone_request
        assert r["light"] == "medium" and r["pet_safe"] is True

    def test_other_zones_not_in_update(self):
        sessions = {
            "lr": _zs("lr", zone_request={"light": "medium"}),
            "office": _zs("office"),
        }
        _, w = self._run("lr", sessions, MockZR("lr", zone_request={"light": "high"}))
        assert "office" not in w.get("zone_sessions", {})

    def test_no_active_zone_returns_empty(self):
        i, w = _handle_refinement(InteractionState(active_zone_id=None), WorldModel(), {}, 2)
        assert i == {} and w == {}

    def test_no_extraction_returns_empty(self):
        interaction = InteractionState(turn_count=2, active_zone_id="lr")
        world_model = WorldModel(zone_sessions={"lr": _zs("lr")})
        with patch(f"{MN}._parse_extraction_result", return_value=None):
            i, w = _handle_refinement(interaction, world_model, {}, 2)
        assert i == {} and w == {}

    def test_current_recommendation_not_cleared(self):
        prior = {"plants": ["Snake Plant"]}
        sessions = {"lr": _zs("lr", zone_request={"light": "medium"},
                               current_recommendation=prior)}
        _, w = self._run("lr", sessions, MockZR("lr", zone_request={"light": "high"}))
        assert w["zone_sessions"]["lr"].current_recommendation == prior

    def test_zone_id_mismatch_falls_back_to_first_zone(self):
        session = _zs("living_room_1", zone_request={"light": "medium"})
        interaction = InteractionState(turn_count=2, active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session}, constraints={})
        lounge_zr = MockZR("lounge", zone_request={"light": "high"})
        with patch(f"{MN}._parse_extraction_result", return_value=MockMZR(zones=[lounge_zr])), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            _, w = _handle_refinement(interaction, world_model, {}, 2)
        assert "living_room_1" in w.get("zone_sessions", {})


# ══════════════════════════════════════════════════════════════════════════════
# GROUP J — _handle_user_override
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleUserOverride:

    def test_delta_applied(self):
        pushback = _pb(delta={"plant_preferences": {"plants": ["cactus"]}})
        session = _zs("lr", zone_request={"zone_id": "lr", "plant_preferences": {}})
        _, w = _handle_user_override(
            InteractionState(turn_count=3, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": session}), 3
        )
        assert w["zone_sessions"]["lr"].zone_request["plant_preferences"]["plants"] == ["cactus"]

    def test_pushback_cleared(self):
        pushback = _pb()
        i, _ = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": _zs("lr")}), 2
        )
        assert i["pending_pushback"] is None

    def test_compliance_note_stored(self):
        note = "⚠ Peace Lily is toxic to cats."
        pushback = _pb(compliance_note=note)
        i, _ = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": _zs("lr")}), 2
        )
        assert i["clarification_question"] == note

    def test_design_concern_no_compliance_note(self):
        pushback = _pb(compliance_note=None, category="DESIGN_CONCERN")
        i, _ = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": _zs("lr")}), 2
        )
        assert i["clarification_question"] is None

    def test_no_pushback_returns_empty(self):
        i, w = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=None),
            WorldModel(zone_sessions={"lr": _zs("lr")}), 2
        )
        assert i == {} and w == {}

    def test_empty_delta_preserves_zone_request(self):
        pushback = _pb(delta={})
        original = {"zone_id": "lr", "light": "medium"}
        session = _zs("lr", zone_request=original.copy())
        _, w = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": session}), 2
        )
        assert w["zone_sessions"]["lr"].zone_request == original

    def test_current_extraction_updated(self):
        pushback = _pb(delta={"style": "boho"})
        session = _zs("lr", zone_request={"zone_id": "lr", "style": "zen"})
        _, w = _handle_user_override(
            InteractionState(turn_count=2, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": session}), 2
        )
        assert w["current_extraction"]["style"] == "boho"

    def test_nested_delta_merged_not_replaced(self):
        pushback = _pb(delta={"plant_preferences": {"specific_plants": ["cactus"]}})
        session = _zs("lr", zone_request={
            "zone_id": "lr",
            "plant_preferences": {"plant_size": "medium", "specific_plants": []}
        })
        _, w = _handle_user_override(
            InteractionState(turn_count=3, active_zone_id="lr", pending_pushback=pushback),
            WorldModel(zone_sessions={"lr": session}), 3
        )
        req = w["zone_sessions"]["lr"].zone_request
        assert req["plant_preferences"]["plant_size"] == "medium"
        assert req["plant_preferences"]["specific_plants"] == ["cactus"]


# ══════════════════════════════════════════════════════════════════════════════
# GROUP K — _handle_continuation
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleContinuation:

    def test_returns_empty_dicts(self):
        i, w = _handle_continuation(InteractionState(), WorldModel())
        assert i == {} and w == {}

    def test_zone_sessions_not_in_world_model_update(self):
        sessions = {"lr": _zs("lr", status="has_recommendation")}
        _, w = _handle_continuation(InteractionState(), WorldModel(zone_sessions=sessions))
        assert "zone_sessions" not in w


# ══════════════════════════════════════════════════════════════════════════════
# GROUP L — _handle_image
# ══════════════════════════════════════════════════════════════════════════════

class TestHandleImage:

    def test_no_new_image_unchanged(self):
        te = TurnExtraction(new_image_detected=False)
        s, h = _handle_image(InteractionState(active_zone_id="lr"), WorldModel(), te, {}, {})
        assert s == {} and h == {}

    def test_no_active_zone_unchanged(self):
        te = TurnExtraction(new_image_detected=True, current_image_hash="abc")
        s, h = _handle_image(InteractionState(active_zone_id=None), WorldModel(), te, {}, {})
        assert s == {} and h == {}

    def test_same_image_hash_only(self):
        te = TurnExtraction(
            new_image_detected=True, active_zone_image_changed=False,
            current_image_hash="same_hash"
        )
        s, h = _handle_image(InteractionState(active_zone_id="lr"), WorldModel(), te, {}, {})
        assert h["lr"] == "same_hash" and "lr" not in s

    # def test_new_image_updates_index_and_hash(self):
    #     te = TurnExtraction(
    #         new_image_detected=True, active_zone_image_changed=True,
    #         current_image_hash="new_hash"
    #     )
    #     world_model = WorldModel(
    #         images={0: _img_schema("new_hash")},
    #         zone_sessions={"lr": _zs("lr", image_index=None)}
    #     )
    #     s, h = _handle_image(InteractionState(active_zone_id="lr"), world_model, te, {}, {})
    #     assert s["lr"].image_index == 0 and h["lr"] == "new_hash"


    def test_new_image_updates_index_and_hash(self):
        te = TurnExtraction(
            new_image_detected=True, active_zone_image_changed=True,
            current_image_hash="new_hash"
        )
        world_model = WorldModel(zone_sessions={"lr": _zs("lr", image_index=None)})
        world_model.images = {0: _img_schema("new_hash")}   # set after construction
        s, h = _handle_image(InteractionState(active_zone_id="lr"), world_model, te, {}, {})
        assert s["lr"].image_index == 0 and h["lr"] == "new_hash"

    def test_hash_not_found_unchanged(self):
        te = TurnExtraction(
            new_image_detected=True, active_zone_image_changed=True,
            current_image_hash="unknown"
        )
        world_model = WorldModel(zone_sessions={"lr": _zs("lr")})
        world_model.images = {0: _img_schema("different")}   # set after construction
        s, h = _handle_image(InteractionState(active_zone_id="lr"), world_model, te, {}, {})
        assert s == {} and h == {}

    def test_prefers_branch_updated_session(self):
        te = TurnExtraction(
            new_image_detected=True, active_zone_image_changed=True,
            current_image_hash="h1"
        )
        world_model = WorldModel(zone_sessions={"lr": _zs("lr", status="unstarted")})
        world_model.images = {0: _img_schema("h1")}   # set after construction
        branch = {"lr": _zs("lr", status="active", zone_request={"updated": True})}
        s, _ = _handle_image(InteractionState(active_zone_id="lr"), world_model, te, branch, {})
        assert s["lr"].zone_request.get("updated") is True

    def test_does_not_mutate_sessions_input(self):
        te = TurnExtraction(
            new_image_detected=True, active_zone_image_changed=False,
            current_image_hash="hash"
        )
        original = {}
        _handle_image(InteractionState(active_zone_id="lr"), WorldModel(), te, original, {})
        assert original == {}


# ══════════════════════════════════════════════════════════════════════════════
# GROUP M — _detect_new_zones
# ══════════════════════════════════════════════════════════════════════════════

class TestDetectNewZones:

    def test_none_parsed_empty(self):
        assert _detect_new_zones(None, {}, 1) == {}

    def test_empty_zones_empty(self):
        assert _detect_new_zones(MockMZR(zones=[]), {}, 1) == {}

    def test_new_zone_added_unstarted(self):
        r = _detect_new_zones(MockMZR(zones=[MockZR("bath")]), {}, 3)
        assert "bath" in r and r["bath"].status == "unstarted"

    def test_existing_zone_not_readded(self):
        parsed = MockMZR(zones=[MockZR("lr"), MockZR("office")])
        r = _detect_new_zones(parsed, {"lr": _zs("lr")}, 3)
        assert "lr" not in r and "office" in r

    def test_all_known_empty(self):
        parsed = MockMZR(zones=[MockZR("lr"), MockZR("office")])
        assert _detect_new_zones(parsed, {"lr": _zs("lr"), "office": _zs("office")}, 3) == {}

    def test_multiple_new_zones_all_unstarted(self):
        parsed = MockMZR(zones=[MockZR("a"), MockZR("b"), MockZR("c")])
        r = _detect_new_zones(parsed, {}, 2)
        assert len(r) == 3
        assert all(s.status == "unstarted" for s in r.values())


# ══════════════════════════════════════════════════════════════════════════════
# GROUP N — merge_node main integration
# ══════════════════════════════════════════════════════════════════════════════

class TestMergeNodeMain:

    # def test_invalid_query_relation_falls_back(self):
    #     result = merge_node(_state(query_relation="INVALID"), {})
    #     assert "interaction" in result

    def test_e5_ghost_active_zone_cleared(self):
        result = merge_node(_state(
            query_relation="continuation",
            active_zone_id="ghost",
            zone_sessions={"lr": _zs("lr")},
        ), {})
        assert result["interaction"].active_zone_id is None

    def test_never_crashes_on_branch_exception(self):
        with patch(f"{MN}._handle_new_context", side_effect=RuntimeError("boom")):
            result = merge_node(_state(query_relation="new_context"), {})
        assert "interaction" in result

    def test_pushback_cleared_on_refinement(self):
        pushback = _pb()
        session = _zs("lr", zone_request={"light": "medium"})
        parsed = MockMZR(zones=[MockZR("lr", zone_request={"light": "high"})])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            result = merge_node(_state(
                query_relation="refinement",
                active_zone_id="lr",
                zone_sessions={"lr": session},
                pending_pushback=pushback,
            ), {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_continuation(self):
        result = merge_node(_state(
            query_relation="continuation",
            active_zone_id="lr",
            zone_sessions={"lr": _zs("lr")},
            pending_pushback=_pb(),
        ), {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_zone_transition(self):
        result = merge_node(_state(
            query_relation="zone_transition",
            active_zone_id="lr",
            zone_sessions={
                "lr": _zs("lr", status="active"),
                "office": _zs("office", status="unstarted"),
            },
            pending_pushback=_pb(),
            target_zone_id="office",
        ), {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_new_recommendation(self):
        session = _zs("lr", current_recommendation={"p": "A"})
        result = merge_node(_state(
            query_relation="new_recommendation",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            pending_pushback=_pb(),
        ), {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_user_override(self):
        result = merge_node(_state(
            query_relation="user_override",
            active_zone_id="lr",
            zone_sessions={"lr": _zs("lr")},
            pending_pushback=_pb(delta={"style": "boho"}),
        ), {})
        assert result["interaction"].pending_pushback is None

    def test_metadata_includes_merge_node(self):
        result = merge_node(_state(query_relation="continuation"), {})
        assert "merge_node" in result["metadata"].tools_called

    def test_turn_count_preserved(self):
        result = merge_node(_state(query_relation="continuation", turn_count=7), {})
        assert result["interaction"].turn_count == 7

    def test_interaction_sync_after_zone_transition(self):
        result = merge_node(_state(
            query_relation="zone_transition",
            active_zone_id="lr",
            zone_sessions={
                "lr": _zs("lr", status="active"),
                "office": _zs("office", status="unstarted",
                               zone_request={"zone_id": "office", "light": "low"}),
            },
            target_zone_id="office",
        ), {})
        assert result["interaction"].active_zone_id == "office"
        assert result["interaction"].current_zone is not None
        assert result["interaction"].current_zone.get("zone_id") == "office"

    def test_context_switch_back_falls_back_gracefully(self):
        result = merge_node(_state(
            query_relation="context_switch_back",
            active_zone_id="lr",
            zone_sessions={"lr": _zs("lr")},
        ), {})
        assert "interaction" in result

    def test_world_model_returned(self):
        result = merge_node(_state(query_relation="continuation"), {})
        assert "world_model" in result


# ══════════════════════════════════════════════════════════════════════════════
# GROUP O — Real conversation scenario traces
# ══════════════════════════════════════════════════════════════════════════════

class TestRealConversationScenarios:

    def test_turn1_single_zone_activates(self):
        parsed = MockMZR(zones=[MockZR("lr", "Living Room",
                                       zone_request={"zone_id": "lr", "light": "medium"})])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            result = merge_node(_state(query_relation="new_context", turn_count=1), {})
        assert result["interaction"].active_zone_id == "lr"
        assert result["interaction"].clarification_needed is False

    def test_turn1_multi_zone_triggers_selection(self):
        parsed = MockMZR(zones=[MockZR("lr"), MockZR("office"), MockZR("bedroom")])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            result = merge_node(_state(query_relation="new_context", turn_count=1), {})
        assert result["interaction"].clarification_needed is True
        assert result["interaction"].clarification_question == "zone_selection"
        assert result["interaction"].active_zone_id is None

    def test_turn1_no_zones_need_more_info(self):
        with patch(f"{MN}._parse_extraction_result", return_value=None):
            result = merge_node(_state(query_relation="new_context", turn_count=1), {})
        assert result["interaction"].clarification_question == "need_more_info"

    def test_turn3_refinement_adds_constraint(self):
        session = _zs("lr", zone_request={"zone_id": "lr", "light": "medium"})
        parsed = MockMZR(zones=[
            MockZR("lr", zone_request={"global_constraints": {"safety": {"pets_present": "cats"}}})
        ])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            result = merge_node(_state(
                query_relation="refinement",
                active_zone_id="lr",
                zone_sessions={"lr": session},
                turn_count=3,
            ), {})
        assert result["interaction"].active_zone_id == "lr"

    def test_turn4_new_recommendation(self):
        session = _zs("lr", status="has_recommendation",
                      current_recommendation={"plants": ["Snake Plant", "Pothos"]})
        result = merge_node(_state(
            query_relation="new_recommendation",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            turn_count=4,
        ), {})
        assert result.get("world_model") is not None

    def test_turn5_zone_chip_activates_office(self):
        sessions = {
            "lr": _zs("lr", status="has_recommendation", turn_activated=1),
            "office": _zs("office", status="unstarted"),
        }
        result = merge_node(_state(
            query_relation="zone_transition",
            active_zone_id="lr",
            zone_sessions=sessions,
            target_zone_id="office",
            turn_count=5,
        ), {})
        assert result["interaction"].active_zone_id == "office"

    def test_full_workspace_reset_new_project(self):
        sessions = {
            "lr": _zs("lr", status="has_recommendation"),
            "office": _zs("office", status="complete"),
        }
        parsed = MockMZR(zones=[MockZR("restaurant_lobby", "Restaurant Lobby")])
        with patch(f"{MN}._parse_extraction_result", return_value=parsed), \
             patch(f"{MN}._accumulate_global_constraints", return_value={}):
            result = merge_node(_state(
                query_relation="new_context",
                active_zone_id="lr",
                zone_sessions=sessions,
                turn_count=7,
            ), {})
        assert result["interaction"].active_zone_id == "restaurant_lobby"

    def test_turn8_revisit_completed_zone(self):
        sessions = {
            "lr": _zs("lr", status="complete",
                      current_recommendation={"plants": ["A"]}, turn_activated=1),
            "office": _zs("office", status="has_recommendation", turn_activated=3),
        }
        result = merge_node(_state(
            query_relation="zone_transition",
            active_zone_id="office",
            zone_sessions=sessions,
            target_zone_id="lr",
            turn_count=8,
        ), {})
        assert result["interaction"].active_zone_id == "lr"
        assert result["interaction"].clarification_question == "zone_reactivated"

    def test_user_override_cactus_with_note(self):
        pushback = _pb(
            delta={"plant_preferences": {"specific_plants": ["cactus"]}},
            compliance_note="Note: cacti prefer direct sun — watch for stretching.",
        )
        session = _zs("lr", zone_request={"zone_id": "lr", "light": "low"})
        result = merge_node(_state(
            query_relation="user_override",
            active_zone_id="lr",
            zone_sessions={"lr": session},
            pending_pushback=pushback,
            turn_count=6,
        ), {})
        assert result["interaction"].pending_pushback is None
        assert "cacti prefer direct sun" in result["interaction"].clarification_question


# ══════════════════════════════════════════════════════════════════════════════
# GROUP P — merge_world_model reducer
# ══════════════════════════════════════════════════════════════════════════════

class TestMergeWorldModelReducer:

    # ── zone_sessions three-way sentinel ─────────────────────────────────────

    def test_none_zone_sessions_skips(self):
        """None = node didn't touch zone_sessions → existing preserved."""
        wm1 = WorldModel(zone_sessions={"lr": _zs("lr", status="active")})
        wm2 = WorldModel()   # zone_sessions=None (default)
        result = merge_world_model(wm1, wm2)
        assert "lr" in (result.zone_sessions or {})

    def test_empty_zone_sessions_wipes(self):
        """{}  = intentional full wipe."""
        wm1 = WorldModel(zone_sessions={"lr": _zs("lr", status="active")})
        wm2 = WorldModel(zone_sessions={})
        result = merge_world_model(wm1, wm2)
        assert result.zone_sessions == {}

    def test_nonempty_per_id_merge_untouched_preserved(self):
        wm1 = WorldModel(zone_sessions={
            "lr": _zs("lr", status="active"),
            "office": _zs("office", status="unstarted"),
        })
        wm2 = WorldModel(zone_sessions={"lr": _zs("lr", status="has_recommendation")})
        result = merge_world_model(wm1, wm2)
        assert result.zone_sessions["lr"].status == "has_recommendation"
        assert result.zone_sessions["office"].status == "unstarted"

    def test_new_zone_added_wholesale(self):
        wm1 = WorldModel(zone_sessions={"lr": _zs("lr")})
        wm2 = WorldModel(zone_sessions={"office": _zs("office")})
        result = merge_world_model(wm1, wm2)
        assert "lr" in result.zone_sessions and "office" in result.zone_sessions

    # ── extraction_history ────────────────────────────────────────────────────

    def test_extraction_history_new_key_added(self):
        wm1 = WorldModel(extraction_history={"1": {"zones": []}})
        wm2 = WorldModel(extraction_history={"3": {"zones": [{"zone_id": "lr"}]}})
        result = merge_world_model(wm1, wm2)
        assert "1" in result.extraction_history and "3" in result.extraction_history

    def test_extraction_history_empty_preserves_existing(self):
        wm1 = WorldModel(extraction_history={"1": {"zones": []}})
        result = merge_world_model(wm1, WorldModel(extraction_history={}))
        assert "1" in result.extraction_history

    # ── current_extraction ────────────────────────────────────────────────────

    def test_current_extraction_none_preserves(self):
        wm1 = WorldModel(current_extraction={"zones": [{"zone_id": "lr"}]})
        result = merge_world_model(wm1, WorldModel())  # None
        assert result.current_extraction is not None

    def test_current_extraction_replaced(self):
        wm1 = WorldModel(current_extraction={"zones": [{"zone_id": "lr"}]})
        wm2 = WorldModel(current_extraction={"zones": [{"zone_id": "office"}]})
        result = merge_world_model(wm1, wm2)
        assert result.current_extraction["zones"][0]["zone_id"] == "office"

    # ── recommendations ───────────────────────────────────────────────────────

    def test_recommendation_rotated_to_history(self):
        prior = {"plants": ["Snake Plant"]}
        result = merge_world_model(
            WorldModel(current_recommendation=prior, result_history=[]),
            WorldModel(current_recommendation={"plants": ["Pothos"]})
        )
        assert result.current_recommendation == {"plants": ["Pothos"]}
        assert prior in result.result_history

    def test_result_history_accumulates_three_turns(self):
        r1, r2, r3 = {"p": "A"}, {"p": "B"}, {"p": "C"}
        wm = WorldModel()
        wm = merge_world_model(wm, WorldModel(current_recommendation=r1))
        wm = merge_world_model(wm, WorldModel(current_recommendation=r2))
        wm = merge_world_model(wm, WorldModel(current_recommendation=r3))
        assert wm.current_recommendation == r3
        assert len(wm.result_history) == 2
        assert r1 in wm.result_history and r2 in wm.result_history

    # ── entities / constraints ────────────────────────────────────────────────

    def test_entities_accumulate(self):
        result = merge_world_model(
            WorldModel(entities={"Snake Plant": True}),
            WorldModel(entities={"Pothos": True})
        )
        assert result.entities == {"Snake Plant": True, "Pothos": True}

    def test_constraints_accumulate(self):
        result = merge_world_model(
            WorldModel(constraints={"pet_safe": True}),
            WorldModel(constraints={"budget": "low"})
        )
        assert result.constraints == {"pet_safe": True, "budget": "low"}

    def test_current_does_not_mutate(self):
        wm1 = WorldModel(entities={"Snake Plant": True})
        original = dict(wm1.entities)
        merge_world_model(wm1, WorldModel(entities={"Pothos": True}))
        assert wm1.entities == original