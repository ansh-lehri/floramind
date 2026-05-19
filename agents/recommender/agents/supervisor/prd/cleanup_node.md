# Plan: Implement cleanup_node.py

## Context

`cleanup_node` is the last node in every turn of the FloraMind supervisor graph.
It runs after `supervisor_node` exits the ReAct loop (no more tool calls). Its
job is to reset all ephemeral per-turn data while preserving all persistent
conversation state, then increment `turn_count` so the next turn starts clean.

**Position in graph:**
```
supervisor_node
    ↓ (no tool calls left)
cleanup_node         ← this node
    ↓
END (graph returns to orchestrator)
```

**Type:** Pure Python node. No LLM. No external calls. Never crashes.

---

## Files to Create

```
recommender/agents/supervisor/nodes/cleanup_node.py
recommender/test/agents/supervisor/nodes/test_cleanup_node.py
```

## Files Referenced (read-only)

```
recommender/agents/supervisor/state.py   — complete state schema (attached)
recommender/agents/supervisor/nodes/merge_node.py   — pattern reference
```

---

## Critical Design Decisions (locked — do not revisit)

### Which WorldModel fields are ephemeral vs persistent

**Ephemeral — cleared per active_zone_id each turn:**
```
plant_candidates[active_zone_id]    search results for this turn only
plant_placement[active_zone_id]     placement assignments for this turn only
```

**Persistent — NEVER cleared by cleanup_node:**
```
placement_slots[active_zone_id]     derived from image analysis — expensive,
                                    cleared only by image_analysis_node when
                                    user uploads a new image
inpainted_images[active_zone_id]    rendered images are part of recommendation,
                                    kept as permanent output
zones_surface_objects_bbox[...]     derived from image analysis — expensive,
                                    cleared only by image_analysis_node
zone_sessions                       all zone data persists across all turns
current_extraction                  persists until new_context
extraction_history                  never cleared
zone_image_hashes                   image tracking, persists
images                              conversation image pool, persists
current_recommendation              persists
result_history                      persists
entities                            accumulates
constraints                         accumulates
```

**Ephemeral top-level fields:**
```
turn_extraction         reset to None (pre-processing outputs, no longer needed)
last_tool_agent_error   reset to None (error state is per-turn)
```

**Incremented:**
```
interaction.turn_count  +1 (marks completion of this turn)
```

### Proactive zone suggestion — NOT new fields

The original spec mentioned `pending_zone_suggestion` and `pending_zone_labels`
fields on `InteractionState`. These were **decided against** — they are redundant
because `supervisor_node` can derive the same information directly from:
- `interaction.pending_zones` (already maintained by merge_node)
- `world_model.zone_sessions[active_zone_id].status`

cleanup_node does NOT set any suggestion flags. It does NOT add fields to
InteractionState. Supervisor reads existing state directly.

---

## Complete Logic

### Step 1 — Read active_zone_id

```python
active_zone_id = state["interaction"].active_zone_id
```

This may be None (zone selection pending, no active zone). All per-zone cleanup
is conditional on this being non-None.

### Step 2 — Clear plant_candidates for active zone

```python
# plant_candidates is dict[str, Any] | None in WorldModel
# keyed by zone_id — only remove the active zone's entry
if active_zone_id and world_model.plant_candidates:
    new_candidates = {
        k: v for k, v in world_model.plant_candidates.items()
        if k != active_zone_id
    }
else:
    new_candidates = world_model.plant_candidates  # None or {} — unchanged
```

### Step 3 — Clear plant_placement for active zone

Same pattern as plant_candidates.

```python
if active_zone_id and world_model.plant_placement:
    new_placement = {
        k: v for k, v in world_model.plant_placement.items()
        if k != active_zone_id
    }
else:
    new_placement = world_model.plant_placement
```

### Step 4 — Build WorldModel update

Only include fields that actually changed. Use sparse WorldModel construction
(same pattern as merge_node — only pass fields that changed, let reducer
handle the rest).

```python
wm_kwargs = {}
if new_candidates != world_model.plant_candidates:
    wm_kwargs["plant_candidates"] = new_candidates
if new_placement != world_model.plant_placement:
    wm_kwargs["plant_placement"] = new_placement
```

### Step 5 — Increment turn_count

```python
updated_interaction = state["interaction"].model_copy(
    update={"turn_count": state["interaction"].turn_count + 1}
)
```

### Step 6 — Build return

```python
return {
    "turn_extraction": None,
    "last_tool_agent_error": None,
    "interaction": updated_interaction,
    "world_model": WorldModel(**wm_kwargs) if wm_kwargs else WorldModel(),
    "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
}
```

---

## Full Implementation

```python
"""
cleanup_node — FloraMind Supervisor turn boundary cleanup.

Runs after every supervisor ReAct loop completes (supervisor_node exits
with no tool calls). Resets ephemeral per-turn data so the next turn
starts clean while preserving all persistent conversation state.

Pure Python. No LLM. No external calls. Never crashes.
"""

import logging
from langchain_core.runnables import RunnableConfig

from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    WorldModel,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "cleanup_node"


def cleanup_node(state: SupervisorState, config: RunnableConfig) -> dict:
    """
    Reset ephemeral per-turn state and increment turn_count.

    What gets reset:
        turn_extraction               → None
        last_tool_agent_error         → None
        plant_candidates[zone_id]     → entry removed
        plant_placement[zone_id]      → entry removed
        interaction.turn_count        → incremented by 1

    What does NOT get reset (intentional — all persistent):
        placement_slots               cleared by image_analysis_node on new image
        inpainted_images              permanent rendered output
        zones_surface_objects_bbox    cleared by image_analysis_node on new image
        zone_sessions                 all zone data persists
        current_extraction            persists until new_context
        extraction_history            never cleared
        zone_image_hashes             persists
        images                        persists
        current_recommendation        persists
        result_history                persists
        entities                      accumulates
        constraints                   accumulates
    """
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    active_zone_id = interaction.active_zone_id

    # ── Clear plant_candidates for active zone ────────────────────────────────
    # plant_candidates is keyed by zone_id — only remove active zone's entry.
    # Other zones' candidates (if any) are untouched.
    new_candidates = world_model.plant_candidates
    if active_zone_id and world_model.plant_candidates:
        if active_zone_id in world_model.plant_candidates:
            new_candidates = {
                k: v
                for k, v in world_model.plant_candidates.items()
                if k != active_zone_id
            }
            logger.debug(
                "cleanup_node: cleared plant_candidates for zone '%s'",
                active_zone_id,
            )

    # ── Clear plant_placement for active zone ─────────────────────────────────
    new_placement = world_model.plant_placement
    if active_zone_id and world_model.plant_placement:
        if active_zone_id in world_model.plant_placement:
            new_placement = {
                k: v
                for k, v in world_model.plant_placement.items()
                if k != active_zone_id
            }
            logger.debug(
                "cleanup_node: cleared plant_placement for zone '%s'",
                active_zone_id,
            )

    # ── Increment turn_count ──────────────────────────────────────────────────
    updated_interaction = interaction.model_copy(
        update={"turn_count": interaction.turn_count + 1}
    )

    # ── Build sparse WorldModel update ────────────────────────────────────────
    # Only include fields that actually changed — reducer handles the rest.
    wm_kwargs = {}
    if new_candidates is not world_model.plant_candidates:
        wm_kwargs["plant_candidates"] = new_candidates
    if new_placement is not world_model.plant_placement:
        wm_kwargs["plant_placement"] = new_placement

    updated_world_model = WorldModel(**wm_kwargs) if wm_kwargs else WorldModel()

    return {
        "turn_extraction": None,
        "last_tool_agent_error": None,
        "interaction": updated_interaction,
        "world_model": updated_world_model,
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }
```

---

## Edge Cases

### E1 — active_zone_id is None

Zone selection is pending — no active zone. Skip all per-zone cleanup.
Still reset `turn_extraction`, `last_tool_agent_error`, increment `turn_count`.

### E2 — plant_candidates or plant_placement is None

WorldModel fields default to `None` (not `{}`). Check for None before iterating.
The `if world_model.plant_candidates:` guard handles this — `None` is falsy.

### E3 — active_zone_id not in plant_candidates

Tool wasn't called this turn (continuation turn). No entry to remove.
The `if active_zone_id in world_model.plant_candidates:` check handles this —
no-op, nothing to clear.

### E4 — turn_count correctness

`turn_count` starts at 1 (set by orchestrator on first invocation).
cleanup_node increments it after every completed turn. Turn 1 ends → turn_count
becomes 2. This is correct — turn_count represents the NEXT turn number,
consistent with how InteractionState documents it:
"Number of completed assistant turns + 1 (i.e. current turn number)."

### E5 — plant_candidates dict comparison

Use `is not` identity check (not `!=` value equality) to detect if a new dict
was created. This is correct because we build a new dict via dict comprehension
only when the zone_id key was present. If no change needed, we assign the
original reference back — identity check catches this efficiently.

### E6 — Never crashes

Wrap entire function in try/except as a last resort. If anything goes wrong,
at minimum increment turn_count and reset turn_extraction — the two fields
that absolutely must change between turns.

```python
# Add outer try/except around everything except the return:
try:
    # ... all logic above ...
except Exception:
    logger.exception("cleanup_node: unexpected error — applying minimal cleanup")
    updated_interaction = state["interaction"].model_copy(
        update={"turn_count": state["interaction"].turn_count + 1}
    )
    return {
        "turn_extraction": None,
        "last_tool_agent_error": None,
        "interaction": updated_interaction,
        "world_model": WorldModel(),
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }
```

---

## Test File: `test_cleanup_node.py`

All tests pure Python. No LangGraph execution, no LLM.

### Fixtures

```python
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
    from recommender.agents.supervisor.state import (
        InteractionState, WorldModel, ExecutionMetadata,
        SessionContext, TurnExtraction, ZoneSession
    )
    from langchain_core.messages import HumanMessage

    wm_kwargs = dict(constraints={}, extraction_history={})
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
```

### Test Cases

```
TestTurnExtraction:
    test_turn_extraction_reset_to_none
        turn_extraction set → cleanup → None

    test_turn_extraction_none_stays_none
        turn_extraction already None → cleanup → still None

TestLastToolAgentError:
    test_last_tool_agent_error_reset_to_none
        last_tool_agent_error = {"tool": "search", "code": "TIMEOUT"} → None

    test_last_tool_agent_error_none_stays_none
        last_tool_agent_error already None → stays None

TestTurnCount:
    test_turn_count_incremented_by_one
        turn_count = 1 → cleanup → turn_count = 2

    test_turn_count_incremented_from_higher_value
        turn_count = 5 → cleanup → turn_count = 6

    test_turn_count_incremented_even_with_no_active_zone
        active_zone_id = None, turn_count = 3 → cleanup → turn_count = 4

TestPlantCandidatesCleanup:
    test_plant_candidates_active_zone_cleared
        plant_candidates = {"lr": [...], "office": [...]}
        active_zone_id = "lr"
        → result: plant_candidates = {"office": [...]}

    test_plant_candidates_other_zones_preserved
        plant_candidates = {"lr": [...], "office": [...], "bedroom": [...]}
        active_zone_id = "lr"
        → "office" and "bedroom" entries preserved

    test_plant_candidates_none_stays_none
        plant_candidates = None → stays None (no update)

    test_plant_candidates_empty_stays_empty
        plant_candidates = {} → stays {} (no update)

    test_plant_candidates_zone_not_present_no_change
        plant_candidates = {"office": [...]}
        active_zone_id = "lr"  (lr not in candidates)
        → no change to plant_candidates

    test_plant_candidates_no_active_zone_no_change
        plant_candidates = {"lr": [...]}
        active_zone_id = None
        → plant_candidates unchanged

TestPlantPlacementCleanup:
    test_plant_placement_active_zone_cleared
        (same tests as plant_candidates, for plant_placement)

    test_plant_placement_other_zones_preserved

    test_plant_placement_none_stays_none

    test_plant_placement_no_active_zone_no_change

TestPersistentFieldsNotCleared:
    test_placement_slots_not_cleared
        placement_slots = {"lr": {...surface data...}}
        → placement_slots unchanged in return

    test_inpainted_images_not_cleared
        inpainted_images = {"lr": {"url": "https://..."}}
        → inpainted_images unchanged in return

    test_zones_surface_bbox_not_cleared
        zones_surface_objects_bbox = {"lr": {"sofa": {...}}}
        → zones_surface_objects_bbox unchanged in return

    test_zone_sessions_not_cleared
        zone_sessions = {"lr": ZoneSession(..., status="active")}
        → zone_sessions unchanged (not in cleanup return at all)

    test_current_extraction_not_cleared
        current_extraction = {"zones": [{"zone_id": "lr"}]}
        → current_extraction unchanged in return

    test_entities_not_cleared
    test_constraints_not_cleared

TestMetadata:
    test_metadata_includes_cleanup_node
        → result["metadata"].tools_called == ["cleanup_node"]

TestReturnStructure:
    test_all_expected_keys_present
        → result has: turn_extraction, last_tool_agent_error, interaction,
                      world_model, metadata

    test_interaction_is_updated_interaction_state_instance
        → result["interaction"] is InteractionState instance

    test_world_model_is_worldmodel_instance
        → result["world_model"] is WorldModel instance

TestContinuationTurn:
    test_continuation_turn_no_candidates_no_placement
        Simulates a continuation turn where no tools were called —
        no plant_candidates or plant_placement for active zone.
        active_zone_id = "lr"
        plant_candidates = None
        plant_placement = None
        → only turn_count incremented, turn_extraction reset

TestFullTurnSimulation:
    test_after_recommendation_turn
        Simulates a complete recommendation turn:
        plant_candidates = {"lr": [{"plant_id": "p1"}, {"plant_id": "p2"}]}
        plant_placement  = {"lr": {"p1": "corner", "p2": "shelf"}}
        placement_slots  = {"lr": {"corner": {...}, "shelf": {...}}}
        inpainted_images = {"lr": {"url": "https://rendered.jpg"}}
        active_zone_id   = "lr"
        turn_count       = 3
        last_tool_agent_error = {"tool": "search", "code": "SLOW"}

        After cleanup:
        → plant_candidates has no "lr" key
        → plant_placement has no "lr" key
        → placement_slots["lr"] preserved
        → inpainted_images["lr"] preserved
        → turn_extraction = None
        → last_tool_agent_error = None
        → turn_count = 4
```

---

## Verification

```
pytest recommender/test/agents/supervisor/nodes/test_cleanup_node.py -v

Manual trace — Turn 1 recommendation completes:
    State entering cleanup_node:
        active_zone_id = "living_room_1"
        turn_count = 1
        turn_extraction = TurnExtraction(query_relation="refinement", ...)
        last_tool_agent_error = None
        plant_candidates = {"living_room_1": [<6 plant dicts>]}
        plant_placement  = {"living_room_1": {<placement assignments>}}
        placement_slots  = {"living_room_1": {<surface data>}}
        inpainted_images = {"living_room_1": {"url": "https://..."}}

    After cleanup_node:
        turn_extraction = None
        last_tool_agent_error = None  (was already None)
        turn_count = 2
        plant_candidates = {}  (lr entry removed)
        plant_placement  = {}  (lr entry removed)
        placement_slots  = {"living_room_1": {<surface data>}}  ← PRESERVED
        inpainted_images = {"living_room_1": {"url": "..."}}    ← PRESERVED

Manual trace — Turn 2 continuation (user asks about a plant):
    State entering cleanup_node:
        active_zone_id = "living_room_1"
        turn_count = 2
        plant_candidates = None   (no search this turn)
        plant_placement  = None   (no placement this turn)

    After cleanup_node:
        turn_count = 3
        plant_candidates = None  (unchanged — nothing to clear)
        plant_placement  = None  (unchanged)

Manual trace — No active zone (zone selection pending):
    State entering cleanup_node:
        active_zone_id = None
        turn_count = 1
        plant_candidates = None

    After cleanup_node:
        turn_count = 2
        plant_candidates = None  (skipped — no active zone)
        turn_extraction = None
```

---

## Notes for Claude Code

- `cleanup_node` is the **simplest** node in the entire graph. Target: under
  80 lines including imports, docstring, and edge case handling.

- The `wm_kwargs` sparse pattern must be used — do not return
  `WorldModel(plant_candidates={}, plant_placement={})` when nothing changed.
  The `WorldModel()` default has `plant_candidates=None` (field default is None).
  Passing `None` explicitly through the reducer is a no-op. So when nothing
  was cleared, return `WorldModel()` with no kwargs — the reducer will skip
  all fields that are None and preserve existing values.

- Use `is not` identity check to decide whether to include a field in wm_kwargs,
  not `!=` value equality. If we assigned the original reference back (no change),
  identity check is `False` → field excluded from wm_kwargs → reducer skips it.
  If we built a new dict (change happened), identity is `True` → field included.

- `turn_extraction` is typed as `Optional[TurnExtraction]` in `SupervisorState`.
  Returning `"turn_extraction": None` is correct — LangGraph overwrites it.

- `last_tool_agent_error` is typed as `Any` in `SupervisorState`.
  Returning `"last_tool_agent_error": None` is correct.

- Do NOT add `pending_zone_suggestion` or `pending_zone_labels` to
  InteractionState or return them from cleanup_node. These fields were
  considered and rejected — supervisor reads `interaction.pending_zones`
  and `zone_sessions[active_zone_id].status` directly.
