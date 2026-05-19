"""
test_cleanup_node — Comprehensive pytest test suite for cleanup_node.py

All tests pure Python. No LangGraph execution, no LLM.
"""

from __future__ import annotations

import pytest
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.nodes.cleanup_node import cleanup_node
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SessionContext,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
)


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures & helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_state(
    active_zone_id: str | None = "lr",
    turn_count: int = 1,
    plant_candidates: dict | None = None,
    plant_placement: dict | None = None,
    placement_slots: dict | None = None,
    inpainted_images: dict | None = None,
    zones_surface_objects_bbox: dict | None = None,
    zone_sessions: dict | None = None,
    current_extraction: dict | None = None,
    last_tool_agent_error: dict | None = None,
    turn_extraction=None,
) -> dict:
    wm_kwargs: dict = dict(constraints={}, extraction_history={})
    if plant_candidates is not None:
        wm_kwargs["plant_candidates"] = plant_candidates
    if plant_placement is not None:
        wm_kwargs["plant_placement"] = plant_placement
    if placement_slots is not None:
        wm_kwargs["placement_slots"] = placement_slots
    if inpainted_images is not None:
        wm_kwargs["inpainted_images"] = inpainted_images
    if zones_surface_objects_bbox is not None:
        wm_kwargs["zones_surface_objects_bbox"] = zones_surface_objects_bbox
    if zone_sessions is not None:
        wm_kwargs["zone_sessions"] = zone_sessions
    if current_extraction is not None:
        wm_kwargs["current_extraction"] = current_extraction

    return {
        "messages": [HumanMessage(content="test")],
        "session": SessionContext(),
        "interaction": InteractionState(
            turn_count=turn_count,
            active_zone_id=active_zone_id,
        ),
        "turn_extraction": turn_extraction or TurnExtraction(),
        "world_model": WorldModel(**wm_kwargs),
        "metadata": ExecutionMetadata(),
        "last_tool_agent_error": last_tool_agent_error,
    }


_CONFIG = RunnableConfig()


# ══════════════════════════════════════════════════════════════════════════════
# TestTurnExtraction
# ══════════════════════════════════════════════════════════════════════════════


class TestTurnExtraction:
    def test_turn_extraction_reset_to_none(self):
        state = _make_state(turn_extraction=TurnExtraction(query_relation="refinement"))
        result = cleanup_node(state, _CONFIG)
        assert result["turn_extraction"] is None

    def test_turn_extraction_none_stays_none(self):
        state = _make_state()
        state["turn_extraction"] = None
        result = cleanup_node(state, _CONFIG)
        assert result["turn_extraction"] is None


# ══════════════════════════════════════════════════════════════════════════════
# TestLastToolAgentError
# ══════════════════════════════════════════════════════════════════════════════


class TestLastToolAgentError:
    def test_last_tool_agent_error_reset_to_none(self):
        state = _make_state(last_tool_agent_error={"tool": "search", "code": "TIMEOUT"})
        result = cleanup_node(state, _CONFIG)
        assert result["last_tool_agent_error"] is None

    def test_last_tool_agent_error_none_stays_none(self):
        state = _make_state(last_tool_agent_error=None)
        result = cleanup_node(state, _CONFIG)
        assert result["last_tool_agent_error"] is None


# ══════════════════════════════════════════════════════════════════════════════
# TestTurnCount
# ══════════════════════════════════════════════════════════════════════════════


class TestTurnCount:
    def test_turn_count_incremented_by_one(self):
        state = _make_state(turn_count=1)
        result = cleanup_node(state, _CONFIG)
        assert result["interaction"].turn_count == 2

    def test_turn_count_incremented_from_higher_value(self):
        state = _make_state(turn_count=5)
        result = cleanup_node(state, _CONFIG)
        assert result["interaction"].turn_count == 6

    def test_turn_count_incremented_even_with_no_active_zone(self):
        state = _make_state(active_zone_id=None, turn_count=3)
        result = cleanup_node(state, _CONFIG)
        assert result["interaction"].turn_count == 4


# ══════════════════════════════════════════════════════════════════════════════
# TestPlantCandidatesCleanup
# ══════════════════════════════════════════════════════════════════════════════


class TestPlantCandidatesCleanup:
    def test_plant_candidates_active_zone_cleared(self):
        state = _make_state(
            active_zone_id="lr",
            plant_candidates={"lr": [{"plant_id": "p1"}], "office": [{"plant_id": "p2"}]},
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_candidates is not None
        assert "lr" not in wm.plant_candidates
        assert "office" in wm.plant_candidates

    def test_plant_candidates_other_zones_preserved(self):
        state = _make_state(
            active_zone_id="lr",
            plant_candidates={
                "lr": [{"plant_id": "p1"}],
                "office": [{"plant_id": "p2"}],
                "bedroom": [{"plant_id": "p3"}],
            },
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert "office" in wm.plant_candidates
        assert "bedroom" in wm.plant_candidates
        assert len(wm.plant_candidates) == 2

    def test_plant_candidates_none_stays_none(self):
        state = _make_state(plant_candidates=None)
        result = cleanup_node(state, _CONFIG)
        # WorldModel returned with no plant_candidates kwarg → default None
        wm = result["world_model"]
        assert wm.plant_candidates is None

    def test_plant_candidates_empty_stays_empty(self):
        state = _make_state(plant_candidates={})
        result = cleanup_node(state, _CONFIG)
        # Empty dict is falsy — guard skips it, no change detected
        wm = result["world_model"]
        assert wm.plant_candidates is None  # WorldModel() default

    def test_plant_candidates_zone_not_present_no_change(self):
        state = _make_state(
            active_zone_id="lr",
            plant_candidates={"office": [{"plant_id": "p2"}]},
        )
        result = cleanup_node(state, _CONFIG)
        # lr not in candidates — no new dict built — identity unchanged
        wm = result["world_model"]
        assert wm.plant_candidates is None  # WorldModel() default — field not in wm_kwargs

    def test_plant_candidates_no_active_zone_no_change(self):
        state = _make_state(
            active_zone_id=None,
            plant_candidates={"lr": [{"plant_id": "p1"}]},
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_candidates is None  # WorldModel() default


# ══════════════════════════════════════════════════════════════════════════════
# TestPlantPlacementCleanup
# ══════════════════════════════════════════════════════════════════════════════


class TestPlantPlacementCleanup:
    def test_plant_placement_active_zone_cleared(self):
        state = _make_state(
            active_zone_id="lr",
            plant_placement={"lr": {"p1": "corner"}, "office": {"p2": "shelf"}},
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_placement is not None
        assert "lr" not in wm.plant_placement
        assert "office" in wm.plant_placement

    def test_plant_placement_other_zones_preserved(self):
        state = _make_state(
            active_zone_id="lr",
            plant_placement={
                "lr": {"p1": "corner"},
                "office": {"p2": "shelf"},
            },
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_placement["office"] == {"p2": "shelf"}

    def test_plant_placement_none_stays_none(self):
        state = _make_state(plant_placement=None)
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_placement is None

    def test_plant_placement_no_active_zone_no_change(self):
        state = _make_state(
            active_zone_id=None,
            plant_placement={"lr": {"p1": "corner"}},
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.plant_placement is None  # WorldModel() default


# ══════════════════════════════════════════════════════════════════════════════
# TestPersistentFieldsNotCleared
# ══════════════════════════════════════════════════════════════════════════════


class TestPersistentFieldsNotCleared:
    """
    Verify that persistent fields are NOT included in cleanup_node's return.
    The returned WorldModel() has these as None (defaults), so the reducer
    will skip them and preserve the existing values.
    """

    def test_placement_slots_not_cleared(self):
        state = _make_state(placement_slots={"lr": {"corner": {"x": 1}}})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.placement_slots is None  # not in return → reducer preserves existing

    def test_inpainted_images_not_cleared(self):
        state = _make_state(inpainted_images={"lr": {"url": "https://rendered.jpg"}})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.inpainted_images is None

    def test_zones_surface_bbox_not_cleared(self):
        state = _make_state(zones_surface_objects_bbox={"lr": {"sofa": {"x": 0}}})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.zones_surface_objects_bbox == {}  # Field default is dict

    def test_zone_sessions_not_cleared(self):
        state = _make_state(
            zone_sessions={"lr": ZoneSession(zone_id="lr", status="active")}
        )
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.zone_sessions is None  # not in return

    def test_current_extraction_not_cleared(self):
        state = _make_state(current_extraction={"zones": [{"zone_id": "lr"}]})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.current_extraction is None  # not in return

    def test_entities_not_cleared(self):
        state = _make_state()
        state["world_model"] = WorldModel(entities={"Snake Plant": True})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.entities == {}  # WorldModel() default

    def test_constraints_not_cleared(self):
        state = _make_state()
        state["world_model"] = WorldModel(constraints={"pet_safe": True})
        result = cleanup_node(state, _CONFIG)
        wm = result["world_model"]
        assert wm.constraints == {}  # WorldModel() default


# ══════════════════════════════════════════════════════════════════════════════
# TestMetadata
# ══════════════════════════════════════════════════════════════════════════════


class TestMetadata:
    def test_metadata_includes_cleanup_node(self):
        state = _make_state()
        result = cleanup_node(state, _CONFIG)
        assert result["metadata"].tools_called == ["cleanup_node"]


# ══════════════════════════════════════════════════════════════════════════════
# TestReturnStructure
# ══════════════════════════════════════════════════════════════════════════════


class TestReturnStructure:
    def test_all_expected_keys_present(self):
        state = _make_state()
        result = cleanup_node(state, _CONFIG)
        expected_keys = {
            "turn_extraction",
            "last_tool_agent_error",
            "interaction",
            "world_model",
            "metadata",
        }
        assert set(result.keys()) == expected_keys

    def test_interaction_is_interaction_state_instance(self):
        state = _make_state()
        result = cleanup_node(state, _CONFIG)
        assert isinstance(result["interaction"], InteractionState)

    def test_world_model_is_worldmodel_instance(self):
        state = _make_state()
        result = cleanup_node(state, _CONFIG)
        assert isinstance(result["world_model"], WorldModel)


# ══════════════════════════════════════════════════════════════════════════════
# TestContinuationTurn
# ══════════════════════════════════════════════════════════════════════════════


class TestContinuationTurn:
    def test_continuation_turn_no_candidates_no_placement(self):
        """Simulates a continuation turn where no tools were called."""
        state = _make_state(
            active_zone_id="lr",
            turn_count=2,
            plant_candidates=None,
            plant_placement=None,
        )
        result = cleanup_node(state, _CONFIG)
        assert result["interaction"].turn_count == 3
        assert result["turn_extraction"] is None
        assert result["last_tool_agent_error"] is None
        # No changes to world_model — empty WorldModel()
        wm = result["world_model"]
        assert wm.plant_candidates is None
        assert wm.plant_placement is None


# ══════════════════════════════════════════════════════════════════════════════
# TestFullTurnSimulation
# ══════════════════════════════════════════════════════════════════════════════


class TestFullTurnSimulation:
    def test_after_recommendation_turn(self):
        """Simulates a complete recommendation turn with all ephemeral data."""
        state = _make_state(
            active_zone_id="lr",
            turn_count=3,
            plant_candidates={"lr": [{"plant_id": "p1"}, {"plant_id": "p2"}]},
            plant_placement={"lr": {"p1": "corner", "p2": "shelf"}},
            placement_slots={"lr": {"corner": {"x": 1}, "shelf": {"x": 2}}},
            inpainted_images={"lr": {"url": "https://rendered.jpg"}},
            last_tool_agent_error={"tool": "search", "code": "SLOW"},
            turn_extraction=TurnExtraction(query_relation="refinement"),
        )

        result = cleanup_node(state, _CONFIG)

        # Ephemeral — cleared
        assert result["turn_extraction"] is None
        assert result["last_tool_agent_error"] is None
        assert result["interaction"].turn_count == 4

        wm = result["world_model"]
        # plant_candidates: lr entry removed
        assert wm.plant_candidates is not None
        assert "lr" not in wm.plant_candidates
        # plant_placement: lr entry removed
        assert wm.plant_placement is not None
        assert "lr" not in wm.plant_placement

        # Persistent — not in return (reducer preserves existing)
        assert wm.placement_slots is None
        assert wm.inpainted_images is None
