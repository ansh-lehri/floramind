import io
import logging
import json

from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime
from typing import List, Optional

from recommender.agents.supervisor.schema import RuntimeContext
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SessionContext,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
    PendingPushback
)
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult
from recommender.graph_schema import (
    AgentError,
    ErrorCode,
    ErrorSeverity,
    ImageSchema,
)
from recommender.agents.events import ClassificationStartedEvent, ClassificationCompleteEvent

logger = logging.getLogger(__name__)

AGENT_NAME = "user_query_schema_extraction"

HISTORY_WINDOW = 10

def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }



def _build_conversation_history(
    messages: list,
    current_message_index: int,
    window: int,
) -> str:
    """
    Build the formatted conversation history string from the messages list.
 
    Takes up to `window` messages immediately before the current message.
    Formats each as "User: <text>" or "Assistant: <text>".
 
    Args:
        messages:               Full state["messages"] list.
        current_message_index:  Index of the current user message (last message).
        window:                 Max number of prior messages to include.
 
    Returns:
        Formatted history string, or "None" if no prior messages exist.
    """
    prior_messages = messages[:current_message_index]
    windowed = prior_messages[-window:] if len(prior_messages) > window else prior_messages
 
    if not windowed:
        return "None"
 
    lines = []
    for msg in windowed:
        role = getattr(msg, "type", "unknown")
        content = getattr(msg, "content", "") or ""
        if role == "human":
            lines.append(f"User: {content}")
        elif role == "ai":
            lines.append(f"Assistant: {content}")
        # tool messages and system messages are excluded —
        # they are internal plumbing, not conversation turns
 
    return "\n".join(lines) if lines else "None"
 
 
def _build_active_zone_label(
    active_zone_id: Optional[str],
    zone_sessions: dict,
) -> str:
    """
    Build the active zone label string for the classification prompt.
 
    Returns "zone_id: User Label (status)" if active zone exists,
    "None" otherwise.
    """
    if not active_zone_id:
        return "None"
 
    session = zone_sessions.get(active_zone_id)
    if session is None:
        return "None"
 
    # zone_sessions values may be ZoneSession instances or plain dicts
    if isinstance(session, ZoneSession):
        return f"{active_zone_id}: {session.user_label} ({session.status})"
    return f"{active_zone_id}: {session.get('user_label', '')} ({session.get('status', '')})"
 
 
def _build_known_zones_context(zone_sessions: dict) -> str:
    """
    Build the known zones context string for the classification prompt.
 
    Returns newline-separated "zone_id: User Label (status)" lines
    for all zones in zone_sessions, or "None" if empty.
    """
    if not zone_sessions:
        return "None"
 
    lines = []
    for zone_id, session in zone_sessions.items():
        if isinstance(session, ZoneSession):
            lines.append(f"{zone_id}: {session.user_label} ({session.status})")
        else:
            lines.append(
                f"{zone_id}: {session.get('user_label', '')} ({session.get('status', '')})"
            )
    return "\n".join(lines)
 
 
def _build_pending_pushback_summary(interaction: InteractionState) -> str:
    """
    Build the pending pushback summary string for the classification prompt.
 
    Returns the request_summary from pending_pushback if set,
    "None" otherwise.
    """
    if interaction.pending_pushback is None:
        return "None"
 
    return interaction.pending_pushback.request_summary
 
 
async def classify_conversation(
    state: SupervisorState,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:
    # ── Runtime context ───────────────────────────────────────────────────────
 
    try:
        mcp_client = runtime.context["mcp_client"]
        llm_registry = runtime.context["llm_registry"]
    except AttributeError as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"missing_context_key": str(exc)},
            )
        )

    event_emitter = getattr(runtime.context, "event_emitter", None)
    if event_emitter:
        event_emitter.emit(ClassificationStartedEvent(), source_node=AGENT_NAME)

    # ── State ────────────────────────────────────────────────────────────────
 
    messages: list = state["messages"]
    interaction: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    turn_extraction: Optional[TurnExtraction] = state.get("turn_extraction")
 
    # ── Extract all user prompt fields from state ─────────────────────────────
 
    # current_message: last message in the list is always the current user turn
    current_message: str = messages[-1].content if messages else ""
 
    # conversation_history: all messages before the current one, windowed
    conversation_history: str = _build_conversation_history(
        messages=messages,
        current_message_index=len(messages) - 1,
        window=HISTORY_WINDOW,
    )
 
    # active_zone_label: "zone_id: User Label (status)" or "None"
    active_zone_label: str = _build_active_zone_label(
        active_zone_id=interaction.active_zone_id,
        zone_sessions=world_model.zone_sessions or {},
    )

    # known_zones_context: all zones as labelled lines or "None"
    known_zones_context: str = _build_known_zones_context(
        zone_sessions=world_model.zone_sessions or {},
    )
 
    # new_image_detected: set by orchestrator on TurnExtraction before ainvoke
    # Falls back to False if turn_extraction not yet set (should not happen
    # since classification runs in parallel with extraction, but defensive)
    new_image_detected: bool = (
        turn_extraction.new_image_detected
        if turn_extraction is not None
        else False
    )
 
    # active_zone_image_changed: set by orchestrator on TurnExtraction
    # None  = no active zone, comparison not applicable
    # False = no new image or same image re-uploaded
    # True  = new/different image for active zone
    active_zone_image_changed: Optional[bool] = (
        turn_extraction.active_zone_image_changed
        if turn_extraction is not None
        else None
    )
 
    # pending_pushback_summary: request_summary from pending_pushback or "None"
    pending_pushback_summary: str = _build_pending_pushback_summary(interaction)
 
    # ── System prompt ─────────────────────────────────────────────────────────
 
    try:
        system_prompt = await mcp_client.get_prompt(
            prompt_name="conversation_classification_sys_prompt",
            mcp_server_name="",
            version="",
        )
    except Exception as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"prompt_name": "conversation_classification_sys_prompt"},
            )
        )
 
    if not system_prompt or not system_prompt.strip():
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message="System prompt returned empty from MCP server.",
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"prompt_name": "conversation_classification_sys_prompt"},
            )
        )
 
    try:
        user_prompt = await mcp_client.get_prompt(
            prompt_name="conversation_classification_user_prompt",
            mcp_server_name="",
            version="",
        )
    except Exception as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"prompt_name": "conversation_classification_user_prompt"},
            )
        )
 
    if not user_prompt or not user_prompt.strip():
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message="User prompt returned empty from MCP server.",
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"prompt_name": "conversation_classification_user_prompt"},
            )
        )
 
    # ── LLM chain ─────────────────────────────────────────────────────────────
 
    try:
        llm_chain = await llm_registry.get_llm_chain_client(
            llm_client=(await llm_registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            )).llm_client,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            output_parsers=[],
            cache_key="",
        )
    except Exception as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.LLM_CHAIN_SETUP_FAILED,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
            )
        )
 
    # ── LLM call ──────────────────────────────────────────────────────────────
 
    try:
        response = await llm_chain.ainvoke(
            {
                "current_message":           current_message,
                "history_window":            HISTORY_WINDOW,
                "conversation_history":      conversation_history,
                "active_zone_label":         active_zone_label,
                "known_zones_context":       known_zones_context,
                "new_image_detected":        new_image_detected,
                "active_zone_image_changed": active_zone_image_changed,
                "pending_pushback_summary":  pending_pushback_summary,
            }
        )
    except Exception as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.LLM_CALL_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=True,
            )
        )
 
    # ── Parse response ────────────────────────────────────────────────────────
 
    raw_content: str = (
        response.content
        if hasattr(response, "content")
        else str(response)
    )
 
    try:
        parsed: dict = json.loads(raw_content.strip())
    except (json.JSONDecodeError, ValueError) as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.LLM_OUTPUT_PARSE_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=True,
                context={"raw_response": raw_content[:500]},
            )
        )
 
    # ── Validate query_relation ───────────────────────────────────────────────
 
    valid_relations = {
        "continuation",
        "refinement",
        "new_context",
        "zone_transition",
        "new_recommendation",
        "user_override",
        "context_switch_back",
    }
 
    query_relation: str = parsed.get("query_relation", "")
    target_zone_id: Optional[str] = parsed.get("target_zone_id") or None
 
    if query_relation not in valid_relations:
        logger.warning(
            "Classification LLM returned invalid query_relation '%s'. "
            "Falling back to 'continuation'.",
            query_relation,
        )
        query_relation = "continuation"
        target_zone_id = None
 
    # target_zone_id only meaningful on zone_transition
    if query_relation != "zone_transition":
        target_zone_id = None
 
    logger.info(
        "Classification result: query_relation=%s target_zone_id=%s reasoning=%s",
        query_relation,
        target_zone_id,
        parsed.get("reasoning", ""),
    )
 
    # ── Write to state ────────────────────────────────────────────────────────
    # classification_node owns query_relation and target_zone_id on TurnExtraction.
    # extraction_node owns raw_result on TurnExtraction.
    # Both run in parallel — each writes only its own fields via a full
    # TurnExtraction object. LangGraph fan-in merges via the overwrite reducer.
    # To avoid overwriting extraction_node's raw_result, we read the current
    # turn_extraction and copy it forward with our fields updated.
 
    current_te: TurnExtraction = state.get("turn_extraction") or TurnExtraction()

    if event_emitter:
        event_emitter.emit(
            ClassificationCompleteEvent(
                query_relation=query_relation,
                target_zone_id=target_zone_id or "",
            ),
            source_node=AGENT_NAME,
        )

    return {
        "turn_extraction": TurnExtraction(
            raw_result=current_te.raw_result,
            query_relation=query_relation,
            target_zone_id=target_zone_id,
            new_image_detected=current_te.new_image_detected,
            active_zone_image_changed=current_te.active_zone_image_changed,
            current_image_hash=current_te.current_image_hash,
            switch_back_to_turn=current_te.switch_back_to_turn,
        ),
        "metadata": ExecutionMetadata(
            tools_called=[AGENT_NAME],
            llm_calls=1,
        ),
    }


if __name__ == "__main__":

    import asyncio
    from langchain_core.messages import HumanMessage, AIMessage
    from mcp_client_ops import MCPClients, FastMCPClientOps
    from llm_interface.llm_registry import get_llm_registry
    from recommender.graph_schema import ImageRecord

    async def main():
        state = SupervisorState(
            messages=[
                HumanMessage("I want a cactus"),
                AIMessage("Cacti need direct sun — your low-light room won't suit it. I'd suggest Snake Plant instead."),
                HumanMessage("I understand the risk but I still want the cactus please"),
                # AIMessage("Your office is ready when you are"),
                # HumanMessage("Ok let's do the office now")
            ],
            session=SessionContext(user_id="U2"),
            interaction=InteractionState(
                active_zone_id = "living_room_1",
                pending_pushback = PendingPushback(
                    request_summary = "user wants a cactus despite low-light room",
                    pushback_category = "SURVIVAL_RISK",
                    pushback_count = 1
                )
            ),
            turn_extraction = TurnExtraction(
                new_image_detected = False,
                active_zone_image_changed = False
            ),
            world_model=WorldModel(
                current_extraction={},
                images={
                    0: ImageSchema(
                        original_image=ImageRecord(
                            image_id="uimage_1",
                            image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_1.jpg",
                        )
                    )
                },
                zone_sessions = {
                    "living_room_1": ZoneSession(
                        zone_id = "living_room_1",
                        user_label = "Living Room",
                        status = "has_recommendation",
                    ),
                    # "office_1": ZoneSession(
                    #     zone_id = "office_1",
                    #     user_label = "Office",
                    #     status = "unstarted",
                    # ),
                }
            ),
            metadata=ExecutionMetadata(),
        )

        mcp_clients = MCPClients(config={
            "mcpServers": {
                "prompts_server": {
                    "transport": "streamable-http",
                    "url": "http://127.0.0.1:9001/mcp",
                }
            }
        })
        await mcp_clients.initialize_clients()

        fastmcp_client_ops = FastMCPClientOps(fastmcp_client=mcp_clients.fastmcp_client)
        registry = get_llm_registry()

        await asyncio.gather(
            registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-20b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.7,
                    "streaming": True,
                    "tool_calling": True,
                    "tools": []
                }
            ),
            registry.get_llm(
                {
                    "model_provider": "groqcloud",
                    "model_name": "openai/gpt-oss-120b",
                    "model_interface_framework_type": "langchain",
                    "temperature": 0.1,
                }
            )
        )

        result = await classify_conversation(
            state=state,
            config={},
            runtime=Runtime(
                context = {
                    "lemma_model": None,
                    "replicate_client": None,
                    "mcp_client": fastmcp_client_ops,
                    "llm_registry": registry,
                }
            ),
        )
        print(result)

    asyncio.run(main())
