# Plan: Implement route_node.py

## Context

`route_node` is the entry point of the FloraMind supervisor graph. It runs
on every turn before any LLM call is made. Its sole job is to decide which
path the conversation takes — it reads one boolean from state and returns
a routing string. Pure Python. No LLM. No external calls. No state changes.

---

## Files to Create

```
recommender/agents/supervisor/nodes/route_node.py
recommender/test/test_route_node.py
```

## Files Referenced (read-only)

```
state.py        — SupervisorState, InteractionState
graph.py        — shows how route_decision is consumed as conditional edge function
```

---

## Graph Context (how route_node fits in)

```python
# In graph.py (already designed, not written yet):
graph.set_entry_point("route_node")

graph.add_conditional_edges("route_node", route_decision, {
    "clarification": "clarification_handler",
    "normal":        ["extraction_node", "classification_node"],  # parallel fan-out
})
```

`route_node` is a regular LangGraph node that returns a state dict (empty `{}`).
`route_decision` is a separate function used as the conditional edge evaluator
that returns `"clarification"` or `"normal"` based on state.

Both live in `route_node.py`.

---

## Critical Implementation Notes

### Two functions, not one

LangGraph conditional edges require a **separate function** from the node itself.
The node (`route_node`) runs and returns `{}` (no state changes).
The edge function (`route_decision`) is called by LangGraph after the node to
decide which path to take. It reads state and returns a string key.

```python
def route_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """No-op node. State inspection happens in route_decision."""
    return {}

def route_decision(state: SupervisorState) -> str | list[str]:
    """
    Called by LangGraph as the conditional edge function after route_node.
    Returns the routing key consumed by graph.add_conditional_edges.
    """
    ...
```

### Return type of route_decision

When returning `"normal"` (fan-out to two nodes), LangGraph handles the
parallelism via the graph edge definition — `route_decision` just returns
the string `"normal"`. The mapping `"normal": ["extraction_node", "classification_node"]`
in `add_conditional_edges` is what triggers the fan-out. `route_decision`
never returns a list itself.

### route_node returns empty dict

`route_node` makes no state changes. It returns `{}`. All logic is in
`route_decision`. This is intentional — the node exists purely because
LangGraph requires a node at the entry point, not just an edge function.

---

## Complete Logic

### route_decision

```
Read: state["interaction"].clarification_needed (bool)

if clarification_needed is True:
    return "clarification"

else:
    return "normal"
```

That is the complete logic. One read, one branch, one return.

### Defensive handling

`clarification_needed` defaults to `False` in `InteractionState`.
If `interaction` is somehow missing or malformed, default to `"normal"`
(the safe path — LLM nodes will handle any inconsistency downstream).

```python
try:
    clarification_needed = state["interaction"].clarification_needed
except (KeyError, AttributeError):
    logger.warning("route_decision: could not read clarification_needed — defaulting to normal")
    return "normal"
```

---

## What route_node Does NOT Do

```
Does NOT read clarification_question  → not needed for routing decision
Does NOT read world_model             → not needed
Does NOT read turn_extraction         → not needed
Does NOT read messages                → not needed
Does NOT modify any state field       → returns {} always
Does NOT call any LLM                 → pure Python
Does NOT validate state               → downstream nodes handle that
Does NOT have conditional sub-cases   → one boolean, one branch, done
```

The temptation to add sub-cases (e.g. `clarification_question == "need_more_info"`
→ route to normal) must be resisted. The design decision is clear: `clarification_needed`
is the only signal. `clarification_handler` decides what to do based on
`clarification_question` — that is its job, not route_node's.

---

## Implementation

### `route_node.py`

```python
"""
route_node — FloraMind Supervisor entry point.

Runs on every turn before any LLM call. Reads clarification_needed from
InteractionState and routes to either clarification_handler (if the user
is answering a system question) or to the extraction + classification
parallel fan-out (normal flow).

Pure Python. No LLM. No external calls. No state changes.
"""

import logging
from langchain_core.runnables import RunnableConfig
from recommender.agents.supervisor.state import SupervisorState

logger = logging.getLogger(__name__)

ROUTE_CLARIFICATION = "clarification"
ROUTE_NORMAL = "normal"


def route_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """
    Entry point node. Makes no state changes.
    Routing logic lives in route_decision (the conditional edge function).
    """
    return {}


def route_decision(state: SupervisorState) -> str:
    """
    Conditional edge function consumed by graph.add_conditional_edges.

    Returns:
        "clarification" → clarification_handler
        "normal"        → extraction_node + classification_node (parallel fan-out)
    """
    try:
        clarification_needed: bool = state["interaction"].clarification_needed
    except (KeyError, AttributeError):
        logger.warning(
            "route_decision: could not read clarification_needed "
            "— defaulting to normal flow"
        )
        return ROUTE_NORMAL

    if clarification_needed:
        logger.debug("route_decision → clarification_handler")
        return ROUTE_CLARIFICATION

    logger.debug("route_decision → normal (extraction + classification)")
    return ROUTE_NORMAL
```

---

## Test File: `recommender/test/test_route_node.py`

All tests pure Python. No LangGraph, no graph execution, no LLM.
Test both `route_node` and `route_decision` independently.

### Test cases

```
TestRouteNode:
    test_route_node_returns_empty_dict
        route_node(state, config) == {}
        (any state, always returns empty dict)

    test_route_node_does_not_modify_state
        state before == state after route_node call

TestRouteDecision:
    test_clarification_needed_true_returns_clarification
        state: clarification_needed=True
        → "clarification"

    test_clarification_needed_false_returns_normal
        state: clarification_needed=False
        → "normal"

    test_clarification_needed_false_is_default
        state: InteractionState() (default, clarification_needed=False)
        → "normal"

    test_clarification_needed_true_regardless_of_question
        state: clarification_needed=True, clarification_question="zone_selection"
        → "clarification"
        state: clarification_needed=True, clarification_question="need_more_info"
        → "clarification"
        state: clarification_needed=True, clarification_question=None
        → "clarification"
        (clarification_question never affects routing)

    test_missing_interaction_defaults_to_normal
        state: {} (no "interaction" key)
        → "normal" (safe fallback, warning logged)

    test_malformed_interaction_defaults_to_normal
        state: {"interaction": None}
        → "normal" (safe fallback, warning logged)

TestRouteConstants:
    test_constants_match_graph_edge_keys
        ROUTE_CLARIFICATION == "clarification"
        ROUTE_NORMAL == "normal"
        (these must match the keys in graph.add_conditional_edges)
```

### Test fixture pattern

```python
def _make_state(clarification_needed: bool = False,
                clarification_question: str | None = None) -> dict:
    return {
        "interaction": InteractionState(
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
        )
    }
```

---

## Verification

```
Run pytest recommender/test/test_route_node.py -v — all tests pass

Manual trace 1 — normal turn:
    state["interaction"].clarification_needed = False
    route_node(state) → {}   (no state change)
    route_decision(state) → "normal"
    graph routes to: extraction_node + classification_node (parallel)

Manual trace 2 — zone selection pending:
    state["interaction"].clarification_needed = True
    state["interaction"].clarification_question = "zone_selection"
    route_node(state) → {}   (no state change)
    route_decision(state) → "clarification"
    graph routes to: clarification_handler

Manual trace 3 — need_more_info pending:
    state["interaction"].clarification_needed = True
    state["interaction"].clarification_question = "need_more_info"
    route_node(state) → {}
    route_decision(state) → "clarification"
    graph routes to: clarification_handler
    (clarification_handler handles need_more_info — not route_node's concern)

Manual trace 4 — missing interaction (defensive):
    state = {}
    route_decision(state) → "normal"  (warning logged, safe fallback)
```

---

## Notes for Claude Code

- `route_node` and `route_decision` are **two separate functions** in the
  same file. Both are exported. `graph.py` imports both:
  ```python
  from recommender.agents.supervisor.nodes.route_node import route_node, route_decision
  ```

- The string constants `"clarification"` and `"normal"` MUST match exactly
  what `graph.py` uses as keys in `add_conditional_edges`. Define them as
  module-level constants (`ROUTE_CLARIFICATION`, `ROUTE_NORMAL`) so graph.py
  can import them instead of hardcoding strings.

- Do not add complexity. This file should be under 60 lines including imports
  and docstrings. If it grows beyond that, something is wrong.