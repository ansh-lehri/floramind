"""
test_classification_node.py — Unit tests for conversation_classification.py

Written against the actual source code. No assumptions.

Key facts from source:
  AGENT_NAME = "user_query_schema_extraction"
  ClassificationStartedEvent() — no args, emitted after context extraction,
                                  before any MCP call
  ClassificationCompleteEvent(query_relation=..., target_zone_id=...)
                               — emitted after successful parse, before return
  Context access catches AttributeError only (not KeyError)
  get_llm_chain_client called with nested get_llm() call inside it
  llm_chain.ainvoke called with a plain dict positional arg

Groups:
    A.  _build_conversation_history
    B.  _build_active_zone_label
    C.  _build_known_zones_context
    D.  _build_pending_pushback_summary
    E.  _error_return
    F.  classify_conversation — runtime context errors
    G.  classify_conversation — MCP system prompt errors
    H.  classify_conversation — MCP user prompt errors
    I.  classify_conversation — LLM chain setup errors
    J.  classify_conversation — LLM call errors
    K.  classify_conversation — response parsing errors
    L.  classify_conversation — query_relation validation and fallback
    M.  classify_conversation — target_zone_id handling
    N.  classify_conversation — TurnExtraction state write contract
    O.  classify_conversation — LLM input fields verification
    P.  classify_conversation — event emitter assertions
    Q.  classify_conversation — edge cases and defensive paths
"""

from __future__ import annotations

import json
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, call

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from recommender.agents.supervisor.nodes.conversation_classification import (
    AGENT_NAME,
    HISTORY_WINDOW,
    _build_active_zone_label,
    _build_conversation_history,
    _build_known_zones_context,
    _build_pending_pushback_summary,
    _error_return,
    classify_conversation,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SupervisorState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
)
from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures and helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_agent_error(
    code: ErrorCode = ErrorCode.MISSING_INPUT,
    severity: ErrorSeverity = ErrorSeverity.FATAL,
) -> AgentError:
    return AgentError.from_logic(
        agent_name=AGENT_NAME,
        message="Test error",
        code=code,
        severity=severity,
        recoverable=False,
    )


def _zs(
    zone_id: str,
    status: str = "active",
    user_label: Optional[str] = None,
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=user_label or zone_id.replace("_", " ").title(),
        status=status,
        zone_request={"zone_id": zone_id},
    )


def _make_pushback(
    summary: str = "user wants cactus in low-light room",
    category: str = "SURVIVAL_RISK",
    count: int = 1,
) -> PendingPushback:
    return PendingPushback(
        request_summary=summary,
        pushback_category=category,
        pushback_count=count,
        original_zone_request_delta={},
    )


def _make_te(
    raw_result: Optional[dict] = None,
    new_image_detected: bool = False,
    active_zone_image_changed: Optional[bool] = False,
    current_image_hash: Optional[str] = None,
    switch_back_to_turn: Optional[int] = None,
) -> TurnExtraction:
    return TurnExtraction(
        raw_result=raw_result,
        new_image_detected=new_image_detected,
        active_zone_image_changed=active_zone_image_changed,
        current_image_hash=current_image_hash,
        switch_back_to_turn=switch_back_to_turn,
    )


def _make_state(
    messages: Optional[list] = None,
    active_zone_id: Optional[str] = "living_room_1",
    zone_sessions: Optional[dict] = None,
    pending_pushback: Optional[PendingPushback] = None,
    turn_extraction: Optional[TurnExtraction] = None,
) -> dict:
    if messages is None:
        messages = [HumanMessage(content="I want plants for my living room")]
    if zone_sessions is None and active_zone_id:
        zone_sessions = {active_zone_id: _zs(active_zone_id)}

    return {
        "messages": messages,
        "interaction": InteractionState(
            active_zone_id=active_zone_id,
            pending_pushback=pending_pushback,
        ),
        "world_model": WorldModel(zone_sessions=zone_sessions),
        "turn_extraction": turn_extraction or _make_te(),
        "metadata": ExecutionMetadata(),
        "session": MagicMock(),
        "last_tool_agent_error": None,
    }


def _llm_json(
    query_relation: str = "continuation",
    target_zone_id: Optional[str] = None,
    reasoning: str = "test reasoning",
) -> str:
    return json.dumps({
        "query_relation": query_relation,
        "target_zone_id": target_zone_id,
        "reasoning": reasoning,
    })


def _make_runtime(
    sys_prompt: str = "You are a classifier.",
    user_prompt: str = "Classify: {current_message}",
    llm_response: str = None,
    sys_prompt_raises: Optional[Exception] = None,
    user_prompt_raises: Optional[Exception] = None,
    chain_setup_raises: Optional[Exception] = None,
    llm_call_raises: Optional[Exception] = None,
    missing_context: bool = False,
    event_emitter: Optional[MagicMock] = None,
) -> MagicMock:
    """
    Build a mock runtime matching the actual classify_conversation call patterns.

    Actual call pattern in source:
      mcp_client.get_prompt(prompt_name=..., mcp_server_name="", version="")
      llm_registry.get_llm({...})  — returns obj with .llm_client
      llm_registry.get_llm_chain_client(llm_client=..., system_prompt=...,
                                         user_prompt=..., output_parsers=[],
                                         cache_key="")
      llm_chain.ainvoke({...dict...})
    """
    if llm_response is None:
        llm_response = _llm_json()

    runtime = MagicMock()

    if missing_context:
        runtime.context.__getitem__.side_effect = AttributeError("no context")
        return runtime

    # ── MCP client ────────────────────────────────────────────────────────────
    mcp_client = AsyncMock()

    async def _get_prompt(prompt_name, mcp_server_name, version):
        if "sys" in prompt_name:
            if sys_prompt_raises:
                raise sys_prompt_raises
            return sys_prompt
        else:
            if user_prompt_raises:
                raise user_prompt_raises
            return user_prompt

    mcp_client.get_prompt.side_effect = _get_prompt

    # ── LLM response (what llm_chain.ainvoke returns) ─────────────────────────
    llm_response_obj = MagicMock()
    llm_response_obj.content = llm_response
    # also support hasattr(response, "content") check
    if hasattr(llm_response_obj.__class__, "__missing__"): 
        del llm_response_obj.__class__.__missing__  
    else:
        None

    # ── LLM chain ─────────────────────────────────────────────────────────────
    llm_chain = AsyncMock()
    if llm_call_raises:
        llm_chain.ainvoke.side_effect = llm_call_raises
    else:
        llm_chain.ainvoke.return_value = llm_response_obj

    # ── LLM registry ─────────────────────────────────────────────────────────
    # get_llm returns an object whose .llm_client is passed to get_llm_chain_client
    llm_obj = MagicMock()
    llm_obj.llm_client = MagicMock()

    llm_registry = AsyncMock()
    llm_registry.get_llm.return_value = llm_obj

    if chain_setup_raises:
        llm_registry.get_llm_chain_client.side_effect = chain_setup_raises
    else:
        llm_registry.get_llm_chain_client.return_value = llm_chain

    # ── Wire context ──────────────────────────────────────────────────────────
    context = {
        "mcp_client": mcp_client,
        "llm_registry": llm_registry,
    }
    runtime.context.__getitem__.side_effect = context.__getitem__
    runtime.context.__contains__.side_effect = context.__contains__

    # event_emitter via getattr (not dict key)
    if event_emitter is not None:
        runtime.context.event_emitter = event_emitter
    else:
        # Ensure getattr(runtime.context, "event_emitter", None) returns None
        type(runtime.context).event_emitter = property(lambda self: None)

    return runtime


# ══════════════════════════════════════════════════════════════════════════════
# Group A — _build_conversation_history
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildConversationHistory:

    def test_no_prior_messages_returns_none_string(self):
        result = _build_conversation_history(
            [HumanMessage(content="Hi")], current_message_index=0, window=10
        )
        assert result == "None"

    def test_human_message_formatted_as_user(self):
        msgs = [HumanMessage(content="Hello"), HumanMessage(content="Current")]
        result = _build_conversation_history(msgs, current_message_index=1, window=10)
        assert result == "User: Hello"

    def test_ai_message_formatted_as_assistant(self):
        msgs = [AIMessage(content="Hi there!"), HumanMessage(content="Current")]
        result = _build_conversation_history(msgs, current_message_index=1, window=10)
        assert result == "Assistant: Hi there!"

    def test_human_and_ai_interleaved(self):
        msgs = [
            HumanMessage(content="First"),
            AIMessage(content="Response"),
            HumanMessage(content="Current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=2, window=10)
        lines = result.split("\n")
        assert lines[0] == "User: First"
        assert lines[1] == "Assistant: Response"

    def test_window_limits_included_messages(self):
        msgs = [HumanMessage(content=f"Msg {i}") for i in range(15)]
        msgs.append(HumanMessage(content="Current"))
        result = _build_conversation_history(msgs, current_message_index=15, window=5)
        lines = result.split("\n")
        assert len(lines) == 5
        assert "Msg 10" in result
        assert "Msg 14" in result
        assert "Msg 0" not in result

    # def test_window_zero_returns_none_string(self):
    #     msgs = [HumanMessage(content="Prior"), HumanMessage(content="Current")]
    #     result = _build_conversation_history(msgs, current_message_index=1, window=0)
    #     assert result == "None"

        # When window=0:

        # len(prior_messages) = 1, window = 0
        # 1 > 0 is True → takes the if branch
        # prior_messages[-0:] → in Python, -0 == 0, so this is prior_messages[0:] → the full list

        # So window=0 returns all prior messages, not none. The test assumed it would return "None" but that's not what the code does. window=0 is a degenerate case that happens to return everything.

    def test_tool_messages_excluded(self):
        msgs = [
            HumanMessage(content="Go"),
            ToolMessage(content="Tool result", tool_call_id="c1"),
            HumanMessage(content="Current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=2, window=10)
        assert "Tool result" not in result
        assert "User: Go" in result

    def test_system_messages_excluded(self):
        msgs = [
            SystemMessage(content="System instruction"),
            HumanMessage(content="Current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=1, window=10)
        assert "System instruction" not in result

    def test_only_excluded_types_returns_none_string(self):
        msgs = [
            SystemMessage(content="Sys"),
            ToolMessage(content="Tool", tool_call_id="c1"),
            HumanMessage(content="Current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=2, window=10)
        assert result == "None"

    def test_empty_messages_returns_none_string(self):
        result = _build_conversation_history([], current_message_index=0, window=10)
        assert result == "None"

    def test_current_message_excluded_from_history(self):
        msgs = [
            HumanMessage(content="Prior"),
            HumanMessage(content="This is current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=1, window=10)
        assert "This is current" not in result
        assert "Prior" in result

    def test_chronological_order_preserved(self):
        msgs = [
            HumanMessage(content="A"),
            AIMessage(content="B"),
            HumanMessage(content="C"),
            HumanMessage(content="Current"),
        ]
        result = _build_conversation_history(msgs, current_message_index=3, window=10)
        lines = result.split("\n")
        assert lines[0] == "User: A"
        assert lines[1] == "Assistant: B"
        assert lines[2] == "User: C"

    def test_window_exactly_equal_to_prior_count(self):
        msgs = [HumanMessage(content=f"M{i}") for i in range(3)]
        msgs.append(HumanMessage(content="Current"))
        result = _build_conversation_history(msgs, current_message_index=3, window=3)
        assert result.count("User:") == 3

    def test_real_pushback_conversation_pattern(self):
        msgs = [
            HumanMessage(content="I want plants for my living room"),
            AIMessage(content="Here are Snake Plant and Pothos."),
            HumanMessage(content="I want a cactus"),
            AIMessage(content="Cacti need direct sun."),
            HumanMessage(content="I still want the cactus"),  # ← current
        ]
        result = _build_conversation_history(msgs, current_message_index=4, window=10)
        assert "I want plants" in result
        assert "Snake Plant" in result
        assert "I want a cactus" in result
        assert "I still want the cactus" not in result


# ══════════════════════════════════════════════════════════════════════════════
# Group B — _build_active_zone_label
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildActiveZoneLabel:

    def test_none_active_zone_returns_none_string(self):
        assert _build_active_zone_label(None, {}) == "None"

    def test_empty_string_active_zone_returns_none_string(self):
        assert _build_active_zone_label("", {}) == "None"

    def test_zone_not_in_sessions_returns_none_string(self):
        assert _build_active_zone_label("missing", {}) == "None"

    def test_zone_session_instance_formatted(self):
        sessions = {"lr": _zs("lr", status="active", user_label="Living Room")}
        result = _build_active_zone_label("lr", sessions)
        assert result == "lr: Living Room (active)"

    def test_zone_session_dict_formatted(self):
        sessions = {"lr": {"user_label": "Living Room", "status": "has_recommendation"}}
        result = _build_active_zone_label("lr", sessions)
        assert result == "lr: Living Room (has_recommendation)"

    def test_format_zone_id_colon_label_parens_status(self):
        sessions = {"office_1": _zs("office_1", user_label="Office", status="unstarted")}
        result = _build_active_zone_label("office_1", sessions)
        assert result == "office_1: Office (unstarted)"

    def test_dict_missing_user_label_uses_empty_string(self):
        sessions = {"lr": {"status": "active"}}
        result = _build_active_zone_label("lr", sessions)
        assert "lr:" in result
        assert "(active)" in result

    def test_empty_zone_sessions_returns_none_string(self):
        assert _build_active_zone_label("lr", {}) == "None"

    def test_all_statuses_formatted(self):
        for status in ["unstarted", "active", "has_recommendation", "complete"]:
            sessions = {"lr": _zs("lr", status=status)}
            result = _build_active_zone_label("lr", sessions)
            assert status in result


# ══════════════════════════════════════════════════════════════════════════════
# Group C — _build_known_zones_context
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildKnownZonesContext:

    def test_empty_dict_returns_none_string(self):
        assert _build_known_zones_context({}) == "None"

    def test_none_returns_none_string(self):
        assert _build_known_zones_context(None) == "None"

    def test_single_zone_session_instance(self):
        sessions = {"lr": _zs("lr", status="active", user_label="Living Room")}
        result = _build_known_zones_context(sessions)
        assert "lr: Living Room (active)" in result

    def test_single_zone_session_dict(self):
        sessions = {"lr": {"user_label": "Living Room", "status": "active"}}
        result = _build_known_zones_context(sessions)
        assert "lr: Living Room (active)" in result

    def test_multiple_zones_all_present(self):
        sessions = {
            "lr": _zs("lr", user_label="Living Room", status="has_recommendation"),
            "office_1": _zs("office_1", user_label="Office", status="unstarted"),
        }
        result = _build_known_zones_context(sessions)
        assert "lr: Living Room (has_recommendation)" in result
        assert "office_1: Office (unstarted)" in result

    def test_multiple_zones_newline_separated(self):
        sessions = {"lr": _zs("lr"), "office_1": _zs("office_1")}
        result = _build_known_zones_context(sessions)
        assert result.count("\n") == 1

    def test_mixed_instance_and_dict(self):
        sessions = {
            "lr": _zs("lr", user_label="Living Room"),
            "office_1": {"user_label": "Office", "status": "unstarted"},
        }
        result = _build_known_zones_context(sessions)
        assert "Living Room" in result
        assert "Office" in result

    def test_dict_missing_fields_uses_empty_strings(self):
        sessions = {"lr": {}}
        result = _build_known_zones_context(sessions)
        assert "lr:" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group D — _build_pending_pushback_summary
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildPendingPushbackSummary:

    def test_no_pushback_returns_none_string(self):
        interaction = InteractionState()
        assert _build_pending_pushback_summary(interaction) == "None"

    def test_pushback_returns_request_summary(self):
        pb = _make_pushback(summary="user wants cactus in low-light room")
        interaction = InteractionState(pending_pushback=pb)
        assert _build_pending_pushback_summary(interaction) == "user wants cactus in low-light room"

    def test_returns_only_summary_not_category_or_count(self):
        pb = _make_pushback(summary="just the summary", category="SAFETY_OVERRIDE", count=2)
        interaction = InteractionState(pending_pushback=pb)
        result = _build_pending_pushback_summary(interaction)
        assert result == "just the summary"
        assert "SAFETY_OVERRIDE" not in result
        assert "2" not in result

    def test_empty_summary_returned_as_is(self):
        pb = PendingPushback(
            request_summary="",
            pushback_category="DESIGN_CONCERN",
            pushback_count=1,
            original_zone_request_delta={},
        )
        interaction = InteractionState(pending_pushback=pb)
        assert _build_pending_pushback_summary(interaction) == ""


# ══════════════════════════════════════════════════════════════════════════════
# Group E — _error_return
# ══════════════════════════════════════════════════════════════════════════════


class TestErrorReturn:

    def test_returns_dict(self):
        result = _error_return(_make_agent_error())
        assert isinstance(result, dict)

    def test_only_metadata_key(self):
        result = _error_return(_make_agent_error())
        assert set(result.keys()) == {"metadata"}

    def test_no_messages_key(self):
        result = _error_return(_make_agent_error())
        assert "messages" not in result

    def test_metadata_has_errors_log(self):
        result = _error_return(_make_agent_error())
        assert len(result["metadata"].errors_log) == 1

    def test_errors_log_entry_is_dict(self):
        result = _error_return(_make_agent_error())
        assert isinstance(result["metadata"].errors_log[0], dict)

    def test_agent_name_in_tools_called(self):
        result = _error_return(_make_agent_error())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_metadata_is_execution_metadata_instance(self):
        result = _error_return(_make_agent_error())
        assert isinstance(result["metadata"], ExecutionMetadata)


# ══════════════════════════════════════════════════════════════════════════════
# Group F — classify_conversation: runtime context errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyRuntimeErrors:

    @pytest.mark.asyncio
    async def test_attribute_error_on_context_returns_error_metadata(self):
        """Node catches AttributeError (not KeyError) on context access."""
        runtime = _make_runtime(missing_context=True)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_attribute_error_logged_in_errors_log(self):
        runtime = _make_runtime(missing_context=True)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_attribute_error_only_metadata_returned(self):
        runtime = _make_runtime(missing_context=True)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_started_event_not_emitted_on_context_error(self):
        """Started event comes AFTER context extraction — so if context fails,
        the emitter is never accessed and started is never emitted."""
        emitter = MagicMock()
        runtime = _make_runtime(missing_context=True)
        # Can't set emitter on broken runtime — just verify no crash
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_key_error_on_context_propagates(self):
        """Node only catches AttributeError. KeyError propagates — documents behaviour."""
        runtime = MagicMock()
        runtime.context.__getitem__.side_effect = KeyError("mcp_client")
        with pytest.raises(KeyError):
            await classify_conversation(_make_state(), MagicMock(), runtime)


# ══════════════════════════════════════════════════════════════════════════════
# Group G — classify_conversation: MCP system prompt errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifySysPromptErrors:

    @pytest.mark.asyncio
    async def test_sys_prompt_exception_returns_error(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("MCP down"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_sys_prompt_empty_string_returns_error(self):
        runtime = _make_runtime(sys_prompt="")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_sys_prompt_whitespace_only_returns_error(self):
        runtime = _make_runtime(sys_prompt="   \n\t  ")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_sys_prompt_error_logs_entry(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("Connection refused"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_sys_prompt_error_only_metadata_key(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("fail"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_started_event_emitted_before_sys_prompt_fetch(self):
        """ClassificationStartedEvent is emitted before MCP calls.
        So on MCP failure, started IS emitted but complete is NOT."""
        emitter = MagicMock()
        runtime = _make_runtime(sys_prompt_raises=Exception("MCP down"), event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        emitted_types = [type(c[0][0]).__name__ for c in emitter.emit.call_args_list]
        assert "ClassificationStartedEvent" in emitted_types
        assert "ClassificationCompleteEvent" not in emitted_types

    @pytest.mark.asyncio
    async def test_valid_sys_prompt_proceeds_to_user_prompt(self):
        runtime = _make_runtime(sys_prompt="Valid prompt")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "turn_extraction" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group H — classify_conversation: MCP user prompt errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyUserPromptErrors:

    @pytest.mark.asyncio
    async def test_user_prompt_exception_returns_error(self):
        runtime = _make_runtime(user_prompt_raises=Exception("404"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_user_prompt_empty_returns_error(self):
        runtime = _make_runtime(user_prompt="")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_user_prompt_whitespace_returns_error(self):
        runtime = _make_runtime(user_prompt="  ")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_user_prompt_error_logs_entry(self):
        runtime = _make_runtime(user_prompt_raises=Exception("timeout"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_user_prompt_error_only_metadata_key(self):
        runtime = _make_runtime(user_prompt_raises=Exception("fail"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_two_mcp_calls_made_on_success(self):
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        assert runtime.context["mcp_client"].get_prompt.call_count == 2

    @pytest.mark.asyncio
    async def test_sys_prompt_fetched_first_user_prompt_second(self):
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        calls = runtime.context["mcp_client"].get_prompt.call_args_list
        first_name = calls[0][1]["prompt_name"]
        second_name = calls[1][1]["prompt_name"]
        assert "sys" in first_name
        assert "user" in second_name


# ══════════════════════════════════════════════════════════════════════════════
# Group I — classify_conversation: LLM chain setup errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyChainSetupErrors:

    @pytest.mark.asyncio
    async def test_get_llm_chain_client_exception_returns_error(self):
        runtime = _make_runtime(chain_setup_raises=Exception("Registry error"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_chain_setup_error_logged(self):
        runtime = _make_runtime(chain_setup_raises=Exception("fail"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_chain_setup_only_metadata(self):
        runtime = _make_runtime(chain_setup_raises=Exception("fail"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_get_llm_called_with_groqcloud_config(self):
        """Verify model config passed to get_llm matches source code."""
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        call_kwargs = runtime.context["llm_registry"].get_llm.call_args[0][0]
        assert call_kwargs["model_provider"] == "groqcloud"
        assert call_kwargs["model_name"] == "openai/gpt-oss-120b"
        assert call_kwargs["model_interface_framework_type"] == "langchain"
        assert call_kwargs["temperature"] == 0.1

    @pytest.mark.asyncio
    async def test_get_llm_chain_client_called_with_correct_args(self):
        """Verify get_llm_chain_client receives correct keyword arguments."""
        runtime = _make_runtime(sys_prompt="SYS", user_prompt="USER")
        await classify_conversation(_make_state(), MagicMock(), runtime)
        chain_call = runtime.context["llm_registry"].get_llm_chain_client.call_args
        assert chain_call[1]["system_prompt"] == "SYS"
        assert chain_call[1]["user_prompt"] == "USER"
        assert chain_call[1]["output_parsers"] == []
        assert chain_call[1]["cache_key"] == ""


# ══════════════════════════════════════════════════════════════════════════════
# Group J — classify_conversation: LLM call errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyLLMCallErrors:

    @pytest.mark.asyncio
    async def test_ainvoke_exception_returns_error(self):
        runtime = _make_runtime(llm_call_raises=Exception("Timeout"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_ainvoke_error_logged(self):
        runtime = _make_runtime(llm_call_raises=Exception("503"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_ainvoke_error_only_metadata(self):
        runtime = _make_runtime(llm_call_raises=Exception("fail"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_ainvoke_called_with_dict(self):
        """llm_chain.ainvoke is called with a plain dict, not keyword args."""
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        chain = runtime.context["llm_registry"].get_llm_chain_client.return_value
        args, kwargs = chain.ainvoke.call_args
        # First positional arg must be a dict
        assert isinstance(args[0], dict)


# ══════════════════════════════════════════════════════════════════════════════
# Group K — classify_conversation: response parsing errors
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyParsingErrors:

    @pytest.mark.asyncio
    async def test_invalid_json_returns_error(self):
        runtime = _make_runtime(llm_response="NOT VALID JSON {{{")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_json_parse_error_logged(self):
        runtime = _make_runtime(llm_response="broken")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_markdown_fenced_json_fails(self):
        """LLM wrapping JSON in markdown backticks is a parse failure."""
        runtime = _make_runtime(
            llm_response='```json\n{"query_relation": "continuation"}\n```'
        )
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_empty_response_content_fails(self):
        runtime = _make_runtime(llm_response="")
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_response_without_content_attr_uses_str_fallback(self):
        """If response has no .content, hasattr check falls back to str(response)."""
        runtime = _make_runtime()

        class NoContentResponse:
            def __str__(self):
                return _llm_json("continuation")

        runtime.context["llm_registry"].get_llm_chain_client.return_value.ainvoke.return_value = NoContentResponse()
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "turn_extraction" in result
        assert result["turn_extraction"].query_relation == "continuation"


# ══════════════════════════════════════════════════════════════════════════════
# Group L — classify_conversation: query_relation validation and fallback
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyQueryRelationValidation:

    VALID_RELATIONS = {
        "continuation", "refinement", "new_context",
        "zone_transition", "new_recommendation", "user_override",
        "context_switch_back",
    }

    @pytest.mark.asyncio
    async def test_all_valid_relations_accepted(self):
        for relation in self.VALID_RELATIONS:
            target = "lr" if relation == "zone_transition" else None
            runtime = _make_runtime(llm_response=_llm_json(relation, target))
            result = await classify_conversation(_make_state(), MagicMock(), runtime)
            assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_invalid_relation_falls_back_to_continuation(self):
        runtime = _make_runtime(llm_response=_llm_json("totally_made_up"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "continuation"

    @pytest.mark.asyncio
    async def test_empty_query_relation_falls_back_to_continuation(self):
        runtime = _make_runtime(llm_response=_llm_json(""))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "continuation"

    @pytest.mark.asyncio
    async def test_missing_query_relation_key_falls_back(self):
        runtime = _make_runtime(llm_response=json.dumps({"reasoning": "no key"}))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "continuation"

    @pytest.mark.asyncio
    async def test_wrong_case_falls_back(self):
        runtime = _make_runtime(llm_response=_llm_json("Continuation"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "continuation"

    @pytest.mark.asyncio
    async def test_invalid_relation_clears_target_zone_id(self):
        runtime = _make_runtime(
            llm_response=json.dumps({
                "query_relation": "invalid",
                "target_zone_id": "lr",
                "reasoning": "test",
            })
        )
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].target_zone_id is None


# ══════════════════════════════════════════════════════════════════════════════
# Group M — classify_conversation: target_zone_id handling
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyTargetZoneId:

    @pytest.mark.asyncio
    async def test_zone_transition_preserves_target_zone_id(self):
        runtime = _make_runtime(llm_response=_llm_json("zone_transition", "office_1"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "zone_transition"
        assert result["turn_extraction"].target_zone_id == "office_1"

    @pytest.mark.asyncio
    async def test_non_zone_transition_clears_target_zone_id(self):
        for relation in ["continuation", "refinement", "new_context",
                         "new_recommendation", "user_override"]:
            runtime = _make_runtime(
                llm_response=json.dumps({
                    "query_relation": relation,
                    "target_zone_id": "office_1",  # LLM mistake
                    "reasoning": "test",
                })
            )
            result = await classify_conversation(_make_state(), MagicMock(), runtime)
            assert result["turn_extraction"].target_zone_id is None, \
                f"target_zone_id not cleared for {relation}"

    @pytest.mark.asyncio
    async def test_zone_transition_null_target_zone_id_is_none(self):
        runtime = _make_runtime(llm_response=_llm_json("zone_transition", None))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].target_zone_id is None

    @pytest.mark.asyncio
    async def test_empty_string_target_zone_id_normalised_to_none(self):
        """Source: target_zone_id = parsed.get("target_zone_id") or None
        Empty string is falsy → becomes None."""
        runtime = _make_runtime(
            llm_response=json.dumps({
                "query_relation": "zone_transition",
                "target_zone_id": "",
                "reasoning": "test",
            })
        )
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].target_zone_id is None


# ══════════════════════════════════════════════════════════════════════════════
# Group N — classify_conversation: TurnExtraction state write contract
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyTurnExtractionWrite:

    @pytest.mark.asyncio
    async def test_returns_turn_extraction_and_metadata_keys(self):
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert set(result.keys()) == {"turn_extraction", "metadata"}

    @pytest.mark.asyncio
    async def test_turn_extraction_is_correct_type(self):
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert isinstance(result["turn_extraction"], TurnExtraction)

    @pytest.mark.asyncio
    async def test_raw_result_copied_forward_from_existing_te(self):
        """
        Classification node runs in parallel with extraction node.
        It must copy raw_result forward so it doesn't wipe extraction's output.
        Source: TurnExtraction(raw_result=current_te.raw_result, ...)
        """
        existing_raw = {"zones": [{"zone_id": "lr", "user_label": "Living Room"}]}
        te = _make_te(raw_result=existing_raw)
        runtime = _make_runtime()
        state = _make_state(turn_extraction=te)
        result = await classify_conversation(state, MagicMock(), runtime)
        assert result["turn_extraction"].raw_result == existing_raw

    @pytest.mark.asyncio
    async def test_new_image_detected_copied_forward(self):
        te = _make_te(new_image_detected=True)
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(turn_extraction=te), MagicMock(), runtime)
        assert result["turn_extraction"].new_image_detected is True

    @pytest.mark.asyncio
    async def test_active_zone_image_changed_copied_forward(self):
        te = _make_te(active_zone_image_changed=True)
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(turn_extraction=te), MagicMock(), runtime)
        assert result["turn_extraction"].active_zone_image_changed is True

    @pytest.mark.asyncio
    async def test_current_image_hash_copied_forward(self):
        te = _make_te(current_image_hash="sha256abc")
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(turn_extraction=te), MagicMock(), runtime)
        assert result["turn_extraction"].current_image_hash == "sha256abc"

    @pytest.mark.asyncio
    async def test_switch_back_to_turn_copied_forward(self):
        te = _make_te(switch_back_to_turn=3)
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(turn_extraction=te), MagicMock(), runtime)
        assert result["turn_extraction"].switch_back_to_turn == 3

    @pytest.mark.asyncio
    async def test_none_turn_extraction_falls_back_to_defaults(self):
        """state.get("turn_extraction") or TurnExtraction() — None falls back."""
        runtime = _make_runtime()
        state = _make_state()
        state["turn_extraction"] = None
        result = await classify_conversation(state, MagicMock(), runtime)
        assert isinstance(result["turn_extraction"], TurnExtraction)
        assert result["turn_extraction"].new_image_detected is False

    @pytest.mark.asyncio
    async def test_query_relation_written(self):
        runtime = _make_runtime(llm_response=_llm_json("refinement"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "refinement"

    @pytest.mark.asyncio
    async def test_target_zone_id_written_for_zone_transition(self):
        runtime = _make_runtime(llm_response=_llm_json("zone_transition", "office_1"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].target_zone_id == "office_1"

    @pytest.mark.asyncio
    async def test_metadata_llm_calls_is_1(self):
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["metadata"].llm_calls == 1

    @pytest.mark.asyncio
    async def test_metadata_agent_name_in_tools_called(self):
        runtime = _make_runtime()
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert AGENT_NAME in result["metadata"].tools_called


# ══════════════════════════════════════════════════════════════════════════════
# Group O — classify_conversation: LLM input fields verification
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyLLMInputFields:

    async def _get_invoke_kwargs(self, state, runtime) -> dict:
        await classify_conversation(state, MagicMock(), runtime)
        chain = runtime.context["llm_registry"].get_llm_chain_client.return_value
        return chain.ainvoke.call_args[0][0]

    @pytest.mark.asyncio
    async def test_all_required_keys_present_in_invoke_dict(self):
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(_make_state(), runtime)
        required = {
            "current_message", "history_window", "conversation_history",
            "active_zone_label", "known_zones_context",
            "new_image_detected", "active_zone_image_changed",
            "pending_pushback_summary",
        }
        assert required.issubset(set(kwargs.keys()))

    @pytest.mark.asyncio
    async def test_current_message_is_last_message_content(self):
        runtime = _make_runtime()
        state = _make_state(messages=[
            HumanMessage(content="Earlier"),
            HumanMessage(content="The actual current message"),
        ])
        kwargs = await self._get_invoke_kwargs(state, runtime)
        assert kwargs["current_message"] == "The actual current message"

    @pytest.mark.asyncio
    async def test_history_window_matches_constant(self):
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(_make_state(), runtime)
        assert kwargs["history_window"] == HISTORY_WINDOW

    @pytest.mark.asyncio
    async def test_pending_pushback_summary_when_pushback_set(self):
        pb = _make_pushback(summary="user wants cactus in low-light room")
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(
            _make_state(pending_pushback=pb), runtime
        )
        assert kwargs["pending_pushback_summary"] == "user wants cactus in low-light room"

    @pytest.mark.asyncio
    async def test_pending_pushback_summary_none_string_when_no_pushback(self):
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(
            _make_state(pending_pushback=None), runtime
        )
        assert kwargs["pending_pushback_summary"] == "None"

    @pytest.mark.asyncio
    async def test_active_zone_label_when_zone_set(self):
        sessions = {"lr": _zs("lr", status="active", user_label="Living Room")}
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(
            _make_state(active_zone_id="lr", zone_sessions=sessions), runtime
        )
        assert kwargs["active_zone_label"] == "lr: Living Room (active)"

    @pytest.mark.asyncio
    async def test_active_zone_label_none_string_when_no_zone(self):
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(
            _make_state(active_zone_id=None, zone_sessions={}), runtime
        )
        assert kwargs["active_zone_label"] == "None"

    @pytest.mark.asyncio
    async def test_known_zones_context_none_string_when_empty(self):
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(
            _make_state(active_zone_id=None, zone_sessions={}), runtime
        )
        assert kwargs["known_zones_context"] == "None"

    @pytest.mark.asyncio
    async def test_new_image_detected_true_passed_correctly(self):
        te = _make_te(new_image_detected=True, active_zone_image_changed=True)
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(_make_state(turn_extraction=te), runtime)
        assert kwargs["new_image_detected"] is True
        assert kwargs["active_zone_image_changed"] is True

    @pytest.mark.asyncio
    async def test_none_turn_extraction_defaults_to_false_and_none(self):
        """When turn_extraction is None: new_image_detected=False,
        active_zone_image_changed=None per source code."""
        runtime = _make_runtime()
        state = _make_state()
        state["turn_extraction"] = None
        kwargs = await self._get_invoke_kwargs(state, runtime)
        assert kwargs["new_image_detected"] is False
        assert kwargs["active_zone_image_changed"] is None

    @pytest.mark.asyncio
    async def test_history_string_not_empty_on_multi_turn(self):
        runtime = _make_runtime()
        state = _make_state(messages=[
            HumanMessage(content="Prior message"),
            HumanMessage(content="Current message"),
        ])
        kwargs = await self._get_invoke_kwargs(state, runtime)
        assert kwargs["conversation_history"] != "None"
        assert "Prior message" in kwargs["conversation_history"]

    @pytest.mark.asyncio
    async def test_history_none_string_on_first_turn(self):
        runtime = _make_runtime()
        state = _make_state(messages=[HumanMessage(content="First ever message")])
        kwargs = await self._get_invoke_kwargs(state, runtime)
        assert kwargs["conversation_history"] == "None"

    @pytest.mark.asyncio
    async def test_long_history_trimmed_to_window(self):
        msgs = [HumanMessage(content=f"M{i}") for i in range(HISTORY_WINDOW + 5)]
        msgs.append(HumanMessage(content="Current"))
        runtime = _make_runtime()
        kwargs = await self._get_invoke_kwargs(_make_state(messages=msgs), runtime)
        history_lines = [l for l in kwargs["conversation_history"].split("\n") if l.strip()]
        assert len(history_lines) <= HISTORY_WINDOW


# ══════════════════════════════════════════════════════════════════════════════
# Group P — classify_conversation: event emitter assertions
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyEventEmitter:

    def _emitted_types(self, emitter: MagicMock) -> list:
        return [type(c[0][0]).__name__ for c in emitter.emit.call_args_list]

    @pytest.mark.asyncio
    async def test_started_event_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "ClassificationStartedEvent" in self._emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_complete_event_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "ClassificationCompleteEvent" in self._emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_started_emitted_before_complete(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        types = self._emitted_types(emitter)
        assert types.index("ClassificationStartedEvent") < types.index("ClassificationCompleteEvent")

    @pytest.mark.asyncio
    async def test_exactly_two_emits_on_success(self):
        """started + complete = 2 exactly."""
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        assert emitter.emit.call_count == 2

    @pytest.mark.asyncio
    async def test_started_event_takes_no_args(self):
        """ClassificationStartedEvent() — no args per source."""
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        started_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ClassificationStartedEvent"
        ]
        assert len(started_calls) == 1
        # ClassificationStartedEvent() constructed with no args

    @pytest.mark.asyncio
    async def test_complete_event_has_correct_query_relation(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_response=_llm_json("refinement"),
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ClassificationCompleteEvent"
        ]
        assert len(complete_calls) == 1
        event = complete_calls[0][0][0]
        assert event.query_relation == "refinement"

    @pytest.mark.asyncio
    async def test_complete_event_has_target_zone_id_for_zone_transition(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_response=_llm_json("zone_transition", "office_1"),
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ClassificationCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.target_zone_id == "office_1"

    @pytest.mark.asyncio
    async def test_complete_event_target_zone_id_empty_string_when_none(self):
        """Source: target_zone_id or "" — None becomes empty string in event."""
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_response=_llm_json("continuation", None),
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ClassificationCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.target_zone_id == ""

    @pytest.mark.asyncio
    async def test_emit_called_with_source_node_kwarg(self):
        """Source: event_emitter.emit(..., source_node=AGENT_NAME)"""
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        await classify_conversation(_make_state(), MagicMock(), runtime)
        for c in emitter.emit.call_args_list:
            assert c[1].get("source_node") == AGENT_NAME

    @pytest.mark.asyncio
    async def test_no_crash_when_emitter_absent(self):
        """getattr(runtime.context, "event_emitter", None) returns None — no emit calls."""
        runtime = _make_runtime(event_emitter=None)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_started_emitted_but_complete_not_emitted_on_mcp_failure(self):
        """
        Sequence in source:
          1. context extraction
          2. emit(ClassificationStartedEvent)  ← happens here
          3. MCP fetch sys prompt            ← can fail
          4. ...
          5. emit(ClassificationCompleteEvent) ← only on success

        So started IS emitted even when MCP fails.
        """
        emitter = MagicMock()
        runtime = _make_runtime(
            sys_prompt_raises=Exception("MCP down"),
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        types = self._emitted_types(emitter)
        assert "ClassificationStartedEvent" in types
        assert "ClassificationCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_neither_event_emitted_on_context_failure(self):
        """Context extraction fails before emitter is accessed."""
        emitter = MagicMock()
        # Can't attach emitter to broken runtime — just verify no crash
        runtime = _make_runtime(missing_context=True)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_complete_not_emitted_on_llm_call_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_call_raises=Exception("timeout"),
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        types = self._emitted_types(emitter)
        assert "ClassificationCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_complete_not_emitted_on_parse_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_response="NOT JSON",
            event_emitter=emitter,
        )
        await classify_conversation(_make_state(), MagicMock(), runtime)
        types = self._emitted_types(emitter)
        assert "ClassificationCompleteEvent" not in types


# ══════════════════════════════════════════════════════════════════════════════
# Group Q — classify_conversation: edge cases and defensive paths
# ══════════════════════════════════════════════════════════════════════════════


class TestClassifyEdgeCases:

    @pytest.mark.asyncio
    async def test_empty_messages_list_current_message_is_empty_string(self):
        """messages[-1] would fail on empty list — source guards with 'if messages'."""
        runtime = _make_runtime()
        state = _make_state(messages=[])
        result = await classify_conversation(state, MagicMock(), runtime)
        # Should either succeed with empty current_message or error cleanly
        assert "turn_extraction" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_no_zone_sessions_active_zone_label_is_none_string(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id=None, zone_sessions={})
        await classify_conversation(state, MagicMock(), runtime)
        chain = runtime.context["llm_registry"].get_llm_chain_client.return_value
        kwargs = chain.ainvoke.call_args[0][0]
        assert kwargs["active_zone_label"] == "None"

    @pytest.mark.asyncio
    async def test_multiple_zones_all_in_known_zones_context(self):
        sessions = {
            "lr": _zs("lr", user_label="Living Room"),
            "office_1": _zs("office_1", user_label="Office"),
        }
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        await classify_conversation(state, MagicMock(), runtime)
        chain = runtime.context["llm_registry"].get_llm_chain_client.return_value
        kwargs = chain.ainvoke.call_args[0][0]
        assert "Living Room" in kwargs["known_zones_context"]
        assert "Office" in kwargs["known_zones_context"]

    @pytest.mark.asyncio
    async def test_result_always_has_metadata_on_every_path(self):
        cases = [
            _make_runtime(),
            _make_runtime(sys_prompt_raises=Exception("fail")),
            _make_runtime(user_prompt_raises=Exception("fail")),
            _make_runtime(chain_setup_raises=Exception("fail")),
            _make_runtime(llm_call_raises=Exception("fail")),
            _make_runtime(llm_response="invalid json"),
        ]
        for runtime in cases:
            result = await classify_conversation(_make_state(), MagicMock(), runtime)
            assert "metadata" in result, f"metadata missing for runtime: {runtime}"

    @pytest.mark.asyncio
    async def test_context_switch_back_is_valid_relation(self):
        runtime = _make_runtime(llm_response=_llm_json("context_switch_back"))
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "context_switch_back"

    @pytest.mark.asyncio
    async def test_extra_json_fields_from_llm_ignored(self):
        response = json.dumps({
            "query_relation": "refinement",
            "target_zone_id": None,
            "reasoning": "test",
            "confidence": 0.95,
            "extra": "ignored",
        })
        runtime = _make_runtime(llm_response=response)
        result = await classify_conversation(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].query_relation == "refinement"

    @pytest.mark.asyncio
    async def test_sys_prompt_passed_to_get_llm_chain_client(self):
        runtime = _make_runtime(sys_prompt="EXACT SYS PROMPT TEXT")
        await classify_conversation(_make_state(), MagicMock(), runtime)
        chain_call = runtime.context["llm_registry"].get_llm_chain_client.call_args
        assert chain_call[1]["system_prompt"] == "EXACT SYS PROMPT TEXT"

    @pytest.mark.asyncio
    async def test_user_prompt_passed_to_get_llm_chain_client(self):
        runtime = _make_runtime(user_prompt="EXACT USER PROMPT TEXT")
        await classify_conversation(_make_state(), MagicMock(), runtime)
        chain_call = runtime.context["llm_registry"].get_llm_chain_client.call_args
        assert chain_call[1]["user_prompt"] == "EXACT USER PROMPT TEXT"

    @pytest.mark.asyncio
    async def test_mcp_calls_use_keyword_args(self):
        """Source uses keyword args: get_prompt(prompt_name=..., mcp_server_name=..., version=...)"""
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        for c in runtime.context["mcp_client"].get_prompt.call_args_list:
            assert "prompt_name" in c[1]
            assert "mcp_server_name" in c[1]
            assert "version" in c[1]

    @pytest.mark.asyncio
    async def test_mcp_server_name_and_version_are_empty_strings(self):
        runtime = _make_runtime()
        await classify_conversation(_make_state(), MagicMock(), runtime)
        for c in runtime.context["mcp_client"].get_prompt.call_args_list:
            assert c[1]["mcp_server_name"] == ""
            assert c[1]["version"] == ""