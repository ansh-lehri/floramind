# FloraMind Supervisor Node — Product Requirements Document

> **Document Type:** Product Requirements Document (PRD)
> **Audience:** Claude Code implementing supervisor_node
> **Companion Doc:** `SUPERVISOR_NODE_TECHNICAL_IMPL.md` — read both before writing any code
> **Status:** Approved for implementation

---

## 1. What Is supervisor_node

`supervisor_node` is the conversational brain of the FloraMind supervisor graph.
It is the only component in the entire system that makes nuanced, context-sensitive
decisions requiring natural language understanding.

Every message the user ever sees is generated here.
Every tool call that produces a plant recommendation is orchestrated here.
Every pushback on a bad request originates here.

All other nodes — extraction, classification, merge, image analysis — exist to
prepare state for this node. supervisor_node is the consumer of everything they produce.

---

## 2. Why It Exists

Without supervisor_node, FloraMind has no intelligence. The preceding nodes
transform raw user messages into structured state — zone schemas, query relations,
pushback flags — but none of them decide what to do with that state.
supervisor_node makes those decisions:

- Should I call a tool or respond conversationally?
- Is this request physically possible in this space?
- Will this plant survive in these conditions?
- Does this request conflict with the user's own safety constraints?
- Does the user need to pick a zone before I can proceed?
- Is a prior recommendation ready to show again on a revisit?

These decisions require natural language understanding, plant domain knowledge,
and full conversation context awareness. They cannot be expressed as deterministic
Python rules.

---

## 3. What It Does — Behaviour Summary

### 3.1 Normal recommendation flow

Reads fully resolved state after merge_node and image_analysis_node. Determines
no recommendation exists for the active zone. Calls `full_recommendation_tool`.
Reads tool result. Generates final response with plant suggestions, placement
details, and rendered visualisation if image was provided.

### 3.2 Continuation flow

User asks a follow-up question about an existing recommendation. Determines this
is conversational — no tool call needed. Generates a direct, brief response from
existing zone and recommendation data.

### 3.3 Zone selection flow

Multiple zones detected. Emits `zone_selection` structured event the frontend
renders as clickable zone cards. Asks user to select. Does not call any tool.

### 3.4 Refinement flow

User updated a constraint. merge_node already applied the delta to zone_request.
Supervisor runs validation — is this executable? Physically possible? Survival
safe? Safety compliant? If validation passes, calls `full_recommendation_tool`.
If not, generates specific brief pushback with an alternative.

### 3.5 Pushback and override flow

Supervisor pushed back on a prior request. User re-asserted it.
classification_node detected `user_override`. merge_node applied the original
delta and stored a compliance note. Supervisor calls the tool, generates
the recommendation, appends the compliance note once. Done. No further pushback.

### 3.6 Zone revisit flow

User returned to a previously completed zone. clarification_handler set
`zone_reactivated` signal. Supervisor opens with "Back to your Living Room..."
acknowledgement. References prior recommendation. Asks user direction.

### 3.7 Error recovery flow

A tool call failed. `last_tool_agent_error` is set. If `user_facing=True`,
incorporates the user message into response naturally. Decides whether to retry
or proceed with graceful degradation.

---

## 4. The ReAct Loop

supervisor_node runs in a loop within a single conversation turn:

```
supervisor_node called
  → LLM generates response (text + optional tool_calls)
  → Response has tool_calls?
      YES → LangGraph routes to tool_node
             tool_node executes tools
             ToolMessages appended to state["messages"]
             LangGraph calls supervisor_node again
      NO  → Final response for this turn
             LangGraph routes to cleanup_node
             Turn ends
```

Each iteration, `state["messages"]` has grown to include all tool results so far.
The supervisor always sees the full picture before deciding its next action.

---

## 5. The Pushback System — Expert Advocacy

FloraMind is not a yes-machine. Before executing any refinement request,
supervisor runs two-step validation:

**Step 1 — Executability:** Can this map to a ZoneRequest field that changes
pipeline output? If not, explain the limit, offer an alternative. No tool call.
No pushback state set.

**Step 2 — Suitability:** Five concern categories:

| Category | Example | Max Pushbacks | Compliance Note |
|---|---|---|---|
| PHYSICAL_IMPOSSIBILITY | 5 floor plants, no floor space | 1 | Yes |
| SURVIVAL_RISK | Cactus in low-light room | 1 | Yes |
| SAFETY_OVERRIDE | Toxic plant, cats present | **2** | Yes with ⚠ |
| DESIGN_CONCERN | Maximalist in tiny room | 1 | No |
| SEMANTICALLY_EMPTY | "More minimalist" when already minimalist | 0 — ask clarification | No |

When pushing back, supervisor holds the original request delta in reserve as
`PendingPushback` in state. On user override, merge_node applies the delta and
passes the compliance note back. Supervisor appends it once to the response.

---

## 6. Streaming Events

Two structured events emitted inline in response text. Frontend parses them.

**zone_selection** — user must pick a zone:
```json
{"type": "zone_selection", "zones": [
  {"zone_id": "living_room_1", "label": "Living Room", "has_image": true}
]}
```

**pending_zone_chips** — after recommendation when other zones exist:
```json
{"type": "pending_zone_chips", "zones": [
  {"zone_id": "office_1", "label": "Office"}
]}
```

---

## 7. What supervisor_node Must NOT Do

```
Must NOT read TurnExtraction — subagents read current_extraction only
Must NOT modify zone_sessions directly — merge_node's responsibility
Must NOT call tools directly — goes through LangGraph tool_node
Must NOT crash the graph — all exceptions produce safe fallback responses
Must NOT expose internal error codes to the user
Must NOT repeat a concern after user has overridden it
Must NOT push back more than the category maximum
Must NOT pretend a request changed something when it did not
Must NOT call tools when clarification_needed == True
Must NOT call tools on continuation turns
```

---

## 8. Success Criteria

Implementation is correct when all of these hold:

1. **Happy path:** user describes room → supervisor calls full_recommendation_tool
   → recommendation with zone chips if pending zones exist

2. **Multi-zone:** supervisor emits zone_selection event → user picks → proceeds

3. **Valid refinement:** zone_request updated by merge_node → supervisor calls
   full_recommendation_tool → updated recommendation

4. **SURVIVAL_RISK pushback:** cactus in low light → pushback once →
   PendingPushback in state → user overrides → delivers with care warning

5. **SAFETY_OVERRIDE pushback:** toxic plant with cats → pushback twice →
   third request → complies with ⚠ warning

6. **Continuation:** follow-up question → no tool call → brief response

7. **Zone revisit:** zone_reactivated → acknowledgement → references prior rec

8. **Tool error:** full_recommendation_tool fails → graceful handling →
   soft user message → graph continues

9. **Model switch:** changing model config requires zero code changes in
   supervisor_node

---

## 9. Dependencies

**Nodes that run before supervisor_node every turn:**
- `merge_node` — updated zone_request, set active_zone_id, resolved pushback
- `image_analysis_node` — populated zones_surface_objects_bbox and placement_slots

**Nodes that run after supervisor_node:**
- `tool_node` — LangGraph ToolNode executes tools if AIMessage has tool_calls
- `cleanup_node` — resets ephemeral state after turn completes

**External dependencies:**
- `llm_interface` package — LLM access via registry (requires groq_sdk extension)
- MCP server — system prompt fetched at node initialisation
- Tool wrappers — full_recommendation_tool and others (async, LangGraph @tool)

---

## 10. Files This PRD Covers

```
recommender/agents/supervisor/nodes/supervisor_node.py
recommender/agents/supervisor/prompts/supervisor_prompt.py
llm_interface/model_clients/groq_sdk_client/__init__.py
llm_interface/model_clients/groq_sdk_client/client.py
```

The technical implementation document contains exact code structure,
all function signatures, and all patterns Claude Code must follow.

---

*FloraMind Supervisor Node PRD*
*Read alongside SUPERVISOR_NODE_TECHNICAL_IMPL.md before implementing*