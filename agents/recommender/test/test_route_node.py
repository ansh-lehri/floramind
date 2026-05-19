"""
Unit tests for recommender/agents/supervisor/nodes/route_node.py

Tests both route_node and route_decision independently.
All tests are pure Python — no LangGraph, no graph execution, no LLM.
"""

import pytest

from recommender.agents.supervisor.nodes.route_node import (
    ROUTE_CLARIFICATION,
    ROUTE_NORMAL,
    route_decision,
    route_node,
)
from recommender.agents.supervisor.state import InteractionState


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────


def _make_state(
    clarification_needed: bool = False,
    clarification_question: str | None = None,
) -> dict:
    return {
        "interaction": InteractionState(
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
        )
    }


# ─────────────────────────────────────────────────────────────────────────────
# TestRouteNode
# ─────────────────────────────────────────────────────────────────────────────


class TestRouteNode:

    def test_route_node_returns_empty_dict(self):
        state = _make_state()
        result = route_node(state, {})
        assert result == {}

    def test_route_node_does_not_modify_state(self):
        state = _make_state(clarification_needed=True, clarification_question="zone_selection")
        interaction_before = state["interaction"]
        route_node(state, {})
        assert state["interaction"] is interaction_before
        assert state["interaction"].clarification_needed is True
        assert state["interaction"].clarification_question == "zone_selection"


# ─────────────────────────────────────────────────────────────────────────────
# TestRouteDecision
# ─────────────────────────────────────────────────────────────────────────────


class TestRouteDecision:

    def test_clarification_needed_true_returns_clarification(self):
        state = _make_state(clarification_needed=True)
        assert route_decision(state) == ROUTE_CLARIFICATION

    def test_clarification_needed_false_returns_normal(self):
        state = _make_state(clarification_needed=False)
        assert route_decision(state) == ROUTE_NORMAL

    def test_clarification_needed_false_is_default(self):
        state = {"interaction": InteractionState()}
        assert route_decision(state) == ROUTE_NORMAL

    def test_clarification_needed_true_regardless_of_question(self):
        """clarification_question never affects routing — only clarification_needed does."""
        for question in ("zone_selection", "need_more_info", None):
            state = _make_state(clarification_needed=True, clarification_question=question)
            assert route_decision(state) == ROUTE_CLARIFICATION, (
                f"Expected clarification for clarification_question={question!r}"
            )

    def test_missing_interaction_defaults_to_normal(self):
        """Missing 'interaction' key → safe fallback to normal."""
        state = {}
        assert route_decision(state) == ROUTE_NORMAL

    def test_malformed_interaction_defaults_to_normal(self):
        """interaction=None → AttributeError caught → safe fallback to normal."""
        state = {"interaction": None}
        assert route_decision(state) == ROUTE_NORMAL


# ─────────────────────────────────────────────────────────────────────────────
# TestRouteConstants
# ─────────────────────────────────────────────────────────────────────────────


class TestRouteConstants:

    def test_constants_match_graph_edge_keys(self):
        """These must match the keys used in graph.add_conditional_edges."""
        assert ROUTE_CLARIFICATION == "clarification"
        assert ROUTE_NORMAL == "normal"
