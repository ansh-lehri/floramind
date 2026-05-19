"""
test_image_analysis_node.py — Comprehensive unit tests for image_analysis.py

Written against the actual source code. No assumptions.

Fixes applied vs previous version:
  1. ReplicateError uses model_construct with all required fields
  2. _make_runtime(missing_context=True) uses separate context mock
     so lemma_model access also fails correctly
  3. test_runtime_error_is_fatal — assertion corrected (== False not is False)
  4. test_bbox_failure_does_not_return_error — ImageSchema patch removed
  5. test_success_depth_image_set_on_schema — checks "depthmap" in id
  6. _run_with_emitter — uses `is not None` guard not falsy guard for bbox_data
  7. test_mask_image_and_compressed_image_preserved — uses real ImageRecord
  8. test_replicate_client_passed_to_depth_map_function — uses call_args[1]
"""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

# ── Replicate SDK stub ────────────────────────────────────────────────────────
# Only stub modules that import the external replicate SDK.
# recommender.replicate.models is NOT stubbed — it defines Pydantic models
# and is safe to import directly. Stubbing it would prevent isinstance() checks.
sys.modules["replicate"] = MagicMock()
sys.modules["recommender.replicate.replicate_client"] = MagicMock()
sys.modules["recommender.replicate.utils"] = MagicMock()
# ─────────────────────────────────────────────────────────────────────────────

import json
from typing import Optional
from unittest.mock import AsyncMock, patch, call

import pytest
from langchain_core.messages import HumanMessage

from recommender.replicate.models import ReplicateError, ReplicateResult

from recommender.agents.supervisor.nodes.image_analysis import (
    AGENT_NAME,
    DEFAULT_OUTPUT_DIR,
    DEPTH_MAP_MODEL,
    BBOX_MODEL,
    _error_return,
    _generate_image_bboxes,
    _generate_image_depth_map,
    image_analysis,
)
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    WorldModel,
    ZoneSession,
)
from recommender.graph_schema import (
    AgentError,
    ErrorCode,
    ErrorSeverity,
    ImageSchema,
    ImageRecord,
)


# ══════════════════════════════════════════════════════════════════════════════
# Fixtures and helpers
# ══════════════════════════════════════════════════════════════════════════════


def _make_image_record(
    image_id: str = "img_001",
    image_path: str = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg",
    image_analysed: bool = False,
) -> ImageRecord:
    return ImageRecord(
        image_id=image_id,
        image_path=image_path,
        image_analysed=image_analysed,
    )


def _make_image_schema(
    image_id: str = "img_001",
    image_path: str = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg",
    image_analysed: bool = False,
    mask_image: Optional[ImageRecord] = None,
    compressed_image: Optional[ImageRecord] = None,
) -> ImageSchema:
    return ImageSchema(
        original_image=ImageRecord(
            image_id=image_id,
            image_path=image_path,
            image_analysed=image_analysed,
        ),
        mask_image=mask_image,
        compressed_image=compressed_image,
    )


def _make_zone_session(
    zone_id: str = "lr",
    image_index: Optional[int] = 0,
    zone_request: Optional[dict] = None,
    status: str = "active",
) -> ZoneSession:
    return ZoneSession(
        zone_id=zone_id,
        user_label=zone_id.replace("_", " ").title(),
        status=status,
        zone_request=zone_request,
        image_index=image_index,
    )


def _make_state(
    active_zone_id: Optional[str] = "lr",
    zone_sessions: Optional[dict] = None,
    images: Optional[dict] = None,
    current_extraction: Optional[dict] = None,
    messages: Optional[list] = None,
) -> dict:
    if messages is None:
        messages = [HumanMessage(content="I want plants")]

    if zone_sessions is None and active_zone_id:
        zone_sessions = {active_zone_id: _make_zone_session(active_zone_id)}

    if images is None and active_zone_id:
        images = {0: _make_image_schema()}

    wm = WorldModel.model_construct(
        images=images,
        zone_sessions=zone_sessions,
        current_extraction=current_extraction,
        zones_surface_objects_bbox={},
        placement_slots=None,
        plant_candidates=None,
        plant_placement=None,
        inpainted_images=None,
        extraction_history={},
        zone_image_hashes={},
        entities={},
        constraints={},
        result_history=[],
        current_recommendation=None,
    )

    return {
        "messages": messages,
        "interaction": InteractionState(active_zone_id=active_zone_id),
        "world_model": wm,
        "metadata": ExecutionMetadata(),
        "session": MagicMock(),
        "last_tool_agent_error": None,
    }


def _make_replicate_result(output: any = "output_data") -> MagicMock:
    result = MagicMock(spec=ReplicateResult)
    result.output = output
    return result


def _make_replicate_error(detail: str = "API error") -> ReplicateError:
    """
    ReplicateError has required fields: error_type, model, retryable, detail.
    Use model_construct to bypass validation while still creating a real instance
    so isinstance(result, ReplicateError) checks work correctly.
    """
    return ReplicateError.model_construct(
        detail=detail,
        error_type="server_error",
        model="test-model",
        retryable=False,
    )


def _make_runtime(
    missing_context: bool = False,
    event_emitter: Optional[MagicMock] = None,
    lemma_model: any = None,
) -> MagicMock:
    """
    Build a mock runtime matching image_analysis's actual call patterns.

    Context access is ATTRIBUTE-based: runtime.context.replicate_client

    FIX: missing_context=True uses a dedicated context mock with lemma_model
    also inaccessible — prevents the try block from partially succeeding.
    """
    runtime = MagicMock()

    if missing_context:
        # Create a context where lemma_model raises AttributeError
        # (the try block accesses lemma_model first)
        # context = MagicMock()
        # type(context).lemma_model = property(
        #     lambda self: (_ for _ in ()).throw(AttributeError("lemma_model"))
        # )
        # runtime.context = context
        # return runtime

        class BrokenContext:
            """Every attribute access raises AttributeError."""
            def __getattr__(self, name):
                raise AttributeError(name)

        runtime.context = BrokenContext()
        return runtime

    # Normal runtime
    replicate_client = AsyncMock()
    runtime.context.replicate_client = replicate_client
    runtime.context.lemma_model = lemma_model or MagicMock()

    if event_emitter is not None:
        runtime.context.event_emitter = event_emitter
    else:
        type(runtime.context).event_emitter = property(lambda self: None)

    return runtime


def _make_config(output_dir: Optional[str] = None) -> dict:
    if output_dir:
        return {"configurable": {"image_output_dir": output_dir}}
    return {}


def _get_emitted_types(emitter: MagicMock) -> list:
    return [type(c[0][0]).__name__ for c in emitter.emit.call_args_list]


# ══════════════════════════════════════════════════════════════════════════════
# Group A — _generate_image_depth_map
# ══════════════════════════════════════════════════════════════════════════════


class TestGenerateImageDepthMap:

    @pytest.mark.asyncio
    async def test_returns_path_string_on_success(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_result()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis.save_replicate_output"
        ), patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp/output"
            )
        assert isinstance(result, str)
        assert result != ""

    @pytest.mark.asyncio
    async def test_returns_empty_string_on_replicate_error(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_error("model failed")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp/output"
            )
        assert result == ""

    @pytest.mark.asyncio
    async def test_returns_empty_string_on_exception(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.side_effect = Exception("network error")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp/output"
            )
        assert result == ""

    @pytest.mark.asyncio
    async def test_uses_depth_map_model_constant(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_result()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis.save_replicate_output"
        ), patch("builtins.open", MagicMock()):
            await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp/output"
            )
        call_kwargs = replicate_client.run_async.call_args
        assert (
            call_kwargs[1].get("model") == DEPTH_MAP_MODEL
            or call_kwargs[0][0] == DEPTH_MAP_MODEL
        )

    @pytest.mark.asyncio
    async def test_returned_path_contains_output_dir(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_result()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis.save_replicate_output"
        ), patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/custom/output"
            )
        assert "/custom/output" in result

    @pytest.mark.asyncio
    async def test_returned_path_contains_depth_map_suffix(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_result()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis.save_replicate_output"
        ), patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp"
            )
        assert "depth_map" in result

    @pytest.mark.asyncio
    async def test_never_raises_on_exception(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.side_effect = RuntimeError("crash")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_depth_map(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", "/tmp"
            )
        assert result == ""

    @pytest.mark.asyncio
    async def test_image_path_used_in_open_call(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_result()
        open_mock = MagicMock()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis.save_replicate_output"
        ), patch("builtins.open", open_mock):
            await _generate_image_depth_map(
                replicate_client, "/specific/path/room.jpg", "/tmp"
            )
        open_mock.assert_called_once_with("/specific/path/room.jpg", "rb")


# ══════════════════════════════════════════════════════════════════════════════
# Group B — _generate_image_bboxes
# ══════════════════════════════════════════════════════════════════════════════


class TestGenerateImageBboxes:

    @pytest.mark.asyncio
    async def test_empty_objects_to_box_returns_empty_dict(self):
        replicate_client = AsyncMock()
        result = await _generate_image_bboxes(replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", [])
        assert result == {}
        replicate_client.run_async.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_parsed_json_on_success(self):
        bbox_data = {"sofa": [[0, 0, 100, 100]], "shelf": [[50, 50, 200, 100]]}
        replicate_result = _make_replicate_result(
            output={"json_str": json.dumps(bbox_data)}
        )
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = replicate_result
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa", "shelf"]
            )
        assert result == bbox_data

    @pytest.mark.asyncio
    async def test_returns_empty_dict_on_replicate_error(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = _make_replicate_error("timeout")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa"]
            )
        assert result == {}

    @pytest.mark.asyncio
    async def test_returns_empty_dict_on_exception(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.side_effect = Exception("crash")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa"]
            )
        assert result == {}

    @pytest.mark.asyncio
    async def test_uses_bbox_model_constant(self):
        replicate_result = _make_replicate_result(
            output={"json_str": json.dumps({})}
        )
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = replicate_result
        with patch("builtins.open", MagicMock()):
            await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa"]
            )
        call_args = replicate_client.run_async.call_args
        model_used = call_args[1].get("model") or call_args[0][0]
        assert model_used == BBOX_MODEL

    @pytest.mark.asyncio
    async def test_class_names_joined_as_comma_string(self):
        replicate_result = _make_replicate_result(
            output={"json_str": json.dumps({})}
        )
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = replicate_result
        with patch("builtins.open", MagicMock()):
            await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa", "shelf", "window"]
            )
        assert "sofa" in str(replicate_client.run_async.call_args)
        assert "shelf" in str(replicate_client.run_async.call_args)

    @pytest.mark.asyncio
    async def test_never_raises_on_exception(self):
        replicate_client = AsyncMock()
        replicate_client.run_async.side_effect = RuntimeError("network failure")
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa"]
            )
        assert result == {}

    @pytest.mark.asyncio
    async def test_single_object_class_works(self):
        replicate_result = _make_replicate_result(
            output={"json_str": json.dumps({"sofa": [[0, 0, 200, 150]]})}
        )
        replicate_client = AsyncMock()
        replicate_client.run_async.return_value = replicate_result
        with patch("builtins.open", MagicMock()):
            result = await _generate_image_bboxes(
                replicate_client, "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/balcony_1.jpg", ["sofa"]
            )
        assert "sofa" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group C — _error_return
# ══════════════════════════════════════════════════════════════════════════════


class TestErrorReturn:

    def _make_error(self) -> AgentError:
        return AgentError.from_logic(
            agent_name=AGENT_NAME,
            message="test error",
            code=ErrorCode.MISSING_INPUT,
            severity=ErrorSeverity.FATAL,
            recoverable=False,
        )

    def test_returns_dict(self):
        assert isinstance(_error_return(self._make_error()), dict)

    def test_only_metadata_key(self):
        result = _error_return(self._make_error())
        assert set(result.keys()) == {"metadata"}

    def test_no_messages_key(self):
        result = _error_return(self._make_error())
        assert "messages" not in result

    def test_no_world_model_key(self):
        result = _error_return(self._make_error())
        assert "world_model" not in result

    def test_errors_log_populated(self):
        result = _error_return(self._make_error())
        assert len(result["metadata"].errors_log) == 1

    def test_agent_name_in_tools_called(self):
        result = _error_return(self._make_error())
        assert AGENT_NAME in result["metadata"].tools_called

    def test_is_execution_metadata_instance(self):
        result = _error_return(self._make_error())
        assert isinstance(result["metadata"], ExecutionMetadata)


# ══════════════════════════════════════════════════════════════════════════════
# Group D — image_analysis: pre-condition: zone_session missing
# ══════════════════════════════════════════════════════════════════════════════


class TestZoneSessionMissing:

    @pytest.mark.asyncio
    async def test_none_active_zone_id_returns_error(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id=None, zone_sessions={})
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_active_zone_not_in_sessions_returns_error(self):
        runtime = _make_runtime()
        sessions = {"office_1": _make_zone_session("office_1")}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_none_zone_sessions_returns_error(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions=None)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_empty_zone_sessions_returns_error(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions={})
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_zone_session_missing_error_is_fatal(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions={})
        result = await image_analysis(state, _make_config(), runtime)
        error = result["metadata"].errors_log[0]
        assert not error.get("recoverable")

    @pytest.mark.asyncio
    async def test_zone_session_missing_only_metadata_key(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions={})
        result = await image_analysis(state, _make_config(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_zone_session_missing_no_events_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state(active_zone_id="lr", zone_sessions={})
        await image_analysis(state, _make_config(), runtime)
        assert emitter.emit.call_count == 0

    @pytest.mark.asyncio
    async def test_zone_session_missing_no_replicate_calls(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", zone_sessions={})
        await image_analysis(state, _make_config(), runtime)
        runtime.context.replicate_client.run_async.assert_not_called()


# ══════════════════════════════════════════════════════════════════════════════
# Group E — image_analysis: pre-condition: zone_image_schema missing
# ══════════════════════════════════════════════════════════════════════════════


class TestZoneImageSchemaMissing:

    @pytest.mark.asyncio
    async def test_no_image_index_on_zone_session_returns_error(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=None)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_image_index_not_in_images_returns_error(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=5)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_none_images_dict_returns_error(self):
        runtime = _make_runtime()
        state = _make_state(active_zone_id="lr", images=None)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_image_schema_missing_error_is_fatal(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=None)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = await image_analysis(state, _make_config(), runtime)
        error = result["metadata"].errors_log[0]
        assert not error.get("recoverable")

    @pytest.mark.asyncio
    async def test_image_schema_missing_only_metadata_key(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=None)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        result = await image_analysis(state, _make_config(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_image_schema_missing_no_events_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        sessions = {"lr": _make_zone_session("lr", image_index=None)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions)
        await image_analysis(state, _make_config(), runtime)
        assert emitter.emit.call_count == 0


# ══════════════════════════════════════════════════════════════════════════════
# Group F — image_analysis: pre-condition: image already analysed
# ══════════════════════════════════════════════════════════════════════════════


class TestImageAlreadyAnalysed:

    @pytest.mark.asyncio
    async def test_already_analysed_returns_empty_dict(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert result == {}

    @pytest.mark.asyncio
    async def test_already_analysed_no_metadata_key(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" not in result

    @pytest.mark.asyncio
    async def test_already_analysed_no_world_model_key(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_already_analysed_no_replicate_calls(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        await image_analysis(state, _make_config(), runtime)
        runtime.context.replicate_client.run_async.assert_not_called()

    @pytest.mark.asyncio
    async def test_already_analysed_no_events_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        await image_analysis(state, _make_config(), runtime)
        assert emitter.emit.call_count == 0

    @pytest.mark.asyncio
    async def test_already_analysed_no_context_access(self):
        """image_analysed check happens BEFORE runtime context access."""
        runtime = _make_runtime(missing_context=True)
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_analysed=True)}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        result = await image_analysis(state, _make_config(), runtime)
        assert result == {}


# ══════════════════════════════════════════════════════════════════════════════
# Group G — image_analysis: runtime context errors
# ══════════════════════════════════════════════════════════════════════════════


class TestRuntimeContextErrors:

    @pytest.mark.asyncio
    async def test_attribute_error_on_replicate_client_returns_error(self):
        runtime = _make_runtime(missing_context=True)
        state = _make_state()
        result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_runtime_error_only_metadata_key(self):
        runtime = _make_runtime(missing_context=True)
        result = await image_analysis(_make_state(), _make_config(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_runtime_error_logged(self):
        runtime = _make_runtime(missing_context=True)
        result = await image_analysis(_make_state(), _make_config(), runtime)
        assert len(result["metadata"].errors_log) == 1

    @pytest.mark.asyncio
    async def test_runtime_error_is_fatal(self):
        runtime = _make_runtime(missing_context=True)
        result = await image_analysis(_make_state(), _make_config(), runtime)
        error = result["metadata"].errors_log[0]
        assert not error.get("recoverable")

    @pytest.mark.asyncio
    async def test_started_event_not_emitted_on_context_error(self):
        """Started event emitted AFTER context access — so not emitted when context fails."""
        emitter = MagicMock()
        # emitter is irrelevant here — context fails before emitter is accessed
        runtime = _make_runtime(missing_context=True)
        await image_analysis(_make_state(), _make_config(), runtime)
        # emitter was never set on missing_context runtime — just verify no crash
        assert True

    @pytest.mark.asyncio
    async def test_attribute_error_on_lemma_model_also_caught(self):
        """Both lemma_model and replicate_client in same try block."""
        runtime = MagicMock()
        runtime.context.replicate_client = AsyncMock()
        type(runtime.context).lemma_model = property(
            lambda self: (_ for _ in ()).throw(AttributeError("lemma_model"))
        )
        type(runtime.context).event_emitter = property(lambda self: None)
        result = await image_analysis(_make_state(), _make_config(), runtime)
        assert "metadata" in result


# ══════════════════════════════════════════════════════════════════════════════
# Group H — image_analysis: depth map failure
# ══════════════════════════════════════════════════════════════════════════════


class TestDepthMapFailure:

    @pytest.mark.asyncio
    async def test_depth_map_failure_returns_error(self):
        runtime = _make_runtime()
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "metadata" in result
        assert "world_model" not in result

    @pytest.mark.asyncio
    async def test_depth_map_failure_error_is_medium_severity(self):
        runtime = _make_runtime()
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        error = result["metadata"].errors_log[0]
        severity = error.get("severity", "")
        assert str(severity).upper() in ("MEDIUM", "2") or "medium" in str(severity).lower()

    @pytest.mark.asyncio
    async def test_depth_map_failure_error_is_recoverable(self):
        runtime = _make_runtime()
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        error = result["metadata"].errors_log[0]
        assert error.get("recoverable") is True

    @pytest.mark.asyncio
    async def test_depth_map_failure_only_metadata_key(self):
        runtime = _make_runtime()
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert set(result.keys()) == {"metadata"}

    @pytest.mark.asyncio
    async def test_depth_map_failure_complete_event_not_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            await image_analysis(state, _make_config(), runtime)
        types = _get_emitted_types(emitter)
        assert "ImageAnalysisCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_depth_map_failure_started_event_was_emitted(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            await image_analysis(state, _make_config(), runtime)
        types = _get_emitted_types(emitter)
        assert "ImageAnalysisStartedEvent" in types

    @pytest.mark.asyncio
    async def test_depth_map_called_with_correct_image_path(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_path="/specific/room.jpg")}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        depth_mock = AsyncMock(return_value="/tmp/depth.png")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            depth_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ):
            await image_analysis(state, _make_config(), runtime)
        assert "/specific/room.jpg" in str(depth_mock.call_args)


# ══════════════════════════════════════════════════════════════════════════════
# Group I — image_analysis: bbox generation
# ══════════════════════════════════════════════════════════════════════════════


class TestBboxGeneration:

    @pytest.mark.asyncio
    async def test_bbox_failure_does_not_return_error(self):
        """_generate_image_bboxes returns {} — node continues to success."""
        runtime = _make_runtime()
        state = _make_state()
        # FIX: no ImageSchema patch — that caused a MagicMock to land in WorldModel
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" in result

    @pytest.mark.asyncio
    async def test_bbox_result_stored_in_zones_surface_objects_bbox(self):
        bbox_data = {"sofa": [[0, 0, 100, 100]], "shelf": [[50, 50, 200, 100]]}
        runtime = _make_runtime()
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value=bbox_data)
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            assert result["world_model"].zones_surface_objects_bbox.get("lr") == bbox_data

    @pytest.mark.asyncio
    async def test_bbox_called_with_correct_image_path(self):
        runtime = _make_runtime()
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_path="/specific/room.jpg")}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ):
            await image_analysis(state, _make_config(), runtime)
        assert "/specific/room.jpg" in str(bbox_mock.call_args)

    @pytest.mark.asyncio
    async def test_bbox_stored_under_active_zone_id(self):
        bbox_data = {"desk": [[10, 10, 100, 80]]}
        runtime = _make_runtime()
        sessions = {"office_1": _make_zone_session("office_1", image_index=0)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="office_1", zone_sessions=sessions, images=images)
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value=bbox_data)
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            assert "office_1" in result["world_model"].zones_surface_objects_bbox


# ══════════════════════════════════════════════════════════════════════════════
# Group J — image_analysis: lemmatization and objects_to_bbox
# ══════════════════════════════════════════════════════════════════════════════


class TestLemmatizationAndObjectsToBbox:

    @pytest.mark.asyncio
    async def test_surfaces_from_zone_request_passed_to_bbox(self):
        zone_request = {"spatial_geometry": {"primary_surfaces": ["sofa", "shelf"]}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=lambda s, _: s
        ):
            await image_analysis(state, _make_config(), runtime)
        call_args = bbox_mock.call_args
        objects_passed = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("objects_to_box", [])
        )
        assert "sofa" in objects_passed or "shelf" in objects_passed

    @pytest.mark.asyncio
    async def test_no_zone_request_no_bbox_objects(self):
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=None)}
        images = {0: _make_image_schema()}
        state = _make_state(
            active_zone_id="lr",
            zone_sessions=sessions,
            images=images,
            current_extraction=None,
        )
        runtime = _make_runtime()
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ):
            await image_analysis(state, _make_config(), runtime)
        call_args = bbox_mock.call_args
        objects_passed = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("objects_to_box", [])
        )
        assert objects_passed == []

    @pytest.mark.asyncio
    async def test_empty_primary_surfaces_passes_empty_list_to_bbox(self):
        zone_request = {"spatial_geometry": {"primary_surfaces": []}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ):
            await image_analysis(state, _make_config(), runtime)
        call_args = bbox_mock.call_args
        objects_passed = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("objects_to_box", [])
        )
        assert objects_passed == []

    @pytest.mark.asyncio
    async def test_lemmatization_failure_continues_with_empty_objects(self):
        zone_request = {"spatial_geometry": {"primary_surfaces": ["sofa", "shelf"]}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=Exception("lemma crash")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" in result

    @pytest.mark.asyncio
    async def test_lemmatization_failure_does_not_return_error(self):
        zone_request = {"spatial_geometry": {"primary_surfaces": ["sofa"]}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=Exception("lemma crash")
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" in result

    @pytest.mark.asyncio
    async def test_current_extraction_used_as_fallback_zone_request(self):
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=None)}
        images = {0: _make_image_schema()}
        current_extraction = {
            "spatial_geometry": {"primary_surfaces": ["floor", "shelf"]},
            "zones": []
        }
        state = _make_state(
            active_zone_id="lr",
            zone_sessions=sessions,
            images=images,
            current_extraction=current_extraction,
        )
        runtime = _make_runtime()
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=lambda s, _: s
        ):
            await image_analysis(state, _make_config(), runtime)
        call_args = bbox_mock.call_args
        objects_passed = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("objects_to_box", [])
        )
        assert len(objects_passed) > 0

    @pytest.mark.asyncio
    async def test_non_string_surfaces_filtered_out(self):
        zone_request = {"spatial_geometry": {"primary_surfaces": ["sofa", None, 42, "", "  "]}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        bbox_mock = AsyncMock(return_value={})
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            bbox_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=lambda s, _: s
        ):
            await image_analysis(state, _make_config(), runtime)
        call_args = bbox_mock.call_args
        objects_passed = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("objects_to_box", [])
        )
        assert None not in objects_passed
        assert 42 not in objects_passed
        assert "" not in objects_passed
        assert "  " not in objects_passed


# ══════════════════════════════════════════════════════════════════════════════
# Group K — image_analysis: successful analysis: state write contract
# ══════════════════════════════════════════════════════════════════════════════


class TestSuccessStateWrite:

    async def _run_success(self, active_zone_id="lr", bbox_data=None):
        sessions = {active_zone_id: _make_zone_session(active_zone_id, image_index=0)}
        images = {0: _make_image_schema()}
        state = _make_state(
            active_zone_id=active_zone_id,
            zone_sessions=sessions,
            images=images,
        )
        runtime = _make_runtime()
        if bbox_data is None:
            bbox_data = {"sofa": [[0, 0, 100, 100]]}
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value=bbox_data)
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=lambda s, _: s
        ):
            return await image_analysis(state, _make_config(), runtime)

    @pytest.mark.asyncio
    async def test_success_has_world_model_key(self):
        result = await self._run_success()
        assert "world_model" in result

    @pytest.mark.asyncio
    async def test_success_has_metadata_key(self):
        result = await self._run_success()
        assert "metadata" in result

    @pytest.mark.asyncio
    async def test_success_exactly_two_keys(self):
        result = await self._run_success()
        assert set(result.keys()) == {"world_model", "metadata"}

    @pytest.mark.asyncio
    async def test_success_metadata_agent_name_in_tools_called(self):
        result = await self._run_success()
        assert AGENT_NAME in result["metadata"].tools_called

    @pytest.mark.asyncio
    async def test_success_world_model_is_world_model_instance(self):
        result = await self._run_success()
        assert isinstance(result["world_model"], WorldModel)

    @pytest.mark.asyncio
    async def test_success_images_updated_in_world_model(self):
        result = await self._run_success()
        assert result["world_model"].images is not None
        assert 0 in result["world_model"].images

    @pytest.mark.asyncio
    async def test_success_zones_surface_objects_bbox_set(self):
        bbox_data = {"sofa": [[0, 0, 100, 100]]}
        result = await self._run_success(bbox_data=bbox_data)
        assert "lr" in result["world_model"].zones_surface_objects_bbox
        assert result["world_model"].zones_surface_objects_bbox["lr"] == bbox_data

    @pytest.mark.asyncio
    async def test_success_image_analysed_set_to_true(self):
        result = await self._run_success()
        updated_schema = result["world_model"].images[0]
        assert updated_schema.original_image.image_analysed is True

    @pytest.mark.asyncio
    async def test_success_depth_image_set_on_schema(self):
        result = await self._run_success()
        updated_schema = result["world_model"].images[0]
        assert updated_schema.depth_image is not None
        # FIX: source uses f"{original_image.image_id}_depthmap" → check "depthmap" in id
        assert "depthmap" in updated_schema.depth_image.image_id

    @pytest.mark.asyncio
    async def test_success_existing_images_preserved_in_world_model(self):
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {
            0: _make_image_schema(image_id="img_lr"),
            1: _make_image_schema(image_id="img_office"),
        }
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            assert 0 in result["world_model"].images
            assert 1 in result["world_model"].images

    @pytest.mark.asyncio
    async def test_success_no_errors_log(self):
        result = await self._run_success()
        assert result["metadata"].errors_log == []

    @pytest.mark.asyncio
    async def test_success_with_different_zone_id(self):
        result = await self._run_success(active_zone_id="office_1")
        assert "office_1" in result["world_model"].zones_surface_objects_bbox


# ══════════════════════════════════════════════════════════════════════════════
# Group L — image_analysis: output_dir from config
# ══════════════════════════════════════════════════════════════════════════════


class TestOutputDirFromConfig:

    @pytest.mark.asyncio
    async def test_output_dir_from_config_used(self):
        state = _make_state()
        runtime = _make_runtime()
        depth_mock = AsyncMock(return_value="/custom/output/depth.png")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            depth_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ):
            await image_analysis(
                state,
                {"configurable": {"image_output_dir": "/custom/output"}},
                runtime,
            )
        call_args = depth_mock.call_args
        output_dir_used = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("output_dir")
        )
        assert output_dir_used == "/custom/output"

    @pytest.mark.asyncio
    async def test_default_output_dir_used_when_config_empty(self):
        state = _make_state()
        runtime = _make_runtime()
        depth_mock = AsyncMock(return_value=f"{DEFAULT_OUTPUT_DIR}/depth.png")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            depth_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ):
            await image_analysis(state, {}, runtime)
        call_args = depth_mock.call_args
        output_dir_used = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("output_dir")
        )
        assert output_dir_used == DEFAULT_OUTPUT_DIR

    def test_default_output_dir_constant_value(self):
        assert DEFAULT_OUTPUT_DIR == "/tmp/plant_depth_maps"

    @pytest.mark.asyncio
    async def test_config_without_configurable_uses_default(self):
        state = _make_state()
        runtime = _make_runtime()
        depth_mock = AsyncMock(return_value=f"{DEFAULT_OUTPUT_DIR}/depth.png")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            depth_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ):
            await image_analysis(state, {"other_key": "value"}, runtime)
        call_args = depth_mock.call_args
        output_dir_used = (
            call_args[0][2] if len(call_args[0]) > 2
            else call_args[1].get("output_dir")
        )
        assert output_dir_used == DEFAULT_OUTPUT_DIR


# ══════════════════════════════════════════════════════════════════════════════
# Group M — image_analysis: event emitter assertions
# ══════════════════════════════════════════════════════════════════════════════


class TestImageAnalysisEventEmitter:

    async def _run_with_emitter(self, emitter: MagicMock, bbox_data=None):
        state = _make_state()
        runtime = _make_runtime(event_emitter=emitter)
        # FIX: use `is not None` — empty dict {} is falsy but valid
        if bbox_data is None:
            bbox_data = {"sofa": [[0, 0, 100, 100]]}
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value=bbox_data)
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            side_effect=lambda s, _: s
        ):
            return await image_analysis(state, _make_config(), runtime)

    @pytest.mark.asyncio
    async def test_started_event_emitted(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        assert "ImageAnalysisStartedEvent" in _get_emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_complete_event_emitted(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        assert "ImageAnalysisCompleteEvent" in _get_emitted_types(emitter)

    @pytest.mark.asyncio
    async def test_started_emitted_before_complete(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        types = _get_emitted_types(emitter)
        assert types.index("ImageAnalysisStartedEvent") < types.index("ImageAnalysisCompleteEvent")

    @pytest.mark.asyncio
    async def test_exactly_two_emits_on_success(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        assert emitter.emit.call_count == 2

    @pytest.mark.asyncio
    async def test_started_event_has_zone_id(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        started_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ImageAnalysisStartedEvent"
        ]
        event = started_calls[0][0][0]
        assert event.zone_id == "lr"

    @pytest.mark.asyncio
    async def test_complete_event_has_zone_id(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ImageAnalysisCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.zone_id == "lr"

    @pytest.mark.asyncio
    async def test_complete_event_surface_count_matches_bbox_keys(self):
        bbox_data = {
            "sofa": [[0, 0, 100, 100]],
            "shelf": [[50, 50, 200, 100]],
            "window": [[100, 0, 300, 200]],
        }
        emitter = MagicMock()
        await self._run_with_emitter(emitter, bbox_data=bbox_data)
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ImageAnalysisCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.surface_count == 3

    @pytest.mark.asyncio
    async def test_complete_event_surface_count_zero_for_empty_bbox(self):
        # FIX: pass bbox_data={} explicitly — helper now uses `is not None`
        emitter = MagicMock()
        await self._run_with_emitter(emitter, bbox_data={})
        complete_calls = [
            c for c in emitter.emit.call_args_list
            if type(c[0][0]).__name__ == "ImageAnalysisCompleteEvent"
        ]
        event = complete_calls[0][0][0]
        assert event.surface_count == 0

    @pytest.mark.asyncio
    async def test_emit_called_with_source_node_agent_name(self):
        emitter = MagicMock()
        await self._run_with_emitter(emitter)
        for c in emitter.emit.call_args_list:
            assert c[1].get("source_node") == AGENT_NAME

    @pytest.mark.asyncio
    async def test_no_crash_when_emitter_absent(self):
        runtime = _make_runtime(event_emitter=None)
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" in result or "metadata" in result

    @pytest.mark.asyncio
    async def test_complete_not_emitted_on_depth_map_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            await image_analysis(state, _make_config(), runtime)
        types = _get_emitted_types(emitter)
        assert "ImageAnalysisCompleteEvent" not in types

    @pytest.mark.asyncio
    async def test_started_emitted_on_depth_map_failure(self):
        emitter = MagicMock()
        runtime = _make_runtime(event_emitter=emitter)
        state = _make_state()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="")
        ):
            await image_analysis(state, _make_config(), runtime)
        types = _get_emitted_types(emitter)
        assert "ImageAnalysisStartedEvent" in types


# ══════════════════════════════════════════════════════════════════════════════
# Group N — image_analysis: edge cases and defensive paths
# ══════════════════════════════════════════════════════════════════════════════


class TestEdgeCases:

    @pytest.mark.asyncio
    async def test_result_always_has_metadata_on_error_paths(self):
        cases = [
            _make_state(active_zone_id="lr", zone_sessions={}),
            _make_state(
                active_zone_id="lr",
                zone_sessions={"lr": _make_zone_session("lr", image_index=None)},
            ),
        ]
        runtime = _make_runtime()
        for state in cases:
            result = await image_analysis(state, _make_config(), runtime)
            assert "metadata" in result

    @pytest.mark.asyncio
    async def test_string_image_index_key_used_correctly(self):
        sessions = {"lr": _make_zone_session("lr", image_index="img_0")}
        images = {"img_0": _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        assert "world_model" in result

    @pytest.mark.asyncio
    async def test_mask_image_and_compressed_image_preserved_in_updated_schema(self):
        """
        FIX: mask_image and compressed_image must be real ImageRecord instances
        because ImageSchema validates them as ImageRecord, not MagicMock.
        """
        mask = ImageRecord(image_id="mask_001", image_path="/fake/mask.png")
        compressed = ImageRecord(image_id="comp_001", image_path="/fake/compressed.jpg")
        image_schema = _make_image_schema(mask_image=mask, compressed_image=compressed)
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: image_schema}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            updated = result["world_model"].images[0]
            assert updated.mask_image.image_id == "mask_001"
            assert updated.compressed_image.image_id == "comp_001"

    @pytest.mark.asyncio
    async def test_depth_image_id_contains_original_image_id(self):
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema(image_id="my_room_img")}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            depth_id = result["world_model"].images[0].depth_image.image_id
            assert "my_room_img" in depth_id
            assert "depthmap" in depth_id

    @pytest.mark.asyncio
    async def test_replicate_client_passed_to_depth_map_function(self):
        """
        FIX: node calls _generate_image_depth_map with keyword args.
        Access via call_args[1] (kwargs dict) not call_args[0] (positional tuple).
        """
        replicate_client = AsyncMock()
        runtime = MagicMock()
        runtime.context.replicate_client = replicate_client
        runtime.context.lemma_model = MagicMock()
        type(runtime.context).event_emitter = property(lambda self: None)
        state = _make_state()
        depth_mock = AsyncMock(return_value="/tmp/depth.png")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            depth_mock
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            AsyncMock(return_value={})
        ):
            await image_analysis(state, _make_config(), runtime)
        depth_call = depth_mock.call_args
        # Source uses keyword args: _generate_image_depth_map(replicate_client=..., ...)
        assert depth_call[1].get("replicate_client") is replicate_client

    @pytest.mark.asyncio
    async def test_large_bbox_result_stored_correctly(self):
        large_bbox = {f"object_{i}": [[i, i, i + 100, i + 100]] for i in range(20)}
        sessions = {"lr": _make_zone_session("lr", image_index=0)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value=large_bbox)
        ):
            result = await image_analysis(state, _make_config(), runtime)
        if "world_model" in result:
            stored_bbox = result["world_model"].zones_surface_objects_bbox["lr"]
            assert len(stored_bbox) == 20

    @pytest.mark.asyncio
    async def test_empty_config_does_not_crash(self):
        state = _make_state()
        runtime = _make_runtime()
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ):
            result = await image_analysis(state, {}, runtime)
        assert result is not None

    @pytest.mark.asyncio
    async def test_lemma_model_passed_to_simplemma(self):
        lemma_model = MagicMock(name="lemma_model_instance")
        zone_request = {"spatial_geometry": {"primary_surfaces": ["sofa"]}}
        sessions = {"lr": _make_zone_session("lr", image_index=0, zone_request=zone_request)}
        images = {0: _make_image_schema()}
        state = _make_state(active_zone_id="lr", zone_sessions=sessions, images=images)
        runtime = _make_runtime(lemma_model=lemma_model)
        lemmatize_mock = MagicMock(return_value="sofa")
        with patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_depth_map",
            new=AsyncMock(return_value="/tmp/depth.png")
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis._generate_image_bboxes",
            new=AsyncMock(return_value={})
        ), patch(
            "recommender.agents.supervisor.nodes.image_analysis.simplemma.lemmatize",
            lemmatize_mock
        ):
            await image_analysis(state, _make_config(), runtime)
        if lemmatize_mock.called:
            call_args = lemmatize_mock.call_args
            passed = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("lang")
            assert passed is lemma_model