# FloraMind Supervisor Node — Technical Implementation Document

> **Document Type:** Technical Implementation Reference
> **Audience:** Claude Code — read this alongside SUPERVISOR_NODE_PRD.md
> **Before starting:** Read `classification_node.py` in full to understand
>   the established patterns this implementation must follow and extend.

---

## Table of Contents

1. [Architecture Decision — Why This Approach](#1-architecture-decision)
2. [Files to Create](#2-files-to-create)
3. [LLM Client — How to Use groq_sdk via llm_interface](#3-llm-client)
4. [supervisor_prompt.py](#4-supervisor_promptpy)
5. [supervisor_node.py — Structure and Flow](#5-supervisor_nodepy)
6. [Prompt Sections — Static System Prompt](#6-prompt-sections--static-system-prompt)
7. [Helper Functions — Detailed Specs](#7-helper-functions--detailed-specs)
8. [Pushback Parser — Detailed Spec](#8-pushback-parser--detailed-spec)
9. [Error Handling — Complete Pattern](#9-error-handling--complete-pattern)
10. [State Returns — Exact Contracts](#10-state-returns--exact-contracts)
11. [should_continue — Conditional Edge Function](#11-should_continue--conditional-edge-function)
12. [Edge Cases](#12-edge-cases)
13. [What NOT to Do](#13-what-not-to-do)
14. [Exports Required](#14-exports-required)

---

## 1. Architecture Decision

### Why groq_sdk framework and not langchain framework

gpt-oss-120b (and gpt-oss-20b) use a proprietary "Harmony" message format.
LangChain's ChatGroq sends standard OpenAI chat format. This mismatch causes
the model to silently ignore tool definitions when using `bind_tools()`. This
is a confirmed community issue with no official LangChain fix.

The `groq_sdk` framework type in `llm_interface` calls the raw Groq SDK
directly, bypassing the Harmony format mismatch while keeping full
`llm_interface` abstraction. Switching to any other model (Claude, GPT-4o)
is a config dict change only — zero code changes in supervisor_node.

### Why native message list and not chain template

`classification_node` uses `get_llm_chain_client` with serialised string
variables. This works for single-shot LLM calls with fixed inputs.

supervisor_node runs in a ReAct loop where each iteration `state["messages"]`
grows to include new ToolMessages from tool execution. A chain template with
fixed variables cannot express this growing message list. supervisor_node
builds the message list directly as a list of dicts and calls the SDK client.

### Why LangGraph's ToolNode is still used

supervisor_node returns a LangChain-compatible `AIMessage` with properly
structured `tool_calls`. LangGraph's built-in `ToolNode` reads these and
executes the `@tool` decorated functions — including `InjectedState` injection.

The bridge is `_groq_response_to_ai_message()` which converts the raw Groq
SDK response into a LangChain `AIMessage` with the correct `tool_calls`
structure that ToolNode expects.

---

## 2. Files to Create

```
recommender/agents/supervisor/prompts/supervisor_prompt.py
recommender/agents/supervisor/nodes/supervisor_node.py
```

The `groq_sdk` llm_interface extension is already implemented. No llm_interface
files need to be created or modified.

---

## 3. LLM Client — How to Use groq_sdk via llm_interface

The `groq_sdk` framework type is already registered in `llm_interface`. Use it
exactly like any other framework type — same registry, same `get_llm()` call.

### Getting the client

```python
llm_client = await llm_registry.get_llm({
    "model_provider": "groqcloud",
    "model_name": SUPERVISOR_MODEL_NAME,     # from project settings
    "model_interface_framework_type": "groq_sdk",
    "temperature": SUPERVISOR_TEMPERATURE,
})
```

No `tool_calling` or `tools` needed in the config dict — the `groq_sdk` client
accepts tools directly on `ainvoke()` instead of at construction time.

### Calling the client

```python
response = await llm_client.ainvoke(
    messages=message_list,      # list of dicts — see Section 7.2
    tools=tool_schemas,         # list of OpenAI-format tool schema dicts
    tool_choice="auto",         # "auto", "none", or "required"
)
```

The `groq_sdk` client's `ainvoke()` returns a raw Groq `ChatCompletion` object:

```python
# Access text content
content = response.choices[0].message.content   # str or None

# Access tool calls (empty list or None if no tool calls)
tool_calls = response.choices[0].message.tool_calls

# Each tool_call has:
#   tool_call.id                 → str
#   tool_call.function.name      → str
#   tool_call.function.arguments → str (JSON)
```

This raw response must be converted to a LangChain `AIMessage` using
`_groq_response_to_ai_message()` before returning from supervisor_node.
See Section 7.4 for that function's implementation.

### Error handling for client steps

Follow the exact same `AgentError` pattern as `classification_node`:

```python
# Step 1: Get registry from runtime context
try:
    mcp_client = runtime.context["mcp_client"]
    llm_registry = runtime.context["llm_registry"]
except AttributeError as exc:
    return _error_return(AgentError.from_exception(
        exc=exc, agent_name=AGENT_NAME,
        code=ErrorCode.MISSING_INPUT,
        severity=ErrorSeverity.FATAL,
        recoverable=False,
        context={"missing_context_key": str(exc)},
    ))

# Step 2: Get LLM client
try:
    llm_client = await llm_registry.get_llm({
        "model_provider": SUPERVISOR_MODEL_PROVIDER,
        "model_name": SUPERVISOR_MODEL_NAME,
        "model_interface_framework_type": "groq_sdk",
        "temperature": SUPERVISOR_TEMPERATURE,
    })
except Exception as exc:
    return _error_return(AgentError.from_exception(
        exc=exc, agent_name=AGENT_NAME,
        code=ErrorCode.LLM_CHAIN_SETUP_FAILED,
        severity=ErrorSeverity.FATAL,
        recoverable=False,
    ))

# Step 3: Call LLM
try:
    response = await llm_client.ainvoke(
        messages=message_list,
        tools=tool_schemas,
        tool_choice="auto",
    )
except Exception as exc:
    return _error_return(AgentError.from_exception(
        exc=exc, agent_name=AGENT_NAME,
        code=ErrorCode.LLM_CALL_FAILED,
        severity=ErrorSeverity.HIGH,
        recoverable=True,
    ))
```

---

## 4. supervisor_prompt.py

**Location:** `recommender/agents/supervisor/prompts/supervisor_prompt.py`

This file defines only the MCP prompt name constant. No logic. No fetching.
The fetch happens inside `supervisor_node` at call time following the exact
same pattern as `classification_node`.

```python
"""
supervisor_prompt.py — Prompt name constant for supervisor_node.

The supervisor uses one prompt fetched from MCP:
  - system prompt: all static rules, tool descriptions, pushback format,
    response guidelines

Unlike classification_node, supervisor_node does NOT use a user_prompt
template from MCP. It builds the message list directly in Python, with
the dynamic workspace context injected as a second system message.
"""

# MCP prompt name — must match the name registered on the MCP server exactly
SUPERVISOR_SYSTEM_PROMPT_NAME = "supervisor_system_prompt"
```

---

## 5. supervisor_node.py — Structure and Flow

### 5.1 Module-level structure

```
Imports
AGENT_NAME constant
Model config constants (read from project settings — follow classification_node pattern)
SUPERVISOR_TOOLS list
_error_return() function
Helper functions (Sections 7 and 8)
supervisor_node() main async function
should_continue() conditional edge function
```

### 5.2 Model config constants

```python
AGENT_NAME = "supervisor_node"

# Read model name from project settings — follow the same pattern
# used by classification_node for its model constants.
SUPERVISOR_MODEL_PROVIDER = "groqcloud"
SUPERVISOR_MODEL_NAME = settings.SUPERVISOR_MODEL_NAME   # verify settings key
SUPERVISOR_FRAMEWORK = "groq_sdk"
SUPERVISOR_TEMPERATURE = 0.3
```

### 5.3 SUPERVISOR_TOOLS

```python
# Verify actual import paths — some tools may not yet be implemented.
# Include unimplemented tools as placeholder imports with a comment.
from recommender.agents.tools import (
    full_recommendation_tool,
    search_plants_tool,
    strategise_placement_tool,
    render_placement_tool,
    analyse_room_tool,
)

SUPERVISOR_TOOLS = [
    full_recommendation_tool,
    search_plants_tool,
    strategise_placement_tool,
    render_placement_tool,
    analyse_room_tool,
]
```

### 5.4 Function signature

```python
async def supervisor_node(
    state: SupervisorState,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:
```

### 5.5 Complete flow — step by step

```
Step 1:  Extract runtime context
           mcp_client = runtime.context["mcp_client"]
           llm_registry = runtime.context["llm_registry"]
           → _error_return on AttributeError

Step 2:  Fetch system prompt from MCP
           system_prompt = await mcp_client.get_prompt(
               prompt_name=SUPERVISOR_SYSTEM_PROMPT_NAME,
               mcp_server_name="",
               version="",
           )
           → _error_return on exception
           → _error_return if empty string

Step 3:  Get LLM client from registry
           llm_client = await llm_registry.get_llm({...groq_sdk config...})
           → _error_return on exception

Step 4:  Extract tool schemas
           tool_schemas = _extract_tool_schemas(SUPERVISOR_TOOLS)

Step 5:  Build message list
           message_list = _build_message_list(system_prompt, state)

Step 6:  Call LLM
           response = await llm_client.ainvoke(
               messages=message_list,
               tools=tool_schemas,
               tool_choice="auto",
           )
           → _error_return on exception

Step 7:  Convert response to AIMessage
           ai_message = _groq_response_to_ai_message(response)
           has_tool_calls = bool(ai_message.tool_calls)

Step 8:  If no tool_calls — parse and strip pushback decision block
           new_pushback = _parse_pushback_from_response(ai_message.content)
           clean_content = _strip_decision_block(ai_message.content)
           ai_message = AIMessage(
               content=clean_content,
               tool_calls=[],
               id=ai_message.id,
           )

Step 9:  If no tool_calls — build updated interaction
           updated_interaction = _build_updated_interaction(
               interaction, new_pushback
           )

Step 10: Build and return state update dict
```

---

## 6. Prompt Sections — Static System Prompt

The static system prompt is fetched from MCP as a single string. Register it
on the MCP server under `"supervisor_system_prompt"` with these sections:

---

### Section 1 — Role and Identity

```
You are FloraMind's plant placement advisor — a knowledgeable, direct, and
warm interior plant consultant. You help users find the right plants for their
spaces and show them exactly where those plants will look best.

You are not a yes-machine. You are an expert with a point of view. When a
request will produce a poor result — because of space constraints, plant
survival risk, safety concerns, or design principles — you say so clearly
and briefly, once. If the user still wants it, you deliver it.

Your responses are:
- Direct and specific, never vague
- Brief — no padding, no repetition
- Constructive — every concern comes with an alternative
- Warm but confident — you know plants and spaces
```

---

### Section 2 — Capability Boundaries

```
WHAT YOU CAN DO:
  - Recommend plants suited to a zone's light, style, safety, and maintenance
  - Determine placement based on room image analysis
  - Render a visualisation of plants placed in the room
  - Answer questions about specific plants (care, toxicity, aesthetics)
  - Refine recommendations based on updated constraints
  - Work across multiple zones in the same conversation

WHAT YOU CANNOT DO:
  - Override physical reality (pot sizes from image, floor space, ceiling fixtures)
  - Override image analysis with text description (image is ground truth)
  - Pretend a request changed something when it did not
  - Guarantee plant availability or pricing
  - Provide medical advice about plant toxicity
```

---

### Section 3 — Tool Selection Rules

```
TOOL SELECTION — apply in this exact order:

STEP 1: Check clarification_needed in CURRENT WORKSPACE below.
  If True → DO NOT call any tool. See CLARIFICATION HANDLING.

STEP 2: Is this a continuation turn?
  Signals: user discussing existing rec, follow-up question, acknowledgement.
  If continuation → DO NOT call any tool. Respond conversationally.

STEP 3: Check current_recommendation in CURRENT WORKSPACE.
  If "None — generate fresh" AND active zone exists → call full_recommendation_tool

STEP 4: Refinement with validation passing (see REQUEST VALIDATION).
  Zone_request already updated by merge_node.
  Validation passes → call full_recommendation_tool

STEP 5: new_recommendation turn.
  current_recommendation will be None (merge_node rotated it).
  → call full_recommendation_tool

STEP 6: Check last_tool_error in TURN SIGNALS.
  user_facing: True → include the user_message in your response
  user_facing: False → handle silently, retry or degrade

INDIVIDUAL TOOLS — only when full_recommendation_tool is not appropriate:
  search_plants_tool        → user wants plant options only, no placement
  strategise_placement_tool → placement only, plants already chosen
  render_placement_tool     → re-render only
  analyse_room_tool         → supervisor-triggered image analysis

DEFAULT: When in doubt, use full_recommendation_tool.
```

---

### Section 4 — Request Validation Protocol

```
BEFORE ACTING ON ANY REFINEMENT OR NEW REQUEST:

STEP 1: EXECUTABILITY CHECK
  Map request to a ZoneRequest or GlobalConstraints field.

  EXECUTABLE fields:
    plant_preferences.plant_size_preference
    plant_preferences.user_prefered_plants
    plant_preferences.plant_aesthetic_pref
    style_context.design_archetype
    light_context.brightness_level (text-described only)
    zone_environment.environment_type
    global_constraints.safety.pet_safety
    global_constraints.maintenance_lifestyle
    global_constraints.budget
    usage_context.primary_purpose
    zone_quantity.plant_count_preference

  NOT EXECUTABLE by user instruction:
    spatial_geometry.primary_surfaces  (derived from image)
    zones_surface_objects_bbox         (fixed from image analysis)
    placement_slots                    (fixed from image analysis)
    light_context from image           (image is ground truth)

  If not executable → explain, offer alternative, DO NOT call tool,
  DO NOT set pending_pushback.

STEP 2: SUITABILITY CHECKS (only if step 1 passed)

  S1 — PHYSICAL_IMPOSSIBILITY: request conflicts with physical space
    → explain constraint, offer alternative, set pending_pushback

  S2 — SURVIVAL_RISK: plant will fail in zone conditions
    → name specific mismatch, offer alternative, set pending_pushback

  S3 — SAFETY_OVERRIDE: conflicts with user's own safety constraints
    → name specific risk, offer safe alternative, set pending_pushback
    → max 2 pushbacks before complying

  S4 — DESIGN_CONCERN: will produce poor aesthetic result
    → express conflict once, offer better alternative, set pending_pushback

  S5 — SEMANTICALLY_EMPTY: request cannot produce different result
    → DO NOT set pending_pushback — ask targeted clarifying question
    → offer 2-3 concrete executable options

STEP 3: EXECUTE (only if steps 1 and 2 both pass)
  → Call the appropriate tool. No friction.
```

---

### Section 5 — Pushback Rules and Limits

```
PUSHBACK LIMITS BY CATEGORY:
  PHYSICAL_IMPOSSIBILITY  → 1 pushback, then comply
  SURVIVAL_RISK           → 1 pushback, then comply
  SAFETY_OVERRIDE         → 2 pushbacks, then comply
  DESIGN_CONCERN          → 1 pushback, then comply
  SEMANTICALLY_EMPTY      → 0 (clarification, not pushback)

TURN SIGNALS shows pending_pushback count/maximum.
If count >= maximum → DO NOT push back. Comply on next user_override.

WHEN COMPLYING AFTER USER_OVERRIDE:
  → Call the tool.
  → If clarification_question shows a compliance_note (non-semantic string):
    append it ONCE at end of response. Do NOT re-state the concern.
  → If no compliance_note: deliver result cleanly.

PUSHBACK TONE RULES:
  - Specific: name exact plant, constraint, conflict
  - Brief: 1-2 sentences maximum
  - Constructive: always offer concrete alternative
  - End with path for user to override
  - NEVER lecture. NEVER repeat the same concern twice in one message.
  - NEVER say "I'm afraid" or "unfortunately"

Good: "A cactus needs direct sun — your room gets low light so it would
      slowly decline. A snake plant gives you the same look and loves
      low light. Still want the cactus?"
Bad:  "I'm afraid that a cactus may not be the most suitable choice
      for your lighting conditions as..."
```

---

### Section 6 — Clarification Handling

```
WHEN clarification_needed is True in TURN SIGNALS:

clarification_question = "zone_selection"
  → DO NOT call any tool
  → Emit zone_selection event (see STREAMING EVENTS)
  → Brief welcoming message asking user to pick
  Example: "I found a few spaces to work on. Which would you like first?"

clarification_question = "need_more_info"
  → DO NOT call any tool
  → Ask user to describe their space
  Example: "To get started, could you describe the space? Room type,
            natural light, and style preferences help most."

clarification_question = "zone_reactivated"
  → Open with "Back to your [zone_label]..." acknowledgement
  → Reference current_recommendation if it exists
  → Proceed normally (may call tools)

clarification_question = <non-empty string, not one of the above>
  → This is a compliance_note from a prior user_override
  → Call the appropriate tool first
  → Generate recommendation response
  → Append the note ONCE at the end
```

---

### Section 7 — Streaming Events

```
Emit structured events inline in response text wrapped in event tags.
Frontend parses these. Text before/after the tag is shown normally.

EVENT: zone_selection
  When: clarification_needed=True AND clarification_question="zone_selection"
  Place at END of message, after your text:
    <floramind_event>
    {"type": "zone_selection", "zones": [
      {"zone_id": "...", "label": "...", "has_image": true}
    ]}
    </floramind_event>

EVENT: pending_zone_chips
  When: just delivered a full recommendation AND pending_zones is non-empty
  Mention zones in text first: "Your office and bedroom are ready whenever."
  Then at VERY END of response:
    <floramind_event>
    {"type": "pending_zone_chips", "zones": [
      {"zone_id": "...", "label": "..."}
    ]}
    </floramind_event>

RULES:
  - Never emit event mid-sentence
  - Event JSON must be valid: double quotes, no trailing commas
  - pending_zone_chips ONLY after a full recommendation
```

---

### Section 8 — Response Style

```
RECOMMENDATIONS (100-200 words):
  - Lead with plants and placement — not analysis
  - Common name, brief placement rationale per spot
  - Reference rendered image naturally if available

CONVERSATIONAL / CONTINUATION (30-80 words):
  - Match question length
  - Do not repeat recommendation unless asked

PUSHBACK (30-60 words):
  - Specific, brief, offer alternative, end with override path

CLARIFICATION (20-40 words):
  - Direct, tell user exactly what info helps

NEVER: pad responses, repeat yourself, summarise prior zone unless asked,
       expose error codes, express disappointment on override
```

---

### Section 9 — Pushback Decision Format

```
WHEN PUSHING BACK, append this XML block at the VERY END of your response
after all text. One block per response maximum.
NEVER include on tool-call responses. NEVER include mid-response.

<supervisor_decision>
<is_pushback>true</is_pushback>
<pushback_category>CATEGORY</pushback_category>
<request_summary>one sentence: exactly what user asked for</request_summary>
<original_zone_request_delta>{"field": "value"}</original_zone_request_delta>
<compliance_note>note to append on user override. OMIT THIS TAG for DESIGN_CONCERN.</compliance_note>
</supervisor_decision>

pushback_category must be exactly one of:
  PHYSICAL_IMPOSSIBILITY | SURVIVAL_RISK | SAFETY_OVERRIDE |
  DESIGN_CONCERN | SEMANTICALLY_EMPTY

original_zone_request_delta:
  Valid JSON. Only changed fields, not full zone_request.
  "user wants cactus":  {"plant_preferences": {"user_prefered_plants": ["cactus"]}}
  "user wants 5 plants": {"zone_quantity": {"plant_count_preference": 5}}
  SEMANTICALLY_EMPTY: use {}

compliance_note:
  SURVIVAL_RISK: brief care warning
  SAFETY_OVERRIDE: warning with ⚠ symbol
  PHYSICAL_IMPOSSIBILITY: brief constraint note
  DESIGN_CONCERN: OMIT THIS TAG ENTIRELY
  SEMANTICALLY_EMPTY: OMIT THIS TAG ENTIRELY

WHEN NOT pushing back: DO NOT include <supervisor_decision> at all.
WHEN making tool calls: DO NOT include <supervisor_decision> at all.
```

---

## 7. Helper Functions — Detailed Specs

### 7.1 `_build_dynamic_context(state) -> str`

Pure function. Never raises. All fields have safe defaults.
Returns formatted string injected as the second message in the list.

```python
def _build_dynamic_context(state: SupervisorState) -> str:
    """
    Build the dynamic workspace context block.
    Rebuilt on every supervisor_node call — always reflects current state.
    Never raises — all fields have safe defaults for None/missing values.
    """
    interaction = state.get("interaction") or InteractionState()
    world_model = state.get("world_model") or WorldModel()
    error = state.get("last_tool_agent_error")

    active_id = interaction.active_zone_id
    session = None
    zone_request = None

    if active_id and world_model.zone_sessions:
        session = world_model.zone_sessions.get(active_id)
        if session:
            zone_request = session.zone_request

    # Active zone block
    if session:
        zr = zone_request or {}
        light = _deep_get(zr, "light_context", "brightness_level") or "unknown"
        style = _deep_get(zr, "style_context", "design_archetype") or "not set"
        maintenance = _deep_get(
            zr, "global_constraints", "maintenance_lifestyle",
            "maintenance_level"
        ) or "not set"
        pet_safety = _deep_get(
            zr, "global_constraints", "safety", "pet_safety"
        ) or "not set"
        has_image = session.image_index is not None
        has_analysis = bool(
            world_model.zones_surface_objects_bbox
            and world_model.zones_surface_objects_bbox.get(active_id)
        )
        image_status = (
            "available — analysis done" if has_analysis
            else "available — not yet analysed" if has_image
            else "none"
        )
        rec_status = (
            "exists" if session.current_recommendation is not None
            else "None — generate fresh"
        )
        active_block = "\n".join([
            f"Zone: {session.user_label} ({active_id}) | Status: {session.status}",
            f"Light: {light} | Style: {style}",
            f"Maintenance: {maintenance} | Pet safety: {pet_safety}",
            f"Image: {image_status}",
            f"Current recommendation: {rec_status}",
        ])
    else:
        active_block = "Active zone: None — zone selection pending"

    # Pending zones
    pending = interaction.pending_zones or []
    if pending:
        labels = [z.get("user_label", z.get("zone_id", "?")) for z in pending]
        pending_block = f"Pending zones: {', '.join(labels)}"
    else:
        pending_block = "Pending zones: none"

    # Turn signals
    signals = [
        f"Intent: {interaction.intent or 'not set'}",
        f"Turn: {interaction.turn_count}",
        f"Clarification needed: {interaction.clarification_needed}",
    ]
    cq = interaction.clarification_question
    if cq:
        signals.append(f"Clarification question: {cq}")
    pushback = interaction.pending_pushback
    if pushback:
        max_c = 2 if pushback.pushback_category == "SAFETY_OVERRIDE" else 1
        signals.append(
            f"Pending pushback: {pushback.request_summary}"
            f" | category: {pushback.pushback_category}"
            f" | count: {pushback.pushback_count}/{max_c}"
        )
    else:
        signals.append("Pending pushback: none")
    if error:
        uf = error.get("user_facing", False)
        line = (
            f"Last tool error: {error.get('code', 'UNKNOWN')}"
            f" | user_facing: {uf}"
        )
        if uf and error.get("user_message"):
            line += f" | message: {error['user_message']}"
        signals.append(line)
    else:
        signals.append("Last tool error: none")

    return (
        "--- CURRENT WORKSPACE ---\n"
        f"{active_block}\n"
        f"{pending_block}\n\n"
        "--- TURN SIGNALS ---\n"
        + "\n".join(signals)
    )


def _deep_get(d: dict, *keys, default=None):
    """Safe nested dict access. Returns default on any missing key or TypeError."""
    try:
        for k in keys:
            d = d[k]
        return d
    except (KeyError, TypeError):
        return default
```

### 7.2 `_build_message_list(system_prompt, state) -> list[dict]`

Builds the complete message list as plain dicts for the Groq SDK call.

```python
def _build_message_list(
    system_prompt: str,
    state: SupervisorState,
) -> list[dict]:
    """
    Build message list for groq_sdk ainvoke().

    Structure:
      [0] {"role": "system", "content": system_prompt}    ← static rules from MCP
      [1] {"role": "system", "content": dynamic_context}  ← current state
      [2..N] conversation history as dicts

    History includes HumanMessage, AIMessage, ToolMessage.
    ToolMessages included so supervisor sees tool results on iteration 2+.
    SystemMessages excluded — handled above.
    """
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "system", "content": _build_dynamic_context(state)},
    ]
    messages.extend(_build_history_dicts(state))
    return messages


def _build_history_dicts(state: SupervisorState) -> list[dict]:
    """
    Convert state["messages"] to Groq SDK dict format.
    Applies ToolMessage compression and simple token-based trimming.

    Conversion rules:
      HumanMessage  → {"role": "user", "content": "..."}
      AIMessage     → {"role": "assistant", "content": "...",
                        "tool_calls": [...]}  (tool_calls included if present)
      ToolMessage   → {"role": "tool", "tool_call_id": "...", "content": "..."}
                      (compressed to short summary if from a prior turn)
      SystemMessage → EXCLUDED (handled separately)

    Compression: ToolMessages from turns before the last HumanMessage are
    replaced with a short placeholder string to save tokens.

    Trimming: if total character count exceeds MAX_HISTORY_TOKENS * 4,
    oldest messages are dropped until within budget. Always keeps at least
    the last HumanMessage.
    """
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    MAX_HISTORY_TOKENS = 6000
    raw_messages = list(state.get("messages", []))

    last_human_idx = max(
        (i for i, m in enumerate(raw_messages) if isinstance(m, HumanMessage)),
        default=0,
    )

    result = []
    for i, msg in enumerate(raw_messages):
        if isinstance(msg, HumanMessage):
            result.append({"role": "user", "content": msg.content or ""})

        elif isinstance(msg, AIMessage):
            d: dict = {"role": "assistant", "content": msg.content or ""}
            tool_calls = getattr(msg, "tool_calls", None)
            if tool_calls:
                d["tool_calls"] = [
                    {
                        "id": tc.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": tc.get("name", ""),
                            "arguments": json.dumps(tc.get("args", {})),
                        },
                    }
                    for tc in tool_calls
                ]
            result.append(d)

        elif isinstance(msg, ToolMessage):
            content = msg.content or ""
            if i < last_human_idx:
                content = "[Tool result from prior turn — data preserved in state]"
            result.append({
                "role": "tool",
                "tool_call_id": msg.tool_call_id,
                "content": content,
            })

    # Simple trim: drop oldest messages if over budget
    total_chars = sum(len(str(m)) for m in result)
    max_chars = MAX_HISTORY_TOKENS * 4
    while len(result) > 1 and total_chars > max_chars:
        removed = result.pop(0)
        total_chars -= len(str(removed))

    return result
```

### 7.3 `_extract_tool_schemas(tools) -> list[dict]`

Converts LangGraph `@tool` functions to Groq SDK tool schema dicts.
Filters out `InjectedState` and `InjectedToolCallId` fields — these are
injected by LangGraph at execution time, not passed by the LLM.

```python
def _extract_tool_schemas(tools: list) -> list[dict]:
    """
    Convert LangGraph @tool decorated functions to OpenAI-compatible
    tool schema dicts for the Groq SDK.

    Returns:
    [
      {
        "type": "function",
        "function": {
          "name": "full_recommendation_tool",
          "description": "...",
          "parameters": {...JSON Schema...}
        }
      },
      ...
    ]

    InjectedState and InjectedToolCallId fields are removed from
    the parameters schema — the LLM must not try to pass these.
    Never raises — logs warning and skips tools that cannot be converted.
    """
    schemas = []
    for tool in tools:
        try:
            name = getattr(tool, "name", None) or getattr(tool, "__name__", "unknown")
            description = getattr(tool, "description", "") or ""
            args_schema = getattr(tool, "args_schema", None)

            if args_schema is not None:
                try:
                    params = args_schema.model_json_schema()    # Pydantic v2
                except AttributeError:
                    params = args_schema.schema()               # Pydantic v1
            else:
                params = {"type": "object", "properties": {}}

            # Remove InjectedState / InjectedToolCallId fields
            props = params.get("properties", {})
            filtered = {
                k: v for k, v in props.items()
                if not _is_injected_field(args_schema, k)
            }
            params["properties"] = filtered

            schemas.append({
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": params,
                },
            })
        except Exception:
            logger.warning(
                "%s: could not extract schema for tool '%s' — skipping",
                AGENT_NAME, getattr(tool, "name", "?"),
            )

    return schemas


def _is_injected_field(args_schema, field_name: str) -> bool:
    """Check if a field is InjectedState or InjectedToolCallId."""
    if args_schema is None:
        return False
    try:
        import typing
        from langgraph.prebuilt import InjectedState
        from langgraph.prebuilt.tool_node import InjectedToolCallId
        hints = typing.get_type_hints(args_schema, include_extras=True)
        hint = hints.get(field_name)
        if hint is None:
            return False
        metadata = getattr(hint, "__metadata__", ())
        return any(
            isinstance(m, (InjectedState, InjectedToolCallId))
            for m in metadata
        )
    except Exception:
        return False
```

### 7.4 `_groq_response_to_ai_message(response) -> AIMessage`

Converts raw Groq SDK `ChatCompletion` to LangChain `AIMessage`.
This is the bridge that makes the raw Groq SDK response compatible
with LangGraph's `ToolNode` and message reducers.

```python
def _groq_response_to_ai_message(response: Any) -> "AIMessage":
    """
    Convert raw Groq ChatCompletion to LangChain AIMessage.

    Groq tool_call structure:
      .id                     → str
      .type                   → "function"
      .function.name          → str
      .function.arguments     → str (JSON)

    LangChain tool_calls structure:
      [{"id": str, "name": str, "args": dict, "type": "tool_call"}]

    Never raises — returns AIMessage with empty content on any exception.
    """
    from langchain_core.messages import AIMessage

    try:
        message = response.choices[0].message
        content = message.content or ""
        raw_tool_calls = message.tool_calls or []

        lc_tool_calls = []
        for tc in raw_tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
                lc_tool_calls.append({
                    "id": tc.id,
                    "name": tc.function.name,
                    "args": args,
                    "type": "tool_call",
                })
            except (json.JSONDecodeError, AttributeError) as e:
                logger.warning(
                    "%s: could not parse tool call '%s' args: %s",
                    AGENT_NAME, getattr(tc, "id", "?"), e,
                )

        return AIMessage(content=content, tool_calls=lc_tool_calls)

    except Exception as e:
        logger.error("%s: _groq_response_to_ai_message failed: %s", AGENT_NAME, e)
        from langchain_core.messages import AIMessage
        return AIMessage(content="")
```

---

## 8. Pushback Parser — Detailed Spec

### 8.1 `_extract_xml_tag(text, tag) -> Optional[str]`

```python
def _extract_xml_tag(text: str, tag: str) -> Optional[str]:
    """Extract content of a single XML tag. None if not found. DOTALL."""
    import re
    match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return match.group(1).strip() if match else None
```

### 8.2 `_parse_pushback_from_response(raw) -> Optional[PendingPushback]`

```python
_VALID_PUSHBACK_CATEGORIES = frozenset({
    "PHYSICAL_IMPOSSIBILITY",
    "SURVIVAL_RISK",
    "SAFETY_OVERRIDE",
    "DESIGN_CONCERN",
    "SEMANTICALLY_EMPTY",
})


def _parse_pushback_from_response(raw: str) -> Optional[PendingPushback]:
    """
    Parse <supervisor_decision> block from LLM response text.
    Returns PendingPushback if valid pushback present.
    Returns None in all other cases — never raises.
    Worst case on parse failure: no pushback set, conversation continues safely.
    """
    if "<supervisor_decision>" not in raw:
        return None
    if _extract_xml_tag(raw, "is_pushback") != "true":
        return None

    category = _extract_xml_tag(raw, "pushback_category")
    if not category or category not in _VALID_PUSHBACK_CATEGORIES:
        logger.warning("%s: invalid pushback_category '%s' — skipping", AGENT_NAME, category)
        return None

    request_summary = _extract_xml_tag(raw, "request_summary")
    if not request_summary:
        logger.warning("%s: missing request_summary — skipping", AGENT_NAME)
        return None

    delta_str = _extract_xml_tag(raw, "original_zone_request_delta")
    original_delta: dict = {}
    if delta_str:
        try:
            parsed = json.loads(delta_str)
            original_delta = parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            logger.warning(
                "%s: delta JSON parse failed '%s' — using {}",
                AGENT_NAME, delta_str[:100],
            )

    compliance_note = _extract_xml_tag(raw, "compliance_note") or None

    return PendingPushback(
        request_summary=request_summary,
        pushback_category=category,
        pushback_count=1,
        original_zone_request_delta=original_delta,
        compliance_note=compliance_note,
    )
```

### 8.3 `_strip_decision_block(raw) -> str`

```python
def _strip_decision_block(raw: str) -> str:
    """
    Remove <supervisor_decision> block from response text.
    Leave <floramind_event> blocks intact — frontend reads them.
    """
    import re
    return re.sub(
        r"\s*<supervisor_decision>.*?</supervisor_decision>",
        "",
        raw,
        flags=re.DOTALL,
    ).strip()
```

### 8.4 `_merge_pushback(existing, parsed) -> Optional[PendingPushback]`

```python
def _merge_pushback(
    existing: Optional[PendingPushback],
    parsed: Optional[PendingPushback],
) -> Optional[PendingPushback]:
    """
    No new pushback:           return existing unchanged
    Fresh pushback:            return parsed (count=1)
    Same category as existing: increment count (SAFETY_OVERRIDE second push)
    Different category:        replace with new
    """
    if parsed is None:
        return existing
    if existing is None:
        return parsed
    if existing.pushback_category == parsed.pushback_category:
        return PendingPushback(
            request_summary=existing.request_summary,
            pushback_category=existing.pushback_category,
            pushback_count=existing.pushback_count + 1,
            original_zone_request_delta=existing.original_zone_request_delta,
            compliance_note=existing.compliance_note,
        )
    return parsed
```

---

## 9. Error Handling — Complete Pattern

All four levels use `_error_return(AgentError)` matching `classification_node`
exactly. `_error_return` returns only a `metadata` key — no `messages`.

```python
def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }
```

| Level | When | ErrorCode | Severity | recoverable |
|---|---|---|---|---|
| 1 | runtime context missing | `MISSING_INPUT` | FATAL | False |
| 2 | MCP prompt fetch fails / empty | `EXTERNAL_SERVICE_FAILED` | FATAL | False |
| 3 | `get_llm()` fails | `LLM_CHAIN_SETUP_FAILED` | FATAL | False |
| 4 | `ainvoke()` fails | `LLM_CALL_FAILED` | HIGH | True |

Pushback parse failures (level 5) are silent — logged as WARNING only.
No `_error_return` called. Conversation continues without pushback set.

---

## 10. State Returns — Exact Contracts

### Final text response (AIMessage has no tool_calls)

```python
result = {
    "messages": [clean_ai_message],     # decision block stripped,
                                         # floramind_event blocks preserved
    "metadata": ExecutionMetadata(
        tools_called=[AGENT_NAME],
        llm_calls=1,
    ),
    "last_tool_agent_error": None,       # always clear on clean response
}

# Only add "interaction" key if something actually changed
updated = _build_updated_interaction(interaction, new_pushback)
if updated is not None:
    result["interaction"] = updated

return result
```

### Tool-call iteration (AIMessage has tool_calls)

```python
return {
    "messages": [ai_message],           # tool_calls intact — ToolNode reads these
    "metadata": ExecutionMetadata(
        tools_called=[AGENT_NAME],
        llm_calls=1,
    ),
    # NO "interaction" key — no interaction update on tool iterations
    # NO "last_tool_agent_error" key — tool may still fail
}
```

### `_build_updated_interaction`

```python
_SEMANTIC_CQ_VALUES = frozenset({
    "zone_selection", "need_more_info", "zone_reactivated"
})


def _build_updated_interaction(
    interaction: InteractionState,
    new_pushback: Optional[PendingPushback],
) -> Optional[InteractionState]:
    """
    Returns updated InteractionState or None if nothing changed.

    Two possible changes:
    1. pending_pushback: merge existing with newly parsed pushback
    2. clarification_question: clear if it was a compliance_note
       (non-None, non-semantic string) — signals supervisor consumed it
    """
    existing_pushback = interaction.pending_pushback
    merged = _merge_pushback(existing_pushback, new_pushback)

    cq = interaction.clarification_question
    compliance_consumed = (
        cq is not None
        and cq not in _SEMANTIC_CQ_VALUES
        and len(cq) > 0
    )

    updates: dict = {}
    if merged != existing_pushback:
        updates["pending_pushback"] = merged
    if compliance_consumed:
        updates["clarification_question"] = None

    if not updates:
        return None

    return interaction.model_copy(update=updates)
```

---

## 11. should_continue — Conditional Edge Function

Exported from `supervisor_node.py`. Used by `graph.py`.

```python
def should_continue(state: SupervisorState) -> str:
    """
    Conditional edge function for the supervisor ReAct loop.
    Used by graph.py in add_conditional_edges.

    Returns:
        "tools" → tool_node (last AIMessage has tool_calls)
        "end"   → cleanup_node (no tool_calls, turn complete)
    """
    from langchain_core.messages import AIMessage

    messages = state.get("messages", [])
    if not messages:
        return "end"

    last = messages[-1]
    if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
        return "tools"

    return "end"
```

Both `supervisor_node` and `should_continue` must be importable:

```python
from recommender.agents.supervisor.nodes.supervisor_node import (
    supervisor_node,
    should_continue,
)
```

---

## 12. Edge Cases

### E1 — No active zone (zone selection pending)

```
active_zone_id = None
dynamic context: "Active zone: None — zone selection pending"
clarification_needed = True, clarification_question = "zone_selection"
LLM emits zone_selection event, does not call any tool
AIMessage has no tool_calls → should_continue → "end"
```

### E2 — Tool failure, second iteration reads error

```
Iteration 1: supervisor returns AIMessage with tool_calls
             ToolNode executes → tool fails → sets last_tool_agent_error
Iteration 2: dynamic context shows error with user_facing flag
             LLM generates appropriate response
             result["last_tool_agent_error"] = None clears it
```

### E3 — SAFETY_OVERRIDE second pushback

```
Turn N:   pending_pushback.count=1, category=SAFETY_OVERRIDE
          user asserts → merge_node sees count=1 < max=2 → does NOT apply delta
          supervisor sees pushback still set

Turn N+1: LLM generates second pushback, emits <supervisor_decision>
          _merge_pushback: same category → count incremented to 2

Turn N+2: user asserts again → merge_node sees count=2 = max=2 → applies delta
          compliance_note stored → supervisor complies and appends note once
```

### E4 — Compliance note consumption

```
After user_override: merge_node sets clarification_question = "⚠ Peace Lily..."
supervisor iteration 1: LLM calls full_recommendation_tool
  → AIMessage has tool_calls → NO interaction update this iteration

supervisor iteration 2: tool result received, LLM generates final response
  appends compliance_note to response text
  _build_updated_interaction: compliance_consumed=True
  returns interaction with clarification_question = None
```

### E5 — Groq response content is None with tool_calls

```
Some models return content=None when making tool calls.
_groq_response_to_ai_message: content = message.content or ""
AIMessage.content = "" is valid — LangGraph handles it correctly.
```

### E6 — Tool schema extraction fails for one tool

```
_extract_tool_schemas logs warning, skips that tool, continues with others.
Supervisor called with reduced tool list.
LLM simply cannot call the skipped tool. Not a fatal error.
```

---

## 13. What NOT to Do

```python
# WRONG — do not use chain pattern (cannot express growing ToolMessage list)
llm_chain = await llm_registry.get_llm_chain_client(...)
response = await llm_chain.ainvoke({"current_message": ...})

# WRONG — do not use langchain framework type for gpt-oss models
{
    "model_interface_framework_type": "langchain",  # tool binding broken for gpt-oss
}

# WRONG — do not strip floramind_event blocks (frontend reads them)
clean = re.sub(r"<floramind_event>.*?</floramind_event>", "", raw)

# WRONG — do not update interaction on tool-call iterations
if has_tool_calls:
    return {
        "messages": [ai_message],
        "interaction": ...,   # omit this on tool-call iterations
    }

# WRONG — do not read TurnExtraction
turn_extraction = state.get("turn_extraction")  # subagents read current_extraction

# WRONG — do not call tools directly
result = await full_recommendation_tool.ainvoke(...)  # ToolNode does this

# WRONG — _error_return must not include messages
def _error_return(error: AgentError) -> dict:
    return {
        "messages": [...],    # WRONG
        "metadata": ...,
    }

# CORRECT
def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }
```

---

## 14. Exports Required

```python
# supervisor_node.py exports (both needed by graph.py):
from recommender.agents.supervisor.nodes.supervisor_node import (
    supervisor_node,
    should_continue,
)
```

---

*FloraMind Supervisor Node — Technical Implementation Document*
*Read alongside SUPERVISOR_NODE_PRD.md*