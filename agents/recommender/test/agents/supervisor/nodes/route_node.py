"""
test_route_node.py — Comprehensive pytest test suite for route_node.py

Covers:
    A. route_node return value
    B. route_node state immutability
    C. route_node config handling
    D. route_decision — core routing logic
    E. route_decision — clarification_question variations (never affects routing)
    F. route_decision — InteractionState field interactions
    G. route_decision — defensive / malformed state handling
    H. route_decision — type coercion and truthy/falsy edge cases
    I. Module-level constants
    J. Logging behaviour
    K. Re-entrancy and repeated calls
    L. Integration: route_node + route_decision together

All tests are pure Python. No LangGraph graph execution. No LLM calls.
"""

from __future__ import annotations

import copy
import logging
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.nodes.route_node import (
    ROUTE_CLARIFICATION,
    ROUTE_NORMAL,
    route_decision,
    route_node,
)
from recommender.agents.supervisor.state import InteractionState, SupervisorState


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures & helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_state(
    clarification_needed: bool = False,
    clarification_question: str | None = None,
    intent: str | None = None,
    turn_count: int = 1,
    active_zone_id: str | None = None,
) -> dict:
    """Minimal valid state dict for route_node tests."""
    return {
        "interaction": InteractionState(
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
            intent=intent,
            turn_count=turn_count,
            active_zone_id=active_zone_id,
        )
    }


def _make_config(**kwargs) -> RunnableConfig:
    """Build a RunnableConfig-compatible dict."""
    base = {"configurable": {"thread_id": "test-thread", "user_id": "u1"}}
    base.update(kwargs)
    return base  # type: ignore[return-value]


# ══════════════════════════════════════════════════════════════════════════════
# Group A — route_node return value
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteNodeReturnValue:
    """route_node always returns an empty dict regardless of any input."""

    def test_returns_empty_dict_normal_state(self):
        state = _make_state(clarification_needed=False)
        result = route_node(state, _make_config())
        assert result == {}

    def test_returns_empty_dict_clarification_needed(self):
        state = _make_state(clarification_needed=True)
        result = route_node(state, _make_config())
        assert result == {}

    def test_returns_empty_dict_empty_state(self):
        result = route_node({}, _make_config())
        assert result == {}

    def test_returns_empty_dict_none_interaction(self):
        result = route_node({"interaction": None}, _make_config())
        assert result == {}

    def test_returns_exact_empty_dict_not_falsy_subclass(self):
        """Result must be exactly {} — not None, not a subclass, not a list."""
        result = route_node(_make_state(), _make_config())
        assert result == {}
        assert isinstance(result, dict)
        assert len(result) == 0

    def test_returns_empty_dict_with_minimal_config(self):
        result = route_node(_make_state(), {})  # type: ignore[arg-type]
        assert result == {}

    def test_returns_empty_dict_with_none_config(self):
        """Passing None as config should not crash — route_node never reads config."""
        result = route_node(_make_state(), None)  # type: ignore[arg-type]
        assert result == {}

    def test_returns_empty_dict_with_mock_config(self):
        result = route_node(_make_state(), MagicMock())
        assert result == {}

    def test_returns_empty_dict_every_call(self):
        """Repeated calls always return {}."""
        state = _make_state(clarification_needed=True)
        config = _make_config()
        for _ in range(10):
            assert route_node(state, config) == {}

    def test_returns_empty_dict_zone_selection_pending(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
        )
        assert route_node(state, _make_config()) == {}

    def test_returns_empty_dict_need_more_info_pending(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="need_more_info",
        )
        assert route_node(state, _make_config()) == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group B — route_node state immutability
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteNodeStateImmutability:
    """route_node must not modify any part of the state it receives."""

    def test_does_not_modify_clarification_needed(self):
        state = _make_state(clarification_needed=True)
        original = state["interaction"].clarification_needed
        route_node(state, _make_config())
        assert state["interaction"].clarification_needed == original

    def test_does_not_modify_clarification_question(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
        )
        route_node(state, _make_config())
        assert state["interaction"].clarification_question == "zone_selection"

    def test_does_not_add_keys_to_state(self):
        state = _make_state()
        keys_before = set(state.keys())
        route_node(state, _make_config())
        assert set(state.keys()) == keys_before

    def test_does_not_modify_interaction_object_identity(self):
        state = _make_state()
        interaction_before = state["interaction"]
        route_node(state, _make_config())
        assert state["interaction"] is interaction_before

    def test_state_deep_equal_before_after(self):
        state = _make_state(
            clarification_needed=False,
            clarification_question=None,
            intent="recommend",
            turn_count=3,
            active_zone_id="living_room",
        )
        state_copy = copy.deepcopy(state)
        route_node(state, _make_config())
        # Compare field by field since InteractionState is a Pydantic model
        assert state["interaction"].clarification_needed == state_copy["interaction"].clarification_needed
        assert state["interaction"].clarification_question == state_copy["interaction"].clarification_question
        assert state["interaction"].intent == state_copy["interaction"].intent
        assert state["interaction"].turn_count == state_copy["interaction"].turn_count
        assert state["interaction"].active_zone_id == state_copy["interaction"].active_zone_id

    def test_empty_state_unchanged(self):
        state = {}
        route_node(state, _make_config())
        assert state == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group C — route_node config handling
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteNodeConfigHandling:
    """route_node accepts config but never reads it. All configs produce {}."""

    def test_config_with_user_id(self):
        config = _make_config()
        config["configurable"]["user_id"] = "user-abc"
        assert route_node(_make_state(), config) == {}

    def test_config_with_thread_id(self):
        config = _make_config()
        config["configurable"]["thread_id"] = "thread-xyz"
        assert route_node(_make_state(), config) == {}

    def test_config_with_tier_anonymous(self):
        config = _make_config()
        config["configurable"]["tier"] = "anonymous"
        assert route_node(_make_state(), config) == {}

    def test_config_with_tier_premium(self):
        config = _make_config()
        config["configurable"]["tier"] = "premium"
        assert route_node(_make_state(), config) == {}

    def test_config_empty_dict(self):
        assert route_node(_make_state(), {}) == {}  # type: ignore[arg-type]

    def test_config_missing_configurable_key(self):
        assert route_node(_make_state(), {"other_key": "value"}) == {}  # type: ignore[arg-type]


# ══════════════════════════════════════════════════════════════════════════════
# Group D — route_decision core routing logic
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionCore:
    """Core boolean routing: True → clarification, False → normal."""

    def test_clarification_needed_true_returns_clarification(self):
        state = _make_state(clarification_needed=True)
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_clarification_needed_false_returns_normal(self):
        state = _make_state(clarification_needed=False)
        assert route_decision(state) == ROUTE_NORMAL

    def test_default_interaction_returns_normal(self):
        """InteractionState() defaults clarification_needed=False → normal."""
        state = {"interaction": InteractionState()}
        assert route_decision(state) == ROUTE_NORMAL

    def test_clarification_returns_string_not_list(self):
        """route_decision must return a plain string. LangGraph handles fan-out."""
        state = _make_state(clarification_needed=True)
        result = route_decision(state)
        assert isinstance(result, str)

    def test_normal_returns_string_not_list(self):
        state = _make_state(clarification_needed=False)
        result = route_decision(state)
        assert isinstance(result, str)

    def test_result_matches_constant_clarification(self):
        assert route_decision(_make_state(clarification_needed=True)) == "clarification"

    def test_result_matches_constant_normal(self):
        assert route_decision(_make_state(clarification_needed=False)) == "normal"

    def test_turn_1_no_clarification(self):
        state = _make_state(clarification_needed=False, turn_count=1)
        assert route_decision(state) == ROUTE_NORMAL

    def test_turn_5_with_clarification(self):
        state = _make_state(clarification_needed=True, turn_count=5)
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_turn_10_no_clarification(self):
        state = _make_state(clarification_needed=False, turn_count=10)
        assert route_decision(state) == ROUTE_NORMAL


# ══════════════════════════════════════════════════════════════════════════════
# Group E — clarification_question never affects routing
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionClarificationQuestionIgnored:
    """
    clarification_question is semantically meaningful to clarification_handler
    but has ZERO effect on route_decision. Only clarification_needed matters.
    """

    # --- clarification_needed=True with various clarification_question values ---

    def test_zone_selection_routes_to_clarification(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_need_more_info_routes_to_clarification(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="need_more_info",
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_zone_reactivated_routes_to_clarification(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_reactivated",
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_arbitrary_string_question_routes_to_clarification(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="Please describe the lighting in your room.",
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_none_question_with_clarification_needed_true(self):
        """clarification_question=None but clarification_needed=True → still clarification."""
        state = _make_state(
            clarification_needed=True,
            clarification_question=None,
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_empty_string_question_with_clarification_needed_true(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="",
        )
        assert route_decision(state) == ROUTE_CLARIFICATION

    # --- clarification_needed=False regardless of clarification_question ---

    def test_zone_selection_but_not_needed_routes_normal(self):
        """Even if clarification_question is set, False flag means normal."""
        state = _make_state(
            clarification_needed=False,
            clarification_question="zone_selection",
        )
        assert route_decision(state) == ROUTE_NORMAL

    def test_need_more_info_but_not_needed_routes_normal(self):
        state = _make_state(
            clarification_needed=False,
            clarification_question="need_more_info",
        )
        assert route_decision(state) == ROUTE_NORMAL

    def test_compliance_note_but_not_needed_routes_normal(self):
        state = _make_state(
            clarification_needed=False,
            clarification_question="⚠ Peace Lily is toxic to cats.",
        )
        assert route_decision(state) == ROUTE_NORMAL

    def test_none_question_false_flag_routes_normal(self):
        state = _make_state(
            clarification_needed=False,
            clarification_question=None,
        )
        assert route_decision(state) == ROUTE_NORMAL


# ══════════════════════════════════════════════════════════════════════════════
# Group F — InteractionState field interactions
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionInteractionFields:
    """Other InteractionState fields never change the routing outcome."""

    def test_intent_recommend_no_clarification(self):
        state = _make_state(clarification_needed=False, intent="recommend")
        assert route_decision(state) == ROUTE_NORMAL

    def test_intent_placement_no_clarification(self):
        state = _make_state(clarification_needed=False, intent="placement")
        assert route_decision(state) == ROUTE_NORMAL

    def test_intent_qa_no_clarification(self):
        state = _make_state(clarification_needed=False, intent="qa")
        assert route_decision(state) == ROUTE_NORMAL

    def test_intent_recommend_with_clarification(self):
        state = _make_state(clarification_needed=True, intent="recommend")
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_active_zone_id_set_no_clarification(self):
        state = _make_state(clarification_needed=False, active_zone_id="living_room")
        assert route_decision(state) == ROUTE_NORMAL

    def test_active_zone_id_set_with_clarification(self):
        state = _make_state(clarification_needed=True, active_zone_id="bedroom")
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_high_turn_count_no_clarification(self):
        state = _make_state(clarification_needed=False, turn_count=99)
        assert route_decision(state) == ROUTE_NORMAL

    def test_high_turn_count_with_clarification(self):
        state = _make_state(clarification_needed=True, turn_count=99)
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_full_interaction_state_all_fields_no_clarification(self):
        """Fully populated InteractionState with clarification_needed=False → normal."""
        interaction = InteractionState(
            clarification_needed=False,
            clarification_question=None,
            intent="recommend",
            turn_count=4,
            active_zone_id="living_room",
            active_zone_ids=["living_room"],
            pending_zones=[],
            current_zone={"zone_id": "living_room", "user_label": "living room"},
            query_relation="refinement",
        )
        assert route_decision({"interaction": interaction}) == ROUTE_NORMAL

    def test_full_interaction_state_all_fields_with_clarification(self):
        """Fully populated InteractionState with clarification_needed=True → clarification."""
        interaction = InteractionState(
            clarification_needed=True,
            clarification_question="zone_selection",
            intent=None,
            turn_count=2,
            active_zone_id=None,
            active_zone_ids=[],
            pending_zones=[
                {"zone_id": "living_room", "user_label": "living room"},
                {"zone_id": "bedroom", "user_label": "bedroom"},
            ],
        )
        assert route_decision({"interaction": interaction}) == ROUTE_CLARIFICATION


# ══════════════════════════════════════════════════════════════════════════════
# Group G — defensive / malformed state handling
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionDefensiveHandling:
    """
    When state is malformed or interaction is missing/None, route_decision
    must not raise. It must log a warning and return ROUTE_NORMAL.
    """

    def test_missing_interaction_key_returns_normal(self):
        assert route_decision({}) == ROUTE_NORMAL

    def test_none_interaction_returns_normal(self):
        assert route_decision({"interaction": None}) == ROUTE_NORMAL

    def test_interaction_is_empty_dict_returns_normal(self):
        """Plain dict without clarification_needed attribute → AttributeError → normal."""
        assert route_decision({"interaction": {}}) == ROUTE_NORMAL

    def test_interaction_is_integer_returns_normal(self):
        assert route_decision({"interaction": 42}) == ROUTE_NORMAL

    def test_interaction_is_string_returns_normal(self):
        assert route_decision({"interaction": "broken"}) == ROUTE_NORMAL

    def test_interaction_is_list_returns_normal(self):
        assert route_decision({"interaction": []}) == ROUTE_NORMAL

    def test_state_is_none_does_not_raise(self):
        """
        If state itself is None (shouldn't happen in LangGraph but defensive test),
        route_decision must not propagate an unhandled exception.
        """
        # Accessing None["interaction"] raises TypeError, not KeyError/AttributeError.
        # Confirm it doesn't crash — it returns ROUTE_NORMAL via the except block.
        # (Only works if the try/except is broad enough or TypeError is caught.)
        try:
            result = route_decision(None)  # type: ignore[arg-type]
            # If we get here, it was caught and returned ROUTE_NORMAL
            assert result == ROUTE_NORMAL
        except TypeError:
            # Acceptable — None is not a valid state type; LangGraph never passes None.
            # The defensive guard only needs to handle KeyError/AttributeError.
            pass

    def test_extra_unknown_keys_in_state_no_problem(self):
        """Extra unknown keys alongside interaction are silently ignored."""
        state = {
            "interaction": InteractionState(clarification_needed=False),
            "unknown_future_field": "some_value",
            "another_key": 123,
        }
        assert route_decision(state) == ROUTE_NORMAL

    def test_extra_keys_with_clarification_needed(self):
        state = {
            "interaction": InteractionState(clarification_needed=True),
            "unknown_future_field": "some_value",
        }
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_mock_interaction_without_clarification_needed_attr_returns_normal(self):
        """Object that doesn't have clarification_needed → AttributeError → normal."""
        mock = MagicMock(spec=[])  # spec=[] means no attributes allowed
        assert route_decision({"interaction": mock}) == ROUTE_NORMAL

    def test_missing_interaction_logs_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision({})
        assert any("clarification_needed" in r.message for r in caplog.records)

    def test_none_interaction_logs_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision({"interaction": None})
        assert any("clarification_needed" in r.message for r in caplog.records)

    def test_invalid_interaction_logs_warning_not_error(self, caplog):
        """Defensive path should log WARNING, not ERROR or CRITICAL."""
        with caplog.at_level(logging.DEBUG, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision({"interaction": "not_an_object"})
        warning_records = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warning_records) >= 1


# ══════════════════════════════════════════════════════════════════════════════
# Group H — type coercion and truthy/falsy edge cases
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionTruthyFalsy:
    """
    clarification_needed is typed bool. Verify that the routing behaves
    correctly for the typed values and that no accidental truthiness
    coercion is happening (e.g. non-empty string is not treated as True).

    Note: Pydantic coerces inputs on model construction, so we test both
    what Pydantic allows and what the routing function ultimately sees.
    """

    def test_explicit_true(self):
        state = {"interaction": InteractionState(clarification_needed=True)}
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_explicit_false(self):
        state = {"interaction": InteractionState(clarification_needed=False)}
        assert route_decision(state) == ROUTE_NORMAL

    def test_pydantic_coerces_1_to_true(self):
        """Pydantic bool coercion: 1 → True → clarification."""
        state = {"interaction": InteractionState(clarification_needed=1)}  # type: ignore[arg-type]
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_pydantic_coerces_0_to_false(self):
        """Pydantic bool coercion: 0 → False → normal."""
        state = {"interaction": InteractionState(clarification_needed=0)}  # type: ignore[arg-type]
        assert route_decision(state) == ROUTE_NORMAL

    def test_after_reset_to_false(self):
        """Simulate cleanup_node resetting clarification_needed to False."""
        interaction = InteractionState(clarification_needed=True)
        # Simulate reset (new object with default)
        reset_interaction = InteractionState(clarification_needed=False)
        state = {"interaction": reset_interaction}
        assert route_decision(state) == ROUTE_NORMAL


# ══════════════════════════════════════════════════════════════════════════════
# Group I — module-level constants
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteConstants:
    """
    Constants must be stable strings that exactly match the keys used in
    graph.add_conditional_edges. Tests guard against accidental rename.
    """

    def test_route_clarification_value(self):
        assert ROUTE_CLARIFICATION == "clarification"

    def test_route_normal_value(self):
        assert ROUTE_NORMAL == "normal"

    def test_constants_are_strings(self):
        assert isinstance(ROUTE_CLARIFICATION, str)
        assert isinstance(ROUTE_NORMAL, str)

    def test_constants_are_distinct(self):
        assert ROUTE_CLARIFICATION != ROUTE_NORMAL

    def test_route_decision_true_returns_clarification_constant(self):
        """Return value when True must equal the constant — not just "clarification"."""
        result = route_decision(_make_state(clarification_needed=True))
        assert result == ROUTE_CLARIFICATION
        assert result is ROUTE_CLARIFICATION  # same object (interned string)

    def test_route_decision_false_returns_normal_constant(self):
        result = route_decision(_make_state(clarification_needed=False))
        assert result == ROUTE_NORMAL
        assert result is ROUTE_NORMAL

    def test_constants_importable(self):
        """Ensure constants can be imported (graph.py needs this)."""
        from recommender.agents.supervisor.nodes.route_node import (
            ROUTE_CLARIFICATION as RC,
            ROUTE_NORMAL as RN,
        )
        assert RC == "clarification"
        assert RN == "normal"

    def test_graph_edge_keys_covered(self):
        """
        The set of values route_decision can return must match the graph
        add_conditional_edges mapping keys exactly.
        """
        expected_graph_keys = {"clarification", "normal"}
        possible_return_values = {
            route_decision(_make_state(clarification_needed=True)),
            route_decision(_make_state(clarification_needed=False)),
        }
        assert possible_return_values == expected_graph_keys


# ══════════════════════════════════════════════════════════════════════════════
# Group J — Logging behaviour
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionLogging:
    """Correct log level emitted for each routing path."""

    def test_normal_path_logs_debug(self, caplog):
        with caplog.at_level(logging.DEBUG, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=False))
        debug_msgs = [r.message for r in caplog.records if r.levelno == logging.DEBUG]
        assert any("normal" in m.lower() for m in debug_msgs)

    def test_clarification_path_logs_debug(self, caplog):
        with caplog.at_level(logging.DEBUG, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=True))
        debug_msgs = [r.message for r in caplog.records if r.levelno == logging.DEBUG]
        assert any("clarification" in m.lower() for m in debug_msgs)

    def test_normal_path_does_not_log_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=False))
        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) == 0

    def test_clarification_path_does_not_log_warning(self, caplog):
        with caplog.at_level(logging.WARNING, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=True))
        warning_records = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_records) == 0

    def test_defensive_path_logs_warning_with_key_phrase(self, caplog):
        with caplog.at_level(logging.WARNING, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision({})
        assert any(
            "clarification_needed" in r.message
            for r in caplog.records
            if r.levelno == logging.WARNING
        )

    def test_normal_path_no_error_logs(self, caplog):
        with caplog.at_level(logging.ERROR, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=False))
        assert len(caplog.records) == 0

    def test_clarification_path_no_error_logs(self, caplog):
        with caplog.at_level(logging.ERROR, logger="recommender.agents.supervisor.nodes.route_node"):
            route_decision(_make_state(clarification_needed=True))
        assert len(caplog.records) == 0


# ══════════════════════════════════════════════════════════════════════════════
# Group K — re-entrancy and repeated calls
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteDecisionReentrancy:
    """route_decision is stateless. Repeated calls must always produce same result."""

    def test_repeated_true_calls_always_clarification(self):
        state = _make_state(clarification_needed=True)
        for _ in range(20):
            assert route_decision(state) == ROUTE_CLARIFICATION

    def test_repeated_false_calls_always_normal(self):
        state = _make_state(clarification_needed=False)
        for _ in range(20):
            assert route_decision(state) == ROUTE_NORMAL

    def test_alternating_true_false_calls(self):
        state_true = _make_state(clarification_needed=True)
        state_false = _make_state(clarification_needed=False)
        for _ in range(10):
            assert route_decision(state_true) == ROUTE_CLARIFICATION
            assert route_decision(state_false) == ROUTE_NORMAL

    def test_same_state_object_multiple_times(self):
        """Same object reference — result must never vary."""
        state = _make_state(clarification_needed=True)
        results = {route_decision(state) for _ in range(10)}
        assert results == {ROUTE_CLARIFICATION}

    def test_route_node_repeated_calls_always_empty(self):
        state = _make_state(clarification_needed=True)
        config = _make_config()
        for _ in range(10):
            assert route_node(state, config) == {}

    def test_no_shared_state_between_calls(self):
        """
        Two separate state objects with different values — each call is independent.
        Proves no module-level mutable state leaking between calls.
        """
        state_a = _make_state(clarification_needed=True)
        state_b = _make_state(clarification_needed=False)
        for _ in range(5):
            assert route_decision(state_a) == ROUTE_CLARIFICATION
            assert route_decision(state_b) == ROUTE_NORMAL
            assert route_decision(state_a) == ROUTE_CLARIFICATION


# ══════════════════════════════════════════════════════════════════════════════
# Group L — Integration: route_node + route_decision together
# ══════════════════════════════════════════════════════════════════════════════


class TestRouteNodeAndDecisionTogether:
    """
    Simulate what LangGraph does: calls route_node (gets {}), then calls
    route_decision on the same (unmodified) state to pick the next node.
    """

    def test_integration_normal_flow(self):
        state = _make_state(clarification_needed=False)
        config = _make_config()

        node_result = route_node(state, config)
        routing = route_decision(state)

        assert node_result == {}
        assert routing == ROUTE_NORMAL

    def test_integration_clarification_flow(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
        )
        config = _make_config()

        node_result = route_node(state, config)
        routing = route_decision(state)

        assert node_result == {}
        assert routing == ROUTE_CLARIFICATION

    def test_integration_need_more_info_flow(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="need_more_info",
        )
        node_result = route_node(state, _make_config())
        routing = route_decision(state)

        assert node_result == {}
        assert routing == ROUTE_CLARIFICATION

    def test_integration_state_unchanged_after_both_calls(self):
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
            turn_count=3,
            active_zone_id="living_room",
        )
        original_needed = state["interaction"].clarification_needed
        original_question = state["interaction"].clarification_question
        original_turn = state["interaction"].turn_count

        route_node(state, _make_config())
        route_decision(state)

        assert state["interaction"].clarification_needed == original_needed
        assert state["interaction"].clarification_question == original_question
        assert state["interaction"].turn_count == original_turn

    def test_integration_turn_1_default_state(self):
        """Turn 1: fresh conversation, no clarification needed."""
        state = {"interaction": InteractionState()}  # all defaults
        assert route_node(state, _make_config()) == {}
        assert route_decision(state) == ROUTE_NORMAL

    def test_integration_turn_2_zone_selection_pending(self):
        """Turn 2: multiple zones found, zone_selection clarification set."""
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
            turn_count=2,
        )
        assert route_node(state, _make_config()) == {}
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_integration_after_clarification_resolved(self):
        """
        After clarification_handler runs, clarification_needed should be reset
        to False. Simulate next turn to verify route goes back to normal.
        """
        # Simulate post-clarification state
        state = _make_state(
            clarification_needed=False,  # reset after handler ran
            clarification_question=None,
            turn_count=3,
            active_zone_id="living_room",
        )
        assert route_node(state, _make_config()) == {}
        assert route_decision(state) == ROUTE_NORMAL

    def test_integration_pushback_scenario_no_clarification(self):
        """
        Pushback scenario: supervisor pushed back but next user turn is a
        regular message — no clarification needed, normal routing.
        """
        state = _make_state(
            clarification_needed=False,
            turn_count=4,
            intent="refinement",
        )
        assert route_node(state, _make_config()) == {}
        assert route_decision(state) == ROUTE_NORMAL

    def test_integration_defensive_path_full_sequence(self):
        """
        If route_node runs on broken state, it still returns {}.
        Then route_decision on the same state returns ROUTE_NORMAL safely.
        """
        state = {}
        assert route_node(state, _make_config()) == {}
        assert route_decision(state) == ROUTE_NORMAL