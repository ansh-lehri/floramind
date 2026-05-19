# Supervisor State Schema — Implementation PRD
## Step 1 of AI Intelligence Layer

> **File location when committed:** `recommender/agent/supervisor/STATE_PRD.md`
> **Implements:** `recommender/agent/supervisor/state.py`
> **Tests:** `recommender/test/test_supervisor_state.py`
> **Audience:** Claude Code (AI Coding Agent)
> **Status:** Final — implement exactly as written

---

## Important Note for the Implementing Agent

Read this entire document before writing a single line of code. This is Step 1
of the supervisor agent build. It produces exactly two files:

1. `recommender/agent/supervisor/state.py` — state schema and reducers
2. `recommender/test/test_supervisor_state.py` — unit tests

Nothing else. No graph construction. No LangGraph graph. No nodes. No tools.
No LLM calls. No external API calls. Pure Python data structures and merge functions.

Do not create any other files. Do not import from `app/` — this package is
AI-intelligence-only and must have zero knowledge of the backend.

---

## Context

The supervisor agent is a LangGraph `StateGraph`. Every node in the graph reads
from and writes to a shared `SupervisorState` TypedDict. LangGraph uses reducer
functions (attached via `Annotated`) to merge partial state updates from nodes
into the full state.

This file defines that state and those reducers. It is the contract between
every node, tool, and the orchestrator. Once merged into `main`, field names
and reducer behaviours must not change without a migration plan — downstream
nodes depend on them.

The `SupervisorState` TypedDict defined here is separate from the
`SupervisorState` dataclass in `app/ai/state.py` (backend repo). The backend
dataclass is built by the context assembler. The orchestrator translates it
into this TypedDict before calling `graph.ainvoke()`.

---

## File 1 — `recommender/agent/supervisor/state.py`

### Imports Required

```python
from __future__ import annotations

from typing import Annotated, Literal, Optional
from pydantic import BaseModel, Field
from langgraph.graph.message import add_messages
from langchain_core.messages import AnyMessage
from typing_extensions import TypedDict
```

Do not import from `recommender.data_schemas_enums.graph_schema` in this file.
`MultiZoneExtractionResult` is stored as `Optional[dict]` here — the state layer
treats it as an opaque dict. Nodes that need to parse it import the schema
themselves.

---

### Section 1 — Sub-models

Define these five Pydantic `BaseModel` classes in this order.

---

#### 1.1 `SessionContext`

User identity and tier for this session. Set once per turn by the orchestrator
before `graph.ainvoke()`. Never modified by any node inside the graph.

```python
class SessionContext(BaseModel):
    user_id: str = ""
    tier: Literal["anonymous", "free", "premium"] = "anonymous"
    preferences: dict = Field(default_factory=dict)
    # preferences is the raw preferences dict from users.preferences DB column.
    # Subagents may read from this to personalise results.
```

No reducer. Overwrite semantics — the orchestrator sets this fresh each turn.

---

#### 1.2 `InteractionState`

Per-turn operational data updated by classification_node and supervisor_node.
Tracks what is happening in the current turn.

```python
class InteractionState(BaseModel):
    intent: Optional[str] = None
    # Classified intent for this turn.
    # Values: "recommend" | "recommend_place" | "placement" | "validation"
    #         | "styling" | "qa" | None (not yet classified)
    # Set by classification_node. Read by supervisor_node for routing hints.

    query_relation: Optional[Literal[
        "continuation",
        "refinement",
        "new_context",
        "context_switch_back",
    ]] = None
    # How the current turn relates to the prior turn's context.
    # Set by classification_node. Read by merge logic in extraction_node.
    # None means not yet classified (before classification_node runs).

    turn_count: int = 1
    # Number of completed assistant turns + 1 (i.e. current turn number).
    # Starts at 1. Incremented by cleanup_node after each turn completes.
    # Set by orchestrator from backend TurnSignals.turn_count on first invocation.

    clarification_needed: bool = False
    # True when supervisor_node determines it cannot proceed without more info.
    # When True, supervisor generates a clarifying question instead of recommendations.

    clarification_question: Optional[str] = None
    # The clarifying question to ask the user.
    # Only meaningful when clarification_needed=True.

    active_zone_ids: list[str] = Field(default_factory=list)
    # zone_id values from world_model.current_extraction that are active
    # in the current turn. Set by extraction_node after merge.
    # Supervisor uses this to know which zones to route tool calls for.
```

No reducer. Overwrite semantics — each node replaces the full object.

---

#### 1.3 `TurnExtraction`

Ephemeral state for the current turn's pre-processing phase. Holds raw outputs
from extraction_node and classification_node before they are merged into
`world_model`. Reset to `None` at the start of each new turn by cleanup_node.

Subagents MUST NOT read from this field. They read from
`world_model.current_extraction` only, which is the resolved, merged result.

```python
class TurnExtraction(BaseModel):
    raw_result: Optional[dict] = None
    # The raw MultiZoneExtractionResult dict from Call 1 (extraction LLM).
    # Stored as dict — nodes that need to parse it import MultiZoneExtractionResult
    # from data_schemas_enums and call MultiZoneExtractionResult(**raw_result).
    # None until extraction_node completes.

    query_relation: Literal[
        "continuation",
        "refinement",
        "new_context",
        "context_switch_back",
    ] = "continuation"
    # Output of Call 2 (classification LLM).
    # Default is "continuation" — safest assumption before classification runs.

    switch_back_to_turn: Optional[int] = None
    # When query_relation == "context_switch_back", the classification LLM
    # provides the turn number to restore from extraction_history.
    # None for all other query_relation values.

    new_image_detected: bool = False
    # True if the current turn includes an image attachment.
    # Set by orchestrator from backend TurnSignals.has_new_image.

    image_hash_changed: bool = False
    # True if the image in this turn is different from world_model's last image.
    # Set by orchestrator from backend TurnSignals.image_changed.
    # Passed as a fact to classification_node — it does not compute this itself.

    current_image_hash: Optional[str] = None
    # SHA-256 hash of the current turn's image, if present.
    # Used by merge logic to update world_model.zone_image_hashes.
```

No reducer. Overwrite semantics — replaced fresh each turn.

---

#### 1.4 `WorldModel`

The accumulated domain understanding of the conversation. This is the single
source of truth that all subagents read from. It persists across turns —
loaded from `conversations.world_model` in DB at start of turn, written back
at end of turn by the orchestrator.

This model has a custom reducer (`merge_world_model`). Nodes never replace the
entire WorldModel — they return a partial dict of only the fields they changed,
and the reducer merges them in.

```python
class WorldModel(BaseModel):

    # ── Extraction layer ──────────────────────────────────────────────────────

    current_extraction: Optional[dict] = None
    # The latest resolved MultiZoneExtractionResult, stored as dict.
    # This is the primary input to all subagent tool wrappers.
    # Updated every turn by extraction_node + merge logic.
    # On first turn: None (no prior context).
    # On continuation turns: unchanged from prior turn.
    # On refinement turns: prior extraction merged with delta from new turn.
    # On new_context turns: prior extraction retired to extraction_history,
    #                        new extraction becomes current.

    extraction_history: dict = Field(default_factory=dict)
    # Prior MultiZoneExtractionResult dicts keyed by str(turn_count).
    # Example: {"1": {...MultiZoneExtractionResult...}, "4": {...}}
    # Grows over the conversation — never cleared.
    # Used when query_relation == "context_switch_back" to restore prior context.
    # Reducer: merge (new keys added, existing keys updated, nothing deleted).

    zone_image_hashes: dict = Field(default_factory=dict)
    # Maps zone_id → SHA-256 hash of the image associated with that zone.
    # Example: {"living_room": "abc123...", "bedroom": "def456..."}
    # Used to detect when a user uploads a different image for the same zone.
    # Reducer: merge per zone_id — new/updated hashes overwrite, others preserved.

    # ── Image analysis layer ──────────────────────────────────────────────────

    image_analysis: Optional[dict] = None
    # Raw image analysis result from backend (Replicate depth map + scene analysis).
    # Set by orchestrator from backend WorldModel.room_analysis before ainvoke().
    # Stored as dict — subagents that need it import RoomAnalysis and parse it.
    # Replace semantics — if a new image is present, this is replaced entirely.
    # None if no image has been analysed yet.

    # ── Recommendation layer ──────────────────────────────────────────────────

    current_recommendation: Optional[dict] = None
    # The most recent recommendation shown to the user.
    # When a new recommendation is set, the prior one is rotated into
    # result_history before replacement. Never lost.

    result_history: list = Field(default_factory=list)
    # All prior recommendations in chronological order.
    # Only appended to — never directly overwritten by node updates.
    # Grows by one entry each time current_recommendation is replaced.

    # ── Accumulated knowledge ─────────────────────────────────────────────────

    entities: dict = Field(default_factory=dict)
    # Named entities accumulated across turns.
    # Keys are entity names (e.g. plant common names, room labels).
    # Values are whatever the node stored (True, a dict, etc.).
    # Example: {"Snake Plant": True, "living_room": {"zone_id": "living_room"}}
    # Reducer: merge — new keys added, existing keys updated, nothing deleted.

    constraints: dict = Field(default_factory=dict)
    # User constraints accumulated across turns.
    # Example: {"pet_safe": True, "budget": "low", "max_maintenance": "weekly"}
    # Reducer: merge — new keys added, existing keys updated, nothing deleted.
```

Has custom reducer `merge_world_model`. See Section 2.

---

#### 1.5 `ExecutionMetadata`

Operational metadata for monitoring, debugging, and cost tracking. Accumulated
across the ReAct loop — each tool call appends to it.

```python
class ExecutionMetadata(BaseModel):
    tools_called: list[str] = Field(default_factory=list)
    # Names of every tool called this turn, in order.
    # Example: ["search_plants", "strategise_placement"]
    # Reducer: append — lists concatenated, never reset mid-turn.

    tool_durations_ms: dict = Field(default_factory=dict)
    # Wall-clock duration of each tool call in milliseconds.
    # Example: {"search_plants": 340, "strategise_placement": 1200}
    # Reducer: merge — new keys added, existing keys updated.

    llm_calls: int = 0
    # Total number of LLM calls made this turn (across all nodes).
    # Reducer: sum integers.

    last_error: Optional[str] = None
    # The most recent error message from any node or tool, if any.
    # None if no errors occurred this turn.
    # Reducer: take update value if present, keep current if update is None.
```

Has custom reducer `merge_metadata`. See Section 2.

---

### Section 2 — Reducer Functions

Define these two reducer functions after the sub-model class definitions.
They are plain Python functions — no LangGraph imports needed inside them.

---

#### 2.1 `merge_world_model`

```python
def merge_world_model(current: WorldModel, update: WorldModel) -> WorldModel:
    """
    Merge a partial WorldModel update into the current WorldModel.

    Called by LangGraph automatically when any node returns a dict containing
    a 'world_model' key. The 'update' argument is whatever the node returned —
    it may have only some fields set (others will be their defaults).

    Rules per field:
        current_extraction:     replace if update is not None, keep if None
        extraction_history:     merge dicts — update keys win on conflict
        zone_image_hashes:      merge dicts — update keys win on conflict
        image_analysis:         replace if update is not None, keep if None
        current_recommendation: rotate current into result_history, then replace
                                 (only when update is not None)
        result_history:         never directly updated — only via recommendation rotation
        entities:               merge dicts — update keys win on conflict
        constraints:            merge dicts — update keys win on conflict
    """
    # Start from current as base
    merged = current.model_copy(deep=True)

    # current_extraction: replace if update provides one
    if update.current_extraction is not None:
        merged.current_extraction = update.current_extraction

    # extraction_history: always merge
    if update.extraction_history:
        merged.extraction_history = {
            **merged.extraction_history,
            **update.extraction_history,
        }

    # zone_image_hashes: always merge
    if update.zone_image_hashes:
        merged.zone_image_hashes = {
            **merged.zone_image_hashes,
            **update.zone_image_hashes,
        }

    # image_analysis: replace if update provides one
    if update.image_analysis is not None:
        merged.image_analysis = update.image_analysis

    # current_recommendation: rotate existing into history, then replace
    if update.current_recommendation is not None:
        if merged.current_recommendation is not None:
            merged.result_history = [
                *merged.result_history,
                merged.current_recommendation,
            ]
        merged.current_recommendation = update.current_recommendation

    # entities: merge
    if update.entities:
        merged.entities = {**merged.entities, **update.entities}

    # constraints: merge
    if update.constraints:
        merged.constraints = {**merged.constraints, **update.constraints}

    return merged
```

---

#### 2.2 `merge_metadata`

```python
def merge_metadata(
    current: ExecutionMetadata,
    update: ExecutionMetadata,
) -> ExecutionMetadata:
    """
    Merge a partial ExecutionMetadata update into the current metadata.

    Called by LangGraph automatically when any node returns a dict containing
    a 'metadata' key.

    Rules per field:
        tools_called:       append update list to current list
        tool_durations_ms:  merge dicts — update keys win on conflict
        llm_calls:          sum integers
        last_error:         take update value if not None, keep current if None
    """
    return ExecutionMetadata(
        tools_called=current.tools_called + update.tools_called,
        tool_durations_ms={
            **current.tool_durations_ms,
            **update.tool_durations_ms,
        },
        llm_calls=current.llm_calls + update.llm_calls,
        last_error=(
            update.last_error
            if update.last_error is not None
            else current.last_error
        ),
    )
```

---

### Section 3 — SupervisorState TypedDict

Define this after the reducer functions. This is the top-level state type that
LangGraph uses for the `StateGraph`.

```python
class SupervisorState(TypedDict):
    """
    Complete state for the FloraMind supervisor agent graph.

    Every node receives the full state and returns a partial dict containing
    only the fields it modified. LangGraph calls the reducer for each field
    to merge the partial update into the full state.

    Field reducers:
        messages:        add_messages (LangGraph built-in — append-only)
        session:         none (overwrite)
        interaction:     none (overwrite)
        turn_extraction: none (overwrite)
        world_model:     merge_world_model (custom)
        metadata:        merge_metadata (custom)
    """

    messages: Annotated[list[AnyMessage], add_messages]
    # Full conversation message history. LangGraph's add_messages reducer
    # appends new messages and deduplicates by ID. Never manually overwrite.
    # Includes HumanMessage, AIMessage, ToolMessage entries.

    session: SessionContext
    # User identity and tier. Set by orchestrator before ainvoke().
    # No reducer — overwrite. No node should modify this during graph execution.

    interaction: InteractionState
    # Per-turn operational state. Updated by classification_node and cleanup_node.
    # No reducer — overwrite the full object when updating.

    turn_extraction: Optional[TurnExtraction]
    # Ephemeral pre-processing outputs. Set by extraction_node and
    # classification_node. Reset to None by cleanup_node.
    # No reducer — overwrite. Subagents must not read from this.

    world_model: Annotated[WorldModel, merge_world_model]
    # Accumulated domain understanding. Custom merge reducer.
    # Nodes return only the fields they changed — reducer merges them in.

    metadata: Annotated[ExecutionMetadata, merge_metadata]
    # Operational metadata. Custom merge reducer.
    # Tool wrappers append to tools_called and tool_durations_ms.
```

---

### Section 4 — `__init__.py`

Create `recommender/agent/__init__.py` (empty) and
`recommender/agent/supervisor/__init__.py` with this export:

```python
# recommender/agent/supervisor/__init__.py
from recommender.agent.supervisor.state import (
    SessionContext,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ExecutionMetadata,
    merge_world_model,
    merge_metadata,
    SupervisorState,
)

__all__ = [
    "SessionContext",
    "InteractionState",
    "TurnExtraction",
    "WorldModel",
    "ExecutionMetadata",
    "merge_world_model",
    "merge_metadata",
    "SupervisorState",
]
```

---

## File 2 — `recommender/test/test_supervisor_state.py`

### Test Setup

```python
import pytest
from recommender.agent.supervisor.state import (
    SessionContext,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ExecutionMetadata,
    merge_world_model,
    merge_metadata,
    SupervisorState,
)
```

No fixtures needed. Every test constructs its own minimal objects inline.

---

### Group 1 — merge_world_model: current_extraction

**Test 1.1 — update with extraction replaces current**
```
current.current_extraction = {"zones": [{"zone_id": "living_room"}]}
update.current_extraction = {"zones": [{"zone_id": "bedroom"}]}
result = merge_world_model(current, update)
assert result.current_extraction == {"zones": [{"zone_id": "bedroom"}]}
```

**Test 1.2 — update with None preserves current**
```
current.current_extraction = {"zones": [{"zone_id": "living_room"}]}
update.current_extraction = None
result = merge_world_model(current, update)
assert result.current_extraction == {"zones": [{"zone_id": "living_room"}]}
```

**Test 1.3 — both None remains None**
```
current.current_extraction = None
update.current_extraction = None
result = merge_world_model(current, update)
assert result.current_extraction is None
```

---

### Group 2 — merge_world_model: extraction_history

**Test 2.1 — new key is added**
```
current.extraction_history = {"1": {"zones": []}}
update.extraction_history = {"3": {"zones": [{"zone_id": "office"}]}}
result = merge_world_model(current, update)
assert "1" in result.extraction_history
assert "3" in result.extraction_history
```

**Test 2.2 — update wins on key conflict**
```
current.extraction_history = {"1": {"zones": [{"zone_id": "old"}]}}
update.extraction_history = {"1": {"zones": [{"zone_id": "new"}]}}
result = merge_world_model(current, update)
assert result.extraction_history["1"] == {"zones": [{"zone_id": "new"}]}
```

**Test 2.3 — empty update dict preserves current**
```
current.extraction_history = {"1": {"zones": []}}
update.extraction_history = {}
result = merge_world_model(current, update)
assert result.extraction_history == {"1": {"zones": []}}
```

---

### Group 3 — merge_world_model: zone_image_hashes

**Test 3.1 — new zone added**
```
current.zone_image_hashes = {"living_room": "hash_a"}
update.zone_image_hashes = {"bedroom": "hash_b"}
result = merge_world_model(current, update)
assert result.zone_image_hashes == {"living_room": "hash_a", "bedroom": "hash_b"}
```

**Test 3.2 — existing zone hash updated**
```
current.zone_image_hashes = {"living_room": "hash_a"}
update.zone_image_hashes = {"living_room": "hash_b"}
result = merge_world_model(current, update)
assert result.zone_image_hashes["living_room"] == "hash_b"
```

**Test 3.3 — empty update preserves current**
```
current.zone_image_hashes = {"living_room": "hash_a"}
update.zone_image_hashes = {}
result = merge_world_model(current, update)
assert result.zone_image_hashes == {"living_room": "hash_a"}
```

---

### Group 4 — merge_world_model: image_analysis

**Test 4.1 — update with analysis replaces current**
```
current.image_analysis = {"light_level": "low"}
update.image_analysis = {"light_level": "bright_indirect"}
result = merge_world_model(current, update)
assert result.image_analysis == {"light_level": "bright_indirect"}
```

**Test 4.2 — update with None preserves current**
```
current.image_analysis = {"light_level": "low"}
update.image_analysis = None
result = merge_world_model(current, update)
assert result.image_analysis == {"light_level": "low"}
```

---

### Group 5 — merge_world_model: current_recommendation and result_history

**Test 5.1 — new recommendation rotates old into history**
```
current.current_recommendation = {"plants": ["Snake Plant"]}
current.result_history = []
update.current_recommendation = {"plants": ["Pothos"]}
result = merge_world_model(current, update)
assert result.current_recommendation == {"plants": ["Pothos"]}
assert len(result.result_history) == 1
assert result.result_history[0] == {"plants": ["Snake Plant"]}
```

**Test 5.2 — history accumulates across multiple recommendations**
```
current.current_recommendation = {"plants": ["Pothos"]}
current.result_history = [{"plants": ["Snake Plant"]}]
update.current_recommendation = {"plants": ["ZZ Plant"]}
result = merge_world_model(current, update)
assert result.current_recommendation == {"plants": ["ZZ Plant"]}
assert len(result.result_history) == 2
assert result.result_history[0] == {"plants": ["Snake Plant"]}
assert result.result_history[1] == {"plants": ["Pothos"]}
```

**Test 5.3 — first recommendation with no prior (current is None) does not append to history**
```
current.current_recommendation = None
current.result_history = []
update.current_recommendation = {"plants": ["Snake Plant"]}
result = merge_world_model(current, update)
assert result.current_recommendation == {"plants": ["Snake Plant"]}
assert result.result_history == []
```

**Test 5.4 — update with None recommendation preserves current**
```
current.current_recommendation = {"plants": ["Snake Plant"]}
update.current_recommendation = None
result = merge_world_model(current, update)
assert result.current_recommendation == {"plants": ["Snake Plant"]}
assert result.result_history == []
```

**Test 5.5 — result_history direct update in update object is ignored**
```
# result_history should only grow via recommendation rotation
# A node returning result_history directly in its update must not overwrite
current.current_recommendation = {"plants": ["Snake Plant"]}
current.result_history = [{"plants": ["old"]}]
update.result_history = []   # node tried to clear it — must be ignored
update.current_recommendation = None  # no new recommendation
result = merge_world_model(current, update)
assert result.result_history == [{"plants": ["old"]}]
```

---

### Group 6 — merge_world_model: entities and constraints

**Test 6.1 — entities accumulate across updates**
```
current.entities = {"Snake Plant": True}
update.entities = {"Pothos": True}
result = merge_world_model(current, update)
assert result.entities == {"Snake Plant": True, "Pothos": True}
```

**Test 6.2 — entity update wins on key conflict**
```
current.entities = {"Snake Plant": {"zone": "corner"}}
update.entities = {"Snake Plant": {"zone": "shelf"}}
result = merge_world_model(current, update)
assert result.entities["Snake Plant"] == {"zone": "shelf"}
```

**Test 6.3 — empty entities update preserves current**
```
current.entities = {"Snake Plant": True}
update.entities = {}
result = merge_world_model(current, update)
assert result.entities == {"Snake Plant": True}
```

**Test 6.4 — constraints accumulate**
```
current.constraints = {"pet_safe": True}
update.constraints = {"budget": "low"}
result = merge_world_model(current, update)
assert result.constraints == {"pet_safe": True, "budget": "low"}
```

**Test 6.5 — constraint update wins on conflict**
```
current.constraints = {"budget": "low"}
update.constraints = {"budget": "medium"}
result = merge_world_model(current, update)
assert result.constraints["budget"] == "medium"
```

---

### Group 7 — merge_world_model: immutability

**Test 7.1 — original current object is not mutated**
```
current = WorldModel(entities={"Snake Plant": True})
update = WorldModel(entities={"Pothos": True})
original_entities = dict(current.entities)
merge_world_model(current, update)
assert current.entities == original_entities   # current unchanged
```

**Test 7.2 — original update object is not mutated**
```
update = WorldModel(entities={"Pothos": True})
original_update_entities = dict(update.entities)
current = WorldModel()
merge_world_model(current, update)
assert update.entities == original_update_entities   # update unchanged
```

---

### Group 8 — merge_metadata

**Test 8.1 — tools_called appends**
```
current = ExecutionMetadata(tools_called=["search_plants"])
update = ExecutionMetadata(tools_called=["strategise_placement"])
result = merge_metadata(current, update)
assert result.tools_called == ["search_plants", "strategise_placement"]
```

**Test 8.2 — tools_called empty update appends nothing**
```
current = ExecutionMetadata(tools_called=["search_plants"])
update = ExecutionMetadata(tools_called=[])
result = merge_metadata(current, update)
assert result.tools_called == ["search_plants"]
```

**Test 8.3 — llm_calls are summed**
```
current = ExecutionMetadata(llm_calls=2)
update = ExecutionMetadata(llm_calls=1)
result = merge_metadata(current, update)
assert result.llm_calls == 3
```

**Test 8.4 — tool_durations_ms merges**
```
current = ExecutionMetadata(tool_durations_ms={"search_plants": 340})
update = ExecutionMetadata(tool_durations_ms={"strategise_placement": 1200})
result = merge_metadata(current, update)
assert result.tool_durations_ms == {"search_plants": 340, "strategise_placement": 1200}
```

**Test 8.5 — tool_durations_ms update wins on conflict**
```
current = ExecutionMetadata(tool_durations_ms={"search_plants": 340})
update = ExecutionMetadata(tool_durations_ms={"search_plants": 400})
result = merge_metadata(current, update)
assert result.tool_durations_ms["search_plants"] == 400
```

**Test 8.6 — last_error takes update when present**
```
current = ExecutionMetadata(last_error="prior error")
update = ExecutionMetadata(last_error="new error")
result = merge_metadata(current, update)
assert result.last_error == "new error"
```

**Test 8.7 — last_error keeps current when update is None**
```
current = ExecutionMetadata(last_error="prior error")
update = ExecutionMetadata(last_error=None)
result = merge_metadata(current, update)
assert result.last_error == "prior error"
```

**Test 8.8 — both last_error None stays None**
```
current = ExecutionMetadata(last_error=None)
update = ExecutionMetadata(last_error=None)
result = merge_metadata(current, update)
assert result.last_error is None
```

---

### Group 9 — SupervisorState structure

**Test 9.1 — can instantiate with all fields**
```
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
```

**Test 9.2 — WorldModel defaults are correct**
```
wm = WorldModel()
assert wm.current_extraction is None
assert wm.extraction_history == {}
assert wm.zone_image_hashes == {}
assert wm.image_analysis is None
assert wm.current_recommendation is None
assert wm.result_history == []
assert wm.entities == {}
assert wm.constraints == {}
```

**Test 9.3 — InteractionState defaults are correct**
```
i = InteractionState()
assert i.intent is None
assert i.query_relation is None
assert i.turn_count == 1
assert i.clarification_needed is False
assert i.clarification_question is None
assert i.active_zone_ids == []
```

**Test 9.4 — TurnExtraction defaults are correct**
```
te = TurnExtraction()
assert te.raw_result is None
assert te.query_relation == "continuation"
assert te.switch_back_to_turn is None
assert te.new_image_detected is False
assert te.image_hash_changed is False
assert te.current_image_hash is None
```

**Test 9.5 — ExecutionMetadata defaults are correct**
```
m = ExecutionMetadata()
assert m.tools_called == []
assert m.tool_durations_ms == {}
assert m.llm_calls == 0
assert m.last_error is None
```

**Test 9.6 — SessionContext tier literal validation**
```
# valid tiers must not raise
SessionContext(tier="anonymous")
SessionContext(tier="free")
SessionContext(tier="premium")

# invalid tier must raise ValidationError
with pytest.raises(Exception):
    SessionContext(tier="enterprise")
```

**Test 9.7 — TurnExtraction query_relation literal validation**
```
# valid values must not raise
TurnExtraction(query_relation="continuation")
TurnExtraction(query_relation="refinement")
TurnExtraction(query_relation="new_context")
TurnExtraction(query_relation="context_switch_back")

# invalid value must raise ValidationError
with pytest.raises(Exception):
    TurnExtraction(query_relation="unknown")
```

---

### Group 10 — Composite scenario tests

These test multi-step merge sequences that simulate real conversation turns.

**Test 10.1 — Two-turn recommendation flow**
```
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
assert wm.constraints == {"pet_safe": True}   # carried forward
```

**Test 10.2 — Context switch stores then restores extraction**
```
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
assert "1" in wm.extraction_history   # history still preserved
```

**Test 10.3 — metadata accumulates across ReAct loop iterations**
```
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
```

---

## Implementation Order

```
1. Create recommender/agent/__init__.py                (empty)
2. Create recommender/agent/supervisor/__init__.py     (exports from state.py)
3. Create recommender/agent/supervisor/state.py        (all models + reducers + TypedDict)
4. Create recommender/test/test_supervisor_state.py    (all test groups 1-10)
5. Run: pytest recommender/test/test_supervisor_state.py -v
6. All tests must pass before proceeding to Step 2
```

---

## Hard Constraints

- Do not import from `app/` in any file created here
- Do not import `langgraph` in `state.py` except for `add_messages` and `AnyMessage`
- Do not construct a `StateGraph` anywhere in this step
- Do not make any LLM calls in this step
- Do not make any external API calls in this step
- Field names in `SupervisorState`, `WorldModel`, and all sub-models are frozen
  once this step is merged — downstream nodes depend on exact names
- `result_history` must only grow via `current_recommendation` rotation in
  `merge_world_model` — no node should ever set `result_history` directly
- `turn_extraction` is ephemeral — cleanup_node will reset it to None after
  each turn. No subagent tool wrapper reads from it.

---

## Done When

`pytest recommender/test/test_supervisor_state.py -v` runs and all tests pass
with zero failures, zero errors, zero LangGraph graph construction involved.

---

*FloraMind Supervisor State PRD — Step 1 of AI Intelligence Layer*