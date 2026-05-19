"""
Unit tests for recommender/agents/supervisor/state.py

Tests all sub-models, reducer functions, and the SupervisorState TypedDict.
Groups 1-10 as specified in the PRD.
"""
import pytest
from recommender.agents.supervisor.state import (
    SessionContext,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ExecutionMetadata,
    merge_world_model,
    merge_metadata,
    SupervisorState,
)


# ══════════════════════════════════════════════════════════════════════════════
# Group 1 — merge_world_model: current_extraction
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelCurrentExtraction:
    """Test merge_world_model behavior for current_extraction field."""

    def test_update_with_extraction_replaces_current(self):
        """Test 1.1 — update with extraction replaces current."""
        current = WorldModel(current_extraction={"zones": [{"zone_id": "living_room"}]})
        update = WorldModel(current_extraction={"zones": [{"zone_id": "bedroom"}]})
        result = merge_world_model(current, update)
        assert result.current_extraction == {"zones": [{"zone_id": "bedroom"}]}

    def test_update_with_none_preserves_current(self):
        """Test 1.2 — update with None preserves current."""
        current = WorldModel(current_extraction={"zones": [{"zone_id": "living_room"}]})
        update = WorldModel(current_extraction=None)
        result = merge_world_model(current, update)
        assert result.current_extraction == {"zones": [{"zone_id": "living_room"}]}

    def test_both_none_remains_none(self):
        """Test 1.3 — both None remains None."""
        current = WorldModel(current_extraction=None)
        update = WorldModel(current_extraction=None)
        result = merge_world_model(current, update)
        assert result.current_extraction is None


# ══════════════════════════════════════════════════════════════════════════════
# Group 2 — merge_world_model: extraction_history
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelExtractionHistory:
    """Test merge_world_model behavior for extraction_history field."""

    def test_new_key_is_added(self):
        """Test 2.1 — new key is added."""
        current = WorldModel(extraction_history={"1": {"zones": []}})
        update = WorldModel(extraction_history={"3": {"zones": [{"zone_id": "office"}]}})
        result = merge_world_model(current, update)
        assert "1" in result.extraction_history
        assert "3" in result.extraction_history

    def test_update_wins_on_key_conflict(self):
        """Test 2.2 — update wins on key conflict."""
        current = WorldModel(extraction_history={"1": {"zones": [{"zone_id": "old"}]}})
        update = WorldModel(extraction_history={"1": {"zones": [{"zone_id": "new"}]}})
        result = merge_world_model(current, update)
        assert result.extraction_history["1"] == {"zones": [{"zone_id": "new"}]}

    def test_empty_update_dict_preserves_current(self):
        """Test 2.3 — empty update dict preserves current."""
        current = WorldModel(extraction_history={"1": {"zones": []}})
        update = WorldModel(extraction_history={})
        result = merge_world_model(current, update)
        assert result.extraction_history == {"1": {"zones": []}}


# ══════════════════════════════════════════════════════════════════════════════
# Group 3 — merge_world_model: zone_image_hashes
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelZoneImageHashes:
    """Test merge_world_model behavior for zone_image_hashes field."""

    def test_new_zone_added(self):
        """Test 3.1 — new zone added."""
        current = WorldModel(zone_image_hashes={"living_room": "hash_a"})
        update = WorldModel(zone_image_hashes={"bedroom": "hash_b"})
        result = merge_world_model(current, update)
        assert result.zone_image_hashes == {"living_room": "hash_a", "bedroom": "hash_b"}

    def test_existing_zone_hash_updated(self):
        """Test 3.2 — existing zone hash updated."""
        current = WorldModel(zone_image_hashes={"living_room": "hash_a"})
        update = WorldModel(zone_image_hashes={"living_room": "hash_b"})
        result = merge_world_model(current, update)
        assert result.zone_image_hashes["living_room"] == "hash_b"

    def test_empty_update_preserves_current(self):
        """Test 3.3 — empty update preserves current."""
        current = WorldModel(zone_image_hashes={"living_room": "hash_a"})
        update = WorldModel(zone_image_hashes={})
        result = merge_world_model(current, update)
        assert result.zone_image_hashes == {"living_room": "hash_a"}


# ══════════════════════════════════════════════════════════════════════════════
# Group 4 — merge_world_model: image_analysis
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelImageAnalysis:
    """Test merge_world_model behavior for image_analysis field."""

    def test_update_with_analysis_replaces_current(self):
        """Test 4.1 — update with analysis replaces current."""
        current = WorldModel(image_analysis={"light_level": "low"})
        update = WorldModel(image_analysis={"light_level": "bright_indirect"})
        result = merge_world_model(current, update)
        assert result.image_analysis == {"light_level": "bright_indirect"}

    def test_update_with_none_preserves_current(self):
        """Test 4.2 — update with None preserves current."""
        current = WorldModel(image_analysis={"light_level": "low"})
        update = WorldModel(image_analysis=None)
        result = merge_world_model(current, update)
        assert result.image_analysis == {"light_level": "low"}


# ══════════════════════════════════════════════════════════════════════════════
# Group 5 — merge_world_model: current_recommendation and result_history
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelRecommendation:
    """Test merge_world_model behavior for recommendation and history fields."""

    def test_new_recommendation_rotates_old_into_history(self):
        """Test 5.1 — new recommendation rotates old into history."""
        current = WorldModel(
            current_recommendation={"plants": ["Snake Plant"]},
            result_history=[],
        )
        update = WorldModel(current_recommendation={"plants": ["Pothos"]})
        result = merge_world_model(current, update)
        assert result.current_recommendation == {"plants": ["Pothos"]}
        assert len(result.result_history) == 1
        assert result.result_history[0] == {"plants": ["Snake Plant"]}

    def test_history_accumulates_across_multiple_recommendations(self):
        """Test 5.2 — history accumulates across multiple recommendations."""
        current = WorldModel(
            current_recommendation={"plants": ["Pothos"]},
            result_history=[{"plants": ["Snake Plant"]}],
        )
        update = WorldModel(current_recommendation={"plants": ["ZZ Plant"]})
        result = merge_world_model(current, update)
        assert result.current_recommendation == {"plants": ["ZZ Plant"]}
        assert len(result.result_history) == 2
        assert result.result_history[0] == {"plants": ["Snake Plant"]}
        assert result.result_history[1] == {"plants": ["Pothos"]}

    def test_first_recommendation_with_no_prior_does_not_append(self):
        """Test 5.3 — first recommendation with no prior does not append to history."""
        current = WorldModel(
            current_recommendation=None,
            result_history=[],
        )
        update = WorldModel(current_recommendation={"plants": ["Snake Plant"]})
        result = merge_world_model(current, update)
        assert result.current_recommendation == {"plants": ["Snake Plant"]}
        assert result.result_history == []

    def test_update_with_none_recommendation_preserves_current(self):
        """Test 5.4 — update with None recommendation preserves current."""
        current = WorldModel(
            current_recommendation={"plants": ["Snake Plant"]},
            result_history=[],
        )
        update = WorldModel(current_recommendation=None)
        result = merge_world_model(current, update)
        assert result.current_recommendation == {"plants": ["Snake Plant"]}
        assert result.result_history == []

    def test_result_history_direct_update_is_ignored(self):
        """Test 5.5 — result_history direct update in update object is ignored."""
        # result_history should only grow via recommendation rotation
        # A node returning result_history directly in its update must not overwrite
        current = WorldModel(
            current_recommendation={"plants": ["Snake Plant"]},
            result_history=[{"plants": ["old"]}],
        )
        update = WorldModel(
            result_history=[],  # node tried to clear it — must be ignored
            current_recommendation=None,  # no new recommendation
        )
        result = merge_world_model(current, update)
        assert result.result_history == [{"plants": ["old"]}]


# ══════════════════════════════════════════════════════════════════════════════
# Group 6 — merge_world_model: entities and constraints
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelEntitiesConstraints:
    """Test merge_world_model behavior for entities and constraints fields."""

    def test_entities_accumulate_across_updates(self):
        """Test 6.1 — entities accumulate across updates."""
        current = WorldModel(entities={"Snake Plant": True})
        update = WorldModel(entities={"Pothos": True})
        result = merge_world_model(current, update)
        assert result.entities == {"Snake Plant": True, "Pothos": True}

    def test_entity_update_wins_on_key_conflict(self):
        """Test 6.2 — entity update wins on key conflict."""
        current = WorldModel(entities={"Snake Plant": {"zone": "corner"}})
        update = WorldModel(entities={"Snake Plant": {"zone": "shelf"}})
        result = merge_world_model(current, update)
        assert result.entities["Snake Plant"] == {"zone": "shelf"}

    def test_empty_entities_update_preserves_current(self):
        """Test 6.3 — empty entities update preserves current."""
        current = WorldModel(entities={"Snake Plant": True})
        update = WorldModel(entities={})
        result = merge_world_model(current, update)
        assert result.entities == {"Snake Plant": True}

    def test_constraints_accumulate(self):
        """Test 6.4 — constraints accumulate."""
        current = WorldModel(constraints={"pet_safe": True})
        update = WorldModel(constraints={"budget": "low"})
        result = merge_world_model(current, update)
        assert result.constraints == {"pet_safe": True, "budget": "low"}

    def test_constraint_update_wins_on_conflict(self):
        """Test 6.5 — constraint update wins on conflict."""
        current = WorldModel(constraints={"budget": "low"})
        update = WorldModel(constraints={"budget": "medium"})
        result = merge_world_model(current, update)
        assert result.constraints["budget"] == "medium"


# ══════════════════════════════════════════════════════════════════════════════
# Group 7 — merge_world_model: immutability
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeWorldModelImmutability:
    """Test that merge_world_model does not mutate input objects."""

    def test_original_current_object_is_not_mutated(self):
        """Test 7.1 — original current object is not mutated."""
        current = WorldModel(entities={"Snake Plant": True})
        update = WorldModel(entities={"Pothos": True})
        original_entities = dict(current.entities)
        merge_world_model(current, update)
        assert current.entities == original_entities  # current unchanged

    def test_original_update_object_is_not_mutated(self):
        """Test 7.2 — original update object is not mutated."""
        update = WorldModel(entities={"Pothos": True})
        original_update_entities = dict(update.entities)
        current = WorldModel()
        merge_world_model(current, update)
        assert update.entities == original_update_entities  # update unchanged


# ══════════════════════════════════════════════════════════════════════════════
# Group 8 — merge_metadata
# ══════════════════════════════════════════════════════════════════════════════


class TestMergeMetadata:
    """Test merge_metadata behavior for all fields."""

    def test_tools_called_appends(self):
        """Test 8.1 — tools_called appends."""
        current = ExecutionMetadata(tools_called=["search_plants"])
        update = ExecutionMetadata(tools_called=["strategise_placement"])
        result = merge_metadata(current, update)
        assert result.tools_called == ["search_plants", "strategise_placement"]

    def test_tools_called_empty_update_appends_nothing(self):
        """Test 8.2 — tools_called empty update appends nothing."""
        current = ExecutionMetadata(tools_called=["search_plants"])
        update = ExecutionMetadata(tools_called=[])
        result = merge_metadata(current, update)
        assert result.tools_called == ["search_plants"]

    def test_llm_calls_are_summed(self):
        """Test 8.3 — llm_calls are summed."""
        current = ExecutionMetadata(llm_calls=2)
        update = ExecutionMetadata(llm_calls=1)
        result = merge_metadata(current, update)
        assert result.llm_calls == 3

    def test_tool_durations_ms_merges(self):
        """Test 8.4 — tool_durations_ms merges."""
        current = ExecutionMetadata(tool_durations_ms={"search_plants": 340})
        update = ExecutionMetadata(tool_durations_ms={"strategise_placement": 1200})
        result = merge_metadata(current, update)
        assert result.tool_durations_ms == {"search_plants": 340, "strategise_placement": 1200}

    def test_tool_durations_ms_update_wins_on_conflict(self):
        """Test 8.5 — tool_durations_ms update wins on conflict."""
        current = ExecutionMetadata(tool_durations_ms={"search_plants": 340})
        update = ExecutionMetadata(tool_durations_ms={"search_plants": 400})
        result = merge_metadata(current, update)
        assert result.tool_durations_ms["search_plants"] == 400

    def test_last_error_takes_update_when_present(self):
        """Test 8.6 — last_error takes update when present."""
        current = ExecutionMetadata(last_error="prior error")
        update = ExecutionMetadata(last_error="new error")
        result = merge_metadata(current, update)
        assert result.last_error == "new error"

    def test_last_error_keeps_current_when_update_is_none(self):
        """Test 8.7 — last_error keeps current when update is None."""
        current = ExecutionMetadata(last_error="prior error")
        update = ExecutionMetadata(last_error=None)
        result = merge_metadata(current, update)
        assert result.last_error == "prior error"

    def test_both_last_error_none_stays_none(self):
        """Test 8.8 — both last_error None stays None."""
        current = ExecutionMetadata(last_error=None)
        update = ExecutionMetadata(last_error=None)
        result = merge_metadata(current, update)
        assert result.last_error is None


# ══════════════════════════════════════════════════════════════════════════════
# Group 9 — SupervisorState structure
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorStateStructure:
    """Test SupervisorState TypedDict and sub-model defaults."""

    def test_can_instantiate_with_all_fields(self):
        """Test 9.1 — can instantiate with all fields."""
        state = SupervisorState(
            messages=[],
            session=SessionContext(),
            interaction=InteractionState(),
            turn_extraction=None,
            world_model=WorldModel(),
            metadata=ExecutionMetadata(),
        )
        assert state["messages"] == []
        assert state["world_model"].current_extraction is None
        assert state["metadata"].llm_calls == 0

    def test_world_model_defaults_are_correct(self):
        """Test 9.2 — WorldModel defaults are correct."""
        wm = WorldModel()
        assert wm.current_extraction is None
        assert wm.extraction_history == {}
        assert wm.zone_image_hashes == {}
        assert wm.image_analysis is None
        assert wm.current_recommendation is None
        assert wm.result_history == []
        assert wm.entities == {}
        assert wm.constraints == {}

    def test_interaction_state_defaults_are_correct(self):
        """Test 9.3 — InteractionState defaults are correct."""
        i = InteractionState()
        assert i.intent is None
        assert i.query_relation is None
        assert i.turn_count == 1
        assert i.clarification_needed is False
        assert i.clarification_question is None
        assert i.active_zone_ids == []

    def test_turn_extraction_defaults_are_correct(self):
        """Test 9.4 — TurnExtraction defaults are correct."""
        te = TurnExtraction()
        assert te.raw_result is None
        assert te.query_relation == "continuation"
        assert te.switch_back_to_turn is None
        assert te.new_image_detected is False
        assert te.active_zone_image_changed is None
        assert te.current_image_hash is None

    def test_execution_metadata_defaults_are_correct(self):
        """Test 9.5 — ExecutionMetadata defaults are correct."""
        m = ExecutionMetadata()
        assert m.tools_called == []
        assert m.tool_durations_ms == {}
        assert m.llm_calls == 0
        assert m.last_error is None

    def test_session_context_tier_literal_validation(self):
        """Test 9.6 — SessionContext tier literal validation."""
        # valid tiers must not raise
        SessionContext(tier="anonymous")
        SessionContext(tier="free")
        SessionContext(tier="premium")

        # invalid tier must raise ValidationError
        with pytest.raises(Exception):
            SessionContext(tier="enterprise")

    def test_turn_extraction_query_relation_literal_validation(self):
        """Test 9.7 — TurnExtraction query_relation literal validation."""
        # valid values must not raise
        TurnExtraction(query_relation="continuation")
        TurnExtraction(query_relation="refinement")
        TurnExtraction(query_relation="new_context")
        TurnExtraction(query_relation="context_switch_back")

        # invalid value must raise ValidationError
        with pytest.raises(Exception):
            TurnExtraction(query_relation="unknown")


# ══════════════════════════════════════════════════════════════════════════════
# Group 10 — Composite scenario tests
# ══════════════════════════════════════════════════════════════════════════════


class TestCompositeScenarios:
    """Test multi-step merge sequences that simulate real conversation turns."""

    def test_two_turn_recommendation_flow(self):
        """Test 10.1 — Two-turn recommendation flow."""
        # Turn 1: first recommendation arrives
        wm = WorldModel()
        update_1 = WorldModel(
            current_recommendation={"plants": ["Snake Plant"]},
            entities={"Snake Plant": True},
            constraints={"pet_safe": True},
        )
        wm = merge_world_model(wm, update_1)

        assert wm.current_recommendation == {"plants": ["Snake Plant"]}
        assert wm.result_history == []
        assert wm.entities == {"Snake Plant": True}
        assert wm.constraints == {"pet_safe": True}

        # Turn 2: follow-up, new recommendation
        update_2 = WorldModel(
            current_recommendation={"plants": ["Pothos"]},
            entities={"Pothos": True},
        )
        wm = merge_world_model(wm, update_2)

        assert wm.current_recommendation == {"plants": ["Pothos"]}
        assert len(wm.result_history) == 1
        assert wm.result_history[0] == {"plants": ["Snake Plant"]}
        assert wm.entities == {"Snake Plant": True, "Pothos": True}
        assert wm.constraints == {"pet_safe": True}  # carried forward

    def test_context_switch_stores_then_restores_extraction(self):
        """Test 10.2 — Context switch stores then restores extraction."""
        # Turn 1: extraction for living room
        wm = WorldModel()
        update_1 = WorldModel(
            current_extraction={"zones": [{"zone_id": "living_room"}]},
        )
        wm = merge_world_model(wm, update_1)
        living_room_extraction = wm.current_extraction

        # Turn 2: new context — store living room in history, switch to office
        update_2 = WorldModel(
            current_extraction={"zones": [{"zone_id": "office"}]},
            extraction_history={"1": living_room_extraction},
        )
        wm = merge_world_model(wm, update_2)

        assert wm.current_extraction == {"zones": [{"zone_id": "office"}]}
        assert "1" in wm.extraction_history
        assert wm.extraction_history["1"] == {"zones": [{"zone_id": "living_room"}]}

        # Turn 3: switch back — restore living room from history
        restored = wm.extraction_history["1"]
        update_3 = WorldModel(
            current_extraction=restored,
        )
        wm = merge_world_model(wm, update_3)

        assert wm.current_extraction == {"zones": [{"zone_id": "living_room"}]}
        assert "1" in wm.extraction_history  # history still preserved

    def test_metadata_accumulates_across_react_loop_iterations(self):
        """Test 10.3 — metadata accumulates across ReAct loop iterations."""
        metadata = ExecutionMetadata()

        # Tool call 1
        metadata = merge_metadata(metadata, ExecutionMetadata(
            tools_called=["search_plants"],
            tool_durations_ms={"search_plants": 340},
            llm_calls=1,
        ))

        # Tool call 2
        metadata = merge_metadata(metadata, ExecutionMetadata(
            tools_called=["strategise_placement"],
            tool_durations_ms={"strategise_placement": 1200},
            llm_calls=1,
        ))

        # Final supervisor response (no tool call, just LLM)
        metadata = merge_metadata(metadata, ExecutionMetadata(
            llm_calls=1,
        ))

        assert metadata.tools_called == ["search_plants", "strategise_placement"]
        assert metadata.tool_durations_ms == {"search_plants": 340, "strategise_placement": 1200}
        assert metadata.llm_calls == 3
        assert metadata.last_error is None
