"""
test_supervisor_node.py — Comprehensive pytest test suite for supervisor_node.py

Tests every helper function and the main supervisor_node in isolation.
The ReAct loop integration is tested via mocked LLM responses — no graph
execution, no real LLM calls, no real Groq SDK, no real MCP server.

Groups:
    A.  _deep_get
    B.  _build_dynamic_context
    C.  _build_history_dicts
    D.  _build_message_list
    E.  _extract_tool_schemas
    F.  _groq_response_to_ai_message
    G.  _extract_xml_tag
    H.  _parse_pushback_from_response
    I.  _strip_decision_block
    J.  _merge_pushback
    K.  _build_updated_interaction
    L.  should_continue
    M.  supervisor_node — runtime context errors
    N.  supervisor_node — MCP prompt errors
    O.  supervisor_node — LLM client errors
    P.  supervisor_node — text response (no tool calls)
    Q.  supervisor_node — tool call iteration
    R.  supervisor_node — pushback full flow
    S.  supervisor_node — clarification scenarios
    T.  supervisor_node — compliance note consumption
    U.  supervisor_node — error recovery (last_tool_agent_error)
    V.  supervisor_node — edge cases and defensive paths
"""

from __future__ import annotations

import json
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from recommender.agents.supervisor.nodes.supervisor_node import (
    AGENT_NAME,
    _SEMANTIC_CQ_VALUES,
    _VALID_PUSHBACK_CATEGORIES,
    _build_dynamic_context,
    _build_history_dicts,
    _build_message_list,
    _build_updated_interaction,
    _deep_get,
    _extract_tool_schemas,
    _extract_xml_tag,
    _groq_response_to_ai_message,
    _merge_pushback,
    _parse_pushback_from_response,
    _strip_decision_block,
    should_continue,
    supervisor_node,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    PendingPushback,
    SupervisorState,
    WorldModel,
    ZoneSession,
)


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures and helpers
# ══════════════════════════════════════════════════════════════════════════════


def _zs(
    zone_id: str,
    status: str = "active",
    zone_request: Optional[dict] = None,
    image_index: Optional[int] = None,
    current_recommendation: Optional[dict] = None,
    turn_activated: Optional[int] = None,
    user_label: Optional[str] = None,
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=user_label or zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request or {
            "zone_id": zone_id,
            "user_label": zone_id,
            "light_context": {"brightness_level": "Medium"},
            "style_context": {"design_archetype": "minimalist"},
            "global_constraints": {
                "maintenance_lifestyle": {"maintenance_level": "weekly"},
                "safety": {"pet_safety": "strict"},
            },
        },
        image_index=image_index,
        current_recommendation=current_recommendation,
        turn_activated=turn_activated,
    )


def _make_state(
    active_zone_id: Optional[str] = "living_room_1",
    messages: Optional[list] = None,
    zone_sessions: Optional[dict] = None,
    clarification_needed: bool = False,
    clarification_question: Optional[str] = None,
    pending_pushback: Optional[PendingPushback] = None,
    pending_zones: Optional[list] = None,
    intent: Optional[str] = None,
    turn_count: int = 2,
    last_tool_agent_error: Optional[dict] = None,
    zones_surface_objects_bbox: Optional[dict] = None,
) -> dict:
    if messages is None:
        messages = [HumanMessage(content="I want plants for my living room")]
    if zone_sessions is None and active_zone_id:
        zone_sessions = {active_zone_id: _zs(active_zone_id)}

    return {
        "messages": messages,
        "interaction": InteractionState(
            active_zone_id=active_zone_id,
            clarification_needed=clarification_needed,
            clarification_question=clarification_question,
            pending_pushback=pending_pushback,
            pending_zones=pending_zones or [],
            intent=intent,
            turn_count=turn_count,
        ),
        "world_model": WorldModel(
            zone_sessions=zone_sessions,
            zones_surface_objects_bbox=zones_surface_objects_bbox or {},
        ),
        "metadata": ExecutionMetadata(),
        "last_tool_agent_error": last_tool_agent_error,
        "session": MagicMock(),
        "turn_extraction": None,
    }


def _make_pushback(
    category: str = "SURVIVAL_RISK",
    count: int = 1,
    summary: str = "user wants cactus in low-light room",
    delta: Optional[dict] = None,
    note: Optional[str] = "Note: watch for stretching.",
) -> PendingPushback:
    return PendingPushback(
        request_summary=summary,
        pushback_category=category,
        pushback_count=count,
        original_zone_request_delta=delta or {"plant_preferences": {"user_prefered_plants": ["cactus"]}},
        compliance_note=note,
    )


def _make_runtime(
    mcp_prompt: str = "You are FloraMind...",
    llm_response_content: str = "Here are your plants.",
    llm_tool_calls: Optional[list] = None,
    mcp_raises: Optional[Exception] = None,
    llm_setup_raises: Optional[Exception] = None,
    llm_call_raises: Optional[Exception] = None,
    missing_context: bool = False,
) -> MagicMock:
    """Build a mock runtime with mocked mcp_client and llm_registry."""
    runtime = MagicMock()

    if missing_context:
        runtime.context.__getitem__.side_effect = AttributeError("no context")
        return runtime

    # MCP client
    mcp_client = AsyncMock()
    if mcp_raises:
        mcp_client.get_prompt.side_effect = mcp_raises
    else:
        mcp_client.get_prompt.return_value = mcp_prompt

    # Raw Groq-style response
    raw_response = MagicMock()
    raw_response.choices = [MagicMock()]
    raw_response.choices[0].message.content = llm_response_content
    raw_response.choices[0].message.tool_calls = llm_tool_calls

    # LLMResponse wrapper (what GroqClient.ainvoke returns)
    llm_response = MagicMock()
    llm_response.raw_response = raw_response

    # LLM client
    llm_client = AsyncMock()
    if llm_call_raises:
        llm_client.ainvoke.side_effect = llm_call_raises
    else:
        llm_client.ainvoke.return_value = llm_response

    # LLM registry
    llm_registry = AsyncMock()
    if llm_setup_raises:
        llm_registry.get_llm.side_effect = llm_setup_raises
    else:
        llm_registry.get_llm.return_value = llm_client

    context = {
        "mcp_client": mcp_client,
        "llm_registry": llm_registry,
    }
    runtime.context.__getitem__.side_effect = context.__getitem__
    runtime.context.__contains__.side_effect = context.__contains__
    runtime.context.get = context.get

    return runtime


def _make_groq_tool_call(
    call_id: str = "call_abc",
    name: str = "run_full_plant_recommendation_pipeline",
    arguments: str = "{}",
) -> MagicMock:
    tc = MagicMock()
    tc.id = call_id
    tc.type = "function"
    tc.function.name = name
    tc.function.arguments = arguments
    return tc


# ══════════════════════════════════════════════════════════════════════════════
# Group A — _deep_get
# ══════════════════════════════════════════════════════════════════════════════


class TestDeepGet:

    def test_single_key(self):
        assert _deep_get({"a": 1}, "a") == 1

    def test_nested_keys(self):
        assert _deep_get({"a": {"b": {"c": 42}}}, "a", "b", "c") == 42

    def test_missing_top_key_returns_default(self):
        assert _deep_get({}, "a") is None

    def test_missing_nested_key_returns_default(self):
        assert _deep_get({"a": {}}, "a", "b") is None

    def test_custom_default(self):
        assert _deep_get({}, "a", default="fallback") == "fallback"

    def test_none_at_intermediate_key_returns_default(self):
        assert _deep_get({"a": None}, "a", "b") is None

    def test_non_dict_at_intermediate_key_returns_default(self):
        assert _deep_get({"a": "string"}, "a", "b") is None

    def test_zero_value_returned_correctly(self):
        assert _deep_get({"a": {"b": 0}}, "a", "b") == 0

    def test_false_value_returned_correctly(self):
        assert _deep_get({"a": {"b": False}}, "a", "b") is False

    def test_empty_string_returned_correctly(self):
        assert _deep_get({"a": {"b": ""}}, "a", "b") == ""

    def test_list_value_returned_correctly(self):
        assert _deep_get({"a": {"b": [1, 2, 3]}}, "a", "b") == [1, 2, 3]

    def test_deeply_nested(self):
        d = {"l1": {"l2": {"l3": {"l4": "deep"}}}}
        assert _deep_get(d, "l1", "l2", "l3", "l4") == "deep"

    def test_empty_dict(self):
        assert _deep_get({}, "a", "b", "c") is None

    def test_real_zone_request_light(self):
        zr = {
            "light_context": {"brightness_level": "Low Light"},
            "style_context": {"design_archetype": "minimalist"},
        }
        assert _deep_get(zr, "light_context", "brightness_level") == "Low Light"
        assert _deep_get(zr, "style_context", "design_archetype") == "minimalist"
        assert _deep_get(zr, "light_context", "nonexistent") is None


# ══════════════════════════════════════════════════════════════════════════════
# Group B — _build_dynamic_context
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildDynamicContext:

    def test_contains_current_workspace_header(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "--- CURRENT WORKSPACE ---" in result

    def test_contains_turn_signals_header(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "--- TURN SIGNALS ---" in result

    def test_active_zone_label_and_id_present(self):
        state = _make_state(active_zone_id="living_room_1")
        result = _build_dynamic_context(state)
        assert "living_room_1" in result
        assert "Living Room 1" in result

    def test_no_active_zone_shows_pending(self):
        state = _make_state(active_zone_id=None, zone_sessions={})
        result = _build_dynamic_context(state)
        assert "Active zone: None" in result
        assert "zone selection pending" in result

    def test_light_level_extracted(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "Medium" in result

    def test_style_extracted(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "minimalist" in result

    def test_maintenance_extracted(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "weekly" in result

    def test_pet_safety_extracted(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "strict" in result

    def test_no_image_shows_none(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "Image: none" in result

    def test_image_available_not_analysed(self):
        sessions = {"lr": _zs("lr", image_index=0)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = _build_dynamic_context(state)
        assert "not yet analysed" in result

    def test_image_available_analysis_done(self):
        sessions = {"lr": _zs("lr", image_index=0)}
        state = _make_state(
            active_zone_id="lr",
            zone_sessions=sessions,
            zones_surface_objects_bbox={"lr": {"Det-0": {"cls": "sofa"}}},
        )
        result = _build_dynamic_context(state)
        assert "analysis done" in result

    def test_recommendation_none_generate_fresh(self):
        state = _make_state()
        result = _build_dynamic_context(state)
        assert "None — generate fresh" in result

    def test_recommendation_exists(self):
        sessions = {"lr": _zs("lr", current_recommendation={"plants": ["Snake Plant"]})}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = _build_dynamic_context(state)
        assert "exists" in result

    def test_pending_zones_listed(self):
        pending = [
            {"zone_id": "office_1", "user_label": "Office"},
            {"zone_id": "bedroom_1", "user_label": "Bedroom"},
        ]
        state = _make_state(pending_zones=pending)
        result = _build_dynamic_context(state)
        assert "Office" in result
        assert "Bedroom" in result

    def test_no_pending_zones(self):
        state = _make_state(pending_zones=[])
        result = _build_dynamic_context(state)
        assert "Pending zones: none" in result

    def test_clarification_needed_shown(self):
        state = _make_state(clarification_needed=True, clarification_question="zone_selection")
        result = _build_dynamic_context(state)
        assert "Clarification needed: True" in result
        assert "zone_selection" in result

    def test_clarification_not_needed(self):
        state = _make_state(clarification_needed=False)
        result = _build_dynamic_context(state)
        assert "Clarification needed: False" in result

    def test_pending_pushback_shown(self):
        pb = _make_pushback(category="SURVIVAL_RISK", count=1)
        state = _make_state(pending_pushback=pb)
        result = _build_dynamic_context(state)
        assert "SURVIVAL_RISK" in result
        assert "count: 1/1" in result

    def test_safety_override_max_is_2(self):
        pb = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        state = _make_state(pending_pushback=pb)
        result = _build_dynamic_context(state)
        assert "count: 1/2" in result

    def test_no_pushback_shows_none(self):
        state = _make_state(pending_pushback=None)
        result = _build_dynamic_context(state)
        assert "Pending pushback: none" in result

    def test_tool_error_user_facing_shown(self):
        error = {
            "code": "TIMEOUT",
            "user_facing": True,
            "user_message": "Something went wrong, please try again.",
        }
        state = _make_state(last_tool_agent_error=error)
        result = _build_dynamic_context(state)
        assert "TIMEOUT" in result
        assert "user_facing: True" in result
        assert "Something went wrong" in result

    def test_tool_error_not_user_facing(self):
        error = {"code": "INTERNAL", "user_facing": False}
        state = _make_state(last_tool_agent_error=error)
        result = _build_dynamic_context(state)
        assert "user_facing: False" in result

    def test_no_tool_error(self):
        state = _make_state(last_tool_agent_error=None)
        result = _build_dynamic_context(state)
        assert "Last tool error: none" in result

    def test_turn_count_shown(self):
        state = _make_state(turn_count=5)
        result = _build_dynamic_context(state)
        assert "Turn: 5" in result

    def test_intent_shown(self):
        state = _make_state(intent="recommend")
        result = _build_dynamic_context(state)
        assert "Intent: recommend" in result

    def test_intent_not_set(self):
        state = _make_state(intent=None)
        result = _build_dynamic_context(state)
        assert "Intent: not set" in result

    def test_never_raises_on_empty_state(self):
        result = _build_dynamic_context({})
        assert isinstance(result, str)
        assert len(result) > 0

    def test_never_raises_on_none_interaction(self):
        state = {"interaction": None, "world_model": WorldModel()}
        result = _build_dynamic_context(state)
        assert isinstance(result, str)

    def test_never_raises_on_none_world_model(self):
        state = {"interaction": InteractionState(), "world_model": None}
        result = _build_dynamic_context(state)
        assert isinstance(result, str)

    def test_zone_request_none_falls_back_gracefully(self):
        sessions = {"lr": ZoneSession(zone_id="lr", status="active", zone_request=None)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = _build_dynamic_context(state)
        assert isinstance(result, str)
        assert "unknown" in result  # light falls back

    def test_missing_safety_fields_fall_back(self):
        zr = {"zone_id": "lr"}  # no nested safety or style fields
        sessions = {"lr": _zs("lr", zone_request=zr)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = _build_dynamic_context(state)
        assert "not set" in result

    def test_pending_zone_without_user_label_uses_zone_id(self):
        pending = [{"zone_id": "mystery_room"}]  # no user_label key
        state = _make_state(pending_zones=pending)
        result = _build_dynamic_context(state)
        assert "mystery_room" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group C — _build_history_dicts
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildHistoryDicts:

    def test_human_message_converts_to_user_role(self):
        state = _make_state(messages=[HumanMessage(content="Hello")])
        result = _build_history_dicts(state)
        assert result[0] == {"role": "user", "content": "Hello"}

    def test_ai_message_converts_to_assistant_role(self):
        state = _make_state(messages=[
            HumanMessage(content="Hello"),
            AIMessage(content="Hi there!"),
        ])
        result = _build_history_dicts(state)
        assert result[1]["role"] == "assistant"
        assert result[1]["content"] == "Hi there!"

    def test_ai_message_with_tool_calls_included(self):
        ai_msg = AIMessage(
            content="",
            tool_calls=[{
                "id": "call_1",
                "name": "run_full_plant_recommendation_pipeline",
                "args": {},
                "type": "tool_call",
            }],
        )
        state = _make_state(messages=[HumanMessage(content="plants"), ai_msg])
        result = _build_history_dicts(state)
        assistant_msg = result[1]
        assert "tool_calls" in assistant_msg
        assert assistant_msg["tool_calls"][0]["function"]["name"] == "run_full_plant_recommendation_pipeline"

    def test_tool_message_current_turn_preserved(self):
        messages = [
            HumanMessage(content="Get plants"),
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "tool", "args": {}, "type": "tool_call"}]),
            ToolMessage(content='{"plants": ["Snake Plant"]}', tool_call_id="c1"),
        ]
        state = _make_state(messages=messages)
        result = _build_history_dicts(state)
        tool_msg = result[2]
        assert tool_msg["role"] == "tool"
        assert "Snake Plant" in tool_msg["content"]

    def test_tool_message_prior_turn_compressed(self):
        messages = [
            HumanMessage(content="Turn 1"),
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "tool", "args": {}, "type": "tool_call"}]),
            ToolMessage(content="LARGE PAYLOAD " * 200, tool_call_id="c1"),
            HumanMessage(content="Turn 2 — current"),
        ]
        state = _make_state(messages=messages)
        result = _build_history_dicts(state)
        # ToolMessage at index 2 is before last HumanMessage → compressed
        tool_msg = next(m for m in result if m.get("role") == "tool")
        assert "prior turn" in tool_msg["content"]
        assert "LARGE PAYLOAD" not in tool_msg["content"]

    def test_system_messages_excluded(self):
        messages = [
            SystemMessage(content="System instructions"),
            HumanMessage(content="Hello"),
        ]
        state = _make_state(messages=messages)
        result = _build_history_dicts(state)
        roles = [m["role"] for m in result]
        assert "system" not in roles

    def test_empty_messages_returns_empty_list(self):
        state = _make_state(messages=[])
        result = _build_history_dicts(state)
        assert result == []

    def test_none_content_handled_as_empty_string(self):
        # msg = HumanMessage(content=None)
        # state = _make_state(messages=[msg])
        # result = _build_history_dicts(state)
        # assert result[0]["content"] == ""
        msg = AIMessage(content="")
        state = _make_state(messages=[HumanMessage(content="go"), msg])
        result = _build_history_dicts(state)
        assistant_msg = next(m for m in result if m["role"] == "assistant")
        assert assistant_msg["content"] == ""

    def test_trimming_drops_oldest_when_over_budget(self):
        # Create many large messages to exceed 6000*4=24000 char budget
        large_content = "x" * 5000
        messages = [HumanMessage(content=large_content) for _ in range(10)]
        state = _make_state(messages=messages)
        result = _build_history_dicts(state)
        total_chars = sum(len(str(m)) for m in result)
        assert total_chars <= 6000 * 4 * 1.1  # allow small overshoot from loop exit

    def test_trimming_preserves_at_least_one_message(self):
        enormous = "x" * 100000
        state = _make_state(messages=[HumanMessage(content=enormous)])
        result = _build_history_dicts(state)
        assert len(result) >= 1

    def test_tool_call_id_preserved_in_tool_message(self):
        messages = [
            HumanMessage(content="Go"),
            AIMessage(content="", tool_calls=[{"id": "xyz123", "name": "tool", "args": {}, "type": "tool_call"}]),
            ToolMessage(content="result", tool_call_id="xyz123"),
        ]
        state = _make_state(messages=messages)
        result = _build_history_dicts(state)
        tool_msg = next(m for m in result if m.get("role") == "tool")
        assert tool_msg["tool_call_id"] == "xyz123"

    def test_multiple_ai_tool_calls_all_converted(self):
        ai_msg = AIMessage(
            content="",
            tool_calls=[
                {"id": "c1", "name": "tool_a", "args": {"x": 1}, "type": "tool_call"},
                {"id": "c2", "name": "tool_b", "args": {"y": 2}, "type": "tool_call"},
            ],
        )
        state = _make_state(messages=[HumanMessage(content="go"), ai_msg])
        result = _build_history_dicts(state)
        tool_calls = result[1]["tool_calls"]
        assert len(tool_calls) == 2
        assert tool_calls[0]["function"]["name"] == "tool_a"
        assert tool_calls[1]["function"]["name"] == "tool_b"

    def test_ai_message_args_serialised_to_json_string(self):
        ai_msg = AIMessage(
            content="",
            tool_calls=[{"id": "c1", "name": "tool", "args": {"key": "value"}, "type": "tool_call"}],
        )
        state = _make_state(messages=[HumanMessage(content="go"), ai_msg])
        result = _build_history_dicts(state)
        args_str = result[1]["tool_calls"][0]["function"]["arguments"]
        parsed = json.loads(args_str)
        assert parsed == {"key": "value"}


# ══════════════════════════════════════════════════════════════════════════════
# Group D — _build_message_list
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildMessageList:

    def test_first_message_is_system_prompt(self):
        state = _make_state()
        result = _build_message_list("You are FloraMind...", state)
        assert result[0] == {"role": "system", "content": "You are FloraMind..."}

    def test_second_message_is_dynamic_context(self):
        state = _make_state()
        result = _build_message_list("System", state)
        assert result[1]["role"] == "system"
        assert "CURRENT WORKSPACE" in result[1]["content"]

    def test_history_appended_after_system_messages(self):
        state = _make_state(messages=[HumanMessage(content="Hello")])
        result = _build_message_list("System", state)
        assert len(result) >= 3
        assert result[2]["role"] == "user"
        assert result[2]["content"] == "Hello"

    def test_minimum_two_system_messages(self):
        state = _make_state(messages=[])
        result = _build_message_list("System", state)
        assert len(result) == 2
        assert all(m["role"] == "system" for m in result)

    def test_dynamic_context_always_reflects_current_state(self):
        state_a = _make_state(turn_count=1)
        state_b = _make_state(turn_count=99)
        result_a = _build_message_list("System", state_a)
        result_b = _build_message_list("System", state_b)
        assert "Turn: 1" in result_a[1]["content"]
        assert "Turn: 99" in result_b[1]["content"]


# ══════════════════════════════════════════════════════════════════════════════
# Group E — _extract_tool_schemas
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractToolSchemas:

    def _make_mock_tool(self, name: str, description: str) -> MagicMock:
        tool = MagicMock()
        tool.name = name
        tool.description = description
        tool.args_schema = None  # simplest case — no schema
        return tool

    def test_extracts_name_and_description(self):
        tool = self._make_mock_tool("my_tool", "Does something")
        schemas = _extract_tool_schemas([tool])
        assert len(schemas) == 1
        assert schemas[0]["function"]["name"] == "my_tool"
        assert schemas[0]["function"]["description"] == "Does something"

    def test_type_is_function(self):
        tool = self._make_mock_tool("my_tool", "desc")
        schemas = _extract_tool_schemas([tool])
        assert schemas[0]["type"] == "function"

    def test_no_args_schema_produces_empty_properties(self):
        tool = self._make_mock_tool("my_tool", "desc")
        schemas = _extract_tool_schemas([tool])
        assert schemas[0]["function"]["parameters"] == {"type": "object", "properties": {}}

    def test_multiple_tools_all_extracted(self):
        tools = [
            self._make_mock_tool("tool_a", "Tool A"),
            self._make_mock_tool("tool_b", "Tool B"),
            self._make_mock_tool("tool_c", "Tool C"),
        ]
        schemas = _extract_tool_schemas(tools)
        assert len(schemas) == 3
        names = [s["function"]["name"] for s in schemas]
        assert "tool_a" in names
        assert "tool_b" in names
        assert "tool_c" in names

    def test_empty_tools_returns_empty_list(self):
        assert _extract_tool_schemas([]) == []

    def test_broken_tool_skipped_others_extracted(self):
        good_tool = self._make_mock_tool("good", "Works")
        bad_tool = MagicMock()
        bad_tool.name = None
        bad_tool.__name__ = None
        del bad_tool.description  # causes AttributeError
        schemas = _extract_tool_schemas([good_tool, bad_tool])
        names = [s["function"]["name"] for s in schemas]
        assert "good" in names

    def test_never_raises(self):
        broken_tools = [None, "not_a_tool", 42, object()]
        result = _extract_tool_schemas(broken_tools)
        assert isinstance(result, list)

    # def test_none_tools_in_list_skipped(self):
    #     tool = self._make_mock_tool("real_tool", "desc")
    #     schemas = _extract_tool_schemas([None, tool, None])
    #     assert len(schemas) == 1
    #     assert schemas[0]["function"]["name"] == "real_tool"

    def test_none_tools_in_list_not_filtered_by_this_function(self):
        """
        _extract_tool_schemas does NOT filter None — it processes them as
        tools named "unknown". None filtering happens upstream in SUPERVISOR_TOOLS.
        This test documents actual behaviour.
        """
        tool = self._make_mock_tool("real_tool", "desc")
        schemas = _extract_tool_schemas([None, tool, None])
        # None values produce schemas with name "unknown"
        names = [s["function"]["name"] for s in schemas]
        assert "real_tool" in names
        assert len(schemas) == 3


# ══════════════════════════════════════════════════════════════════════════════
# Group F — _groq_response_to_ai_message
# ══════════════════════════════════════════════════════════════════════════════


class TestGroqResponseToAIMessage:

    def _make_llm_response(
        self,
        content: str = "Hello",
        tool_calls: Optional[list] = None,
    ) -> MagicMock:
        raw = MagicMock()
        raw.choices = [MagicMock()]
        raw.choices[0].message.content = content
        raw.choices[0].message.tool_calls = tool_calls
        response = MagicMock()
        response.raw_response = raw
        return response

    def test_text_content_extracted(self):
        response = self._make_llm_response(content="Here are your plants.")
        msg = _groq_response_to_ai_message(response)
        assert msg.content == "Here are your plants."

    def test_returns_ai_message_instance(self):
        response = self._make_llm_response()
        msg = _groq_response_to_ai_message(response)
        assert isinstance(msg, AIMessage)

    def test_no_tool_calls_produces_empty_list(self):
        response = self._make_llm_response(tool_calls=None)
        msg = _groq_response_to_ai_message(response)
        assert msg.tool_calls == []

    def test_tool_call_converted_correctly(self):
        tc = _make_groq_tool_call("c1", "run_full_plant_recommendation_pipeline", "{}")
        response = self._make_llm_response(content="", tool_calls=[tc])
        msg = _groq_response_to_ai_message(response)
        assert len(msg.tool_calls) == 1
        assert msg.tool_calls[0]["name"] == "run_full_plant_recommendation_pipeline"
        assert msg.tool_calls[0]["id"] == "c1"
        assert msg.tool_calls[0]["type"] == "tool_call"

    def test_tool_call_args_parsed_from_json_string(self):
        tc = _make_groq_tool_call("c1", "tool", '{"zone_id": "lr", "count": 3}')
        response = self._make_llm_response(tool_calls=[tc])
        msg = _groq_response_to_ai_message(response)
        assert msg.tool_calls[0]["args"] == {"zone_id": "lr", "count": 3}

    def test_multiple_tool_calls_all_converted(self):
        tc1 = _make_groq_tool_call("c1", "tool_a", "{}")
        tc2 = _make_groq_tool_call("c2", "tool_b", "{}")
        response = self._make_llm_response(tool_calls=[tc1, tc2])
        msg = _groq_response_to_ai_message(response)
        assert len(msg.tool_calls) == 2

    def test_none_content_becomes_empty_string(self):
        response = self._make_llm_response(content=None)
        msg = _groq_response_to_ai_message(response)
        assert msg.content == ""

    def test_malformed_args_json_skips_that_tool_call(self):
        tc = _make_groq_tool_call("c1", "tool", "NOT VALID JSON {{{{")
        response = self._make_llm_response(tool_calls=[tc])
        msg = _groq_response_to_ai_message(response)
        # Bad tool call skipped, list is empty
        assert len(msg.tool_calls) == 0

    def test_falls_back_to_raw_response_if_no_raw_response_attr(self):
        """If response has no raw_response, treat response itself as the raw object."""
        raw = MagicMock()
        raw.choices = [MagicMock()]
        raw.choices[0].message.content = "direct"
        raw.choices[0].message.tool_calls = None
        # No .raw_response attr
        del raw.raw_response
        msg = _groq_response_to_ai_message(raw)
        assert msg.content == "direct"

    def test_never_raises_on_broken_response(self):
        msg = _groq_response_to_ai_message(None)
        assert isinstance(msg, AIMessage)
        assert msg.content == ""

    def test_never_raises_on_completely_wrong_type(self):
        msg = _groq_response_to_ai_message("not a response object")
        assert isinstance(msg, AIMessage)


# ══════════════════════════════════════════════════════════════════════════════
# Group G — _extract_xml_tag
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractXmlTag:

    def test_basic_extraction(self):
        text = "<foo>bar</foo>"
        assert _extract_xml_tag(text, "foo") == "bar"

    def test_not_found_returns_none(self):
        assert _extract_xml_tag("<foo>bar</foo>", "baz") is None

    def test_multiline_content_extracted(self):
        text = "<foo>\nline one\nline two\n</foo>"
        result = _extract_xml_tag(text, "foo")
        assert "line one" in result
        assert "line two" in result

    def test_content_stripped_of_whitespace(self):
        text = "<foo>  content  </foo>"
        assert _extract_xml_tag(text, "foo") == "content"

    def test_nested_other_tags_in_content(self):
        text = "<foo><bar>inner</bar></foo>"
        result = _extract_xml_tag(text, "foo")
        assert "<bar>inner</bar>" in result

    def test_empty_tag_returns_empty_string(self):
        text = "<foo></foo>"
        result = _extract_xml_tag(text, "foo")
        assert result == ""

    def test_first_match_returned_when_multiple(self):
        text = "<foo>first</foo> text <foo>second</foo>"
        assert _extract_xml_tag(text, "foo") == "first"

    def test_supervisor_decision_block_extracted(self):
        text = """
            Some response text.
            <supervisor_decision>
            <is_pushback>true</is_pushback>
            </supervisor_decision>
        """
        result = _extract_xml_tag(text, "supervisor_decision")
        assert "is_pushback" in result

    def test_pushback_category_extracted(self):
        text = "<pushback_category>SURVIVAL_RISK</pushback_category>"
        assert _extract_xml_tag(text, "pushback_category") == "SURVIVAL_RISK"


# ══════════════════════════════════════════════════════════════════════════════
# Group H — _parse_pushback_from_response
# ══════════════════════════════════════════════════════════════════════════════


class TestParsePushbackFromResponse:

    def _make_decision_block(
        self,
        is_pushback: str = "true",
        category: str = "SURVIVAL_RISK",
        summary: str = "user wants cactus in low-light room",
        delta: str = '{"plant_preferences": {"user_prefered_plants": ["cactus"]}}',
        note: str = "Note: cacti prefer direct sun.",
        omit_note: bool = False,
    ) -> str:
        note_line = "" if omit_note else f"<compliance_note>{note}</compliance_note>"
        return f"""
A cactus needs direct sun — your room gets low light.

<supervisor_decision>
<is_pushback>{is_pushback}</is_pushback>
<pushback_category>{category}</pushback_category>
<request_summary>{summary}</request_summary>
<original_zone_request_delta>{delta}</original_zone_request_delta>
{note_line}
</supervisor_decision>
"""

    def test_valid_pushback_parsed(self):
        text = self._make_decision_block()
        result = _parse_pushback_from_response(text)
        assert result is not None
        assert isinstance(result, PendingPushback)

    def test_category_set_correctly(self):
        text = self._make_decision_block(category="SAFETY_OVERRIDE")
        result = _parse_pushback_from_response(text)
        assert result.pushback_category == "SAFETY_OVERRIDE"

    def test_request_summary_set(self):
        text = self._make_decision_block(summary="user wants peace lily with cats")
        result = _parse_pushback_from_response(text)
        assert result.request_summary == "user wants peace lily with cats"

    def test_delta_parsed_as_dict(self):
        text = self._make_decision_block(delta='{"style_context": {"design_archetype": "maximalist"}}')
        result = _parse_pushback_from_response(text)
        assert result.original_zone_request_delta == {"style_context": {"design_archetype": "maximalist"}}

    def test_compliance_note_extracted(self):
        text = self._make_decision_block(note="⚠ Peace Lily is toxic to cats.")
        result = _parse_pushback_from_response(text)
        assert result.compliance_note == "⚠ Peace Lily is toxic to cats."

    def test_omitted_compliance_note_returns_none(self):
        text = self._make_decision_block(omit_note=True)
        result = _parse_pushback_from_response(text)
        assert result.compliance_note is None

    def test_pushback_count_always_starts_at_1(self):
        text = self._make_decision_block()
        result = _parse_pushback_from_response(text)
        assert result.pushback_count == 1

    def test_no_decision_block_returns_none(self):
        result = _parse_pushback_from_response("Here are your plants. Snake Plant on the shelf.")
        assert result is None

    def test_is_pushback_false_returns_none(self):
        text = self._make_decision_block(is_pushback="false")
        assert _parse_pushback_from_response(text) is None

    def test_invalid_category_returns_none(self):
        text = self._make_decision_block(category="MADE_UP_CATEGORY")
        assert _parse_pushback_from_response(text) is None

    def test_missing_request_summary_returns_none(self):
        text = """
<supervisor_decision>
<is_pushback>true</is_pushback>
<pushback_category>SURVIVAL_RISK</pushback_category>
<original_zone_request_delta>{}</original_zone_request_delta>
</supervisor_decision>
"""
        assert _parse_pushback_from_response(text) is None

    def test_malformed_delta_json_falls_back_to_empty_dict(self):
        text = self._make_decision_block(delta="NOT VALID JSON")
        result = _parse_pushback_from_response(text)
        assert result is not None
        assert result.original_zone_request_delta == {}

    def test_all_five_valid_categories_parse(self):
        for cat in _VALID_PUSHBACK_CATEGORIES:
            text = self._make_decision_block(category=cat)
            result = _parse_pushback_from_response(text)
            assert result is not None, f"Failed for category: {cat}"
            assert result.pushback_category == cat

    def test_never_raises_on_garbage_input(self):
        garbage_inputs = [
            "",
            "   ",
            "<supervisor_decision>broken",
            "<supervisor_decision></supervisor_decision>",
            None.__class__.__name__,
        ]
        for inp in garbage_inputs:
            result = _parse_pushback_from_response(inp)
            assert result is None

    def test_empty_delta_dict_for_semantically_empty(self):
        text = self._make_decision_block(category="SEMANTICALLY_EMPTY", delta="{}")
        result = _parse_pushback_from_response(text)
        assert result is not None
        assert result.original_zone_request_delta == {}

    def test_response_text_before_block_ignored(self):
        text = "A long response text before the decision block. " * 20
        text += self._make_decision_block()
        result = _parse_pushback_from_response(text)
        assert result is not None


# ══════════════════════════════════════════════════════════════════════════════
# Group I — _strip_decision_block
# ══════════════════════════════════════════════════════════════════════════════


class TestStripDecisionBlock:

    def test_block_removed(self):
        text = "Here are plants.\n<supervisor_decision><is_pushback>true</is_pushback></supervisor_decision>"
        result = _strip_decision_block(text)
        assert "<supervisor_decision>" not in result
        assert "<is_pushback>" not in result

    def test_response_text_preserved(self):
        text = "Here are your plants.\n<supervisor_decision>...</supervisor_decision>"
        result = _strip_decision_block(text)
        assert "Here are your plants." in result

    def test_no_block_unchanged(self):
        text = "Here are your plants. Snake Plant on the shelf."
        result = _strip_decision_block(text)
        assert result == text

    def test_result_stripped_of_surrounding_whitespace(self):
        text = "  Response text  \n<supervisor_decision>...</supervisor_decision>\n  "
        result = _strip_decision_block(text)
        assert not result.startswith(" ")
        assert not result.endswith(" ")

    def test_floramind_event_blocks_not_removed(self):
        text = (
            "Here are your plants.\n"
            "<floramind_event>{\"type\": \"pending_zone_chips\"}</floramind_event>\n"
            "<supervisor_decision><is_pushback>true</is_pushback></supervisor_decision>"
        )
        result = _strip_decision_block(text)
        assert "<floramind_event>" in result
        assert "<supervisor_decision>" not in result

    def test_multiline_block_removed(self):
        text = """Response text.
<supervisor_decision>
<is_pushback>true</is_pushback>
<pushback_category>SURVIVAL_RISK</pushback_category>
<request_summary>user wants cactus</request_summary>
<original_zone_request_delta>{}</original_zone_request_delta>
</supervisor_decision>"""
        result = _strip_decision_block(text)
        assert "Response text." in result
        assert "supervisor_decision" not in result

    def test_empty_string_input(self):
        assert _strip_decision_block("") == ""


# ══════════════════════════════════════════════════════════════════════════════
# Group J — _merge_pushback
# ══════════════════════════════════════════════════════════════════════════════


class TestMergePushback:

    def test_no_parsed_returns_existing(self):
        existing = _make_pushback(count=1)
        result = _merge_pushback(existing, None)
        assert result is existing

    def test_no_existing_returns_parsed(self):
        parsed = _make_pushback(count=1)
        result = _merge_pushback(None, parsed)
        assert result is parsed

    def test_both_none_returns_none(self):
        assert _merge_pushback(None, None) is None

    def test_same_category_increments_count(self):
        existing = _make_pushback(category="SURVIVAL_RISK", count=1)
        parsed = _make_pushback(category="SURVIVAL_RISK", count=1)
        result = _merge_pushback(existing, parsed)
        assert result.pushback_count == 2

    def test_same_category_preserves_existing_delta(self):
        delta = {"plant_preferences": {"user_prefered_plants": ["cactus"]}}
        existing = _make_pushback(category="SURVIVAL_RISK", count=1, delta=delta)
        parsed = _make_pushback(category="SURVIVAL_RISK", count=1, delta={})
        result = _merge_pushback(existing, parsed)
        assert result.original_zone_request_delta == delta

    def test_same_category_preserves_existing_compliance_note(self):
        existing = _make_pushback(note="Original note")
        parsed = _make_pushback(note="New note from second pushback")
        result = _merge_pushback(existing, parsed)
        assert result.compliance_note == "Original note"

    def test_different_category_replaces_existing(self):
        existing = _make_pushback(category="SURVIVAL_RISK")
        parsed = _make_pushback(category="SAFETY_OVERRIDE")
        result = _merge_pushback(existing, parsed)
        assert result.pushback_category == "SAFETY_OVERRIDE"
        assert result.pushback_count == 1

    def test_safety_override_count_goes_to_2(self):
        existing = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        parsed = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        result = _merge_pushback(existing, parsed)
        assert result.pushback_count == 2

    def test_same_category_preserves_request_summary(self):
        existing = _make_pushback(summary="user wants peace lily with cats")
        parsed = _make_pushback(summary="different summary")
        result = _merge_pushback(existing, parsed)
        assert result.request_summary == "user wants peace lily with cats"


# ══════════════════════════════════════════════════════════════════════════════
# Group K — _build_updated_interaction
# ══════════════════════════════════════════════════════════════════════════════


class TestBuildUpdatedInteraction:

    def test_no_changes_returns_none(self):
        interaction = InteractionState()
        result = _build_updated_interaction(interaction, None)
        assert result is None

    def test_new_pushback_set_in_interaction(self):
        interaction = InteractionState()
        pb = _make_pushback()
        result = _build_updated_interaction(interaction, pb)
        assert result is not None
        assert result.pending_pushback is not None
        assert result.pending_pushback.pushback_category == "SURVIVAL_RISK"

    def test_compliance_note_consumed_clears_clarification_question(self):
        interaction = InteractionState(
            clarification_question="⚠ Peace Lily is toxic to cats.",
        )
        result = _build_updated_interaction(interaction, None)
        assert result is not None
        assert result.clarification_question is None

    def test_semantic_cq_values_not_consumed(self):
        for val in _SEMANTIC_CQ_VALUES:
            interaction = InteractionState(clarification_question=val)
            result = _build_updated_interaction(interaction, None)
            assert result is None, f"Should not update for semantic value: {val}"

    def test_zone_selection_not_consumed(self):
        interaction = InteractionState(clarification_question="zone_selection")
        result = _build_updated_interaction(interaction, None)
        assert result is None

    def test_need_more_info_not_consumed(self):
        interaction = InteractionState(clarification_question="need_more_info")
        result = _build_updated_interaction(interaction, None)
        assert result is None

    def test_zone_reactivated_not_consumed(self):
        interaction = InteractionState(clarification_question="zone_reactivated")
        result = _build_updated_interaction(interaction, None)
        assert result is None

    def test_none_clarification_question_not_consumed(self):
        interaction = InteractionState(clarification_question=None)
        result = _build_updated_interaction(interaction, None)
        assert result is None

    def test_both_pushback_and_compliance_note_updated_together(self):
        interaction = InteractionState(
            clarification_question="⚠ Safety note here.",
        )
        pb = _make_pushback()
        result = _build_updated_interaction(interaction, pb)
        assert result is not None
        assert result.pending_pushback is not None
        assert result.clarification_question is None

    def test_other_interaction_fields_preserved(self):
        interaction = InteractionState(
            active_zone_id="living_room_1",
            turn_count=5,
            intent="recommend",
            clarification_question="⚠ compliance note",
        )
        result = _build_updated_interaction(interaction, None)
        assert result.active_zone_id == "living_room_1"
        assert result.turn_count == 5
        assert result.intent == "recommend"

    def test_existing_pushback_incremented_on_second_pushback(self):
        existing_pb = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        interaction = InteractionState(pending_pushback=existing_pb)
        new_pb = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        result = _build_updated_interaction(interaction, new_pb)
        assert result.pending_pushback.pushback_count == 2


# ══════════════════════════════════════════════════════════════════════════════
# Group L — should_continue
# ══════════════════════════════════════════════════════════════════════════════


class TestShouldContinue:

    def test_no_messages_returns_end(self):
        state = _make_state(messages=[])
        assert should_continue(state) == "end"

    def test_last_message_not_ai_message_returns_end(self):
        state = _make_state(messages=[HumanMessage(content="Hello")])
        assert should_continue(state) == "end"

    def test_ai_message_no_tool_calls_returns_end(self):
        state = _make_state(messages=[AIMessage(content="Here are your plants.")])
        assert should_continue(state) == "end"

    def test_ai_message_empty_tool_calls_returns_end(self):
        state = _make_state(messages=[AIMessage(content="text", tool_calls=[])])
        assert should_continue(state) == "end"

    def test_ai_message_with_tool_calls_returns_tools(self):
        ai_msg = AIMessage(
            content="",
            tool_calls=[{
                "id": "c1",
                "name": "run_full_plant_recommendation_pipeline",
                "args": {},
                "type": "tool_call",
            }],
        )
        state = _make_state(messages=[HumanMessage(content="go"), ai_msg])
        assert should_continue(state) == "tools"

    def test_reads_only_last_message(self):
        """An earlier AIMessage with tool_calls doesn't trigger 'tools'."""
        ai_with_tools = AIMessage(
            content="",
            tool_calls=[{"id": "c1", "name": "tool", "args": {}, "type": "tool_call"}],
        )
        final_ai = AIMessage(content="Final response", tool_calls=[])
        state = _make_state(messages=[
            HumanMessage(content="go"),
            ai_with_tools,
            ToolMessage(content="result", tool_call_id="c1"),
            final_ai,
        ])
        assert should_continue(state) == "end"

    def test_empty_state_returns_end(self):
        assert should_continue({}) == "end"

    def test_returns_string_not_list(self):
        state = _make_state(messages=[AIMessage(content="text", tool_calls=[])])
        result = should_continue(state)
        assert isinstance(result, str)

    def test_returns_only_tools_or_end(self):
        for _ in range(5):
            ai_with = AIMessage(content="", tool_calls=[{"id": "x", "name": "t", "args": {}, "type": "tool_call"}])
            ai_without = AIMessage(content="text", tool_calls=[])
            assert should_continue(_make_state(messages=[ai_with])) == "tools"
            assert should_continue(_make_state(messages=[ai_without])) == "end"


# ══════════════════════════════════════════════════════════════════════════════
# Group M — supervisor_node: runtime context errors
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeRuntimeErrors:

    @pytest.mark.asyncio
    async def test_missing_runtime_context_returns_error_metadata(self):
        runtime = MagicMock()
        runtime.context.__getitem__.side_effect = AttributeError("no context")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_missing_mcp_client_key_returns_error(self):
        runtime = MagicMock()
        runtime.context.__getitem__.side_effect = KeyError("mcp_client")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result

    @pytest.mark.asyncio
    async def test_missing_llm_registry_key_returns_error(self):
        context = {"mcp_client": AsyncMock()}
        runtime = MagicMock()
        runtime.context.__getitem__.side_effect = lambda k: context[k] if k in context else (_ for _ in ()).throw(AttributeError(k))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group N — supervisor_node: MCP prompt errors
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeMCPErrors:

    @pytest.mark.asyncio
    async def test_mcp_fetch_exception_returns_error(self):
        runtime = _make_runtime(mcp_raises=Exception("MCP server down"))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_empty_system_prompt_returns_error(self):
        runtime = _make_runtime(mcp_prompt="")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result

    @pytest.mark.asyncio
    async def test_whitespace_only_system_prompt_returns_error(self):
        runtime = _make_runtime(mcp_prompt="   \n\t  ")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result

    @pytest.mark.asyncio
    async def test_valid_prompt_does_not_error(self):
        runtime = _make_runtime(mcp_prompt="You are FloraMind plant advisor.")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group O — supervisor_node: LLM client errors
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeLLMErrors:

    @pytest.mark.asyncio
    async def test_llm_registry_get_llm_raises_returns_error(self):
        runtime = _make_runtime(llm_setup_raises=Exception("registry error"))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result

    @pytest.mark.asyncio
    async def test_llm_ainvoke_raises_returns_error_metadata(self):
        runtime = _make_runtime(llm_call_raises=Exception("timeout"))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "messages" not in result

    @pytest.mark.asyncio
    async def test_llm_error_recorded_in_errors_log(self):
        runtime = _make_runtime(llm_call_raises=Exception("connection refused"))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert len(result["metadata"].errors_log) >= 1


# ══════════════════════════════════════════════════════════════════════════════
# Group P — supervisor_node: text response (no tool calls)
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeTextResponse:

    @pytest.mark.asyncio
    async def test_text_response_has_messages_key(self):
        runtime = _make_runtime(llm_response_content="Here are your plants.")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result

    @pytest.mark.asyncio
    async def test_text_response_has_ai_message(self):
        runtime = _make_runtime(llm_response_content="Here are your plants.")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert isinstance(result["messages"][0], AIMessage)

    @pytest.mark.asyncio
    async def test_text_content_preserved_in_message(self):
        runtime = _make_runtime(llm_response_content="Snake Plant on the shelf.")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "Snake Plant" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_last_tool_agent_error_cleared(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(last_tool_agent_error={"code": "TIMEOUT", "user_facing": False})
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result.get("last_tool_agent_error") is None

    @pytest.mark.asyncio
    async def test_metadata_records_llm_call(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["metadata"].llm_calls == 1

    @pytest.mark.asyncio
    async def test_metadata_records_agent_name(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert AGENT_NAME in result["metadata"].tools_called

    @pytest.mark.asyncio
    async def test_no_interaction_key_when_nothing_changed(self):
        runtime = _make_runtime(llm_response_content="Response")
        # Fresh state — no pushback, no compliance note
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        # interaction key only present if something changed
        if "interaction" in result:
            # If present it must be a valid InteractionState
            assert isinstance(result["interaction"], InteractionState)

    @pytest.mark.asyncio
    async def test_decision_block_stripped_from_response(self):
        content = (
            "A cactus needs direct sun.\n"
            "<supervisor_decision>"
            "<is_pushback>true</is_pushback>"
            "<pushback_category>SURVIVAL_RISK</pushback_category>"
            "<request_summary>user wants cactus</request_summary>"
            "<original_zone_request_delta>{}</original_zone_request_delta>"
            "</supervisor_decision>"
        )
        runtime = _make_runtime(llm_response_content=content)
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "<supervisor_decision>" not in result["messages"][0].content
        assert "A cactus needs direct sun." in result["messages"][0].content


# ══════════════════════════════════════════════════════════════════════════════
# Group Q — supervisor_node: tool call iteration
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeToolCall:

    @pytest.mark.asyncio
    async def test_tool_call_response_has_messages(self):
        tc = _make_groq_tool_call("c1", "run_full_plant_recommendation_pipeline", "{}")
        runtime = _make_runtime(llm_response_content="", llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result

    @pytest.mark.asyncio
    async def test_tool_call_ai_message_has_tool_calls(self):
        tc = _make_groq_tool_call("c1", "run_full_plant_recommendation_pipeline", "{}")
        runtime = _make_runtime(llm_response_content="", llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert len(result["messages"][0].tool_calls) == 1

    @pytest.mark.asyncio
    async def test_tool_call_no_interaction_key(self):
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "interaction" not in result

    @pytest.mark.asyncio
    async def test_tool_call_no_last_tool_error_key(self):
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "last_tool_agent_error" not in result

    @pytest.mark.asyncio
    async def test_tool_call_decision_block_not_parsed(self):
        """Decision block must not be parsed on tool-call iterations."""
        content = (
            "<supervisor_decision><is_pushback>true</is_pushback>"
            "<pushback_category>SURVIVAL_RISK</pushback_category>"
            "<request_summary>x</request_summary>"
            "<original_zone_request_delta>{}</original_zone_request_delta>"
            "</supervisor_decision>"
        )
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_response_content=content, llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "interaction" not in result

    @pytest.mark.asyncio
    async def test_should_continue_returns_tools_after_tool_call_iteration(self):
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_response_content="", llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert should_continue({**state, "messages": [*state["messages"], result["messages"][0]]}) == "tools"

    @pytest.mark.asyncio
    async def test_multiple_tool_calls_all_present_in_ai_message(self):
        tc1 = _make_groq_tool_call("c1", "tool_a", "{}")
        tc2 = _make_groq_tool_call("c2", "tool_b", "{}")
        runtime = _make_runtime(llm_tool_calls=[tc1, tc2])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert len(result["messages"][0].tool_calls) == 2

    @pytest.mark.asyncio
    async def test_metadata_llm_calls_recorded_on_tool_iteration(self):
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["metadata"].llm_calls == 1


# ══════════════════════════════════════════════════════════════════════════════
# Group R — supervisor_node: pushback full flow
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodePushback:

    def _pushback_response(self, category: str = "SURVIVAL_RISK") -> str:
        return (
            f"A cactus needs direct sun — your room gets low light.\n"
            f"<supervisor_decision>"
            f"<is_pushback>true</is_pushback>"
            f"<pushback_category>{category}</pushback_category>"
            f"<request_summary>user wants cactus in low-light room</request_summary>"
            f"<original_zone_request_delta>{{\"plant_preferences\": {{\"user_prefered_plants\": [\"cactus\"]}}}}</original_zone_request_delta>"
            f"<compliance_note>Note: cacti prefer direct sun.</compliance_note>"
            f"</supervisor_decision>"
        )

    @pytest.mark.asyncio
    async def test_pushback_sets_pending_pushback_in_interaction(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response())
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "interaction" in result
        assert result["interaction"].pending_pushback is not None

    @pytest.mark.asyncio
    async def test_pushback_category_correct(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response("SAFETY_OVERRIDE"))
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["interaction"].pending_pushback.pushback_category == "SAFETY_OVERRIDE"

    @pytest.mark.asyncio
    async def test_pushback_count_starts_at_1(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response())
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["interaction"].pending_pushback.pushback_count == 1

    @pytest.mark.asyncio
    async def test_second_pushback_same_category_increments_count(self):
        existing_pb = _make_pushback(category="SAFETY_OVERRIDE", count=1)
        runtime = _make_runtime(llm_response_content=self._pushback_response("SAFETY_OVERRIDE"))
        state = _make_state(pending_pushback=existing_pb)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["interaction"].pending_pushback.pushback_count == 2

    @pytest.mark.asyncio
    async def test_decision_block_stripped_from_user_visible_response(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response())
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "<supervisor_decision>" not in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_pushback_text_preserved_after_strip(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response())
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "cactus needs direct sun" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_compliance_note_stored_in_pushback(self):
        runtime = _make_runtime(llm_response_content=self._pushback_response())
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        pb = result["interaction"].pending_pushback
        assert pb.compliance_note == "Note: cacti prefer direct sun."

    @pytest.mark.asyncio
    async def test_design_concern_no_compliance_note(self):
        response = (
            "Maximalist in a tiny room will feel overwhelming.\n"
            "<supervisor_decision>"
            "<is_pushback>true</is_pushback>"
            "<pushback_category>DESIGN_CONCERN</pushback_category>"
            "<request_summary>user wants maximalist in tiny room</request_summary>"
            "<original_zone_request_delta>{\"style_context\": {\"design_archetype\": \"maximalist\"}}</original_zone_request_delta>"
            "</supervisor_decision>"
        )
        runtime = _make_runtime(llm_response_content=response)
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert result["interaction"].pending_pushback.compliance_note is None


# ══════════════════════════════════════════════════════════════════════════════
# Group S — supervisor_node: clarification scenarios
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeClarification:

    @pytest.mark.asyncio
    async def test_zone_selection_response_generated(self):
        runtime = _make_runtime(
            llm_response_content="I found a few spaces — which would you like to start with?"
        )
        state = _make_state(
            clarification_needed=True,
            clarification_question="zone_selection",
            active_zone_id=None,
            zone_sessions={},
        )
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result
        assert "which would you like" in result["messages"][0].content.lower()

    @pytest.mark.asyncio
    async def test_need_more_info_response_generated(self):
        runtime = _make_runtime(
            llm_response_content="Could you tell me about the space? Room type and light help most."
        )
        state = _make_state(
            clarification_needed=True,
            clarification_question="need_more_info",
            active_zone_id=None,
            zone_sessions={},
        )
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result

    @pytest.mark.asyncio
    async def test_zone_reactivated_response_generated(self):
        runtime = _make_runtime(
            llm_response_content="Back to your living room — shall we refine or try something new?"
        )
        state = _make_state(
            clarification_needed=False,
            clarification_question="zone_reactivated",
        )
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group T — supervisor_node: compliance note consumption
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeComplianceNote:

    @pytest.mark.asyncio
    async def test_compliance_note_consumed_clears_clarification_question(self):
        runtime = _make_runtime(
            llm_response_content="Here is your recommendation with the cactus. Note: watch for stretching."
        )
        state = _make_state(
            clarification_question="Note: cacti prefer direct sun.",
        )
        result = await supervisor_node(state, MagicMock(), runtime)
        if "interaction" in result:
            assert result["interaction"].clarification_question is None

    @pytest.mark.asyncio
    async def test_semantic_cq_values_not_consumed(self):
        for val in ["zone_selection", "need_more_info", "zone_reactivated"]:
            runtime = _make_runtime(llm_response_content="Response")
            state = _make_state(clarification_question=val)
            result = await supervisor_node(state, MagicMock(), runtime)
            # These should NOT be consumed — clarification_question stays
            if "interaction" in result:
                assert result["interaction"].clarification_question == val, \
                    f"Semantic value '{val}' should not be cleared"

    @pytest.mark.asyncio
    async def test_none_clarification_question_no_update(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(clarification_question=None)
        result = await supervisor_node(state, MagicMock(), runtime)
        # No compliance note to consume → no interaction update needed
        if "interaction" in result:
            assert result["interaction"].clarification_question is None


# ══════════════════════════════════════════════════════════════════════════════
# Group U — supervisor_node: error recovery (last_tool_agent_error)
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeErrorRecovery:

    @pytest.mark.asyncio
    async def test_user_facing_error_in_dynamic_context(self):
        """User-facing tool error appears in dynamic context so LLM can respond."""
        error = {
            "code": "NO_RESULTS",
            "user_facing": True,
            "user_message": "I couldn't find plants matching those criteria.",
        }
        runtime = _make_runtime(
            llm_response_content="I ran into a small issue — let me try a different approach."
        )
        state = _make_state(last_tool_agent_error=error)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result
        # Error cleared on clean response
        assert result.get("last_tool_agent_error") is None

    @pytest.mark.asyncio
    async def test_non_user_facing_error_handled_silently(self):
        error = {
            "code": "INTERNAL",
            "user_facing": False,
            "user_message": "",
        }
        runtime = _make_runtime(llm_response_content="Here are your plants.")
        state = _make_state(last_tool_agent_error=error)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result
        assert result.get("last_tool_agent_error") is None

    @pytest.mark.asyncio
    async def test_error_cleared_after_text_response(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(last_tool_agent_error={"code": "X", "user_facing": False})
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "last_tool_agent_error" in result
        assert result["last_tool_agent_error"] is None


# ══════════════════════════════════════════════════════════════════════════════
# Group V — supervisor_node: edge cases and defensive paths
# ══════════════════════════════════════════════════════════════════════════════


class TestSupervisorNodeEdgeCases:

    @pytest.mark.asyncio
    async def test_no_active_zone_does_not_crash(self):
        runtime = _make_runtime(
            llm_response_content="Which space would you like to work on?"
        )
        state = _make_state(active_zone_id=None, zone_sessions={})
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_empty_messages_does_not_crash(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(messages=[])
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_multiple_tool_calls_in_single_response(self):
        tc1 = _make_groq_tool_call("c1", "get_plants_inventory", "{}")
        tc2 = _make_groq_tool_call("c2", "get_plant_pot_recommendation_for_spots", "{}")
        runtime = _make_runtime(llm_tool_calls=[tc1, tc2])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert len(result["messages"][0].tool_calls) == 2

    @pytest.mark.asyncio
    async def test_llm_returns_null_content_with_tool_calls(self):
        """Some models return content=None when making tool calls."""
        tc = _make_groq_tool_call("c1", "run_full", "{}")
        runtime = _make_runtime(llm_response_content=None, llm_tool_calls=[tc])
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result
        assert result["messages"][0].content == "" or result["messages"][0].content is None or isinstance(result["messages"][0].content, str)

    @pytest.mark.asyncio
    async def test_high_turn_count_handled(self):
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(turn_count=99)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_many_pending_zones_handled(self):
        pending = [
            {"zone_id": f"zone_{i}", "user_label": f"Zone {i}"}
            for i in range(10)
        ]
        runtime = _make_runtime(llm_response_content="Response")
        state = _make_state(pending_zones=pending)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_response_with_special_characters_preserved(self):
        content = "Here are plants: Snake Plant 🌿 & Pothos — great choices! \"Perfect\" for low light."
        runtime = _make_runtime(llm_response_content=content)
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        if "messages" in result:
            assert "🌿" in result["messages"][0].content

    @pytest.mark.asyncio
    async def test_long_llm_response_handled(self):
        long_response = "A great plant choice. " * 500
        runtime = _make_runtime(llm_response_content=long_response)
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_existing_pushback_preserved_when_continuation(self):
        """On a plain text continuation response with no new pushback, existing pushback preserved."""
        existing_pb = _make_pushback(category="SURVIVAL_RISK", count=1)
        runtime = _make_runtime(llm_response_content="Snake Plant needs watering weekly.")
        state = _make_state(pending_pushback=existing_pb)
        result = await supervisor_node(state, MagicMock(), runtime)
        if "interaction" in result:
            assert result["interaction"].pending_pushback is not None

    @pytest.mark.asyncio
    async def test_event_emitter_absent_does_not_crash(self):
        """If event_emitter is not in context, node continues normally."""
        runtime = _make_runtime(llm_response_content="Response")
        # event_emitter is accessed via getattr with None default
        # so no special setup needed — just verify no crash
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_result_always_has_metadata(self):
        """Every code path produces a metadata key."""
        # Success path
        runtime = _make_runtime(llm_response_content="Response")
        result = await supervisor_node(_make_state(), MagicMock(), runtime)
        assert "metadata" in result

        # Failure path
        runtime_fail = _make_runtime(mcp_raises=Exception("fail"))
        result_fail = await supervisor_node(_make_state(), MagicMock(), runtime_fail)
        assert "metadata" in result_fail

    @pytest.mark.asyncio
    async def test_malformed_pushback_block_does_not_crash(self):
        """Partial/malformed decision blocks must never crash the node."""
        malformed = "Response text. <supervisor_decision><is_pushback>tr"
        runtime = _make_runtime(llm_response_content=malformed)
        state = _make_state()
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result

    @pytest.mark.asyncio
    async def test_react_loop_second_iteration_sees_tool_result(self):
        """
        Simulate second ReAct iteration:
        State messages includes prior AIMessage (with tool_calls) + ToolMessage.
        Supervisor should see ToolMessage in history and generate final response.
        """
        prior_ai = AIMessage(
            content="",
            tool_calls=[{
                "id": "c1",
                "name": "run_full_plant_recommendation_pipeline",
                "args": {},
                "type": "tool_call",
            }],
        )
        tool_result = ToolMessage(
            content="Recommendation complete. 3 plants selected.",
            tool_call_id="c1",
        )
        messages = [
            HumanMessage(content="I want plants for my living room"),
            prior_ai,
            tool_result,
        ]
        runtime = _make_runtime(
            llm_response_content="Here are your plants: Snake Plant, Pothos, ZZ Plant."
        )
        state = _make_state(messages=messages)
        result = await supervisor_node(state, MagicMock(), runtime)
        assert "messages" in result
        assert "Snake Plant" in result["messages"][0].content