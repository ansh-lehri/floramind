"""
test_state.py — Comprehensive unit tests for state.py

Tests every model, every field default, every Literal constraint, every
reducer rule, and every edge case in the state schema.

Groups:
    A.  SessionContext
    B.  ZoneSession — field defaults and validation
    C.  ZoneSession — status Literal constraint
    D.  PendingPushback — field defaults and validation
    E.  PendingPushback — pushback_category Literal constraint
    F.  InteractionState — field defaults and validation
    G.  TurnExtraction — field defaults and validation
    H.  TurnExtraction — query_relation Literal constraint
    I.  WorldModel — field defaults and basic construction
    J.  WorldModel — Optional field behavior and None handling
    K.  ExecutionMetadata — field defaults and validation
    L.  _merge_zone_session — all merge rules
    M.  merge_world_model — all merge rules
    N.  merge_metadata — all merge rules
    O.  Cross-cutting: immutability and model_copy safety
    P.  Cross-cutting: edge cases and defensive scenarios
"""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock
from typing import Any

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SessionContext,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
    _merge_zone_session,
    merge_metadata,
    merge_world_model,
)


# ══════════════════════════════════════════════════════════════════════════════
# Helpers
# ══════════════════════════════════════════════════════════════════════════════


def _zs(
    zone_id: str = "lr",
    status: str = "unstarted",
    user_label: str = "Living Room",
    zone_request: dict = None,
    image_index=None,
    current_recommendation: dict = None,
    recommendation_history: list = None,
    turn_activated: int = None,
) -> ZoneSession:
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


def _wm(**kwargs) -> WorldModel:
    return WorldModel(**kwargs)


def _pb(
    summary: str = "user wants cactus",
    category: str = "SURVIVAL_RISK",
    count: int = 1,
    delta: dict = None,
    note: str = None,
) -> PendingPushback:
    return PendingPushback(
        request_summary=summary,
        pushback_category=category,
        pushback_count=count,
        original_zone_request_delta=delta or {},
        compliance_note=note,
    )


# ══════════════════════════════════════════════════════════════════════════════
# Group A — SessionContext
# ══════════════════════════════════════════════════════════════════════════════


class TestSessionContext:

    def test_default_user_id_is_empty_string(self):
        sc = SessionContext()
        assert sc.user_id == ""

    def test_default_tier_is_anonymous(self):
        sc = SessionContext()
        assert sc.tier == "anonymous"

    def test_default_preferences_is_empty_dict(self):
        sc = SessionContext()
        assert sc.preferences == {}

    def test_preferences_default_factory_not_shared(self):
        sc1 = SessionContext()
        sc2 = SessionContext()
        sc1.preferences["key"] = "value"
        assert "key" not in sc2.preferences

    def test_user_id_set(self):
        sc = SessionContext(user_id="user_123")
        assert sc.user_id == "user_123"

    def test_tier_free(self):
        sc = SessionContext(tier="free")
        assert sc.tier == "free"

    def test_tier_premium(self):
        sc = SessionContext(tier="premium")
        assert sc.tier == "premium"

    def test_tier_anonymous(self):
        sc = SessionContext(tier="anonymous")
        assert sc.tier == "anonymous"

    def test_invalid_tier_raises(self):
        with pytest.raises(Exception):
            SessionContext(tier="superuser")

    def test_preferences_dict_stored(self):
        prefs = {"style": "minimalist", "budget": "low"}
        sc = SessionContext(preferences=prefs)
        assert sc.preferences == prefs

    def test_is_pydantic_model(self):
        from pydantic import BaseModel
        assert issubclass(SessionContext, BaseModel)


# ══════════════════════════════════════════════════════════════════════════════
# Group B — ZoneSession: field defaults and validation
# ══════════════════════════════════════════════════════════════════════════════


class TestZoneSessionDefaults:

    def test_zone_id_required(self):
        with pytest.raises(Exception):
            ZoneSession()

    def test_zone_id_set(self):
        zs = ZoneSession(zone_id="living_room_1")
        assert zs.zone_id == "living_room_1"

    def test_default_user_label_empty_string(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.user_label == ""

    def test_default_status_is_unstarted(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.status == "unstarted"

    def test_default_zone_request_is_none(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.zone_request is None

    def test_default_image_index_is_none(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.image_index is None

    def test_default_current_recommendation_is_none(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.current_recommendation is None

    def test_default_recommendation_history_is_empty_list(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.recommendation_history == []

    def test_recommendation_history_default_factory_not_shared(self):
        zs1 = ZoneSession(zone_id="lr1")
        zs2 = ZoneSession(zone_id="lr2")
        zs1.recommendation_history.append({"plants": ["A"]})
        assert zs2.recommendation_history == []

    def test_default_turn_activated_is_none(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.turn_activated is None

    def test_image_index_can_be_int(self):
        zs = ZoneSession(zone_id="lr", image_index=0)
        assert zs.image_index == 0

    def test_image_index_can_be_string(self):
        zs = ZoneSession(zone_id="lr", image_index="img_001")
        assert zs.image_index == "img_001"

    def test_zone_request_stored_as_dict(self):
        zr = {"zone_id": "lr", "light_context": {"brightness_level": "Low"}}
        zs = ZoneSession(zone_id="lr", zone_request=zr)
        assert zs.zone_request == zr

    def test_current_recommendation_stored_as_dict(self):
        rec = {"plants": ["Snake Plant"], "placement": "shelf"}
        zs = ZoneSession(zone_id="lr", current_recommendation=rec)
        assert zs.current_recommendation == rec

    def test_turn_activated_stored_as_int(self):
        zs = ZoneSession(zone_id="lr", turn_activated=3)
        assert zs.turn_activated == 3

    def test_full_construction(self):
        zs = _zs(
            zone_id="office_1",
            status="active",
            user_label="Office",
            zone_request={"zone_id": "office_1"},
            image_index=1,
            current_recommendation={"plants": ["ZZ Plant"]},
            recommendation_history=[{"plants": ["Pothos"]}],
            turn_activated=2,
        )
        assert zs.zone_id == "office_1"
        assert zs.status == "active"
        assert zs.user_label == "Office"
        assert zs.image_index == 1
        assert zs.turn_activated == 2
        assert len(zs.recommendation_history) == 1


# ══════════════════════════════════════════════════════════════════════════════
# Group C — ZoneSession: status Literal constraint
# ══════════════════════════════════════════════════════════════════════════════


class TestZoneSessionStatus:

    VALID_STATUSES = [
        "unstarted", "active", "has_recommendation", "complete", "dismissed"
    ]

    def test_all_valid_statuses_accepted(self):
        for status in self.VALID_STATUSES:
            zs = ZoneSession(zone_id="lr", status=status)
            assert zs.status == status

    def test_invalid_status_raises(self):
        with pytest.raises(Exception):
            ZoneSession(zone_id="lr", status="in_progress")

    def test_empty_string_status_raises(self):
        with pytest.raises(Exception):
            ZoneSession(zone_id="lr", status="")

    def test_wrong_case_raises(self):
        with pytest.raises(Exception):
            ZoneSession(zone_id="lr", status="Active")

    def test_status_unstarted_is_default(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.status == "unstarted"

    def test_status_has_recommendation(self):
        zs = ZoneSession(zone_id="lr", status="has_recommendation")
        assert zs.status == "has_recommendation"

    def test_status_dismissed(self):
        zs = ZoneSession(zone_id="lr", status="dismissed")
        assert zs.status == "dismissed"


# ══════════════════════════════════════════════════════════════════════════════
# Group D — PendingPushback: field defaults and validation
# ══════════════════════════════════════════════════════════════════════════════


class TestPendingPushbackDefaults:

    def test_request_summary_required(self):
        with pytest.raises(Exception):
            PendingPushback(pushback_category="SURVIVAL_RISK")

    def test_pushback_category_required(self):
        with pytest.raises(Exception):
            PendingPushback(request_summary="user wants cactus")

    def test_default_pushback_count_is_1(self):
        pb = _pb()
        assert pb.pushback_count == 1

    def test_default_original_zone_request_delta_is_empty_dict(self):
        pb = _pb()
        assert pb.original_zone_request_delta == {}

    def test_delta_default_factory_not_shared(self):
        pb1 = _pb()
        pb2 = _pb()
        pb1.original_zone_request_delta["key"] = "val"
        assert "key" not in pb2.original_zone_request_delta

    def test_default_compliance_note_is_none(self):
        pb = _pb()
        assert pb.compliance_note is None

    def test_request_summary_stored(self):
        pb = _pb(summary="user wants peace lily with cats")
        assert pb.request_summary == "user wants peace lily with cats"

    def test_pushback_count_set(self):
        pb = _pb(count=2)
        assert pb.pushback_count == 2

    def test_compliance_note_stored(self):
        pb = _pb(note="⚠ Peace Lily toxic to cats")
        assert pb.compliance_note == "⚠ Peace Lily toxic to cats"

    def test_delta_stored_as_dict(self):
        delta = {"plant_preferences": {"user_prefered_plants": ["cactus"]}}
        pb = _pb(delta=delta)
        assert pb.original_zone_request_delta == delta

    def test_full_construction(self):
        pb = PendingPushback(
            request_summary="user wants 5 large floor plants",
            pushback_category="PHYSICAL_IMPOSSIBILITY",
            pushback_count=1,
            original_zone_request_delta={"zone_quantity": {"plant_count_preference": 5}},
            compliance_note="Note: tight fit.",
        )
        assert pb.request_summary == "user wants 5 large floor plants"
        assert pb.pushback_category == "PHYSICAL_IMPOSSIBILITY"
        assert pb.compliance_note == "Note: tight fit."


# ══════════════════════════════════════════════════════════════════════════════
# Group E — PendingPushback: pushback_category Literal constraint
# ══════════════════════════════════════════════════════════════════════════════


class TestPendingPushbackCategory:

    VALID_CATEGORIES = [
        "PHYSICAL_IMPOSSIBILITY",
        "SURVIVAL_RISK",
        "SAFETY_OVERRIDE",
        "DESIGN_CONCERN",
        "SEMANTICALLY_EMPTY",
    ]

    def test_all_valid_categories_accepted(self):
        for cat in self.VALID_CATEGORIES:
            pb = PendingPushback(
                request_summary="test",
                pushback_category=cat,
            )
            assert pb.pushback_category == cat

    def test_invalid_category_raises(self):
        with pytest.raises(Exception):
            PendingPushback(
                request_summary="test",
                pushback_category="AESTHETIC_CONCERN",
            )

    def test_lowercase_category_raises(self):
        with pytest.raises(Exception):
            PendingPushback(
                request_summary="test",
                pushback_category="survival_risk",
            )

    def test_empty_string_category_raises(self):
        with pytest.raises(Exception):
            PendingPushback(
                request_summary="test",
                pushback_category="",
            )


# ══════════════════════════════════════════════════════════════════════════════
# Group F — InteractionState: field defaults and validation
# ══════════════════════════════════════════════════════════════════════════════


class TestInteractionStateDefaults:

    def test_default_intent_is_none(self):
        assert InteractionState().intent is None

    def test_default_query_relation_is_none(self):
        assert InteractionState().query_relation is None

    def test_default_turn_count_is_1(self):
        assert InteractionState().turn_count == 1

    def test_default_clarification_needed_is_false(self):
        assert InteractionState().clarification_needed is False

    def test_default_clarification_question_is_none(self):
        assert InteractionState().clarification_question is None

    def test_default_active_zone_ids_is_empty_list(self):
        assert InteractionState().active_zone_ids == []

    def test_active_zone_ids_default_factory_not_shared(self):
        ia1 = InteractionState()
        ia2 = InteractionState()
        ia1.active_zone_ids.append("lr")
        assert "lr" not in ia2.active_zone_ids

    def test_default_current_zone_is_none(self):
        assert InteractionState().current_zone is None

    def test_default_pending_zones_is_empty_list(self):
        assert InteractionState().pending_zones == []

    def test_pending_zones_default_factory_not_shared(self):
        ia1 = InteractionState()
        ia2 = InteractionState()
        ia1.pending_zones.append({"zone_id": "lr"})
        assert ia2.pending_zones == []

    def test_default_active_zone_id_is_none(self):
        assert InteractionState().active_zone_id is None

    def test_default_pending_pushback_is_none(self):
        assert InteractionState().pending_pushback is None

    def test_active_zone_id_set(self):
        ia = InteractionState(active_zone_id="living_room_1")
        assert ia.active_zone_id == "living_room_1"

    def test_turn_count_set(self):
        ia = InteractionState(turn_count=5)
        assert ia.turn_count == 5

    def test_clarification_needed_true(self):
        ia = InteractionState(clarification_needed=True)
        assert ia.clarification_needed is True

    def test_clarification_question_set(self):
        ia = InteractionState(clarification_question="zone_selection")
        assert ia.clarification_question == "zone_selection"

    def test_pending_pushback_set(self):
        pb = _pb()
        ia = InteractionState(pending_pushback=pb)
        assert ia.pending_pushback is not None
        assert ia.pending_pushback.pushback_category == "SURVIVAL_RISK"

    def test_pending_pushback_accepts_none(self):
        ia = InteractionState(pending_pushback=None)
        assert ia.pending_pushback is None

    def test_query_relation_valid_values(self):
        valid = ["continuation", "refinement", "new_context", "context_switch_back"]
        for val in valid:
            ia = InteractionState(query_relation=val)
            assert ia.query_relation == val

    def test_query_relation_invalid_raises(self):
        with pytest.raises(Exception):
            InteractionState(query_relation="zone_transition")

    def test_intent_set(self):
        ia = InteractionState(intent="recommend")
        assert ia.intent == "recommend"

    def test_model_copy_with_update(self):
        ia = InteractionState(active_zone_id="lr", turn_count=3)
        updated = ia.model_copy(update={"clarification_needed": True})
        assert updated.active_zone_id == "lr"
        assert updated.turn_count == 3
        assert updated.clarification_needed is True
        assert ia.clarification_needed is False  # original unchanged


# ══════════════════════════════════════════════════════════════════════════════
# Group G — TurnExtraction: field defaults and validation
# ══════════════════════════════════════════════════════════════════════════════


class TestTurnExtractionDefaults:

    def test_default_raw_result_is_none(self):
        assert TurnExtraction().raw_result is None

    def test_default_query_relation_is_continuation(self):
        assert TurnExtraction().query_relation == "continuation"

    def test_default_switch_back_to_turn_is_none(self):
        assert TurnExtraction().switch_back_to_turn is None

    def test_default_new_image_detected_is_false(self):
        assert TurnExtraction().new_image_detected is False

    def test_default_active_zone_image_changed_is_none(self):
        assert TurnExtraction().active_zone_image_changed is None

    def test_default_current_image_hash_is_none(self):
        assert TurnExtraction().current_image_hash is None

    def test_default_target_zone_id_is_none(self):
        assert TurnExtraction().target_zone_id is None

    def test_raw_result_set_as_dict(self):
        raw = {"zones": [{"zone_id": "lr"}]}
        te = TurnExtraction(raw_result=raw)
        assert te.raw_result == raw

    def test_new_image_detected_true(self):
        te = TurnExtraction(new_image_detected=True)
        assert te.new_image_detected is True

    def test_active_zone_image_changed_true(self):
        te = TurnExtraction(active_zone_image_changed=True)
        assert te.active_zone_image_changed is True

    def test_active_zone_image_changed_false(self):
        te = TurnExtraction(active_zone_image_changed=False)
        assert te.active_zone_image_changed is False

    def test_current_image_hash_set(self):
        te = TurnExtraction(current_image_hash="sha256abc123")
        assert te.current_image_hash == "sha256abc123"

    def test_target_zone_id_set(self):
        te = TurnExtraction(target_zone_id="office_1")
        assert te.target_zone_id == "office_1"

    def test_switch_back_to_turn_set(self):
        te = TurnExtraction(switch_back_to_turn=3)
        assert te.switch_back_to_turn == 3


# ══════════════════════════════════════════════════════════════════════════════
# Group H — TurnExtraction: query_relation Literal constraint
# ══════════════════════════════════════════════════════════════════════════════


class TestTurnExtractionQueryRelation:

    VALID_RELATIONS = [
        "continuation",
        "refinement",
        "new_context",
        "context_switch_back",
        "zone_transition",
        "new_recommendation",
        "user_override",
    ]

    def test_all_valid_relations_accepted(self):
        for relation in self.VALID_RELATIONS:
            te = TurnExtraction(query_relation=relation)
            assert te.query_relation == relation

    def test_invalid_relation_raises(self):
        with pytest.raises(Exception):
            TurnExtraction(query_relation="something_else")

    def test_empty_string_raises(self):
        with pytest.raises(Exception):
            TurnExtraction(query_relation="")

    def test_wrong_case_raises(self):
        with pytest.raises(Exception):
            TurnExtraction(query_relation="Continuation")

    def test_default_is_continuation(self):
        te = TurnExtraction()
        assert te.query_relation == "continuation"


# ══════════════════════════════════════════════════════════════════════════════
# Group I — WorldModel: field defaults and basic construction
# ══════════════════════════════════════════════════════════════════════════════


class TestWorldModelDefaults:

    def test_default_current_extraction_is_none(self):
        assert WorldModel().current_extraction is None

    def test_default_extraction_history_is_empty_dict(self):
        assert WorldModel().extraction_history == {}

    def test_extraction_history_default_factory_not_shared(self):
        wm1 = WorldModel()
        wm2 = WorldModel()
        wm1.extraction_history["1"] = {"zones": []}
        assert "1" not in wm2.extraction_history

    def test_default_zone_image_hashes_is_empty_dict(self):
        assert WorldModel().zone_image_hashes == {}

    def test_default_images_is_none(self):
        assert WorldModel().images is None

    def test_default_current_recommendation_is_none(self):
        assert WorldModel().current_recommendation is None

    def test_default_result_history_is_empty_list(self):
        assert WorldModel().result_history == []

    def test_result_history_default_factory_not_shared(self):
        wm1 = WorldModel()
        wm2 = WorldModel()
        wm1.result_history.append({"plants": ["A"]})
        assert wm2.result_history == []

    def test_default_entities_is_empty_dict(self):
        assert WorldModel().entities == {}

    def test_default_constraints_is_empty_dict(self):
        assert WorldModel().constraints == {}

    def test_default_zones_surface_objects_bbox_is_empty_dict(self):
        assert WorldModel().zones_surface_objects_bbox == {}

    def test_default_placement_slots_is_none(self):
        assert WorldModel().placement_slots is None

    def test_default_plant_candidates_is_none(self):
        assert WorldModel().plant_candidates is None

    def test_default_plant_placement_is_none(self):
        assert WorldModel().plant_placement is None

    def test_default_inpainted_images_is_none(self):
        assert WorldModel().inpainted_images is None

    def test_default_zone_sessions_is_none(self):
        assert WorldModel().zone_sessions is None

    def test_zone_sessions_dict_stored(self):
        sessions = {"lr": _zs("lr")}
        wm = WorldModel(zone_sessions=sessions)
        assert "lr" in wm.zone_sessions

    def test_current_extraction_dict_stored(self):
        extraction = {"zones": [{"zone_id": "lr"}]}
        wm = WorldModel(current_extraction=extraction)
        assert wm.current_extraction == extraction


# ══════════════════════════════════════════════════════════════════════════════
# Group J — WorldModel: Optional field behavior and None handling
# ══════════════════════════════════════════════════════════════════════════════


class TestWorldModelOptionalFields:

    def test_images_none_default_accepted(self):
        """WorldModel() without passing images → images is None."""
        wm = WorldModel()
        assert wm.images is None

    def test_images_none_explicit_accepted(self):
        """
        WorldModel(images=None) → images is None.
        This requires the field annotation to be dict | None, not just dict.
        After the fix in state.py (images: dict[str | int, ImageSchema] | None = None)
        this must work.
        """
        wm = WorldModel(images=None)
        assert wm.images is None

    def test_images_dict_accepted(self):
        from recommender.graph_schema import ImageSchema, ImageRecord
        img = ImageSchema(
            original_image=ImageRecord(image_id="i1", image_path="/fake/path.jpg")
        )
        wm = WorldModel(images={0: img})
        assert 0 in wm.images

    def test_zone_sessions_none_accepted(self):
        wm = WorldModel(zone_sessions=None)
        assert wm.zone_sessions is None

    def test_zone_sessions_empty_dict_accepted(self):
        wm = WorldModel(zone_sessions={})
        assert wm.zone_sessions == {}

    def test_current_extraction_none_accepted(self):
        wm = WorldModel(current_extraction=None)
        assert wm.current_extraction is None

    def test_placement_slots_none_default_accepted(self):
        """WorldModel() without passing placement_slots → None."""
        wm = WorldModel()
        assert wm.placement_slots is None

    def test_plant_candidates_none_default_accepted(self):
        wm = WorldModel()
        assert wm.plant_candidates is None

    def test_plant_placement_none_default_accepted(self):
        wm = WorldModel()
        assert wm.plant_placement is None

    def test_inpainted_images_none_default_accepted(self):
        wm = WorldModel()
        assert wm.inpainted_images is None

    def test_placement_slots_dict_accepted(self):
        wm = WorldModel(placement_slots={"lr": {"slots": []}})
        assert "lr" in wm.placement_slots

    def test_plant_candidates_dict_accepted(self):
        wm = WorldModel(plant_candidates={"lr": ["Snake Plant"]})
        assert "lr" in wm.plant_candidates

    def test_model_copy_deep_true_does_not_share_dicts(self):
        """model_copy(deep=True) creates independent copies of nested dicts."""
        wm = WorldModel(entities={"plant": True}, constraints={"pet_safe": True})
        copied = wm.model_copy(deep=True)
        copied.entities["new_key"] = "new_value"
        assert "new_key" not in wm.entities


# ══════════════════════════════════════════════════════════════════════════════
# Group K — ExecutionMetadata: field defaults and validation
# ══════════════════════════════════════════════════════════════════════════════


class TestExecutionMetadataDefaults:

    def test_default_tools_called_is_empty_list(self):
        assert ExecutionMetadata().tools_called == []

    def test_tools_called_default_factory_not_shared(self):
        em1 = ExecutionMetadata()
        em2 = ExecutionMetadata()
        em1.tools_called.append("search_plants")
        assert em2.tools_called == []

    def test_default_tool_durations_ms_is_empty_dict(self):
        assert ExecutionMetadata().tool_durations_ms == {}

    def test_tool_durations_default_factory_not_shared(self):
        em1 = ExecutionMetadata()
        em2 = ExecutionMetadata()
        em1.tool_durations_ms["search"] = 100
        assert "search" not in em2.tool_durations_ms

    def test_default_llm_calls_is_0(self):
        assert ExecutionMetadata().llm_calls == 0

    def test_default_errors_log_is_empty_list(self):
        assert ExecutionMetadata().errors_log == []

    def test_errors_log_default_factory_not_shared(self):
        em1 = ExecutionMetadata()
        em2 = ExecutionMetadata()
        em1.errors_log.append({"code": "TIMEOUT"})
        assert em2.errors_log == []

    def test_tools_called_set(self):
        em = ExecutionMetadata(tools_called=["search_plants", "strategise"])
        assert len(em.tools_called) == 2

    def test_llm_calls_set(self):
        em = ExecutionMetadata(llm_calls=3)
        assert em.llm_calls == 3

    def test_errors_log_set(self):
        em = ExecutionMetadata(errors_log=[{"code": "MISSING_INPUT"}])
        assert len(em.errors_log) == 1

    def test_tool_durations_set(self):
        em = ExecutionMetadata(tool_durations_ms={"search": 340})
        assert em.tool_durations_ms["search"] == 340


# ══════════════════════════════════════════════════════════════════════════════
# Group L — _merge_zone_session: all merge rules
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeZoneSession:

    # ── Status ─────────────────────────────────────────────────────────────────

    def test_status_replaced_when_update_provides_one(self):
        current = _zs(status="unstarted")
        update = _zs(status="active")
        result = _merge_zone_session(current, update)
        assert result.status == "active"

    def test_status_kept_when_update_provides_none(self):
        current = _zs(status="active")
        update = ZoneSession(zone_id="lr", status="active")
        # Create update dict with status=None to test
        update_dict = {"status": None}
        result = _merge_zone_session(current, update_dict)
        assert result.status == "active"

    def test_all_valid_status_transitions(self):
        transitions = [
            ("unstarted", "active"),
            ("active", "has_recommendation"),
            ("has_recommendation", "complete"),
            ("complete", "active"),  # revisit
            ("active", "dismissed"),
        ]
        for from_status, to_status in transitions:
            current = _zs(status=from_status)
            update = {"status": to_status}
            result = _merge_zone_session(current, update)
            assert result.status == to_status

    # ── user_label ─────────────────────────────────────────────────────────────

    def test_user_label_replaced_when_update_provides_non_empty(self):
        current = _zs(user_label="Old Label")
        update = {"user_label": "New Label"}
        result = _merge_zone_session(current, update)
        assert result.user_label == "New Label"

    def test_user_label_kept_when_update_provides_empty_string(self):
        current = _zs(user_label="Living Room")
        update = {"user_label": ""}
        result = _merge_zone_session(current, update)
        assert result.user_label == "Living Room"

    def test_user_label_kept_when_update_provides_none(self):
        current = _zs(user_label="Living Room")
        update = {"user_label": None}
        result = _merge_zone_session(current, update)
        assert result.user_label == "Living Room"

    # ── zone_request ───────────────────────────────────────────────────────────

    def test_zone_request_replaced_when_update_provides_one(self):
        current = _zs(zone_request={"light": "low"})
        update = {"zone_request": {"light": "high", "style": "zen"}}
        result = _merge_zone_session(current, update)
        assert result.zone_request == {"light": "high", "style": "zen"}

    def test_zone_request_kept_when_update_provides_none(self):
        current = _zs(zone_request={"light": "low"})
        update = {"zone_request": None}
        result = _merge_zone_session(current, update)
        assert result.zone_request == {"light": "low"}

    def test_zone_request_set_from_none_when_update_provides_dict(self):
        current = _zs(zone_request=None)
        update = {"zone_request": {"light": "medium"}}
        result = _merge_zone_session(current, update)
        assert result.zone_request == {"light": "medium"}

    # ── image_index ────────────────────────────────────────────────────────────

    def test_image_index_replaced_when_update_provides_one(self):
        current = _zs(image_index=None)
        update = {"image_index": 0}
        result = _merge_zone_session(current, update)
        assert result.image_index == 0

    def test_image_index_kept_when_update_provides_none(self):
        current = _zs(image_index=1)
        update = {"image_index": None}
        result = _merge_zone_session(current, update)
        assert result.image_index == 1

    def test_image_index_zero_is_set(self):
        """image_index=0 is falsy but valid — must NOT be treated as None."""
        current = _zs(image_index=None)
        update = {"image_index": 0}
        result = _merge_zone_session(current, update)
        assert result.image_index == 0

    def test_image_index_string_key_set(self):
        current = _zs(image_index=None)
        update = {"image_index": "img_001"}
        result = _merge_zone_session(current, update)
        assert result.image_index == "img_001"

    # ── current_recommendation and recommendation_history ─────────────────────

    def test_current_recommendation_replaced_when_provided(self):
        current = _zs(current_recommendation=None)
        update = {"current_recommendation": {"plants": ["Snake Plant"]}}
        result = _merge_zone_session(current, update)
        assert result.current_recommendation == {"plants": ["Snake Plant"]}

    def test_current_recommendation_kept_when_update_provides_none(self):
        rec = {"plants": ["Pothos"]}
        current = _zs(current_recommendation=rec)
        update = {"current_recommendation": None}
        result = _merge_zone_session(current, update)
        assert result.current_recommendation == rec

    def test_existing_recommendation_rotated_to_history_on_update(self):
        existing_rec = {"plants": ["Pothos"]}
        current = _zs(current_recommendation=existing_rec)
        new_rec = {"plants": ["Snake Plant"]}
        update = {"current_recommendation": new_rec}
        result = _merge_zone_session(current, update)
        assert result.current_recommendation == new_rec
        assert existing_rec in result.recommendation_history

    def test_history_grows_with_each_rotation(self):
        rec1 = {"plants": ["A"]}
        rec2 = {"plants": ["B"]}
        rec3 = {"plants": ["C"]}
        current = _zs(current_recommendation=rec1, recommendation_history=[])
        result1 = _merge_zone_session(current, {"current_recommendation": rec2})
        result2 = _merge_zone_session(result1, {"current_recommendation": rec3})
        assert len(result2.recommendation_history) == 2
        assert rec1 in result2.recommendation_history
        assert rec2 in result2.recommendation_history
        assert result2.current_recommendation == rec3

    def test_no_rotation_when_current_recommendation_is_none(self):
        """First recommendation — nothing to rotate."""
        current = _zs(current_recommendation=None)
        update = {"current_recommendation": {"plants": ["ZZ Plant"]}}
        result = _merge_zone_session(current, update)
        assert result.current_recommendation == {"plants": ["ZZ Plant"]}
        assert result.recommendation_history == []

    def test_recommendation_history_never_set_directly(self):
        """recommendation_history in update dict is intentionally ignored."""
        current = _zs(recommendation_history=[{"plants": ["A"]}])
        update = {"recommendation_history": [{"plants": ["B"]}, {"plants": ["C"]}]}
        result = _merge_zone_session(current, update)
        # Source code: recommendation_history not handled directly
        # It stays as the original — update dict's value is ignored
        assert result.recommendation_history == [{"plants": ["A"]}]

    # ── turn_activated ─────────────────────────────────────────────────────────

    def test_turn_activated_set_once_when_currently_none(self):
        current = _zs(turn_activated=None)
        update = {"turn_activated": 3}
        result = _merge_zone_session(current, update)
        assert result.turn_activated == 3

    def test_turn_activated_not_updated_when_already_set(self):
        """turn_activated is set once — never updated on reactivation."""
        current = _zs(turn_activated=2)
        update = {"turn_activated": 7}
        result = _merge_zone_session(current, update)
        assert result.turn_activated == 2  # original preserved

    def test_turn_activated_kept_when_update_provides_none(self):
        current = _zs(turn_activated=3)
        update = {"turn_activated": None}
        result = _merge_zone_session(current, update)
        assert result.turn_activated == 3

    # ── Input type handling ────────────────────────────────────────────────────

    def test_accepts_zone_session_instance_as_update(self):
        current = _zs(status="unstarted", user_label="Old")
        update = _zs(status="active", user_label="New")
        result = _merge_zone_session(current, update)
        assert result.status == "active"
        assert result.user_label == "New"

    def test_accepts_plain_dict_as_update(self):
        current = _zs(status="unstarted")
        update = {"status": "active"}
        result = _merge_zone_session(current, update)
        assert result.status == "active"

    def test_returns_zone_session_instance(self):
        result = _merge_zone_session(_zs(), {"status": "active"})
        assert isinstance(result, ZoneSession)

    def test_original_current_not_mutated(self):
        """merge must not mutate the current object — deep copy required."""
        current = _zs(status="unstarted", user_label="Original")
        _merge_zone_session(current, {"status": "active", "user_label": "Changed"})
        assert current.status == "unstarted"
        assert current.user_label == "Original"

    def test_empty_update_dict_preserves_all_fields(self):
        current = _zs(
            status="active",
            user_label="Living Room",
            zone_request={"light": "low"},
            image_index=0,
            turn_activated=2,
        )
        result = _merge_zone_session(current, {})
        assert result.status == "active"
        assert result.user_label == "Living Room"
        assert result.zone_request == {"light": "low"}
        assert result.image_index == 0
        assert result.turn_activated == 2


# ══════════════════════════════════════════════════════════════════════════════
# Group M — merge_world_model: all merge rules
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModel:

    # ── current_extraction ─────────────────────────────────────────────────────

    def test_current_extraction_replaced_when_update_not_none(self):
        current = WorldModel(current_extraction={"zones": [{"zone_id": "old"}]})
        update = WorldModel(current_extraction={"zones": [{"zone_id": "new"}]})
        result = merge_world_model(current, update)
        assert result.current_extraction["zones"][0]["zone_id"] == "new"

    def test_current_extraction_kept_when_update_is_none(self):
        existing = {"zones": [{"zone_id": "lr"}]}
        current = WorldModel(current_extraction=existing)
        update = WorldModel()  # current_extraction defaults to None
        result = merge_world_model(current, update)
        assert result.current_extraction == existing

    # ── extraction_history ─────────────────────────────────────────────────────

    def test_extraction_history_merges_new_keys(self):
        current = WorldModel(extraction_history={"1": {"zones": []}})
        update = WorldModel(extraction_history={"2": {"zones": []}})
        result = merge_world_model(current, update)
        assert "1" in result.extraction_history
        assert "2" in result.extraction_history

    def test_extraction_history_update_wins_on_conflict(self):
        current = WorldModel(extraction_history={"1": {"zones": ["old"]}})
        update = WorldModel(extraction_history={"1": {"zones": ["new"]}})
        result = merge_world_model(current, update)
        assert result.extraction_history["1"]["zones"] == ["new"]

    def test_extraction_history_empty_update_does_not_wipe(self):
        current = WorldModel(extraction_history={"1": {"zones": []}})
        update = WorldModel()  # extraction_history defaults to {}
        result = merge_world_model(current, update)
        assert "1" in result.extraction_history

    # ── zone_image_hashes ──────────────────────────────────────────────────────

    def test_zone_image_hashes_merges(self):
        current = WorldModel(zone_image_hashes={"lr": "hash_old"})
        update = WorldModel(zone_image_hashes={"office": "hash_new"})
        result = merge_world_model(current, update)
        assert result.zone_image_hashes["lr"] == "hash_old"
        assert result.zone_image_hashes["office"] == "hash_new"

    def test_zone_image_hashes_update_wins_on_conflict(self):
        current = WorldModel(zone_image_hashes={"lr": "old_hash"})
        update = WorldModel(zone_image_hashes={"lr": "new_hash"})
        result = merge_world_model(current, update)
        assert result.zone_image_hashes["lr"] == "new_hash"

    # ── images ─────────────────────────────────────────────────────────────────

    def test_images_replaced_when_update_not_none(self):
        from recommender.graph_schema import ImageSchema, ImageRecord
        img = ImageSchema(
            original_image=ImageRecord(image_id="i1", image_path="/fake/a.jpg")
        )
        current = WorldModel(images=None)
        update = WorldModel(images={0: img})
        result = merge_world_model(current, update)
        assert 0 in result.images

    def test_images_kept_when_update_is_none(self):
        from recommender.graph_schema import ImageSchema, ImageRecord
        img = ImageSchema(
            original_image=ImageRecord(image_id="i1", image_path="/fake/a.jpg")
        )
        current = WorldModel(images={0: img})
        update = WorldModel()  # images defaults to None
        result = merge_world_model(current, update)
        assert result.images is not None
        assert 0 in result.images

    # ── current_recommendation and result_history ──────────────────────────────

    def test_current_recommendation_replaced_when_update_not_none(self):
        current = WorldModel(current_recommendation={"plants": ["old"]})
        update = WorldModel(current_recommendation={"plants": ["new"]})
        result = merge_world_model(current, update)
        assert result.current_recommendation == {"plants": ["new"]}

    def test_existing_recommendation_rotated_to_result_history(self):
        old_rec = {"plants": ["Pothos"]}
        new_rec = {"plants": ["Snake Plant"]}
        current = WorldModel(current_recommendation=old_rec)
        update = WorldModel(current_recommendation=new_rec)
        result = merge_world_model(current, update)
        assert result.current_recommendation == new_rec
        assert old_rec in result.result_history

    def test_result_history_grows_with_each_rotation(self):
        rec1 = {"plants": ["A"]}
        rec2 = {"plants": ["B"]}
        rec3 = {"plants": ["C"]}
        wm = WorldModel(current_recommendation=rec1)
        wm = merge_world_model(wm, WorldModel(current_recommendation=rec2))
        wm = merge_world_model(wm, WorldModel(current_recommendation=rec3))
        assert len(wm.result_history) == 2
        assert rec1 in wm.result_history
        assert rec2 in wm.result_history
        assert wm.current_recommendation == rec3

    def test_result_history_not_set_directly(self):
        """result_history in update is intentionally not handled."""
        current = WorldModel(current_recommendation=None, result_history=[])
        update = WorldModel(current_recommendation={"plants": ["A"]})
        result = merge_world_model(current, update)
        # Only grows via rotation — direct result_history from update ignored
        assert result.result_history == []

    def test_current_recommendation_kept_when_update_is_none(self):
        existing = {"plants": ["Pothos"]}
        current = WorldModel(current_recommendation=existing)
        update = WorldModel()  # current_recommendation defaults to None
        result = merge_world_model(current, update)
        assert result.current_recommendation == existing

    # ── entities and constraints ───────────────────────────────────────────────

    def test_entities_merged(self):
        current = WorldModel(entities={"Snake Plant": True})
        update = WorldModel(entities={"Pothos": True})
        result = merge_world_model(current, update)
        assert "Snake Plant" in result.entities
        assert "Pothos" in result.entities

    def test_entities_update_wins_on_conflict(self):
        current = WorldModel(entities={"plant": "old_value"})
        update = WorldModel(entities={"plant": "new_value"})
        result = merge_world_model(current, update)
        assert result.entities["plant"] == "new_value"

    def test_entities_empty_update_does_not_wipe(self):
        current = WorldModel(entities={"plant": True})
        update = WorldModel()  # entities defaults to {}
        result = merge_world_model(current, update)
        assert "plant" in result.entities

    def test_constraints_merged(self):
        current = WorldModel(constraints={"pet_safe": True})
        update = WorldModel(constraints={"budget": "low"})
        result = merge_world_model(current, update)
        assert result.constraints["pet_safe"] is True
        assert result.constraints["budget"] == "low"

    # ── zones_surface_objects_bbox and per-zone dicts ──────────────────────────

    def test_zones_surface_objects_bbox_merged_per_zone(self):
        current = WorldModel(zones_surface_objects_bbox={"lr": {"sofa": [0, 0, 100, 100]}})
        update = WorldModel(zones_surface_objects_bbox={"office": {"desk": [50, 50, 200, 200]}})
        result = merge_world_model(current, update)
        assert "lr" in result.zones_surface_objects_bbox
        assert "office" in result.zones_surface_objects_bbox

    def test_placement_slots_merged(self):
        current = WorldModel(placement_slots={"lr": {"slots": []}})
        update = WorldModel(placement_slots={"office": {"slots": []}})
        result = merge_world_model(current, update)
        assert "lr" in result.placement_slots
        assert "office" in result.placement_slots

    def test_plant_candidates_merged(self):
        current = WorldModel(plant_candidates={"lr": ["Snake Plant"]})
        update = WorldModel(plant_candidates={"office": ["ZZ Plant"]})
        result = merge_world_model(current, update)
        assert "lr" in result.plant_candidates
        assert "office" in result.plant_candidates

    def test_plant_placement_merged(self):
        current = WorldModel(plant_placement={"lr": {"spot": "shelf"}})
        update = WorldModel(plant_placement={"office": {"spot": "desk"}})
        result = merge_world_model(current, update)
        assert "lr" in result.plant_placement
        assert "office" in result.plant_placement

    def test_inpainted_images_merged(self):
        current = WorldModel(inpainted_images={"lr": "base64_data_lr"})
        update = WorldModel(inpainted_images={"office": "base64_data_office"})
        result = merge_world_model(current, update)
        assert "lr" in result.inpainted_images
        assert "office" in result.inpainted_images

    def test_none_placement_slots_initialised_to_empty_dict_before_merge(self):
        """
        Source initialises None per-zone dicts to {} before merging.
        merge_world_model must handle current having None for these fields.
        """
        current = WorldModel()  # placement_slots=None
        update = WorldModel(placement_slots={"lr": {"slots": []}})
        result = merge_world_model(current, update)
        assert result.placement_slots is not None
        assert "lr" in result.placement_slots

    # ── zone_sessions ──────────────────────────────────────────────────────────

    def test_zone_sessions_new_zone_added_wholesale(self):
        current = WorldModel(zone_sessions={"lr": _zs("lr", status="active")})
        update = WorldModel(zone_sessions={"office": _zs("office", status="unstarted")})
        result = merge_world_model(current, update)
        assert "lr" in result.zone_sessions
        assert "office" in result.zone_sessions

    def test_zone_sessions_existing_zone_merged_field_by_field(self):
        current = WorldModel(
            zone_sessions={"lr": _zs("lr", status="active", user_label="Old Label")}
        )
        update = WorldModel(
            zone_sessions={"lr": _zs("lr", status="has_recommendation", user_label="New Label")}
        )
        result = merge_world_model(current, update)
        assert result.zone_sessions["lr"].status == "has_recommendation"
        assert result.zone_sessions["lr"].user_label == "New Label"

    def test_zone_sessions_untouched_zones_preserved(self):
        current = WorldModel(
            zone_sessions={
                "lr": _zs("lr", status="active"),
                "office": _zs("office", status="unstarted"),
            }
        )
        update = WorldModel(
            zone_sessions={"lr": _zs("lr", status="has_recommendation")}
        )
        result = merge_world_model(current, update)
        # office untouched
        assert result.zone_sessions["office"].status == "unstarted"

    def test_zone_sessions_none_update_not_applied(self):
        """If update.zone_sessions is None, do not touch current zone_sessions."""
        current = WorldModel(zone_sessions={"lr": _zs("lr", status="active")})
        update = WorldModel()  # zone_sessions defaults to None
        result = merge_world_model(current, update)
        assert "lr" in result.zone_sessions
        assert result.zone_sessions["lr"].status == "active"

    def test_zone_sessions_empty_dict_update_wipes_sessions(self):
        """Source: if not update.zone_sessions: merged.zone_sessions = {}"""
        current = WorldModel(zone_sessions={"lr": _zs("lr")})
        update = WorldModel(zone_sessions={})
        result = merge_world_model(current, update)
        assert result.zone_sessions == {}

    def test_zone_sessions_recommendation_rotated_on_merge(self):
        old_rec = {"plants": ["Pothos"]}
        new_rec = {"plants": ["Snake Plant"]}
        current = WorldModel(
            zone_sessions={"lr": _zs("lr", current_recommendation=old_rec)}
        )
        update = WorldModel(
            zone_sessions={"lr": _zs("lr", current_recommendation=new_rec)}
        )
        result = merge_world_model(current, update)
        assert result.zone_sessions["lr"].current_recommendation == new_rec
        assert old_rec in result.zone_sessions["lr"].recommendation_history

    def test_zone_sessions_plain_dict_values_validated(self):
        """update.zone_sessions values can be plain dicts → ZoneSession.model_validate"""
        current = WorldModel()
        update = WorldModel(
            zone_sessions={
                "lr": ZoneSession(
                    zone_id="lr",
                    user_label="Living Room",
                    status="active",
                )
            }
        )
        result = merge_world_model(current, update)
        assert isinstance(result.zone_sessions["lr"], ZoneSession)

    # ── Immutability ───────────────────────────────────────────────────────────

    def test_current_world_model_not_mutated(self):
        current = WorldModel(
            entities={"plant": True},
            current_recommendation={"plants": ["A"]},
        )
        update = WorldModel(
            entities={"new_plant": True},
            current_recommendation={"plants": ["B"]},
        )
        merge_world_model(current, update)
        # Current must be unchanged
        assert "new_plant" not in current.entities
        assert current.current_recommendation == {"plants": ["A"]}
        assert current.result_history == []


# ══════════════════════════════════════════════════════════════════════════════
# Group N — merge_metadata: all merge rules
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeMetadata:

    def test_tools_called_appended(self):
        current = ExecutionMetadata(tools_called=["search_plants"])
        update = ExecutionMetadata(tools_called=["strategise_placement"])
        result = merge_metadata(current, update)
        assert result.tools_called == ["search_plants", "strategise_placement"]

    def test_tools_called_both_empty(self):
        result = merge_metadata(ExecutionMetadata(), ExecutionMetadata())
        assert result.tools_called == []

    def test_tools_called_order_preserved(self):
        current = ExecutionMetadata(tools_called=["a", "b"])
        update = ExecutionMetadata(tools_called=["c", "d"])
        result = merge_metadata(current, update)
        assert result.tools_called == ["a", "b", "c", "d"]

    def test_tool_durations_merged(self):
        current = ExecutionMetadata(tool_durations_ms={"search": 100})
        update = ExecutionMetadata(tool_durations_ms={"strategise": 200})
        result = merge_metadata(current, update)
        assert result.tool_durations_ms == {"search": 100, "strategise": 200}

    def test_tool_durations_update_wins_on_conflict(self):
        current = ExecutionMetadata(tool_durations_ms={"search": 100})
        update = ExecutionMetadata(tool_durations_ms={"search": 150})
        result = merge_metadata(current, update)
        assert result.tool_durations_ms["search"] == 150

    def test_tool_durations_empty_update_preserves_current(self):
        current = ExecutionMetadata(tool_durations_ms={"search": 100})
        update = ExecutionMetadata()
        result = merge_metadata(current, update)
        assert result.tool_durations_ms["search"] == 100

    def test_llm_calls_summed(self):
        current = ExecutionMetadata(llm_calls=2)
        update = ExecutionMetadata(llm_calls=1)
        result = merge_metadata(current, update)
        assert result.llm_calls == 3

    def test_llm_calls_both_zero(self):
        result = merge_metadata(ExecutionMetadata(), ExecutionMetadata())
        assert result.llm_calls == 0

    def test_llm_calls_large_sum(self):
        current = ExecutionMetadata(llm_calls=10)
        update = ExecutionMetadata(llm_calls=5)
        result = merge_metadata(current, update)
        assert result.llm_calls == 15

    def test_errors_log_appended(self):
        err1 = {"code": "TIMEOUT", "agent": "search"}
        err2 = {"code": "PARSE_FAILED", "agent": "classify"}
        current = ExecutionMetadata(errors_log=[err1])
        update = ExecutionMetadata(errors_log=[err2])
        result = merge_metadata(current, update)
        assert err1 in result.errors_log
        assert err2 in result.errors_log
        assert len(result.errors_log) == 2

    def test_errors_log_order_preserved(self):
        err1 = {"code": "A"}
        err2 = {"code": "B"}
        current = ExecutionMetadata(errors_log=[err1])
        update = ExecutionMetadata(errors_log=[err2])
        result = merge_metadata(current, update)
        assert result.errors_log[0] == err1
        assert result.errors_log[1] == err2

    def test_errors_log_both_empty(self):
        result = merge_metadata(ExecutionMetadata(), ExecutionMetadata())
        assert result.errors_log == []

    def test_returns_execution_metadata_instance(self):
        result = merge_metadata(ExecutionMetadata(), ExecutionMetadata())
        assert isinstance(result, ExecutionMetadata)

    def test_current_not_mutated(self):
        current = ExecutionMetadata(
            tools_called=["a"],
            llm_calls=1,
            errors_log=[{"code": "X"}],
        )
        merge_metadata(current, ExecutionMetadata(tools_called=["b"], llm_calls=1))
        assert current.tools_called == ["a"]
        assert current.llm_calls == 1
        assert len(current.errors_log) == 1

    def test_multiple_chained_merges(self):
        """Simulate multiple tool calls in one turn."""
        base = ExecutionMetadata()
        after_search = merge_metadata(
            base,
            ExecutionMetadata(tools_called=["search"], llm_calls=1, tool_durations_ms={"search": 100})
        )
        after_strategise = merge_metadata(
            after_search,
            ExecutionMetadata(tools_called=["strategise"], llm_calls=0, tool_durations_ms={"strategise": 200})
        )
        after_render = merge_metadata(
            after_strategise,
            ExecutionMetadata(tools_called=["render"], llm_calls=1, tool_durations_ms={"render": 500})
        )
        assert after_render.tools_called == ["search", "strategise", "render"]
        assert after_render.llm_calls == 2
        assert after_render.tool_durations_ms == {
            "search": 100, "strategise": 200, "render": 500
        }


# ══════════════════════════════════════════════════════════════════════════════
# Group O — Cross-cutting: immutability and model_copy safety
# ══════════════════════════════════════════════════════════════════════════════


class TestImmutabilityAndModelCopy:

    def test_merge_zone_session_does_not_mutate_current(self):
        current = _zs(status="unstarted", user_label="Original", zone_request={"a": 1})
        _merge_zone_session(current, {"status": "active", "user_label": "Changed"})
        assert current.status == "unstarted"
        assert current.user_label == "Original"

    def test_merge_world_model_does_not_mutate_current(self):
        current = WorldModel(
            entities={"plant": True},
            constraints={"pet_safe": True},
            zone_sessions={"lr": _zs("lr", status="unstarted")},
        )
        merge_world_model(
            current,
            WorldModel(
                entities={"new": True},
                zone_sessions={"lr": _zs("lr", status="active")},
            )
        )
        assert "new" not in current.entities
        assert current.zone_sessions["lr"].status == "unstarted"

    def test_merge_metadata_does_not_mutate_current(self):
        current = ExecutionMetadata(tools_called=["a"], llm_calls=1)
        merge_metadata(current, ExecutionMetadata(tools_called=["b"], llm_calls=1))
        assert current.tools_called == ["a"]
        assert current.llm_calls == 1

    def test_zone_session_model_copy_with_update_leaves_original_unchanged(self):
        zs = _zs(status="unstarted", user_label="Original")
        updated = zs.model_copy(update={"status": "active"})
        assert zs.status == "unstarted"
        assert updated.status == "active"

    def test_world_model_model_copy_deep_independent(self):
        wm = WorldModel(entities={"a": 1})
        copied = wm.model_copy(deep=True)
        copied.entities["b"] = 2
        assert "b" not in wm.entities

    def test_interaction_state_model_copy_leaves_original_unchanged(self):
        ia = InteractionState(active_zone_id="lr", turn_count=5)
        updated = ia.model_copy(update={"turn_count": 6})
        assert ia.turn_count == 5
        assert updated.turn_count == 6


# ══════════════════════════════════════════════════════════════════════════════
# Group P — Cross-cutting: edge cases and defensive scenarios
# ══════════════════════════════════════════════════════════════════════════════


class TestEdgeCases:

    def test_merge_world_model_both_empty_returns_valid_world_model(self):
        result = merge_world_model(WorldModel(), WorldModel())
        assert isinstance(result, WorldModel)
        assert result.current_extraction is None
        assert result.entities == {}
        assert result.zone_sessions is None

    def test_merge_metadata_both_empty_returns_valid_metadata(self):
        result = merge_metadata(ExecutionMetadata(), ExecutionMetadata())
        assert isinstance(result, ExecutionMetadata)
        assert result.llm_calls == 0

    def test_merge_zone_session_empty_dict_update(self):
        current = _zs(
            status="active",
            user_label="Living Room",
            zone_request={"light": "low"},
            turn_activated=2,
        )
        result = _merge_zone_session(current, {})
        assert result.status == "active"
        assert result.user_label == "Living Room"
        assert result.zone_request == {"light": "low"}
        assert result.turn_activated == 2

    def test_world_model_construction_with_all_defaults(self):
        wm = WorldModel()
        assert wm.images is None
        assert wm.zone_sessions is None
        assert wm.current_extraction is None
        assert wm.placement_slots is None
        assert wm.plant_candidates is None
        assert wm.plant_placement is None
        assert wm.inpainted_images is None
        assert wm.entities == {}
        assert wm.constraints == {}
        assert wm.result_history == []
        assert wm.extraction_history == {}
        assert wm.zones_surface_objects_bbox == {}

    def test_zone_session_with_empty_recommendation_history_default(self):
        zs = ZoneSession(zone_id="lr")
        assert zs.recommendation_history == []
        assert isinstance(zs.recommendation_history, list)

    def test_large_recommendation_history_preserved(self):
        # history = [{"plants": [f"Plant {i}"]} for i in range(20)]
        # zs = _zs(recommendation_history=history)
        # result = _merge_zone_session(zs, {"current_recommendation": {"plants": ["New"]}})
        # assert len(result.recommendation_history) == 21
        # assert result.current_recommendation == {"plants": ["New"]}
        
        history = [{"plants": [f"Plant {i}"]} for i in range(20)]
        # Must have a current_recommendation to rotate — otherwise nothing is added
        zs = _zs(
            recommendation_history=history,
            current_recommendation={"plants": ["Existing"]},  # ← this gets rotated
        )
        result = _merge_zone_session(zs, {"current_recommendation": {"plants": ["New"]}})
        assert len(result.recommendation_history) == 21  # 20 prior + 1 rotated
        assert result.current_recommendation == {"plants": ["New"]}
        assert {"plants": ["Existing"]} in result.recommendation_history

    def test_merge_world_model_many_zones(self):
        """Merge with many zone sessions — all preserved."""
        sessions = {f"zone_{i}": _zs(f"zone_{i}") for i in range(10)}
        current = WorldModel(zone_sessions=sessions)
        update = WorldModel(
            zone_sessions={"zone_0": _zs("zone_0", status="active")}
        )
        result = merge_world_model(current, update)
        assert len(result.zone_sessions) == 10
        assert result.zone_sessions["zone_0"].status == "active"
        assert result.zone_sessions["zone_1"].status == "unstarted"

    def test_pending_pushback_zero_count_accepted(self):
        """pushback_count=0 is technically valid (not restricted by Pydantic)."""
        pb = PendingPushback(
            request_summary="test",
            pushback_category="SURVIVAL_RISK",
            pushback_count=0,
        )
        assert pb.pushback_count == 0

    def test_turn_extraction_default_used_when_not_passed(self):
        te = TurnExtraction()
        assert te.query_relation == "continuation"
        assert te.new_image_detected is False
        assert te.raw_result is None
        assert te.target_zone_id is None

    def test_session_context_full_construction(self):
        sc = SessionContext(
            user_id="user_abc",
            tier="premium",
            preferences={"style": "minimalist", "budget": "high"},
        )
        assert sc.user_id == "user_abc"
        assert sc.tier == "premium"
        assert sc.preferences["style"] == "minimalist"

    def test_world_model_zones_surface_objects_bbox_default_factory(self):
        wm1 = WorldModel()
        wm2 = WorldModel()
        wm1.zones_surface_objects_bbox["lr"] = {"sofa": [0, 0, 100, 100]}
        assert "lr" not in wm2.zones_surface_objects_bbox

    def test_merge_world_model_preserves_result_history_across_multiple_recs(self):
        recs = [{"plants": [f"Plant {i}"]} for i in range(5)]
        wm = WorldModel()
        for rec in recs:
            wm = merge_world_model(wm, WorldModel(current_recommendation=rec))
        # After 5 recommendations: 4 in history, 1 as current
        assert len(wm.result_history) == 4
        assert wm.current_recommendation == recs[-1]

    def test_merge_metadata_with_many_llm_calls(self):
        total = 0
        meta = ExecutionMetadata()
        for i in range(10):
            meta = merge_metadata(meta, ExecutionMetadata(llm_calls=i + 1))
            total += i + 1
        assert meta.llm_calls == total

    def test_zone_session_image_index_int_zero_preserved_through_merge(self):
        """image_index=0 is falsy — must NOT be skipped in merge logic."""
        current = _zs(image_index=None)
        update = {"image_index": 0}
        result = _merge_zone_session(current, update)
        assert result.image_index == 0

    def test_interaction_state_pending_zones_independent_across_instances(self):
        ia1 = InteractionState()
        ia2 = InteractionState()
        ia1.pending_zones.append({"zone_id": "lr"})
        assert ia2.pending_zones == []
