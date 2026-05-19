# FloraMind Supervisor Agent — Graph Assembly PRD

## Overview

The FloraMind supervisor is a LangGraph StateGraph that orchestrates a multi-node
pipeline for every user turn. It takes a user message (with optional image), runs
pre-processing, analysis, and a ReAct loop, then emits a final response.

This document defines every node, every edge, every conditional routing decision,
every state contract, and every design constraint needed to assemble `graph.py`.

---

## 1. Node Inventory

| Node name | Function | AGENT_NAME constant |
|---|---|---|
| `route_node` | Entry router — decides clarification vs extraction path | — |
| `clarification_handler` | Handles turns where prior turn needs clarification | — |
| `extraction_node` | Gemini — extracts zone schema from image + text | `user_query_schema_extraction` |
| `classification_node` | Groq — classifies query_relation | `user_query_schema_extraction` |
| `merge_node` | Merges extraction + classification into WorldModel | — |
| `image_analysis_node` | Depth map + BBox via Replicate | `image_analysis` |
| `supervisor_node` | Main LLM agent — ReAct loop entry | `supervisor_node` |
| `tool_node` | LangGraph ToolNode — executes tool calls | — |
| `cleanup_node` | Resets ephemeral state, increments turn_count | — |

---

## 2. Full Graph Topology

```
START
  │
  ▼
route_node ──────────────────────────────────────────────────────────┐
  │                                                                   │
  │ [default: no clarification pending]                               │ [clarification_needed=True]
  │                                                                   │
  ├──── fan-out ────┐                                                 ▼
  │                 │                                       clarification_handler
  ▼                 ▼                                                 │
extraction_node   classification_node                                 │
  │                 │                                                 │
  └──── fan-in ─────┘                                                 │
            │                                                         │
            ▼                                                         │
         merge_node ◄────────────────────────────────────────────────┘
            │
            ▼
     image_analysis_node
            │
            ▼
      supervisor_node ◄──────────────────────────────────────────────┐
            │                                                         │
            │ [has tool_calls]                                        │
            ▼                                                         │
          tool_node ──────────────────────────────────────────────────┘
            │
            │ [no tool_calls]
            ▼
       cleanup_node
            │
            ▼
           END
```

---

## 3. Node-by-Node Specification

---

### 3.1 route_node

**Purpose:** First node executed every turn. Reads state to decide whether this
turn is a clarification response (user answering a question we asked) or a normal
new turn requiring full extraction and classification.

**Inputs read from state:**
- `state["interaction"].clarification_needed` — bool
- `state["interaction"].clarification_question` — Optional[str]
- `state["messages"]` — to verify a new human message exists

**Outputs written to state:** None. route_node is a pure router — it writes nothing.

**Conditional edge logic:**

```python
def route_after_route_node(state: SupervisorState) -> Literal["clarification_handler", "parallel_preprocess"]:
    if state["interaction"].clarification_needed:
        return "clarification_handler"
    return "parallel_preprocess"
```

Where `"parallel_preprocess"` is the name of a Send-based fan-out node or a
conditional edge that simultaneously targets both `extraction_node` and
`classification_node`.

**Important constraints:**
- route_node must never modify state. If it returns a dict, it must be empty `{}`.
- The clarification check reads the flag set by the PREVIOUS turn's supervisor_node.
  cleanup_node does NOT clear clarification_needed — supervisor_node owns clearing it
  when it decides the clarification has been received.
- If messages list is empty (malformed invocation), route_node should route to
  clarification_handler as a safe fallback rather than crashing.

---

### 3.2 clarification_handler

**Purpose:** Handles turns where the user is responding to a clarifying question
asked by the supervisor in the prior turn. Processes the user's clarification,
reformats the interaction state, and routes to merge_node for full processing.

**Inputs read from state:**
- `state["interaction"].clarification_question` — the question that was asked
- `state["interaction"].clarification_needed` — should be True
- `state["messages"][-1]` — the user's clarification response
- `state["world_model"].zone_sessions` — current zone context

**Outputs written to state:**
- `interaction` — clears `clarification_needed=False`, clears `clarification_question=None`
- `messages` — optionally adds an acknowledgment prefix (implementation detail)

**Fixed edge:** clarification_handler → merge_node

**Rationale for routing to merge_node (not supervisor_node directly):**
The user's clarification response may contain new zone information or refined
constraints that need to be merged into the WorldModel before the supervisor
can act on them. merge_node handles this via the existing query_relation logic.

**Important constraints:**
- clarification_handler must set `clarification_needed=False` — failing to do so
  creates an infinite loop where every subsequent turn routes here.
- clarification_handler does NOT call extraction_node or classification_node.
  The orchestrator must have already set turn_extraction with sensible defaults
  before ainvoke (new_image_detected=False, active_zone_image_changed=False).

---

### 3.3 extraction_node + classification_node (parallel fan-out)

**Purpose:** Run simultaneously — extraction_node calls Gemini to parse zone
schema from image+text; classification_node calls Groq to classify query_relation.
Both write to different fields of `turn_extraction`. LangGraph's fan-in (merge_node)
waits for both.

**Fan-out implementation:**

```python
# In graph builder:
graph.add_node("extraction_node", user_query_schema_extraction)
graph.add_node("classification_node", classify_conversation)

# Fan-out from route_node to both:
graph.add_conditional_edges(
    "route_node",
    route_after_route_node,
    {
        "clarification_handler": "clarification_handler",
        # Fan-out: LangGraph sends to BOTH when condition is "parallel_preprocess"
        "parallel_preprocess": ["extraction_node", "classification_node"],
    }
)
```

LangGraph supports passing a list as the target of a conditional edge to fan-out
to multiple nodes simultaneously.

**Fan-in at merge_node:**
LangGraph automatically waits for all nodes in a fan-out to complete before
advancing to the next node. Since both extraction_node and classification_node
return partial `turn_extraction` updates, the overwrite reducer assembles the
final TurnExtraction before merge_node executes.

**State write contract — extraction_node:**
- `turn_extraction.raw_result` — the parsed MultiZoneExtractionResult dict
- `metadata` — llm_calls=1, tools_called=[AGENT_NAME]
- Does NOT write: query_relation, target_zone_id, new_image_detected, active_zone_image_changed
  (those are set by orchestrator or classification_node)

**State write contract — classification_node:**
- `turn_extraction.query_relation` — validated Literal value
- `turn_extraction.target_zone_id` — only set when query_relation == "zone_transition"
- `turn_extraction.raw_result` — COPIED FORWARD from existing turn_extraction
  (critical: classification must not wipe extraction's output)
- `turn_extraction.new_image_detected` — COPIED FORWARD
- `turn_extraction.active_zone_image_changed` — COPIED FORWARD
- `turn_extraction.current_image_hash` — COPIED FORWARD
- `turn_extraction.switch_back_to_turn` — COPIED FORWARD
- `metadata` — llm_calls=1, tools_called=[AGENT_NAME]

**Error handling:**
Both nodes use `_error_return` which only returns `metadata`. On error, the
`turn_extraction` key is absent from the returned dict — the existing
turn_extraction in state is preserved (set by orchestrator before ainvoke).
merge_node must handle the case where raw_result is None or query_relation
is the default "continuation".

**Important constraints:**
- extraction_node failing (no images, MCP down, LLM down) MUST NOT block
  the full turn. It returns `_error_return` with `recoverable=True` where
  appropriate, and merge_node handles None raw_result gracefully.
- classification_node failing similarly falls back to default "continuation".
- Both nodes read `turn_extraction` from state to copy forward fields —
  the orchestrator MUST set initial turn_extraction before ainvoke with
  `new_image_detected`, `active_zone_image_changed`, `current_image_hash`.

---

### 3.4 merge_node

**Purpose:** The convergence point of the fan-out. Merges raw extraction output
and classification output into WorldModel.zone_sessions. Handles zone lifecycle
transitions based on query_relation. Sets active_zone_id for the turn.

**Inputs read from state:**
- `state["turn_extraction"]` — the merged TurnExtraction after fan-in
- `state["world_model"].zone_sessions` — existing zone sessions
- `state["world_model"].current_extraction` — prior extraction context
- `state["interaction"]` — active_zone_id, pending_zones, turn_count
- `state["interaction"].pending_pushback` — checked on user_override

**Core merge logic by query_relation:**

| query_relation | merge_node action |
|---|---|
| `continuation` | No zone_sessions changes. current_extraction unchanged. |
| `refinement` | Delta from raw_result merged into active zone's zone_request. |
| `new_context` | All zone_sessions cleared. Current extraction retired to extraction_history. New zones built from raw_result. |
| `zone_transition` | active_zone_id switched to target_zone_id. Current zone status → "complete". |
| `new_recommendation` | current_recommendation rotated into recommendation_history for active zone. |
| `user_override` | pending_pushback.original_zone_request_delta applied to active zone_request. pending_pushback cleared. |
| `context_switch_back` | Reserved V2 — no-op for now. |

**Zone creation logic (new zones from raw_result):**

When raw_result contains new zone_ids not in existing zone_sessions:
1. Create ZoneSession with status="unstarted" for each new zone
2. Set user_label from ZoneRequest.user_label
3. Set zone_request to the full ZoneRequest dict
4. Set image_index from ZoneRequest.linked_image_index (links zone to uploaded image)
5. If this is the only zone detected, immediately set status="active" and
   set active_zone_id in InteractionState

**Pending zones logic:**

When raw_result contains multiple zones:
1. First zone → status="active", becomes active_zone_id
2. Remaining zones → status="unstarted", added to interaction.pending_zones
   (as list of {zone_id, user_label} dicts for display in zone_selection UI)

**State write contract:**
- `world_model` — zone_sessions, current_extraction, extraction_history,
  zone_image_hashes (if new image linked)
- `interaction` — active_zone_id, current_zone, pending_zones, pending_pushback
  (cleared on user_override)
- Does NOT write: turn_extraction (extraction_node and classification_node own that)

**Fixed edge:** merge_node → image_analysis_node

**No conditional edge at merge_node.** Even when query_relation is "continuation"
or "zone_transition" (where image analysis seems unnecessary), we still pass
through image_analysis_node. That node self-skips via `if original_image.image_analysed:
return {}` when the image has already been processed. This keeps the graph topology
simple and unconditional.

The only exception: if there is NO active zone (edge case where merge_node
couldn't establish one), image_analysis_node returns _error_return for missing
zone_session. supervisor_node handles this gracefully.

---

### 3.5 image_analysis_node

**Purpose:** Runs depth map (ZoeDepth) and bounding box detection (YOLO) on the
active zone's image. Populates WorldModel with depth_image and bbox data needed
by placement tool wrappers.

**Pre-condition guards (in order — all checked before runtime context access):**
1. `zone_session` exists for `active_zone_id` — else FATAL error
2. `zone_image_schema` exists for `zone_session.image_index` — else FATAL error
3. `original_image.image_analysed == False` — else return `{}` (silent skip)

**The `{}` return is intentional and important.** When image_analysis_node returns
`{}`, LangGraph merges nothing — the WorldModel is unchanged. The graph advances
to supervisor_node with the existing WorldModel intact. This is the normal path
for all turns after Turn 1.

**Inputs read from state:**
- `state["interaction"].active_zone_id`
- `state["world_model"].zone_sessions[active_zone_id].image_index`
- `state["world_model"].images[image_index].original_image`
- `state["world_model"].zone_sessions[active_zone_id].zone_request` — for surface lemmatization
- `state["world_model"].current_extraction` — fallback for zone_request
- `config["configurable"]["image_output_dir"]` — output directory for depth maps

**State write contract (success path):**
- `world_model.images[zone_image_index]` — updated ImageSchema with depth_image set,
  original_image.image_analysed=True, mask_image and compressed_image preserved
- `world_model.zones_surface_objects_bbox[active_zone_id]` — bbox detection results
- `metadata.tools_called` — [AGENT_NAME]

**Fixed edge:** image_analysis_node → supervisor_node

---

### 3.6 supervisor_node

**Purpose:** The main LLM agent. Receives the assembled context from all prior
nodes, generates either a final response or a tool call decision. Entry point
of the ReAct loop.

**Inputs read from state:**
- `state["messages"]` — full conversation history
- `state["world_model"]` — full WorldModel including zone_sessions, plant_candidates,
  placement_slots, inpainted_images, zones_surface_objects_bbox
- `state["interaction"]` — active_zone_id, clarification_needed, pending_pushback,
  turn_count
- `state["turn_extraction"]` — query_relation (as routing hint in dynamic context)
- `state["last_tool_agent_error"]` — if set, supervisor reads and acts on it

**Two-SystemMessage pattern:**
1. Static system prompt — fetched from MCP server once per turn
2. Dynamic context — built from state each call via `_build_dynamic_context(state)`
   Contains: active zone, pending zones, zone_sessions summary, turn signals,
   pending_pushback summary, last_tool_error if user_facing=True

**Pushback mechanism:**
When supervisor decides to push back on a user request:
1. LLM appends `<supervisor_decision>` XML block to response text
2. `_parse_pushback_from_response()` extracts the decision
3. `_strip_decision_block()` removes it from the user-facing message
4. supervisor_node writes `interaction.pending_pushback` with category, summary, delta
5. Node returns AIMessage without tool_calls → routes to cleanup_node

**Compliance notes:**
When merge_node detects `user_override` and applies the delta, it sets
`interaction.clarification_question` to the compliance_note string (reusing
this field as a one-time note carrier). supervisor_node reads this after tool
execution and appends it once to the response. On next call to `_build_dynamic_context`,
the compliance_note is consumed and cleared.

**State write contract:**
- `messages` — AIMessage with either text content (final response) or
  tool_calls (triggering tool_node)
- `interaction` — may update clarification_needed, clarification_question,
  pending_pushback (on pushback decision)
- `metadata` — llm_calls=1, tools_called=[AGENT_NAME]

**Conditional edge — `should_continue`:**

```python
def should_continue(state: SupervisorState) -> Literal["tools", "end"]:
    messages = state["messages"]
    last_message = messages[-1]
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        return "tools"
    return "end"
```

`"tools"` → tool_node
`"end"` → cleanup_node

**Important: `should_continue` inspects `messages[-1]`, not a separate flag.**
This is why supervisor_node MUST append AIMessage to messages before returning —
the routing decision reads from messages directly.

**ReAct loop depth:**
No hard limit is enforced in the graph itself. The supervisor LLM decides
when to stop calling tools. The system prompt instructs it to complete
recommendation in at most N tool calls. If the LLM enters an infinite loop,
this must be caught at the orchestrator level via a max_iterations config.

---

### 3.7 tool_node

**Purpose:** LangGraph's built-in `ToolNode` executes tool calls from the last
AIMessage and appends ToolMessage results to messages.

**Tool set:**
```python
SUPERVISOR_TOOLS = [
    run_full_plant_recommendation_pipeline,
    get_plants_inventory,
    get_plant_pot_recommendation_for_spots,
    perform_inpaint,
    perform_placement_identification,
]
```

**Inputs:** Reads `state["messages"][-1].tool_calls` to know which tools to run.

**State write contract:**
- `messages` — appends ToolMessage for each tool call
- `world_model` — tool wrappers return partial WorldModel updates
  (plant_candidates, placement_slots, plant_placement, inpainted_images)
- `last_tool_agent_error` — set when a tool fails recoverably,
  cleared (set to None) when a tool succeeds

**Fixed edge:** tool_node → supervisor_node

The unconditional loop back to supervisor_node means the ReAct loop
continues until supervisor_node decides not to call tools. ToolNode does
not make routing decisions.

**Error handling:**
Tool wrappers use `Command` to write both ToolMessage and world_model updates
atomically. On recoverable failure, tool wrapper sets `last_tool_agent_error`
with `user_facing=True|False`. supervisor_node reads this on next call and
decides whether to retry, use a fallback, or surface the error to the user.

---

### 3.8 cleanup_node

**Purpose:** Always the final node before END. Resets all ephemeral state
produced during this turn so the next turn starts clean.

**Inputs read from state:**
- `state["interaction"].turn_count`
- `state["turn_extraction"]`
- `state["world_model"]` — ephemeral pipeline fields

**State write contract:**
- `turn_extraction` → None
- `interaction.turn_count` → incremented by 1
- `interaction.clarification_needed` → False (in case supervisor set it mid-turn
  but it was never consumed — defensive reset)
- `world_model.plant_candidates` → reset to None (ephemeral, rebuilt each turn)
- `world_model.detected_spots` / `placement_result` → reset (if present)
- Does NOT reset: zone_sessions, images, zones_surface_objects_bbox,
  current_extraction, extraction_history (all persistent across turns)
- Does NOT reset: last_tool_agent_error — this is supervisor's responsibility

**Fixed edge:** cleanup_node → END

---

## 4. Complete Edge Table

| From | To | Type | Condition |
|---|---|---|---|
| START | route_node | Fixed | Always |
| route_node | clarification_handler | Conditional | `interaction.clarification_needed == True` |
| route_node | extraction_node | Conditional (fan-out) | `interaction.clarification_needed == False` |
| route_node | classification_node | Conditional (fan-out) | `interaction.clarification_needed == False` |
| clarification_handler | merge_node | Fixed | Always |
| extraction_node | merge_node | Fixed | Fan-in (waits for classification_node too) |
| classification_node | merge_node | Fixed | Fan-in (waits for extraction_node too) |
| merge_node | image_analysis_node | Fixed | Always |
| image_analysis_node | supervisor_node | Fixed | Always |
| supervisor_node | tool_node | Conditional | `messages[-1].tool_calls` is non-empty |
| supervisor_node | cleanup_node | Conditional | `messages[-1].tool_calls` is empty or absent |
| tool_node | supervisor_node | Fixed | Always |
| cleanup_node | END | Fixed | Always |

---

## 5. Graph Builder Implementation Sketch

```python
from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from recommender.agents.supervisor.state import SupervisorState
from recommender.agents.supervisor.nodes.route_node import route_node
from recommender.agents.supervisor.nodes.clarification_handler import clarification_handler
from recommender.agents.supervisor.nodes.extraction_node import user_query_schema_extraction
from recommender.agents.supervisor.nodes.conversation_classification import classify_conversation
from recommender.agents.supervisor.nodes.merge_node import merge_node
from recommender.agents.supervisor.nodes.image_analysis import image_analysis
from recommender.agents.supervisor.nodes.supervisor_node import supervisor_node
from recommender.agents.supervisor.nodes.cleanup_node import cleanup_node
from recommender.agents.supervisor.tools import SUPERVISOR_TOOLS


def build_supervisor_graph() -> CompiledGraph:
    builder = StateGraph(SupervisorState)

    # ── Register nodes ─────────────────────────────────────────────────────────
    builder.add_node("route_node",            route_node)
    builder.add_node("clarification_handler", clarification_handler)
    builder.add_node("extraction_node",       user_query_schema_extraction)
    builder.add_node("classification_node",   classify_conversation)
    builder.add_node("merge_node",            merge_node)
    builder.add_node("image_analysis_node",   image_analysis)
    builder.add_node("supervisor_node",       supervisor_node)
    builder.add_node("tool_node",             ToolNode(SUPERVISOR_TOOLS))
    builder.add_node("cleanup_node",          cleanup_node)

    # ── Entry point ────────────────────────────────────────────────────────────
    builder.set_entry_point("route_node")

    # ── route_node → fan-out or clarification ─────────────────────────────────
    builder.add_conditional_edges(
        "route_node",
        _route_decision,
        {
            "clarification": "clarification_handler",
            "extraction":    "extraction_node",        # fan-out: LangGraph sends to both
            # Note: classification_node added below via Send API or parallel edge
        }
    )
    # Parallel fan-out:
    # When returning "extraction", graph also sends to "classification_node".
    # LangGraph supports list targets in add_conditional_edges:
    builder.add_conditional_edges(
        "route_node",
        _route_decision,
        {
            "clarification":       "clarification_handler",
            "parallel_preprocess": ["extraction_node", "classification_node"],
        }
    )

    # ── Clarification path ─────────────────────────────────────────────────────
    builder.add_edge("clarification_handler", "merge_node")

    # ── Fan-in at merge_node (implicit — LangGraph waits for both) ─────────────
    builder.add_edge("extraction_node",    "merge_node")
    builder.add_edge("classification_node", "merge_node")

    # ── Linear pipeline ────────────────────────────────────────────────────────
    builder.add_edge("merge_node",           "image_analysis_node")
    builder.add_edge("image_analysis_node",  "supervisor_node")

    # ── ReAct loop ─────────────────────────────────────────────────────────────
    builder.add_conditional_edges(
        "supervisor_node",
        _should_continue,
        {
            "tools": "tool_node",
            "end":   "cleanup_node",
        }
    )
    builder.add_edge("tool_node", "supervisor_node")

    # ── Final edge ─────────────────────────────────────────────────────────────
    builder.add_edge("cleanup_node", END)

    return builder.compile(name="floramind_supervisor")


# ── Routing functions ──────────────────────────────────────────────────────────

def _route_decision(
    state: SupervisorState,
) -> Literal["clarification", "parallel_preprocess"]:
    if state["interaction"].clarification_needed:
        return "clarification"
    return "parallel_preprocess"


def _should_continue(
    state: SupervisorState,
) -> Literal["tools", "end"]:
    messages = state["messages"]
    if not messages:
        return "end"
    last = messages[-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        return "tools"
    return "end"
```

---

## 6. State Contracts by Phase

### Phase 1: Pre-invocation (Orchestrator responsibility)
Before calling `graph.ainvoke()`, the orchestrator MUST set:
```python
initial_state = {
    "messages": [...],          # full history + new HumanMessage
    "session": SessionContext(...),
    "interaction": InteractionState(
        active_zone_id=...,     # from DB
        turn_count=N,           # from DB
        clarification_needed=prior_clarification_needed,
        # All other fields restored from DB
    ),
    "world_model": WorldModel(...),   # restored from DB
    "turn_extraction": TurnExtraction(
        new_image_detected=bool,          # from TurnSignals
        active_zone_image_changed=bool,   # computed by orchestrator
        current_image_hash=str | None,    # SHA-256 of current image
    ),
    "metadata": ExecutionMetadata(),  # fresh each turn
    "last_tool_agent_error": None,
}
```

### Phase 2: After route_node
State unchanged. route_node is a pure router.

### Phase 3: After extraction_node + classification_node (parallel)
```python
state["turn_extraction"] = TurnExtraction(
    raw_result=...,               # from extraction_node
    query_relation=...,           # from classification_node
    target_zone_id=...,           # from classification_node (zone_transition only)
    new_image_detected=...,       # copied forward by classification_node
    active_zone_image_changed=...,
    current_image_hash=...,
)
state["metadata"].llm_calls == 2  # one from each node
```

### Phase 4: After merge_node
```python
state["world_model"].zone_sessions  # updated with new/modified zones
state["world_model"].current_extraction  # updated if refinement/new_context
state["interaction"].active_zone_id  # set to active zone for this turn
state["interaction"].current_zone    # full ZoneRequest dict
state["interaction"].pending_zones   # remaining unstarted zones
state["interaction"].pending_pushback  # None if user_override was processed
```

### Phase 5: After image_analysis_node
```python
# If image was newly analysed:
state["world_model"].images[idx].original_image.image_analysed == True
state["world_model"].images[idx].depth_image  # set
state["world_model"].zones_surface_objects_bbox[active_zone_id]  # set

# If image already analysed (return {}):
# Nothing changes
```

### Phase 6: After supervisor_node (pre-tool)
```python
state["messages"][-1]  # AIMessage with tool_calls=[...]
```

### Phase 7: After tool_node
```python
state["messages"][-1]  # ToolMessage with tool result
state["world_model"].plant_candidates  # populated (if search tool ran)
state["world_model"].placement_slots   # populated (if placement ran)
state["world_model"].plant_placement   # populated (if placement strategy ran)
state["world_model"].inpainted_images  # populated (if inpaint ran)
state["last_tool_agent_error"]         # None on success, dict on recoverable failure
```

### Phase 8: After supervisor_node (final response)
```python
state["messages"][-1]  # AIMessage with text content, no tool_calls
state["interaction"].clarification_needed  # possibly True if supervisor asks question
state["interaction"].pending_pushback      # possibly set if supervisor pushed back
```

### Phase 9: After cleanup_node (final state written to DB)
```python
state["turn_extraction"]  # None
state["interaction"].turn_count  # N + 1
state["interaction"].clarification_needed  # False (defensive reset)
state["world_model"].plant_candidates  # None (ephemeral reset)
```

---

## 7. Error Propagation Rules

### 7.1 Recoverable node errors
When extraction_node, classification_node, or image_analysis_node return
`_error_return(AgentError(..., recoverable=True))`:
- The error is logged in `metadata.errors_log`
- The node does NOT write its primary output key (turn_extraction or world_model)
- Downstream nodes receive the prior state value for that key
- Processing CONTINUES — the graph does not halt
- supervisor_node receives a potentially degraded context and generates
  a best-effort response

### 7.2 Fatal node errors
When a node returns `_error_return(AgentError(..., recoverable=False))`:
- Same logging behaviour as recoverable
- supervisor_node still runs — it may surface the error to the user
- Graph does not halt on fatal errors either — the supervisor decides response

### 7.3 Unhandled exceptions
LangGraph catches unhandled exceptions from nodes and surfaces them as
graph-level errors. The orchestrator's try/except around `graph.ainvoke()`
catches these. The orchestrator is responsible for generating a fallback
response ("something went wrong") and persisting what state it can.

### 7.4 tool_node errors
Tool wrappers handle their own errors via `last_tool_agent_error`. They never
raise unhandled exceptions. supervisor_node reads `last_tool_agent_error` on
each call and decides:
- If `user_facing=True`: include soft error message in response
- If `user_facing=False`: log silently, attempt alternate tool or conclude

---

## 8. Config and Runtime Context

### 8.1 `config["configurable"]` fields
```python
{
    "image_output_dir": str,     # override DEFAULT_OUTPUT_DIR for depth maps
    "thread_id": str,            # LangGraph checkpoint key
    "user_id": str,              # for rate limiting / logging
}
```

### 8.2 `runtime.context` fields (RuntimeContext)
```python
class RuntimeContext:
    mcp_client: FastMCPClientOps          # for prompt fetching (extraction, classification)
    llm_registry: LLMRegistry             # for LLM client retrieval
    replicate_client: ReplicateClient     # for image_analysis depth map + bbox
    lemma_model: Any                      # simplemma lemmatizer for surface names
    event_emitter: AgentEventEmitter      # optional, emits streaming events to Redis
```

Access patterns per node:
- extraction_node: `runtime.context.mcp_client` (attribute)
- classification_node: `runtime.context["mcp_client"]` (dict key)
- image_analysis_node: `runtime.context.replicate_client` (attribute)
- supervisor_node: `runtime.context.mcp_client` (attribute, for static prompt)

---

## 9. Streaming and Event Emission

Each node emits typed events to `runtime.context.event_emitter` which writes
to a Redis Stream. These are NOT embedded in message content.

| Node | Started event | Complete event |
|---|---|---|
| extraction_node | `ExtractionStartedEvent()` | `ExtractionCompleteEvent(zone_count, has_global_constraints)` |
| classification_node | `ClassificationStartedEvent()` | `ClassificationCompleteEvent(query_relation, target_zone_id)` |
| image_analysis_node | `ImageAnalysisStartedEvent(zone_id)` | `ImageAnalysisCompleteEvent(zone_id, surface_count)` |
| supervisor_node | `SupervisorLlmStartEvent` | `SupervisorLlmEndEvent`, `SupervisorResponseEvent`, `SupervisorToolCalledEvent`, `SupervisorPushbackEvent` |

The infrastructure layer reads `pending_ui_events` from state and emits to Redis.
Nodes themselves call `event_emitter.emit(...)` inline during execution.
`event_emitter` is always optional — `getattr(runtime.context, "event_emitter", None)`
so absent emitter never crashes any node.

---

## 10. Checkpointing

LangGraph checkpointing saves state after each node completes. This means:
- If the graph crashes mid-turn, replay resumes from the last checkpoint
- Checkpoint key = `config["configurable"]["thread_id"]`
- The orchestrator provides a `MemorySaver` or `PostgresSaver` at compile time:
  ```python
  graph = builder.compile(checkpointer=PostgresSaver(conn), name="floramind_supervisor")
  ```
- State is automatically checkpointed — no node needs to call save manually

---

## 11. Key Design Decisions and Rationale

**Why extraction and classification run in parallel (not sequential):**
Both are LLM calls with ~500ms latency. Parallelism saves ~500ms per turn.
They write to different fields of TurnExtraction so there is no write conflict.

**Why merge_node always routes to image_analysis_node (no conditional skip):**
The self-skip guard (`image_analysed=True → return {}`) inside image_analysis_node
keeps the graph topology unconditional and simple. Adding a conditional edge at
merge_node would require merge_node to know about image analysis state, creating
coupling. The current design respects separation of concerns.

**Why tool_node → supervisor_node is unconditional (not tool_node → END):**
The supervisor always needs to see tool results before generating its final response.
Routing directly to END from tool_node would skip the final response generation.

**Why cleanup_node is a separate node (not cleanup inside supervisor_node):**
Cleanup must always run — even if supervisor_node raises an unhandled exception.
Separating cleanup into its own node means LangGraph's error recovery can still
checkpoint the post-cleanup state. Also, cleanup needs to run after the ReAct
loop completes (not after each individual supervisor call).

**Why `should_continue` reads messages[-1] (not a dedicated flag):**
AIMessage.tool_calls is the canonical LangGraph convention for tool routing.
Using a separate flag in InteractionState would require supervisor_node to
write two things atomically. Reading from messages is stateless and always
correct because LangGraph's add_messages reducer guarantees message ordering.

**Why clarification_handler routes to merge_node (not directly to supervisor_node):**
User's clarification response may contain new zone data. Running it through
merge_node ensures the WorldModel is updated before supervisor responds.
This also means clarification responses can trigger image analysis if a
new image was attached to the clarification.