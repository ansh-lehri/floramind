"""
supervisor_node — FloraMind conversational brain.

The only node in the supervisor graph that makes LLM calls, orchestrates tool
use, validates requests, applies pushback, and generates every user-facing
message.

Runs in a ReAct loop:
  supervisor_node → (tool_calls?) → tool_node → supervisor_node → ...
  → no tool_calls → cleanup_node

Uses the Groq SDK directly via llm_interface framework type "groq" to bypass
the Harmony message format mismatch that breaks tool binding on gpt-oss models
when using the LangChain framework type.

Never crashes — all exceptions produce safe fallbacks via _error_return().
"""

import json
import logging
import re
from typing import Any, Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime

from recommender.agents.supervisor.prompts.supervisor_prompt import SUPERVISOR_SYSTEM_PROMPT_NAME
from recommender.agents.supervisor.schema import RuntimeContext
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SupervisorState,
    WorldModel,
)
from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.agents.events import (
    SupervisorLlmStartEvent,
    SupervisorLlmEndEvent,
    SupervisorToolCalledEvent,
    SupervisorPushbackEvent,
    SupervisorResponseEvent,
)
try:
    from recommender.agents.tools.plant_recommendation_and_placement import (
        run_full_plant_recommendation_pipeline,
    )
except ImportError:
    run_full_plant_recommendation_pipeline = None  # type: ignore[assignment]

try:
    from recommender.agents.tools.search_plants import get_plants_inventory
except ImportError:
    get_plants_inventory = None  # type: ignore[assignment]

try:
    from recommender.agents.tools.strategic_placement import get_plant_pot_recommendation_for_spots
except ImportError:
    get_plant_pot_recommendation_for_spots = None  # type: ignore[assignment]

try:
    from recommender.agents.tools.inpaint_image import perform_inpaint
except ImportError:
    perform_inpaint = None  # type: ignore[assignment]

try:
    from recommender.agents.tools.placement_identifier import perform_placement_identification
except ImportError:
    perform_placement_identification = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

AGENT_NAME = "supervisor_node"

SUPERVISOR_MODEL_PROVIDER = "groqcloud"
SUPERVISOR_MODEL_NAME = "openai/gpt-oss-120b"
SUPERVISOR_FRAMEWORK = "groq"
SUPERVISOR_TEMPERATURE = 0.3

SUPERVISOR_TOOLS = [
    t for t in [
        run_full_plant_recommendation_pipeline,
        get_plants_inventory,
        get_plant_pot_recommendation_for_spots,
        perform_inpaint,
        perform_placement_identification,
    ]
    if t is not None
]


# ── Error return ──────────────────────────────────────────────────────────────


def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }


# ── Dynamic context helpers ───────────────────────────────────────────────────


def _deep_get(d: dict, *keys, default=None):
    """Safe nested dict access. Returns default on any missing key or TypeError."""
    try:
        for k in keys:
            d = d[k]
        return d
    except (KeyError, TypeError):
        return default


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


# ── Message list builder ──────────────────────────────────────────────────────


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
    from langchain_core.messages import AIMessage as LC_AIMessage
    from langchain_core.messages import HumanMessage, ToolMessage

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

        elif isinstance(msg, LC_AIMessage):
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


def _build_message_list(
    system_prompt: str,
    state: SupervisorState,
) -> list[dict]:
    """
    Build message list for groq SDK ainvoke().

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


# ── Tool schema extraction ────────────────────────────────────────────────────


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


def _extract_tool_schemas(tools: list) -> list[dict]:
    """
    Convert LangGraph @tool decorated functions to OpenAI-compatible
    tool schema dicts for the Groq SDK.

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


# ── Response conversion ───────────────────────────────────────────────────────


def _groq_response_to_ai_message(response: Any) -> AIMessage:
    """
    Convert GroqClient response to LangChain AIMessage.

    GroqClient.ainvoke() returns LLMResponse wrapping the raw Groq
    ChatCompletion in raw_response. We access raw_response to get tool_calls.

    Groq tool_call structure:
      .id                     → str
      .type                   → "function"
      .function.name          → str
      .function.arguments     → str (JSON)

    LangChain tool_calls structure:
      [{"id": str, "name": str, "args": dict, "type": "tool_call"}]

    Never raises — returns AIMessage with empty content on any exception.
    """
    try:
        # GroqClient returns LLMResponse; raw Groq ChatCompletion is in raw_response
        raw = response.raw_response if hasattr(response, "raw_response") else response
        message = raw.choices[0].message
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
        return AIMessage(content="")


# ── Pushback parser ───────────────────────────────────────────────────────────


def _extract_xml_tag(text: str, tag: str) -> Optional[str]:
    """Extract content of a single XML tag. None if not found. DOTALL."""
    match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return match.group(1).strip() if match else None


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


def _strip_decision_block(raw: str) -> str:
    """
    Remove <supervisor_decision> block from response text.
    Leave <floramind_event> blocks intact — frontend reads them.
    """
    return re.sub(
        r"\s*<supervisor_decision>.*?</supervisor_decision>",
        "",
        raw,
        flags=re.DOTALL,
    ).strip()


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


# ── Interaction update ────────────────────────────────────────────────────────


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


# ══════════════════════════════════════════════════════════════════════════════
# Main node
# ══════════════════════════════════════════════════════════════════════════════


async def supervisor_node(
    state: SupervisorState,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:
    """
    FloraMind supervisor node — conversational brain and tool orchestrator.

    Fetches the system prompt from MCP, builds the full message list including
    dynamic workspace context, calls the LLM via Groq SDK, converts the
    response to a LangChain AIMessage, parses any pushback decision block,
    and returns the appropriate state update.

    On tool-call iterations: returns AIMessage with tool_calls intact.
    On final text response: strips decision block, updates interaction if needed.
    Never crashes — all exceptions produce safe fallbacks via _error_return().
    """

    # ── Step 1: Extract runtime context ──────────────────────────────────────

    try:
        mcp_client = runtime.context["mcp_client"]
        llm_registry = runtime.context["llm_registry"]
    except (AttributeError, KeyError) as exc:
        return _error_return(AgentError.from_exception(
            exc=exc,
            agent_name=AGENT_NAME,
            code=ErrorCode.MISSING_INPUT,
            severity=ErrorSeverity.FATAL,
            recoverable=False,
            context={"missing_context_key": str(exc)},
        ))

    event_emitter = getattr(runtime.context, "event_emitter", None)
    interaction: InteractionState = state["interaction"]

    # ── Step 2: Fetch system prompt from MCP ──────────────────────────────────

    try:
        system_prompt = await mcp_client.get_prompt(
            prompt_name=SUPERVISOR_SYSTEM_PROMPT_NAME,
            mcp_server_name="",
            version="",
        )
    except Exception as exc:
        return _error_return(AgentError.from_exception(
            exc=exc,
            agent_name=AGENT_NAME,
            code=ErrorCode.EXTERNAL_SERVICE_FAILED,
            severity=ErrorSeverity.FATAL,
            recoverable=False,
            context={"prompt_name": SUPERVISOR_SYSTEM_PROMPT_NAME},
        ))

    if not system_prompt or not system_prompt.strip():
        return _error_return(AgentError.from_logic(
            agent_name=AGENT_NAME,
            message="System prompt returned empty from MCP server.",
            code=ErrorCode.EXTERNAL_SERVICE_FAILED,
            severity=ErrorSeverity.FATAL,
            recoverable=False,
            context={"prompt_name": SUPERVISOR_SYSTEM_PROMPT_NAME},
        ))

    # ── Step 3: Get LLM client from registry ─────────────────────────────────

    try:
        llm_client = await llm_registry.get_llm({
            "model_provider": SUPERVISOR_MODEL_PROVIDER,
            "model_name": SUPERVISOR_MODEL_NAME,
            "model_interface_framework_type": SUPERVISOR_FRAMEWORK,
            "temperature": SUPERVISOR_TEMPERATURE,
        })
    except Exception as exc:
        return _error_return(AgentError.from_exception(
            exc=exc,
            agent_name=AGENT_NAME,
            code=ErrorCode.LLM_CHAIN_SETUP_FAILED,
            severity=ErrorSeverity.FATAL,
            recoverable=False,
        ))

    # ── Step 4: Extract tool schemas ──────────────────────────────────────────

    tool_schemas = _extract_tool_schemas(SUPERVISOR_TOOLS)

    # ── Step 5: Build message list ────────────────────────────────────────────

    message_list = _build_message_list(system_prompt, state)

    # ── Step 6: Call LLM ──────────────────────────────────────────────────────

    if event_emitter:
        event_emitter.emit(
            SupervisorLlmStartEvent(
                turn_count=interaction.turn_count,
                message_count=len(message_list),
            ),
            source_node=AGENT_NAME,
        )

    try:
        response = await llm_client.ainvoke(
            messages=message_list,
            tools=tool_schemas,
            tool_choice="auto",
        )
    except Exception as exc:
        return _error_return(AgentError.from_exception(
            exc=exc,
            agent_name=AGENT_NAME,
            code=ErrorCode.LLM_CALL_FAILED,
            severity=ErrorSeverity.HIGH,
            recoverable=True,
        ))
    

    print("RESPONSE: : :  : :     ",response)

    # ── Step 7: Convert to AIMessage ──────────────────────────────────────────

    ai_message = _groq_response_to_ai_message(response)
    has_tool_calls = bool(ai_message.tool_calls)

    if event_emitter:
        first_tool = ai_message.tool_calls[0].get("name", "") if has_tool_calls else ""
        event_emitter.emit(
            SupervisorLlmEndEvent(has_tool_calls=has_tool_calls, tool_name=first_tool),
            source_node=AGENT_NAME,
        )

    # ── Step 8 & 9: Text response — parse pushback, strip decision block ──────

    if not has_tool_calls:
        new_pushback = _parse_pushback_from_response(ai_message.content)
        clean_content = _strip_decision_block(ai_message.content)
        ai_message = AIMessage(
            content=clean_content,
            tool_calls=[],
            id=ai_message.id,
        )
        updated_interaction = _build_updated_interaction(interaction, new_pushback)

        if event_emitter and new_pushback:
            event_emitter.emit(
                SupervisorPushbackEvent(
                    pushback_category=new_pushback.pushback_category,
                    request_summary=new_pushback.request_summary,
                    zone_id=interaction.active_zone_id or "",
                ),
                source_node=AGENT_NAME,
            )

        if event_emitter:
            world_model: WorldModel = state.get("world_model") or WorldModel()
            zone_sessions = world_model.zone_sessions or {}
            active_session = zone_sessions.get(interaction.active_zone_id or "")
            has_rec = bool(
                active_session and getattr(active_session, "current_recommendation", None)
            )
            event_emitter.emit(
                SupervisorResponseEvent(
                    zone_id=interaction.active_zone_id or "",
                    has_recommendation=has_rec,
                ),
                source_node=AGENT_NAME,
            )

        # ── Step 10a: Return text response ────────────────────────────────────
        result: dict = {
            "messages": [ai_message],
            "metadata": ExecutionMetadata(
                tools_called=[AGENT_NAME],
                llm_calls=1,
            ),
            "last_tool_agent_error": None,
        }
        if updated_interaction is not None:
            result["interaction"] = updated_interaction
        return result

    # ── Step 10b: Return tool-call iteration ──────────────────────────────────

    if event_emitter:
        for tc in ai_message.tool_calls:
            event_emitter.emit(
                SupervisorToolCalledEvent(
                    tool_name=tc.get("name", ""),
                    zone_id=interaction.active_zone_id or "",
                ),
                source_node=AGENT_NAME,
            )

    return {
        "messages": [ai_message],   # tool_calls intact — ToolNode reads these
        "metadata": ExecutionMetadata(
            tools_called=[AGENT_NAME],
            llm_calls=1,
        ),
        # NO "interaction" key on tool-call iterations
        # NO "last_tool_agent_error" key — tool may still fail
    }


# ══════════════════════════════════════════════════════════════════════════════
# Conditional edge
# ══════════════════════════════════════════════════════════════════════════════


def should_continue(state: SupervisorState) -> str:
    """
    Conditional edge function for the supervisor ReAct loop.
    Used by graph.py in add_conditional_edges.

    Returns:
        "tools" → tool_node (last AIMessage has tool_calls)
        "end"   → cleanup_node (no tool_calls, turn complete)
    """
    messages = state.get("messages", [])
    if not messages:
        return "end"

    last = messages[-1]
    if isinstance(last, AIMessage) and getattr(last, "tool_calls", None):
        return "tools"

    return "end"





if __name__ == "__main__":

    import asyncio

    from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps
    from llm_interface.llm_registry import get_llm_registry

    from langchain_core.messages import HumanMessage, AIMessage, ToolMessage
 
    from recommender.agents.supervisor.state import (
        ExecutionMetadata,
        InteractionState,
        PendingPushback,
        SessionContext,
        SupervisorState,
        TurnExtraction,
        WorldModel,
        ZoneSession,
    )
    from recommender.graph_schema import ImageRecord, ImageSchema

    def _image(image_id: str = "img_001", path: str = "/fake/room.jpg", analysed: bool = True) -> ImageSchema:
        return ImageSchema(
            original_image=ImageRecord(
                image_id=image_id,
                image_path=path,
                image_analysed=analysed,
            )
        )
 
 
    def _zone(
        zone_id: str,
        user_label: str,
        status: str = "active",
        image_index: int | None = 0,
        zone_request: dict = None,
        current_recommendation: dict = None,
        recommendation_history: list = None,
        turn_activated: int = 1,
    ) -> ZoneSession:
        return ZoneSession(
            zone_id=zone_id,
            user_label=user_label,
            status=status,
            image_index=image_index,
            zone_request=zone_request or {},
            current_recommendation=current_recommendation,
            recommendation_history=recommendation_history or [],
            turn_activated=turn_activated,
        )
    
    
    def _session(user_id: str = "user_001", tier: str = "free") -> SessionContext:
        return SessionContext(user_id=user_id, tier=tier)
    
    
    def _meta(llm_calls: int = 0) -> ExecutionMetadata:
        return ExecutionMetadata(llm_calls=llm_calls)
    
    
    # ── Common zone_requests ───────────────────────────────────────────────────────
    
    LR_ZONE_REQUEST_SAFE = {
        "zone_id": "living_room_1",
        "user_label": "Living Room",
        "light_context": {"brightness_level": "medium", "natural_light": True},
        "style_context": {"design_archetype": "scandinavian"},
        "global_constraints": {
            "safety": {"pets_present": "cats", "pet_safety": "strict"},
            "maintenance_lifestyle": {"maintenance_level": "beginner"},
            "budget": {"budget_level": "medium"},
        },
        "zone_environment": {"environment_type": "indoor"},
        "zone_quantity": {"plant_count_preference": 2},
        "spatial_geometry": {
            "primary_surfaces": ["shelf", "floor_corner"],
            "has_free_floor_space": "yes",
        },
    }
    
    LR_ZONE_REQUEST_LOW_LIGHT = {
        **LR_ZONE_REQUEST_SAFE,
        "light_context": {"brightness_level": "low", "natural_light": False, "facing": "north"},
    }
    
    OFFICE_ZONE_REQUEST = {
        "zone_id": "office_1",
        "user_label": "Office",
        "light_context": {"brightness_level": "bright", "natural_light": True},
        "style_context": {"design_archetype": "minimalist"},
        "global_constraints": {
            "safety": {"pets_present": "none", "pet_safety": "none"},
            "maintenance_lifestyle": {"maintenance_level": "beginner"},
            "budget": {"budget_level": "medium"},
        },
        "zone_environment": {"environment_type": "indoor"},
        "zone_quantity": {"plant_count_preference": 1},
        "spatial_geometry": {
            "primary_surfaces": ["desk", "windowsill"],
            "has_free_floor_space": "no",
        },
    }
    
    BATHROOM_ZONE_REQUEST_ZEN = {
        "zone_id": "bathroom_1",
        "user_label": "Bathroom",
        "light_context": {"brightness_level": "low"},
        "style_context": {"design_archetype": "zen"},
        "global_constraints": {
            "safety": {"pets_present": "none", "pet_safety": "none"},
            "maintenance_lifestyle": {"maintenance_level": "beginner"},
            "budget": {"budget_level": "low"},
        },
        "zone_environment": {"environment_type": "indoor"},
        "zone_quantity": {"plant_count_preference": 2},
        "spatial_geometry": {
            "primary_surfaces": ["windowsill", "shelf"],
            "has_free_floor_space": "no",
            "room_area": "small",
        },
    }
    
    RECOMMENDATION_STUB = {
        "plants": [
            {
                "common_name": "Snake Plant",
                "scientific_name": "Sansevieria trifasciata",
                "placement": "floor_corner",
                "pot_size": "medium",
            },
            {
                "common_name": "Pothos",
                "scientific_name": "Epipremnum aureum",
                "placement": "shelf",
                "pot_size": "small",
            },
        ],
        "inpainted_image_path": "/tmp/inpainted_lr.jpg",
    }

    async def main():

        state = SupervisorState()

        mcp_clients = MCPClients(config = {
            "mcpServers": {
                "prompts_server": {
                    "transport": "streamable-http",
                    "url": "http://127.0.0.1:9001/mcp"
                }
            }
        })
        await mcp_clients.initialize_clients()
        fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)

        registry = get_llm_registry()
        await asyncio.gather(
            registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            ),
        )

        test_state = SupervisorState(
        messages=[
            HumanMessage(
                content="I want plants for my living room, I have cats so everything needs to be safe"
            )
        ],
        session=_session(),
        interaction=InteractionState(
            active_zone_id="living_room_1",
            turn_count=1,
            clarification_needed=False,
            current_zone=LR_ZONE_REQUEST_SAFE,
            pending_zones=[],
        ),
        world_model=WorldModel.model_construct(
            images={0: _image()},
            zone_sessions={
                "living_room_1": _zone(
                    "living_room_1",
                    "Living Room",
                    status="active",
                    zone_request=LR_ZONE_REQUEST_SAFE,
                )
            },
            current_extraction={"zones": [LR_ZONE_REQUEST_SAFE]},
            zones_surface_objects_bbox={
                "living_room_1": {
                    "shelf": [[120, 80, 300, 120]],
                    "floor_corner": [[10, 200, 150, 380]],
                }
            },
            placement_slots=None,
            plant_candidates=None,
            plant_placement=None,
            inpainted_images=None,
            extraction_history={},
            zone_image_hashes={"living_room_1": "abc123"},
            entities={},
            constraints={},
            result_history=[],
            current_recommendation=None,
        ),
        turn_extraction=TurnExtraction(
            raw_result={"zones": [LR_ZONE_REQUEST_SAFE]},
            query_relation="new_context",
            new_image_detected=True,
        ),
        metadata=_meta(),
        last_tool_agent_error=None,
    )
        
        ansh = await supervisor_node(
            test_state,
            config = RunnableConfig(),
            runtime = Runtime(
                context = {
                    "lemma_model": None,
                    "replicate_client": None,
                    "mcp_client": fastmcp_client_ops,
                    "llm_registry": registry
                }
            )
        )

        print(ansh)

    asyncio.run(main())