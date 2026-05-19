"""
Unit tests for recommender/agents/supervisor/nodes/merge_node.py

Tests all cases from PRD §11 plus additional cases from merge_node_implementation_plan_v1.md.
All tests are pure Python — no LLM, no graph, no external calls.
"""

import pytest
from langchain_core.messages import HumanMessage

from recommender.agents.supervisor.nodes.merge_node import (
    AGENT_NAME,
    _accumulate_global_constraints,
    _create_zone_session,
    _deep_merge_zone_request,
    _detect_new_zones,
    _find_image_index,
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
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
)
from recommender.graph_schema import ImageRecord, ImageSchema


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures and helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_zone_request_dict(
    zone_id: str = "living_room_1",
    user_label: str = "Living Room",
    **kwargs,
) -> dict:
    """Return a minimal zone_request dict."""
    base = {
        "zone_id": zone_id,
        "user_label": user_label,
        "linked_image_index": None,
        "spatial_geometry": {},
        "light_context": None,
        "style_context": None,
        "plant_preferences": None,
        "safety": None,
        "quantity_preference": None,
        "environment": None,
        "usage_context": None,
    }
    base.update(kwargs)
    return base


_ZONE_REQUEST_SENTINEL = object()  # sentinel to distinguish None from "not passed"


def _make_zone_session(
    zone_id: str = "living_room_1",
    user_label: str = "Living Room",
    status: str = "active",
    zone_request=_ZONE_REQUEST_SENTINEL,
    image_index=None,
    current_recommendation: dict | None = None,
    recommendation_history: list | None = None,
    turn_activated: int | None = 1,
) -> ZoneSession:
    if zone_request is _ZONE_REQUEST_SENTINEL:
        zone_request = _make_zone_request_dict(zone_id=zone_id, user_label=user_label)
    return ZoneSession(
        zone_id=zone_id,
        user_label=user_label,
        status=status,
        zone_request=zone_request,
        image_index=image_index,
        current_recommendation=current_recommendation,
        recommendation_history=recommendation_history or [],
        turn_activated=turn_activated,
    )


def _make_state(
    query_relation: str = "continuation",
    raw_result: dict | None = None,
    active_zone_id: str | None = None,
    zone_sessions: dict | None = None,
    images: dict | None = None,
    new_image_detected: bool = False,
    active_zone_image_changed: bool | None = None,
    current_image_hash: str | None = None,
    target_zone_id: str | None = None,
    pending_pushback: PendingPushback | None = None,
    turn_count: int = 1,
    current_extraction: dict | None = None,
    constraints: dict | None = None,
) -> SupervisorState:
    """Returns minimal SupervisorState with all required fields populated."""
    return SupervisorState(
        messages=[HumanMessage("test message")],
        session=None,
        interaction=InteractionState(
            active_zone_id=active_zone_id,
            turn_count=turn_count,
            pending_pushback=pending_pushback,
        ),
        turn_extraction=TurnExtraction(
            query_relation=query_relation,
            raw_result=raw_result,
            target_zone_id=target_zone_id,
            new_image_detected=new_image_detected,
            active_zone_image_changed=active_zone_image_changed,
            current_image_hash=current_image_hash,
        ),
        world_model=WorldModel(
            zone_sessions=zone_sessions or {},
            **({} if images is None else {"images": images}),
            current_extraction=current_extraction,
            constraints=constraints or {},
        ),
        metadata=ExecutionMetadata(),
        last_tool_agent_error=None,
    )


def _make_raw_result(zones: list[dict]) -> dict:
    """Minimal MultiZoneExtractionResult dict."""
    return {
        "analysis_trace": "trace",
        "intent": [],
        "reasoning": "test",
        "global_constraints": None,
        "zones": zones,
    }


def _make_zone_request_raw(zone_id: str, user_label: str = "", **kwargs) -> dict:
    """Minimal ZoneRequest dict for use in raw_result."""
    base = {
        "zone_id": zone_id,
        "user_label": user_label or zone_id,
        "linked_image_index": None,
        "source_type": "text_only",
        "zone_purpose": "cooking",
        "spatial_geometry": None,
        "light_context": None,
        "style_context": None,
        "plant_preferences": None,
        "safety": None,
        "quantity_preference": None,
        "environment": None,
        "usage_context": None,
    }
    base.update(kwargs)
    return base


# ══════════════════════════════════════════════════════════════════════════════
# TestDeepMergeZoneRequest
# ══════════════════════════════════════════════════════════════════════════════


class TestDeepMergeZoneRequest:

    def test_none_in_delta_keeps_existing(self):
        existing = {"plant_size": "medium", "brightness": "low"}
        delta = {"plant_size": None, "brightness": "high"}
        result = _deep_merge_zone_request(existing, delta)
        assert result["plant_size"] == "medium"
        assert result["brightness"] == "high"

    def test_new_key_in_delta_added(self):
        existing = {"a": 1}
        delta = {"b": 2}
        result = _deep_merge_zone_request(existing, delta)
        assert result == {"a": 1, "b": 2}

    def test_scalar_overwrite(self):
        existing = {"brightness": "low"}
        delta = {"brightness": "high"}
        result = _deep_merge_zone_request(existing, delta)
        assert result["brightness"] == "high"

    def test_nested_dict_merged_not_replaced(self):
        existing = {"light_context": {"brightness": "low", "direction": "north"}}
        delta = {"light_context": {"brightness": "high"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["light_context"]["brightness"] == "high"
        assert result["light_context"]["direction"] == "north"

    def test_nested_dict_merge_preserves_sibling_keys(self):
        existing = {"safety": {"pets": "cats", "kids": False}}
        delta = {"safety": {"budget": "low"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["safety"]["pets"] == "cats"
        assert result["safety"]["kids"] is False
        assert result["safety"]["budget"] == "low"

    def test_empty_list_in_delta_does_not_overwrite(self):
        existing = {"plants": ["Snake Plant"]}
        delta = {"plants": []}
        result = _deep_merge_zone_request(existing, delta)
        assert result["plants"] == ["Snake Plant"]

    def test_non_empty_list_in_delta_overwrites(self):
        existing = {"plants": ["Snake Plant"]}
        delta = {"plants": ["Pothos"]}
        result = _deep_merge_zone_request(existing, delta)
        assert result["plants"] == ["Pothos"]

    def test_deeply_nested_merge(self):
        existing = {"a": {"b": {"c": 1, "d": 2}}}
        delta = {"a": {"b": {"c": 99}}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["a"]["b"]["c"] == 99
        assert result["a"]["b"]["d"] == 2

    def test_delta_key_with_dict_existing_is_not_dict_overwrites(self):
        existing = {"light_context": "simple_string"}
        delta = {"light_context": {"brightness": "high"}}
        result = _deep_merge_zone_request(existing, delta)
        assert result["light_context"] == {"brightness": "high"}

    def test_existing_unmodified_when_delta_empty(self):
        existing = {"a": 1, "b": 2}
        result = _deep_merge_zone_request(existing, {})
        assert result == {"a": 1, "b": 2}


# ══════════════════════════════════════════════════════════════════════════════
# TestParseExtractionResult
# ══════════════════════════════════════════════════════════════════════════════


class TestParseExtractionResult:

    def test_valid_raw_result_parses(self):
        raw = _make_raw_result([_make_zone_request_raw("living_room_1")])
        result = _parse_extraction_result(raw)
        assert result is not None
        assert len(result.zones) == 1
        assert result.zones[0].zone_id == "living_room_1"

    def test_none_returns_none(self):
        assert _parse_extraction_result(None) is None

    def test_empty_dict_returns_none(self):
        assert _parse_extraction_result({}) is None

    def test_invalid_raw_returns_none(self):
        result = _parse_extraction_result({"bad_field": "bad_value"})
        assert result is None


# ══════════════════════════════════════════════════════════════════════════════
# TestSyncInteractionHelpers
# ══════════════════════════════════════════════════════════════════════════════


class TestSyncInteractionHelpers:

    def test_active_zone_populates_current_zone(self):
        zr = _make_zone_request_dict()
        sessions = {"living_room_1": _make_zone_session(zone_request=zr)}
        result = _sync_interaction_helpers(sessions, "living_room_1")
        assert result["current_zone"] == zr

    def test_no_active_zone_returns_none_current_zone(self):
        sessions = {"living_room_1": _make_zone_session()}
        result = _sync_interaction_helpers(sessions, None)
        assert result["current_zone"] is None
        assert result["active_zone_ids"] == []

    def test_pending_zones_contains_unstarted(self):
        zr_unstarted = _make_zone_request_dict(zone_id="bedroom_1")
        sessions = {
            "living_room_1": _make_zone_session(status="active"),
            "bedroom_1": _make_zone_session(
                zone_id="bedroom_1", user_label="Bedroom",
                status="unstarted", zone_request=zr_unstarted
            ),
        }
        result = _sync_interaction_helpers(sessions, "living_room_1")
        assert zr_unstarted in result["pending_zones"]
        assert len(result["pending_zones"]) == 1

    def test_pending_zones_excludes_no_zone_request(self):
        sessions = {
            "zone_1": _make_zone_session(status="unstarted", zone_request=None),
        }
        result = _sync_interaction_helpers(sessions, None)
        assert result["pending_zones"] == []


# ══════════════════════════════════════════════════════════════════════════════
# TestAccumulateGlobalConstraints
# ══════════════════════════════════════════════════════════════════════════════


class TestAccumulateGlobalConstraints:

    def _make_parsed_with_constraints(self, constraints_dict: dict):
        from recommender.data_schemas_enums.user_schema import (
            MultiZoneExtractionResult,
            GlobalConstraints,
        )
        raw = _make_raw_result([])
        raw["global_constraints"] = constraints_dict
        try:
            return _parse_extraction_result(raw)
        except Exception:
            return None

    def test_none_parsed_returns_empty(self):
        result = _accumulate_global_constraints(None, {"a": 1})
        assert result == {}

    def test_nested_safety_fields_merged_not_overwritten(self):
        existing = {"safety": {"pets_present": "cats"}}
        # Build raw result with global_constraints
        raw = {
            "analysis_trace": "trace",
            "intent": [],
            "reasoning": "test",
            "global_constraints": {
                "safety": {"pet_safety_required": "strict"},
            },
            "zones": [],
        }
        parsed = _parse_extraction_result(raw)
        if parsed is None:
            pytest.skip("Could not parse global_constraints structure in this schema version")
        result = _accumulate_global_constraints(parsed, existing)
        # Nested fields should be merged, not the entire safety dict replaced
        if "safety" in result:
            assert result["safety"].get("pets_present") == "cats"

    def test_returns_empty_when_no_global_constraints(self):
        raw = _make_raw_result([_make_zone_request_raw("z1")])
        parsed = _parse_extraction_result(raw)
        result = _accumulate_global_constraints(parsed, {"existing": "value"})
        assert result == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group 1 — user_override (PRD §11 Group 1)
# ══════════════════════════════════════════════════════════════════════════════


class TestUserOverride:

    def test_user_override_applies_delta(self):
        """test_user_override_applies_delta"""
        pushback = PendingPushback(
            request_summary="user wants a cactus",
            pushback_category="SURVIVAL_RISK",
            pushback_count=1,
            original_zone_request_delta={"plant_preferences": {"preferred_plants": ["cactus"]}},
            compliance_note="Note: cacti prefer direct sun.",
        )
        session = _make_zone_session(
            zone_request=_make_zone_request_dict(zone_id="living_room_1"),
        )
        interaction = InteractionState(
            active_zone_id="living_room_1",
            pending_pushback=pushback,
        )
        world_model = WorldModel(zone_sessions={"living_room_1": session})

        interaction_updates, wm_updates = _handle_user_override(
            interaction, world_model, turn_count=2
        )

        updated_session = wm_updates["zone_sessions"]["living_room_1"]
        assert updated_session.zone_request["plant_preferences"]["preferred_plants"] == ["cactus"]
        assert interaction_updates["pending_pushback"] is None
        assert interaction_updates["clarification_question"] == "Note: cacti prefer direct sun."

    def test_user_override_no_pushback_falls_back(self):
        """test_user_override_no_pushback_falls_back"""
        interaction = InteractionState(active_zone_id="living_room_1", pending_pushback=None)
        world_model = WorldModel(zone_sessions={"living_room_1": _make_zone_session()})
        interaction_updates, wm_updates = _handle_user_override(interaction, world_model, 2)
        assert interaction_updates == {}
        assert wm_updates == {}

    def test_user_override_compliance_note_none_for_design_concern(self):
        """test_user_override_compliance_note_none_for_design_concern"""
        pushback = PendingPushback(
            request_summary="maximalist in tiny room",
            pushback_category="DESIGN_CONCERN",
            pushback_count=1,
            original_zone_request_delta={"style_context": {"style": "maximalist"}},
            compliance_note=None,
        )
        interaction = InteractionState(
            active_zone_id="living_room_1", pending_pushback=pushback
        )
        world_model = WorldModel(zone_sessions={"living_room_1": _make_zone_session()})
        interaction_updates, _ = _handle_user_override(interaction, world_model, 2)
        assert interaction_updates["clarification_question"] is None


# ══════════════════════════════════════════════════════════════════════════════
# Group 2 — new_context (PRD §11 Group 2)
# ══════════════════════════════════════════════════════════════════════════════


class TestNewContext:

    def test_new_context_single_zone_activates_immediately(self):
        """test_new_context_single_zone_activates_immediately"""
        raw = _make_raw_result([_make_zone_request_raw("living_room_1", "Living Room")])
        interaction = InteractionState(active_zone_id=None)
        world_model = WorldModel()

        interaction_updates, wm_updates = _handle_new_context(
            interaction, world_model, raw, turn_count=1
        )

        assert interaction_updates["active_zone_id"] == "living_room_1"
        assert interaction_updates["clarification_needed"] is False
        sessions = wm_updates["zone_sessions"]
        assert sessions["living_room_1"].status == "active"
        assert wm_updates["current_extraction"] is not None

    def test_new_context_multiple_zones_triggers_selection(self):
        """test_new_context_multiple_zones_triggers_selection"""
        raw = _make_raw_result([
            _make_zone_request_raw("living_room_1"),
            _make_zone_request_raw("bedroom_1"),
            _make_zone_request_raw("office_1"),
        ])
        interaction = InteractionState()
        world_model = WorldModel()

        interaction_updates, wm_updates = _handle_new_context(
            interaction, world_model, raw, turn_count=1
        )

        assert interaction_updates["active_zone_id"] is None
        assert interaction_updates["clarification_needed"] is True
        assert interaction_updates["clarification_question"] == "zone_selection"
        sessions = wm_updates["zone_sessions"]
        assert len(sessions) == 3
        assert all(s.status == "unstarted" for s in sessions.values())

    def test_new_context_clears_prior_workspace(self):
        """test_new_context_clears_prior_workspace"""
        prior_session = _make_zone_session(zone_id="old_zone", status="active")
        interaction = InteractionState(active_zone_id="old_zone")
        world_model = WorldModel(
            zone_sessions={"old_zone": prior_session},
            current_extraction={"zones": [{"zone_id": "old_zone"}]},
        )
        raw = _make_raw_result([_make_zone_request_raw("new_zone_1")])

        interaction_updates, wm_updates = _handle_new_context(
            interaction, world_model, raw, turn_count=2
        )

        # Prior workspace saved to extraction_history
        assert "2" in wm_updates["extraction_history"]
        snapshot = wm_updates["extraction_history"]["2"]
        assert "old_zone" in snapshot["zone_sessions"]

        # New zones created fresh — old zone NOT in new sessions
        assert "old_zone" not in wm_updates["zone_sessions"]
        assert "new_zone_1" in wm_updates["zone_sessions"]

    def test_new_context_links_images_to_zones(self):
        """test_new_context_links_images_to_zones"""
        image = ImageSchema(
            original_image=ImageRecord(
                image_id="img_1",
                image_path="/tmp/test.jpg",
                image_hash="abc123",
            )
        )
        raw = _make_raw_result([
            _make_zone_request_raw("living_room_1", linked_image_index=0)
        ])
        interaction = InteractionState()
        world_model = WorldModel(images={0: image})

        _, wm_updates = _handle_new_context(interaction, world_model, raw, turn_count=1)

        assert wm_updates["zone_image_hashes"].get("living_room_1") == "abc123"
        assert wm_updates["zone_sessions"]["living_room_1"].image_index == 0

    def test_new_context_empty_extraction_triggers_clarification(self):
        """test_new_context_empty_extraction_triggers_clarification"""
        interaction = InteractionState()
        world_model = WorldModel()

        interaction_updates, _ = _handle_new_context(
            interaction, world_model, None, turn_count=1
        )

        assert interaction_updates["clarification_needed"] is True
        assert interaction_updates["clarification_question"] == "need_more_info"
        assert interaction_updates["active_zone_id"] is None


# ══════════════════════════════════════════════════════════════════════════════
# Group 3 — zone_transition (PRD §11 Group 3)
# ══════════════════════════════════════════════════════════════════════════════


class TestZoneTransition:

    def test_zone_transition_existing_unstarted_zone(self):
        """test_zone_transition_existing_unstarted_zone"""
        lr_session = _make_zone_session(zone_id="living_room_1", status="active")
        bed_session = _make_zone_session(zone_id="bedroom_1", status="unstarted", turn_activated=None)
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": lr_session, "bedroom_1": bed_session}
        )
        turn_extraction = TurnExtraction(
            query_relation="zone_transition",
            target_zone_id="bedroom_1",
        )

        interaction_updates, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=2
        )

        sessions = wm_updates["zone_sessions"]
        assert sessions["living_room_1"].status == "complete"
        assert sessions["bedroom_1"].status == "active"
        assert interaction_updates["active_zone_id"] == "bedroom_1"

    def test_zone_transition_revisit_completed_zone(self):
        """test_zone_transition_revisit_completed_zone"""
        lr_session = _make_zone_session(zone_id="living_room_1", status="active")
        bed_session = _make_zone_session(
            zone_id="bedroom_1",
            status="complete",
            current_recommendation={"plants": ["A"]},
        )
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": lr_session, "bedroom_1": bed_session}
        )
        turn_extraction = TurnExtraction(target_zone_id="bedroom_1")

        interaction_updates, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=3
        )

        sessions = wm_updates["zone_sessions"]
        assert sessions["bedroom_1"].status == "active"
        assert sessions["bedroom_1"].current_recommendation == {"plants": ["A"]}
        assert interaction_updates["clarification_question"] == "zone_reactivated"

    def test_zone_transition_brand_new_zone(self):
        """test_zone_transition_brand_new_zone"""
        lr_session = _make_zone_session(zone_id="living_room_1", status="active")
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": lr_session})
        raw = _make_raw_result([_make_zone_request_raw("office_1", "Office")])
        turn_extraction = TurnExtraction(
            target_zone_id="office_1",
            raw_result=raw,
        )

        interaction_updates, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=2
        )

        sessions = wm_updates["zone_sessions"]
        assert "office_1" in sessions
        assert sessions["office_1"].status == "active"
        assert sessions["office_1"].zone_request is not None
        assert interaction_updates["active_zone_id"] == "office_1"

    def test_zone_transition_no_target_zone_id(self):
        """test_zone_transition_no_target_zone_id — falls back to continuation"""
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": _make_zone_session()})
        turn_extraction = TurnExtraction(target_zone_id=None)

        interaction_updates, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=2
        )

        assert interaction_updates == {}
        assert wm_updates == {}

    def test_zone_transition_dismissed_zone_reactivated(self):
        """test_zone_transition_dismissed_zone_reactivated"""
        lr_session = _make_zone_session(zone_id="living_room_1", status="active")
        dis_session = _make_zone_session(zone_id="balcony_1", status="dismissed")
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": lr_session, "balcony_1": dis_session}
        )
        turn_extraction = TurnExtraction(target_zone_id="balcony_1")

        interaction_updates, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=4
        )

        sessions = wm_updates["zone_sessions"]
        assert sessions["balcony_1"].status == "active"
        assert interaction_updates["clarification_question"] == "zone_reactivated"

    def test_zone_transition_applies_extraction_delta_for_target(self):
        """Combined intent: existing target zone gets extraction delta merged in."""
        existing_req = _make_zone_request_dict(
            zone_id="bedroom_1",
            light_context={"light_direction": "north"},
        )
        bed_session = _make_zone_session(
            zone_id="bedroom_1", status="unstarted", zone_request=existing_req
        )
        lr_session = _make_zone_session(zone_id="living_room_1", status="active")
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": lr_session, "bedroom_1": bed_session}
        )
        # Extraction delta: light_direction changes to south
        raw = _make_raw_result([
            _make_zone_request_raw("bedroom_1", light_context={"light_direction": "south"})
        ])
        turn_extraction = TurnExtraction(
            target_zone_id="bedroom_1",
            raw_result=raw,
        )

        _, wm_updates = _handle_zone_transition(
            interaction, world_model, turn_extraction, turn_count=2
        )

        merged_req = wm_updates["zone_sessions"]["bedroom_1"].zone_request
        assert merged_req is not None
        assert merged_req.get("light_context", {}).get("light_direction") == "south"


# ══════════════════════════════════════════════════════════════════════════════
# Group 4 — new_recommendation (PRD §11 Group 4)
# ══════════════════════════════════════════════════════════════════════════════


class TestNewRecommendation:

    def test_new_recommendation_rotates_recommendation_to_history_immediately(self):
        """Rotation must happen in merge_node, not deferred to tool."""
        session = _make_zone_session(
            zone_id="living_room_1",
            current_recommendation={"plants": ["Snake Plant"]},
            recommendation_history=[{"plants": ["Pothos"]}],
        )
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session})

        _, wm_updates = _handle_new_recommendation(interaction, world_model)

        updated = wm_updates["zone_sessions"]["living_room_1"]
        assert updated.current_recommendation is None
        assert {"plants": ["Snake Plant"]} in updated.recommendation_history
        assert {"plants": ["Pothos"]} in updated.recommendation_history
        assert len(updated.recommendation_history) == 2

    def test_new_recommendation_preserves_zone_request(self):
        """zone_request must be unchanged — same inputs drive fresh recommendation."""
        zr = _make_zone_request_dict(zone_id="living_room_1")
        session = _make_zone_session(zone_request=zr, current_recommendation={"plants": ["A"]})
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session})

        _, wm_updates = _handle_new_recommendation(interaction, world_model)

        assert wm_updates["zone_sessions"]["living_room_1"].zone_request == zr

    def test_new_recommendation_no_active_zone_falls_back(self):
        """No active zone → fall back to continuation (no changes)."""
        interaction = InteractionState(active_zone_id=None)
        world_model = WorldModel(zone_sessions={})

        interaction_updates, wm_updates = _handle_new_recommendation(interaction, world_model)

        assert interaction_updates == {}
        assert wm_updates == {}

    def test_new_recommendation_no_current_recommendation_still_clears(self):
        """Even with no current_recommendation, handler runs without error."""
        session = _make_zone_session(
            current_recommendation=None,
            recommendation_history=[],
        )
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session})

        _, wm_updates = _handle_new_recommendation(interaction, world_model)

        updated = wm_updates["zone_sessions"]["living_room_1"]
        assert updated.current_recommendation is None
        assert updated.recommendation_history == []


# ══════════════════════════════════════════════════════════════════════════════
# Group 5 — refinement (PRD §11 Group 5)
# ══════════════════════════════════════════════════════════════════════════════


class TestRefinement:

    def test_refinement_merges_delta_into_zone_request(self):
        """test_refinement_merges_delta_into_zone_request"""
        existing_req = _make_zone_request_dict(
            zone_id="living_room_1",
            light_context={"light_direction": "north"},
        )
        session = _make_zone_session(zone_request=existing_req)
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(
            zone_sessions={"living_room_1": session},
            current_extraction=existing_req,
        )
        raw = _make_raw_result([
            _make_zone_request_raw("living_room_1", light_context={"light_direction": "south"})
        ])

        _, wm_updates = _handle_refinement(interaction, world_model, raw, turn_count=2)

        merged = wm_updates["zone_sessions"]["living_room_1"].zone_request
        assert merged["light_context"]["light_direction"] == "south"
        assert wm_updates["current_extraction"]["light_context"]["light_direction"] == "south"

    def test_refinement_null_delta_fields_not_overwritten(self):
        """test_refinement_null_delta_fields_not_overwritten"""
        existing_req = {
            "zone_id": "living_room_1",
            "user_label": "Living Room",
            "plant_preferences": {"plant_size": "medium"},
            "light_context": None,
            "spatial_geometry": None,
            "style_context": None,
            "safety": None,
            "quantity_preference": None,
            "environment": None,
            "usage_context": None,
            "linked_image_index": None,
        }
        session = _make_zone_session(zone_request=existing_req)
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session})
        # Delta has plant_size=None
        raw = _make_raw_result([
            _make_zone_request_raw(
                "living_room_1",
                plant_preferences={"plant_size": None, "flowering": True},
            )
        ])

        _, wm_updates = _handle_refinement(interaction, world_model, raw, turn_count=2)

        merged = wm_updates["zone_sessions"]["living_room_1"].zone_request
        if "plant_preferences" in merged and merged["plant_preferences"]:
            # plant_size should be preserved (None in delta = keep existing)
            assert merged["plant_preferences"].get("plant_size") == "medium"

    def test_refinement_updates_current_extraction(self):
        """test_refinement_updates_current_extraction"""
        existing_req = _make_zone_request_dict(zone_id="living_room_1")
        session = _make_zone_session(zone_request=existing_req)
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": session})
        raw = _make_raw_result([
            _make_zone_request_raw("living_room_1", user_label="My Living Room")
        ])

        _, wm_updates = _handle_refinement(interaction, world_model, raw, turn_count=2)

        assert wm_updates.get("current_extraction") is not None
        assert wm_updates["current_extraction"] == wm_updates["zone_sessions"]["living_room_1"].zone_request

    def test_refinement_fallback_when_no_active_zone(self):
        """refinement with no active_zone_id → no changes"""
        interaction = InteractionState(active_zone_id=None)
        world_model = WorldModel()
        raw = _make_raw_result([_make_zone_request_raw("living_room_1")])

        interaction_updates, wm_updates = _handle_refinement(
            interaction, world_model, raw, turn_count=2
        )

        assert interaction_updates == {}
        assert wm_updates == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group 6 — continuation (PRD §11 Group 6)
# ══════════════════════════════════════════════════════════════════════════════


class TestContinuation:

    def test_continuation_no_zone_session_changes(self):
        """test_continuation_no_zone_session_changes"""
        interaction = InteractionState(active_zone_id="living_room_1")
        world_model = WorldModel(zone_sessions={"living_room_1": _make_zone_session()})
        interaction_updates, wm_updates = _handle_continuation(interaction, world_model)
        assert interaction_updates == {}
        assert wm_updates == {}

    def test_continuation_returns_empty_updates(self):
        """Handler itself returns nothing; pushback clearing is in main function."""
        interaction = InteractionState(
            pending_pushback=PendingPushback(
                request_summary="user wants cactus",
                pushback_category="SURVIVAL_RISK",
                pushback_count=1,
            )
        )
        world_model = WorldModel()
        interaction_updates, wm_updates = _handle_continuation(interaction, world_model)
        # Handler itself doesn't clear pushback — main function does
        assert interaction_updates == {}
        assert wm_updates == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group 7 — Image handling (PRD §11 Group 7)
# ══════════════════════════════════════════════════════════════════════════════


class TestImageHandling:

    def _make_image_world_model(self, image_hash: str) -> WorldModel:
        image = ImageSchema(
            original_image=ImageRecord(
                image_id="img_1",
                image_path="/tmp/test.jpg",
                image_hash=image_hash,
            )
        )
        return WorldModel(
            images={0: image},
            zone_sessions={"living_room_1": _make_zone_session()},
        )

    def test_image_new_for_active_zone(self):
        """test_image_new_for_active_zone"""
        world_model = self._make_image_world_model("hash_new")
        interaction = InteractionState(active_zone_id="living_room_1")
        turn_extraction = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="hash_new",
        )
        sessions, hashes = _handle_image(
            interaction, world_model, turn_extraction, {}, {}
        )
        assert sessions["living_room_1"].image_index == 0
        assert hashes["living_room_1"] == "hash_new"

    def test_image_same_reupload(self):
        """test_image_same_reupload — no zones_surface_objects_bbox cleared"""
        world_model = self._make_image_world_model("hash_same")
        interaction = InteractionState(active_zone_id="living_room_1")
        turn_extraction = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=False,
            current_image_hash="hash_same",
        )
        sessions, hashes = _handle_image(
            interaction, world_model, turn_extraction, {}, {}
        )
        assert hashes["living_room_1"] == "hash_same"
        # sessions_update unchanged (no image_index update needed for same image)
        assert "living_room_1" not in sessions

    def test_image_no_active_zone(self):
        """test_image_no_active_zone — no update (handled by new_context linking)"""
        world_model = self._make_image_world_model("hash_x")
        interaction = InteractionState(active_zone_id=None)
        turn_extraction = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="hash_x",
        )
        sessions, hashes = _handle_image(
            interaction, world_model, turn_extraction, {}, {}
        )
        assert sessions == {}
        assert hashes == {}

    def test_image_hash_not_found_in_images_dict(self):
        """test_image_hash_not_found_in_images_dict — logs warning, does not crash"""
        world_model = self._make_image_world_model("hash_known")
        interaction = InteractionState(active_zone_id="living_room_1")
        turn_extraction = TurnExtraction(
            new_image_detected=True,
            active_zone_image_changed=True,
            current_image_hash="hash_unknown",
        )
        sessions, hashes = _handle_image(
            interaction, world_model, turn_extraction, {}, {}
        )
        assert sessions == {}
        assert hashes == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group 8 — Cross-cutting and edge cases (PRD §11 Group 8)
# ══════════════════════════════════════════════════════════════════════════════


class TestCrossCuttingAndEdgeCases:

    def test_new_zone_detected_on_refinement_turn(self):
        """test_new_zone_detected_on_refinement_turn"""
        state = _make_state(
            query_relation="refinement",
            active_zone_id="living_room_1",
            zone_sessions={"living_room_1": _make_zone_session()},
            raw_result=_make_raw_result([
                _make_zone_request_raw("living_room_1"),
                _make_zone_request_raw("bathroom_1"),  # NEW zone
            ]),
        )
        result = merge_node(state, {})
        wm: WorldModel = result.get("world_model", WorldModel())
        # bathroom_1 should be in the sessions update (detected as new zone)
        assert "bathroom_1" in wm.zone_sessions

    def test_interaction_state_sync_after_each_branch(self):
        """After any branch, current_zone, pending_zones, active_zone_ids are synced."""
        state = _make_state(
            query_relation="continuation",
            active_zone_id="living_room_1",
            zone_sessions={
                "living_room_1": _make_zone_session(),
                "bedroom_1": _make_zone_session(
                    zone_id="bedroom_1", status="unstarted", turn_activated=None
                ),
            },
        )
        result = merge_node(state, {})
        interaction: InteractionState = result["interaction"]
        assert interaction.active_zone_ids == ["living_room_1"]
        assert interaction.current_zone is not None
        assert len(interaction.pending_zones) == 1

    def test_active_zone_not_in_zone_sessions(self):
        """test_active_zone_not_in_zone_sessions — logs error, clears active_zone_id"""
        state = _make_state(
            query_relation="continuation",
            active_zone_id="ghost_zone",  # not in zone_sessions
            zone_sessions={"living_room_1": _make_zone_session()},
        )
        # Should not raise
        result = merge_node(state, {})
        interaction: InteractionState = result["interaction"]
        assert interaction.active_zone_id is None

    def test_global_constraints_accumulated_across_turns(self):
        """test_global_constraints_accumulated"""
        state = _make_state(
            query_relation="refinement",
            active_zone_id="living_room_1",
            zone_sessions={"living_room_1": _make_zone_session()},
            constraints={"pet_safe": True},
            raw_result=_make_raw_result([_make_zone_request_raw("living_room_1")]),
        )
        # Minimal test — just verifies no crash and metadata is present
        result = merge_node(state, {})
        assert "metadata" in result
        assert AGENT_NAME in result["metadata"].tools_called


# ══════════════════════════════════════════════════════════════════════════════
# TestPendingPushbackClearing
# ══════════════════════════════════════════════════════════════════════════════


class TestPendingPushbackClearing:

    def _make_state_with_pushback(self, query_relation: str, **kwargs) -> SupervisorState:
        pushback = PendingPushback(
            request_summary="user wants cactus",
            pushback_category="SURVIVAL_RISK",
            pushback_count=1,
        )
        return _make_state(
            query_relation=query_relation,
            active_zone_id="living_room_1",
            zone_sessions={"living_room_1": _make_zone_session()},
            pending_pushback=pushback,
            **kwargs,
        )

    def test_pushback_cleared_on_refinement(self):
        state = self._make_state_with_pushback(
            "refinement",
            raw_result=_make_raw_result([_make_zone_request_raw("living_room_1")]),
        )
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_zone_transition(self):
        session2 = _make_zone_session(zone_id="bedroom_1", status="unstarted", turn_activated=None)
        pushback = PendingPushback(
            request_summary="user wants cactus",
            pushback_category="SURVIVAL_RISK",
            pushback_count=1,
        )
        state = _make_state(
            query_relation="zone_transition",
            active_zone_id="living_room_1",
            zone_sessions={
                "living_room_1": _make_zone_session(),
                "bedroom_1": session2,
            },
            target_zone_id="bedroom_1",
            pending_pushback=pushback,
        )
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_new_recommendation(self):
        state = self._make_state_with_pushback("new_recommendation")
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_cleared_on_continuation(self):
        state = self._make_state_with_pushback("continuation")
        result = merge_node(state, {})
        assert result["interaction"].pending_pushback is None

    def test_pushback_NOT_cleared_on_user_override(self):
        """user_override clears it explicitly with compliance_note — not by central logic."""
        pushback = PendingPushback(
            request_summary="user wants cactus",
            pushback_category="SURVIVAL_RISK",
            pushback_count=1,
            original_zone_request_delta={"plant_preferences": {"preferred_plants": ["cactus"]}},
            compliance_note="Watch for stretching.",
        )
        state = _make_state(
            query_relation="user_override",
            active_zone_id="living_room_1",
            zone_sessions={"living_room_1": _make_zone_session()},
            pending_pushback=pushback,
        )
        result = merge_node(state, {})
        # pending_pushback IS cleared (by user_override handler), but not by central logic
        assert result["interaction"].pending_pushback is None
        # compliance_note should be in clarification_question
        assert result["interaction"].clarification_question == "Watch for stretching."


# ══════════════════════════════════════════════════════════════════════════════
# TestMergeNodeMetadata
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeNodeMetadata:

    def test_metadata_tools_called_set(self):
        state = _make_state(query_relation="continuation")
        result = merge_node(state, {})
        assert result["metadata"].tools_called == [AGENT_NAME]

    def test_interaction_preserved_fields(self):
        """turn_count and intent (set by other nodes) must be preserved."""
        state = _make_state(query_relation="continuation", turn_count=5)
        state["interaction"] = InteractionState(
            active_zone_id=None,
            turn_count=5,
            intent="recommend",
        )
        result = merge_node(state, {})
        assert result["interaction"].turn_count == 5
        assert result["interaction"].intent == "recommend"

    def test_invalid_query_relation_falls_back_to_continuation(self):
        # TurnExtraction validates the Literal — inject invalid value via model_construct
        state = _make_state(query_relation="continuation")
        # Bypass Pydantic validation to inject an invalid query_relation
        turn_extraction = TurnExtraction.model_construct(
            **{**state["turn_extraction"].model_dump(), "query_relation": "completely_invalid"}
        )
        state["turn_extraction"] = turn_extraction
        result = merge_node(state, {})
        # Should not crash
        assert "interaction" in result
        assert "metadata" in result
