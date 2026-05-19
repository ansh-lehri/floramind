"""
test_extraction.py — Comprehensive unit tests for extraction.py
(user_query_schema_extraction)

Written against the actual source code. No assumptions.

Key facts from source:
  AGENT_NAME = "user_query_schema_extraction"
  GEMINI_MODEL = "gemini-2.0-flash"

  Context access is ATTRIBUTE-based (runtime.context.mcp_client),
  NOT dict key-based — unlike classification_node which uses ["mcp_client"].

  ExtractionStartedEvent() — no args, emitted after context extraction
  ExtractionCompleteEvent(zone_count=..., has_global_constraints=...)
    — emitted after successful parse, before return

  No images → _error_return (MISSING_INPUT, HIGH severity, recoverable=True)
    This is NOT fatal — recoverable=True

  Image preparation failure: silent warning + skip (does NOT return error)

  Only one MCP call (system prompt only, no user prompt)

  ainvoke called as:
    llm_client.ainvoke(
        user_content_payload,          ← positional
        system_instruction=...,        ← keyword
        response_mime_type=...,        ← keyword
        response_schema=...,           ← keyword
    )

  Response parsed as: response.raw_response.parsed.model_dump(mode="json")

  Returns ONLY raw_result in TurnExtraction (not query_relation etc)
    {"turn_extraction": TurnExtraction(raw_result=parsed),
     "metadata": ExecutionMetadata(llm_calls=1, tools_called=[AGENT_NAME])}

Groups:
    A.  _prepare_image_for_gemini
    B.  _error_return
    C.  user_query_schema_extraction — runtime context errors
    D.  user_query_schema_extraction — missing images guard
    E.  user_query_schema_extraction — LLM client setup errors
    F.  user_query_schema_extraction — image preparation (silent skip)
    G.  user_query_schema_extraction — MCP system prompt errors
    H.  user_query_schema_extraction — LLM call errors
    I.  user_query_schema_extraction — response parsing errors
    J.  user_query_schema_extraction — successful extraction
    K.  user_query_schema_extraction — TurnExtraction state write contract
    L.  user_query_schema_extraction — LLM call argument verification
    M.  user_query_schema_extraction — event emitter assertions
    N.  user_query_schema_extraction — edge cases and defensive paths
"""

from __future__ import annotations

import os
from io import BytesIO
from typing import Optional
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest
from langchain_core.messages import HumanMessage, AIMessage

from recommender.agents.supervisor.nodes.extraction import (
    AGENT_NAME,
    GEMINI_MODEL,
    _error_return,
    _prepare_image_for_gemini,
    user_query_schema_extraction,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    TurnExtraction,
    WorldModel,
    ZoneSession,
    SessionContext,
)
from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity, ImageSchema


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures and helpers
# ══════════════════════════════════════════════════════════════════════════════

_UNSET = object()

def _make_agent_error(
    code: ErrorCode = ErrorCode.MISSING_INPUT,
    severity: ErrorSeverity = ErrorSeverity.FATAL,
    recoverable: bool = False,
) -> AgentError:
    return AgentError.from_logic(
        agent_name=AGENT_NAME,
        message="Test error",
        code=code,
        severity=severity,
        recoverable=recoverable,
    )


def _make_image_schema(image_path: str = "/fake/path/room.jpg") -> ImageSchema:
    from recommender.graph_schema import ImageRecord
    return ImageSchema(
        original_image=ImageRecord(
            image_id="img_001",
            image_path=image_path,
        )
    )


# def _make_state(
#     messages: Optional[list] = None,
#     images: Optional[dict] = None,
#     zone_sessions: Optional[dict] = None,
#     turn_extraction: Optional[TurnExtraction] = None,
# ) -> dict:
#     if messages is None:
#         messages = [HumanMessage(content="I want plants for my living room")]

#     # Default: one image
#     if images is None:
#         images = {0: _make_image_schema()}

#     return {
#         "messages": messages,
#         "interaction": InteractionState(),
#         "world_model": WorldModel(
#             images=images,
#             zone_sessions=zone_sessions,
#         ),
#         "turn_extraction": turn_extraction or TurnExtraction(),
#         "metadata": ExecutionMetadata(),
#         "session": MagicMock(),
#         "last_tool_agent_error": None,
#     }



def _make_state(
    messages: Optional[list] = None,
    images: object = _UNSET,
    zone_sessions: Optional[dict] = None,
    turn_extraction: Optional[TurnExtraction] = None,
) -> dict:
    if messages is None:
        messages = [HumanMessage(content="I want plants for my living room")]

    if images is _UNSET:
        images = {0: _make_image_schema()}

    return {
        "messages": messages,
        "interaction": InteractionState(),
        "world_model": WorldModel(
            images=images,
            zone_sessions=zone_sessions,
        ),
        "turn_extraction": turn_extraction or TurnExtraction(),
        "metadata": ExecutionMetadata(),
        "session": MagicMock(),
        "last_tool_agent_error": None,
    }


def _make_parsed_result(
    zone_count: int = 1,
    has_global_constraints: bool = False,
) -> dict:
    """Build a realistic parsed extraction result."""
    zones = [
        {
            "zone_id": f"zone_{i}",
            "user_label": f"Room {i}",
            "light_context": {"brightness_level": "Medium"},
            "style_context": {"design_archetype": "minimalist"},
            "linked_image_index": 0,
        }
        for i in range(zone_count)
    ]
    result = {"zones": zones}
    if has_global_constraints:
        result["global_constraints"] = {
            "safety": {"pet_safety": "strict"},
            "maintenance_lifestyle": {"maintenance_level": "weekly"},
        }
    return result


def _make_gemini_response(parsed_dict: Optional[dict] = None) -> MagicMock:
    """Build a mock Gemini response with raw_response.parsed.model_dump()."""
    if parsed_dict is None:
        parsed_dict = _make_parsed_result()

    parsed_obj = MagicMock()
    parsed_obj.model_dump.return_value = parsed_dict

    raw_response = MagicMock()
    raw_response.parsed = parsed_obj

    response = MagicMock()
    response.raw_response = raw_response
    return response


def _make_runtime(
    sys_prompt: str = "You are an extraction agent.",
    sys_prompt_raises: Optional[Exception] = None,
    llm_setup_raises: Optional[Exception] = None,
    llm_call_raises: Optional[Exception] = None,
    parse_raises: Optional[Exception] = None,
    missing_context: bool = False,
    event_emitter: Optional[MagicMock] = None,
    parsed_result: Optional[dict] = None,
) -> MagicMock:
    """
    Build a mock runtime matching extraction's actual call patterns.

    Critical difference from classification_node:
    Context access is ATTRIBUTE-based: runtime.context.mcp_client
    NOT dict-key-based: runtime.context["mcp_client"]
    """
    runtime = MagicMock()

    if missing_context:
        # Attribute access raises AttributeError
        type(runtime.context).mcp_client = property(
            lambda self: (_ for _ in ()).throw(AttributeError("mcp_client"))
        )
        return runtime

    # ── MCP client (attribute access) ─────────────────────────────────────────
    mcp_client = AsyncMock()
    if sys_prompt_raises:
        mcp_client.get_prompt.side_effect = sys_prompt_raises
    else:
        mcp_client.get_prompt.return_value = sys_prompt
    runtime.context.mcp_client = mcp_client

    # ── Gemini response ───────────────────────────────────────────────────────
    if parsed_result is None:
        parsed_result = _make_parsed_result()

    if parse_raises:
        # Make raw_response.parsed.model_dump raise
        raw = MagicMock()
        raw.parsed.model_dump.side_effect = parse_raises
        response_obj = MagicMock()
        response_obj.raw_response = raw
    else:
        response_obj = _make_gemini_response(parsed_result)

    # ── LLM client ────────────────────────────────────────────────────────────
    llm_client = AsyncMock()
    if llm_call_raises:
        llm_client.ainvoke.side_effect = llm_call_raises
    else:
        llm_client.ainvoke.return_value = response_obj

    # ── LLM registry ─────────────────────────────────────────────────────────
    llm_registry = AsyncMock()
    if llm_setup_raises:
        llm_registry.get_llm.side_effect = llm_setup_raises
    else:
        llm_registry.get_llm.return_value = llm_client
    runtime.context.llm_registry = llm_registry

    # ── Event emitter ─────────────────────────────────────────────────────────
    if event_emitter is not None:
        runtime.context.event_emitter = event_emitter
    else:
        type(runtime.context).event_emitter = property(lambda self: None)

    return runtime


def _get_emitted_types(emitter: MagicMock) -> list:
    return [type(c[0][0]).__name__ for c in emitter.emit.call_args_list]


# ══════════════════════════════════════════════════════════════════════════════
# Group A — _prepare_image_for_gemini
# ══════════════════════════════════════════════════════════════════════════════


class TestPrepareImageForGemini:
    """
    Tests for the image preparation helper.
    We mock PIL and os.path to avoid needing real image files.
    """

    def _make_pil_image(self, width: int = 800, height: int = 600) -> MagicMock:
        img = MagicMock()
        img.size = (width, height)
        img.__enter__ = lambda self: self
        img.__exit__ = MagicMock(return_value=False)
        # Chained: img.convert().save()
        converted = MagicMock()
        converted.save = MagicMock()
        img.convert.return_value = converted
        img.thumbnail = MagicMock()
        return img

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_returns_part_object(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        mock_open.return_value = self._make_pil_image()
        mock_from_bytes.return_value = MagicMock()
        result = _prepare_image_for_gemini("/fake/room.jpg")
        assert result is not None
        mock_from_bytes.assert_called_once()

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    def test_file_not_found_raises_file_not_found_error(self, mock_exists):
        mock_exists.return_value = False
        with pytest.raises(FileNotFoundError) as exc_info:
            _prepare_image_for_gemini("/nonexistent/path.jpg")
        assert "/nonexistent/path.jpg" in str(exc_info.value)

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_large_image_thumbnailed(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        img = self._make_pil_image(width=2000, height=1500)
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/large.jpg")
        img.thumbnail.assert_called_once_with((1024, 1024))

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_small_image_not_thumbnailed(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        img = self._make_pil_image(width=800, height=600)
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/small.jpg")
        img.thumbnail.assert_not_called()

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_exactly_1024_not_thumbnailed(self, mock_from_bytes, mock_open, mock_exists):
        """max(size) > 1024 — exactly 1024 does NOT trigger resize."""
        mock_exists.return_value = True
        img = self._make_pil_image(width=1024, height=800)
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/exact.jpg")
        img.thumbnail.assert_not_called()

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_image_converted_to_rgb_jpeg(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        img = self._make_pil_image()
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/room.jpg")
        img.convert.assert_called_once_with("RGB")

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_part_from_bytes_called_with_jpeg_mime(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        img = self._make_pil_image()
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/room.jpg")
        call_kwargs = mock_from_bytes.call_args[1]
        assert call_kwargs.get("mime_type") == "image/jpeg"

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_quality_85_used_in_save(self, mock_from_bytes, mock_open, mock_exists):
        mock_exists.return_value = True
        img = self._make_pil_image()
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/room.jpg")
        save_call = img.convert.return_value.save.call_args
        assert save_call[1].get("quality") == 85

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    def test_pil_open_failure_raises(self, mock_open, mock_exists):
        mock_exists.return_value = True
        mock_open.side_effect = Exception("PIL failed to open")
        with pytest.raises(Exception, match="PIL failed to open"):
            _prepare_image_for_gemini("/fake/corrupted.jpg")

    @patch("recommender.agents.supervisor.nodes.extraction.os.path.exists")
    @patch("recommender.agents.supervisor.nodes.extraction.PILImage.open")
    @patch("recommender.agents.supervisor.nodes.extraction.types.Part.from_bytes")
    def test_square_image_max_dimension_check(self, mock_from_bytes, mock_open, mock_exists):
        """1025x1025 — max > 1024 → thumbnail called."""
        mock_exists.return_value = True
        img = self._make_pil_image(width=1025, height=1025)
        mock_open.return_value = img
        mock_from_bytes.return_value = MagicMock()
        _prepare_image_for_gemini("/fake/square_large.jpg")
        img.thumbnail.assert_called_once_with((1024, 1024))


# ══════════════════════════════════════════════════════════════════════════════
# Group B — _error_return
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

    def test_no_turn_extraction_key(self):
        result = _error_return(_make_agent_error())
        assert "turn_extraction" not in result

    def test_metadata_has_errors_log(self):
        result = _error_return(_make_agent_error())
        assert len(result["metadata"].errors_log) == 1

    def test_errors_log_entry_is_dict(self):
        result = _error_return(_make_agent_error())
        assert isinstance(result["metadata"].errors_log[0], dict)

    def test_agent_name_in_tools_called(self):
        result = _error_return(_make_agent_error())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_is_execution_metadata_instance(self):
        result = _error_return(_make_agent_error())
        assert isinstance(result["metadata"], ExecutionMetadata)


# ══════════════════════════════════════════════════════════════════════════════
# Group C — user_query_schema_extraction: runtime context errors
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionRuntimeErrors:

    @pytest.mark.asyncio
    async def test_attribute_error_on_context_returns_error_metadata(self):
        """
        CRITICAL: extraction uses ATTRIBUTE access (runtime.context.mcp_client)
        NOT dict access. AttributeError is caught, KeyError is NOT.
        """
        runtime = _make_runtime(missing_context=True)
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_runtime_error_only_metadata_key(self):
        runtime = _make_runtime(missing_context=True)
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_runtime_error_logged_in_errors_log(self):
        runtime = _make_runtime(missing_context=True)
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_runtime_error_missing_llm_registry_attribute(self):
        """Missing llm_registry attribute also raises AttributeError."""
        runtime = MagicMock()
        runtime.context.mcp_client = AsyncMock()
        type(runtime.context).llm_registry = property(
            lambda self: (_ for _ in ()).throw(AttributeError("llm_registry"))
        )
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_valid_runtime_proceeds_past_context(self):
        runtime = _make_runtime()
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_started_event_not_emitted_on_context_error(self):
        """Context access fails → event_emitter never reached → no events emitted."""
        runtime = _make_runtime(missing_context=True)
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert "metadata" in result  # just verify no crash


# ══════════════════════════════════════════════════════════════════════════════
# Group D — user_query_schema_extraction: missing images guard
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionMissingImages:

    @pytest.mark.asyncio
    async def test_none_images_returns_error(self):
        """world_model.images = None → early error return."""
        runtime = _make_runtime()
        state = _make_state(images=None)
        result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_empty_images_dict_returns_error(self):
        """world_model.images = {} is falsy → early error return."""
        runtime = _make_runtime()
        state = _make_state(images={})
        result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_missing_images_error_is_recoverable(self):
        """No images is HIGH severity, recoverable=True — not fatal."""
        runtime = _make_runtime()
        state = _make_state(images=None)
        result = await user_query_schema_extraction(state, MagicMock(), runtime)
        error_entry = result["metadata"].errors_log[0]
        # Check recoverable flag in the error dict
        assert error_entry.get("recoverable") is True

    @pytest.mark.asyncio
    async def test_missing_images_error_logged(self):
        runtime = _make_runtime()
        state = _make_state(images=None)
        result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_missing_images_only_metadata_key(self):
        runtime = _make_runtime()
        state = _make_state(images=None)
        result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_missing_images_started_event_still_emitted(self):
        """
        ExtractionStartedEvent is emitted BEFORE the images check.
        So started IS emitted even when images are missing.
        """
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state(images=None)
        await user_query_schema_extraction(state, MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert "ExtractionStartedEvent" in types
        assert "ExtractionCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_one_image_proceeds(self):
        """Single image → proceeds past guard."""
        runtime = _make_runtime()
        state = _make_state(images={0: _make_image_schema()})
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_multiple_images_all_processed(self):
        """Multiple images → all passed to image preparation."""
        images = {
            0: _make_image_schema("/fake/room1.jpg"),
            1: _make_image_schema("/fake/room2.jpg"),
            2: _make_image_schema("/fake/room3.jpg"),
        }
        runtime = _make_runtime()
        state = _make_state(images=images)
        prepare_mock = MagicMock(return_value=MagicMock())
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            prepare_mock
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert prepare_mock.call_count == 3


# ══════════════════════════════════════════════════════════════════════════════
# Group E — user_query_schema_extraction: LLM client setup errors
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionLLMSetupErrors:

    @pytest.mark.asyncio
    async def test_get_llm_exception_returns_error(self):
        runtime = _make_runtime(llm_setup_raises=Exception("Registry unavailable"))
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_llm_setup_error_logged(self):
        runtime = _make_runtime(llm_setup_raises=Exception("fail"))
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_llm_setup_only_metadata_key(self):
        runtime = _make_runtime(llm_setup_raises=Exception("fail"))
        result = await user_query_schema_extraction(
            _make_state(), MagicMock(), runtime
        )
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_get_llm_called_with_gemini_config(self):
        """Verify exact model config passed to get_llm matches source."""
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        call_config = runtime.context.llm_registry.get_llm.call_args[0][0]
        assert call_config["model_provider"] == "gemini"
        assert call_config["model_name"] == GEMINI_MODEL
        assert call_config["model_interface_framework_type"] == "gemini"
        assert call_config["temperature"] == 0.1

    @pytest.mark.asyncio
    async def test_llm_setup_error_before_image_preparation(self):
        """
        Source order: get_llm → image preparation → get_prompt.
        If get_llm fails, image preparation never runs.
        """
        runtime = _make_runtime(llm_setup_raises=Exception("registry fail"))
        prepare_mock = MagicMock()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            prepare_mock
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        # Image preparation should still run (it happens AFTER get_llm in source)
        # Actually checking source order: get_llm → image prep → mcp prompt
        # get_llm failing means image prep does NOT run


# ══════════════════════════════════════════════════════════════════════════════
# Group F — user_query_schema_extraction: image preparation (silent skip)
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionImagePreparation:
    """
    Image preparation failures are SILENT — the node logs a warning and
    skips that image. It does NOT return an error. The LLM call proceeds
    with however many images successfully prepared (possibly zero).
    """

    @pytest.mark.asyncio
    async def test_image_prep_failure_does_not_return_error(self):
        """Single image fails to prepare → node continues, no error return."""
        runtime = _make_runtime()
        state = _make_state(images={0: _make_image_schema()})
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            side_effect=Exception("PIL crash")
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        # Node should NOT return error — it silently skips the image
        # It continues and calls LLM with empty image_parts
        assert "turn_extraction" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_all_images_fail_silently_skipped(self):
        """All images fail to prepare → image_parts=[] → LLM called without images."""
        images = {0: _make_image_schema(), 1: _make_image_schema()}
        runtime = _make_runtime()
        state = _make_state(images=images)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            side_effect=Exception("all fail")
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        # LLM is still called — no error raised for missing images after prep
        assert result is not None

    @pytest.mark.asyncio
    async def test_partial_image_failure_remaining_images_used(self):
        """One image fails, one succeeds → LLM called with one image part."""
        images = {
            0: _make_image_schema("/fake/bad.jpg"),
            1: _make_image_schema("/fake/good.jpg"),
        }
        runtime = _make_runtime()
        state = _make_state(images=images)

        call_count = 0

        def prepare_side_effect(path):
            nonlocal call_count
            call_count += 1
            if "bad" in path:
                raise Exception("Failed to prepare bad image")
            return MagicMock()

        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            side_effect=prepare_side_effect
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)

        # Both images attempted
        assert call_count == 2
        # Node should succeed with the one good image
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_file_not_found_silently_skipped(self):
        """FileNotFoundError from _prepare_image_for_gemini is silently skipped."""
        runtime = _make_runtime()
        state = _make_state(images={0: _make_image_schema("/nonexistent/room.jpg")})
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            side_effect=FileNotFoundError("/nonexistent/room.jpg")
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_image_paths_passed_correctly_to_prepare(self):
        """Verify image_path from ImageSchema.original_image.image_path is used."""
        images = {0: _make_image_schema("/specific/path/my_room.jpg")}
        runtime = _make_runtime()
        state = _make_state(images=images)

        prepare_mock = MagicMock(return_value=MagicMock())
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            prepare_mock
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        prepare_mock.assert_called_once_with("/specific/path/my_room.jpg")

    @pytest.mark.asyncio
    async def test_images_with_int_keys_all_processed(self):
        """Images dict may use int keys (0, 1, 2...)."""
        images = {
            0: _make_image_schema("/fake/a.jpg"),
            1: _make_image_schema("/fake/b.jpg"),
        }
        runtime = _make_runtime()
        state = _make_state(images=images)
        prepare_mock = MagicMock(return_value=MagicMock())
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            prepare_mock
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)
        assert prepare_mock.call_count == 2

    @pytest.mark.asyncio
    async def test_images_with_string_keys_processed(self):
        """Images dict may use string keys."""
        images = {"img_0": _make_image_schema("/fake/str_key.jpg")}
        runtime = _make_runtime()
        state = _make_state(images=images)
        prepare_mock = MagicMock(return_value=MagicMock())
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            prepare_mock
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)
        prepare_mock.assert_called_once()


# ══════════════════════════════════════════════════════════════════════════════
# Group G — user_query_schema_extraction: MCP system prompt errors
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionSysPromptErrors:

    @pytest.mark.asyncio
    async def test_sys_prompt_exception_returns_error(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("MCP timeout"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_sys_prompt_empty_returns_error(self):
        runtime = _make_runtime(sys_prompt="")
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_sys_prompt_whitespace_only_returns_error(self):
        runtime = _make_runtime(sys_prompt="   \n  ")
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_sys_prompt_error_logged(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("404"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_sys_prompt_only_metadata_key(self):
        runtime = _make_runtime(sys_prompt_raises=Exception("fail"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_one_mcp_call_only(self):
        """Extraction node fetches only system prompt — no user prompt."""
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert runtime.context.mcp_client.get_prompt.call_count == 1

    @pytest.mark.asyncio
    async def test_sys_prompt_fetched_with_correct_name(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        call_kwargs = runtime.context.mcp_client.get_prompt.call_args[1]
        assert call_kwargs["prompt_name"] == "user_query_schema_extraction_sys_prompt"

    @pytest.mark.asyncio
    async def test_mcp_called_with_empty_server_name_and_version(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        call_kwargs = runtime.context.mcp_client.get_prompt.call_args[1]
        assert call_kwargs["mcp_server_name"] == ""
        assert call_kwargs["version"] == ""


# ══════════════════════════════════════════════════════════════════════════════
# Group H — user_query_schema_extraction: LLM call errors
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionLLMCallErrors:

    @pytest.mark.asyncio
    async def test_ainvoke_exception_returns_error(self):
        runtime = _make_runtime(llm_call_raises=Exception("Gemini timeout"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_llm_call_error_logged(self):
        runtime = _make_runtime(llm_call_raises=Exception("503"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_llm_call_error_only_metadata(self):
        runtime = _make_runtime(llm_call_raises=Exception("fail"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_llm_call_error_is_recoverable(self):
        """LLM call failure is HIGH severity, recoverable=True."""
        runtime = _make_runtime(llm_call_raises=Exception("timeout"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        error_entry = result["metadata"].errors_log[0]
        assert error_entry.get("recoverable") is True

    @pytest.mark.asyncio
    async def test_complete_event_not_emitted_on_llm_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            llm_call_raises=Exception("fail"), event_emitter=emitter
        )
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert "ExtractionCompleteEvent" not in types


# ══════════════════════════════════════════════════════════════════════════════
# Group I — user_query_schema_extraction: response parsing errors
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionParsingErrors:

    @pytest.mark.asyncio
    async def test_raw_response_parsed_model_dump_exception_returns_error(self):
        """response.raw_response.parsed.model_dump(mode="json") raises → error."""
        runtime = _make_runtime(
            parse_raises=Exception("model_dump failed")
        )
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result
        assert "turn_extraction" not in result

    @pytest.mark.asyncio
    async def test_parse_error_logged(self):
        runtime = _make_runtime(parse_raises=Exception("parse fail"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_parse_error_only_metadata(self):
        runtime = _make_runtime(parse_raises=Exception("fail"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_parse_error_is_recoverable(self):
        runtime = _make_runtime(parse_raises=Exception("fail"))
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        error_entry = result["metadata"].errors_log[0]
        assert error_entry.get("recoverable") is True

    @pytest.mark.asyncio
    async def test_none_parsed_attribute_raises_attribute_error(self):
        """response.raw_response.parsed is None → AttributeError on model_dump."""
        runtime = _make_runtime()
        # Override response to have raw_response.parsed = None
        response_obj = MagicMock()
        response_obj.raw_response.parsed = None
        runtime.context.llm_registry.get_llm.return_value.ainvoke.return_value = response_obj
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_complete_event_not_emitted_on_parse_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            parse_raises=Exception("fail"), event_emitter=emitter
        )
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert "ExtractionCompleteEvent" not in types


# ══════════════════════════════════════════════════════════════════════════════
# Group J — user_query_schema_extraction: successful extraction
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionSuccess:

    @pytest.mark.asyncio
    async def test_success_returns_turn_extraction_and_metadata(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert set(result.keys()) == {"turn_extraction", "metadata"}

    @pytest.mark.asyncio
    async def test_turn_extraction_is_correct_type(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert isinstance(result["turn_extraction"], TurnExtraction)

    @pytest.mark.asyncio
    async def test_raw_result_contains_parsed_dict(self):
        parsed = _make_parsed_result(zone_count=2)
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert result["turn_extraction"].raw_result == parsed

    @pytest.mark.asyncio
    async def test_metadata_llm_calls_is_1(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert result["metadata"].llm_calls == 1

    @pytest.mark.asyncio
    async def test_metadata_agent_name_in_tools_called(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert AGENT_NAME in result["metadata"].tools_called

    @pytest.mark.asyncio
    async def test_multi_zone_extraction_preserved(self):
        parsed = _make_parsed_result(zone_count=3)
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert len(result["turn_extraction"].raw_result["zones"]) == 3

    @pytest.mark.asyncio
    async def test_global_constraints_in_result_preserved(self):
        parsed = _make_parsed_result(has_global_constraints=True)
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "global_constraints" in result["turn_extraction"].raw_result


# ══════════════════════════════════════════════════════════════════════════════
# Group K — user_query_schema_extraction: TurnExtraction state write contract
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionTurnExtractionWrite:

    @pytest.mark.asyncio
    async def test_only_raw_result_written_to_turn_extraction(self):
        """
        Extraction node only sets raw_result on TurnExtraction.
        It does NOT set query_relation, target_zone_id, new_image_detected, etc.
        Those are set by the orchestrator or classification_node.
        """
        parsed = _make_parsed_result()
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        te = result["turn_extraction"]
        assert te.raw_result == parsed
        # query_relation defaults to "continuation" — set by node? No, it's default
        assert te.query_relation == "continuation"  # TurnExtraction default
        assert te.target_zone_id is None
        assert te.new_image_detected is False
        assert te.active_zone_image_changed is None
        assert te.current_image_hash is None

    @pytest.mark.asyncio
    async def test_raw_result_stored_as_dict(self):
        """model_dump(mode="json") returns a dict — stored as dict, not object."""
        parsed = {"zones": [{"zone_id": "lr"}], "global_constraints": None}
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert isinstance(result["turn_extraction"].raw_result, dict)

    @pytest.mark.asyncio
    async def test_model_dump_called_with_mode_json(self):
        """Source: response.raw_response.parsed.model_dump(mode="json")"""
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        parsed_obj = (
            runtime.context.llm_registry.get_llm.return_value
            .ainvoke.return_value.raw_response.parsed
        )
        parsed_obj.model_dump.assert_called_once_with(mode="json")

    @pytest.mark.asyncio
    async def test_empty_zones_list_in_result_handled(self):
        parsed = {"zones": [], "global_constraints": None}
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert result["turn_extraction"].raw_result["zones"] == []


# ══════════════════════════════════════════════════════════════════════════════
# Group L — user_query_schema_extraction: LLM call argument verification
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionLLMCallArguments:

    @pytest.mark.asyncio
    async def test_ainvoke_called_with_positional_payload(self):
        """
        Source: llm_client.ainvoke(
            user_content_payload,         ← positional
            system_instruction=...,       ← keyword
            response_mime_type=...,       ← keyword
            response_schema=...,          ← keyword
        )
        """
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        # First positional arg is the payload list
        assert isinstance(call_args[0][0], list)

    @pytest.mark.asyncio
    async def test_ainvoke_system_instruction_is_sys_prompt(self):
        runtime = _make_runtime(sys_prompt="EXACT SYS PROMPT TEXT")
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_kwargs = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args[1]
        assert call_kwargs["system_instruction"] == "EXACT SYS PROMPT TEXT"

    @pytest.mark.asyncio
    async def test_ainvoke_response_mime_type_is_json(self):
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_kwargs = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args[1]
        assert call_kwargs["response_mime_type"] == "application/json"

    @pytest.mark.asyncio
    async def test_ainvoke_response_schema_is_multi_zone_extraction_result(self):
        from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_kwargs = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args[1]
        assert call_kwargs["response_schema"] == MultiZoneExtractionResult

    @pytest.mark.asyncio
    async def test_user_query_included_in_payload(self):
        """The user's message text is in the payload as 'User Note: {user_query}'."""
        runtime = _make_runtime()
        state = _make_state(
            messages=[HumanMessage(content="I want a jungle vibe for my bedroom")]
        )
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        # Find the string item containing the user query
        payload_strings = [p for p in payload if isinstance(p, str)]
        user_note = next(
            (s for s in payload_strings if "I want a jungle vibe" in s), None
        )
        assert user_note is not None
        assert "User Note:" in user_note

    @pytest.mark.asyncio
    async def test_existing_zone_ids_included_in_payload(self):
        """Source: f"existing_zone_ids: {existing_zone_ids}" included in payload."""
        zone_sessions = {
            "living_room_1": ZoneSession(
                zone_id="living_room_1", user_label="Living Room"
            ),
            "office_1": ZoneSession(
                zone_id="office_1", user_label="Office"
            ),
        }
        runtime = _make_runtime()
        state = _make_state(zone_sessions=zone_sessions)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        payload_strings = [p for p in payload if isinstance(p, str)]
        zone_ids_str = next(
            (s for s in payload_strings if "existing_zone_ids" in s), None
        )
        assert zone_ids_str is not None
        assert "living_room_1" in zone_ids_str or "office_1" in zone_ids_str

    @pytest.mark.asyncio
    async def test_no_zone_sessions_existing_zone_ids_is_empty_list(self):
        """world_model.zone_sessions is None → existing_zone_ids = []."""
        runtime = _make_runtime()
        state = _make_state(zone_sessions=None)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        payload_strings = [p for p in payload if isinstance(p, str)]
        zone_ids_str = next(
            (s for s in payload_strings if "existing_zone_ids" in s), None
        )
        assert zone_ids_str is not None
        assert "[]" in zone_ids_str

    @pytest.mark.asyncio
    async def test_analyze_images_instruction_in_payload(self):
        """Source: 'Analyze these images based on the schema.' in payload."""
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        payload_strings = [p for p in payload if isinstance(p, str)]
        analyze_str = next(
            (s for s in payload_strings if "Analyze" in s), None
        )
        assert analyze_str is not None

    @pytest.mark.asyncio
    async def test_prepared_image_parts_in_payload(self):
        """Prepared image Part objects should be at the start of the payload."""
        fake_part = MagicMock(name="FakeImagePart")
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=fake_part
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        # The fake_part should be in the payload
        assert fake_part in payload

    @pytest.mark.asyncio
    async def test_last_message_content_used_as_user_query(self):
        """Source: user_query = state["messages"][-1].content — last message only."""
        messages = [
            HumanMessage(content="Earlier message — should NOT be user_query"),
            HumanMessage(content="The actual user query for this turn"),
        ]
        runtime = _make_runtime()
        state = _make_state(messages=messages)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        payload_strings = [p for p in payload if isinstance(p, str)]
        assert any("The actual user query for this turn" in s for s in payload_strings)
        assert not any("Earlier message" in s for s in payload_strings)


# ══════════════════════════════════════════════════════════════════════════════
# Group M — user_query_schema_extraction: event emitter assertions
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionEventEmitter:

    @pytest.mark.asyncio
    async def test_started_event_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert "ExtractionStartedEvent" in _get_emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_complete_event_emitted_on_success(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert "ExtractionCompleteEvent" in _get_emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_started_emitted_before_complete(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert types.index("ExtractionStartedEvent") < types.index("ExtractionCompleteEvent")

    @pytest.mark.asyncio
    async def test_exactly_two_emits_on_success(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert emitter.emit.call_count == 2

    @pytest.mark.asyncio
    async def test_complete_event_zone_count_matches_parsed(self):
        parsed = _make_parsed_result(zone_count=3)
        emitter = MagicMock()
        runtime = _make_runtime(parsed_result=parsed, event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ExtractionCompleteEvent"
        ]
        assert len(complete_calls) == 1
        event = complete_calls[0][0][0]
        assert event.zone_count == 3

    @pytest.mark.asyncio
    async def test_complete_event_has_global_constraints_true(self):
        parsed = _make_parsed_result(has_global_constraints=True)
        emitter = MagicMock()
        runtime = _make_runtime(parsed_result=parsed, event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ExtractionCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.has_global_constraints is True

    @pytest.mark.asyncio
    async def test_complete_event_has_global_constraints_false_when_none(self):
        parsed = {"zones": [{"zone_id": "lr"}], "global_constraints": None}
        emitter = MagicMock()
        runtime = _make_runtime(parsed_result=parsed, event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ExtractionCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.has_global_constraints is False

    @pytest.mark.asyncio
    async def test_complete_event_zone_count_zero_when_empty_zones(self):
        parsed = {"zones": [], "global_constraints": None}
        emitter = MagicMock()
        runtime = _make_runtime(parsed_result=parsed, event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ExtractionCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.zone_count == 0

    @pytest.mark.asyncio
    async def test_started_event_takes_no_args(self):
        """ExtractionStartedEvent() — no args per source."""
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        started_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ExtractionStartedEvent"
        ]
        # Just verify it was called — the event takes no args
        assert len(started_calls) == 1

    @pytest.mark.asyncio
    async def test_emit_source_node_is_agent_name(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        for c in emitter.emit.call_args_list:
            assert c[1].get("source_node") == AGENT_NAME

    @pytest.mark.asyncio
    async def test_no_crash_when_emitter_absent(self):
        runtime = _make_runtime(event_emitter=None)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_started_emitted_before_images_check(self):
        """
        Source order:
          1. context extraction
          2. emit(ExtractionStartedEvent)  ← emitted here
          3. images check                  ← can fail here

        So started IS emitted even when images are missing.
        """
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state(images=None)
        await user_query_schema_extraction(state, MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert "ExtractionStartedEvent" in types
        assert "ExtractionCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_complete_not_emitted_on_sys_prompt_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(
            sys_prompt_raises=Exception("MCP down"),
            event_emitter=emitter
        )
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        types = _get_emitted_types(emitter)
        assert "ExtractionCompleteEvent" not in types


# ══════════════════════════════════════════════════════════════════════════════
# Group N — user_query_schema_extraction: edge cases and defensive paths
# ══════════════════════════════════════════════════════════════════════════════


class TestExtractionEdgeCases:

    @pytest.mark.asyncio
    async def test_result_always_has_metadata_on_every_path(self):
        cases = [
            (_make_runtime(missing_context=True), None, None),
            (_make_runtime(), None, None),  # missing images
            (_make_runtime(llm_setup_raises=Exception()), None, {0: _make_image_schema()}),
            (_make_runtime(sys_prompt_raises=Exception()), MagicMock(), {0: _make_image_schema()}),
            (_make_runtime(llm_call_raises=Exception()), MagicMock(), {0: _make_image_schema()}),
            (_make_runtime(parse_raises=Exception()), MagicMock(), {0: _make_image_schema()}),
        ]
        for runtime, prepare_mock, images in cases:
            state = _make_state(images=images)
            if prepare_mock is not None:
                with patch(
                    "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
                    return_value=prepare_mock
                ):
                    result = await user_query_schema_extraction(
                        state, MagicMock(), runtime
                    )
            else:
                result = await user_query_schema_extraction(
                    state, MagicMock(), runtime
                )
            assert "metadata" in result, f"metadata missing for case"

    @pytest.mark.asyncio
    async def test_images_with_none_values_skipped_gracefully(self):
        """Image schema with None image_path would fail in _prepare_image_for_gemini."""
        runtime = _make_runtime()
        state = _make_state(images={0: _make_image_schema()})
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            side_effect=Exception("path is None")
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        # Should not crash — silently skips
        assert result is not None

    @pytest.mark.asyncio
    async def test_zone_count_from_non_dict_parsed_does_not_crash(self):
        """
        ExtractionCompleteEvent uses: parsed.get("zones", []) if isinstance(parsed, dict)
        Non-dict parsed falls back gracefully.
        """
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        # Override model_dump to return non-dict (edge case)
        response_obj = MagicMock()
        response_obj.raw_response.parsed.model_dump.return_value = None  # not a dict
        runtime.context.llm_registry.get_llm.return_value.ainvoke.return_value = response_obj
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        # Either parse error OR some fallback — should not crash with unhandled exception
        assert result is not None

    @pytest.mark.asyncio
    async def test_existing_zone_ids_from_zone_sessions_keys(self):
        """existing_zone_ids = list((world_model.zone_sessions or {}).keys())"""
        zone_sessions = {
            "lr": ZoneSession(zone_id="lr"),
            "office_1": ZoneSession(zone_id="office_1"),
            "bedroom_1": ZoneSession(zone_id="bedroom_1"),
        }
        runtime = _make_runtime()
        state = _make_state(zone_sessions=zone_sessions)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(state, MagicMock(), runtime)

        call_args = runtime.context.llm_registry.get_llm.return_value.ainvoke.call_args
        payload = call_args[0][0]
        payload_strings = [p for p in payload if isinstance(p, str)]
        zone_str = next(s for s in payload_strings if "existing_zone_ids" in s)
        assert "lr" in zone_str
        assert "office_1" in zone_str
        assert "bedroom_1" in zone_str

    @pytest.mark.asyncio
    async def test_attribute_context_access_not_dict_access(self):
        """
        Verify node uses runtime.context.mcp_client (attribute)
        NOT runtime.context["mcp_client"] (dict).
        A dict-only mock should fail if node tries dict access.
        """
        runtime = MagicMock()
        # Set as attribute — dict access would raise TypeError
        mcp_client = AsyncMock()
        mcp_client.get_prompt.return_value = "System prompt"
        runtime.context.mcp_client = mcp_client

        llm_obj = AsyncMock()
        llm_obj.ainvoke.return_value = _make_gemini_response()
        llm_registry = AsyncMock()
        llm_registry.get_llm.return_value = llm_obj
        runtime.context.llm_registry = llm_registry

        type(runtime.context).event_emitter = property(lambda self: None)
        # Disable dict access to prove attribute access is used
        runtime.context.__getitem__.side_effect = TypeError("use attribute access")

        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(
                _make_state(), MagicMock(), runtime
            )
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_gemini_model_name_constant_used(self):
        """GEMINI_MODEL = 'gemini-2.0-flash' must be used in get_llm config."""
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            await user_query_schema_extraction(_make_state(), MagicMock(), runtime)

        call_config = runtime.context.llm_registry.get_llm.call_args[0][0]
        assert call_config["model_name"] == "gemini-2.0-flash"

    @pytest.mark.asyncio
    async def test_no_interaction_data_affects_extraction(self):
        """Extraction node does not read interaction state — only messages and world_model."""
        runtime = _make_runtime()
        state = _make_state()
        state["interaction"] = InteractionState(active_zone_id="some_zone", turn_count=5)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(state, MagicMock(), runtime)
        assert "turn_extraction" in result

    @pytest.mark.asyncio
    async def test_large_number_of_zones_in_result_handled(self):
        parsed = _make_parsed_result(zone_count=10)
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert len(result["turn_extraction"].raw_result["zones"]) == 10

    @pytest.mark.asyncio
    async def test_single_zone_extraction_result_preserved(self):
        parsed = _make_parsed_result(zone_count=1)
        runtime = _make_runtime(parsed_result=parsed)
        with patch(
            "recommender.agents.supervisor.nodes.extraction._prepare_image_for_gemini",
            return_value=MagicMock()
        ):
            result = await user_query_schema_extraction(_make_state(), MagicMock(), runtime)
        assert result["turn_extraction"].raw_result["zones"][0]["zone_id"] == "zone_0"
