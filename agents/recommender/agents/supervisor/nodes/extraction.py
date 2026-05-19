import io
import logging
import os

from google import genai
from google.genai import types
from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime
from PIL import Image as PILImage
from typing import List

from recommender.agents.supervisor.schema import RuntimeContext
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SessionContext,
    SupervisorState,
    TurnExtraction,
    WorldModel,
)
from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult
from recommender.graph_schema import (
    AgentError,
    ErrorCode,
    ErrorSeverity,
    ImageSchema,
)
from recommender.agents.events import ExtractionStartedEvent, ExtractionCompleteEvent

logger = logging.getLogger(__name__)

AGENT_NAME = "user_query_schema_extraction"
GEMINI_MODEL = "gemini-2.0-flash"


def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }


def _prepare_image_for_gemini(image_path: str) -> types.Part:
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"Image not found: {image_path}")

    with PILImage.open(image_path) as img:
        if max(img.size) > 1024:
            img.thumbnail((1024, 1024))

        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=85)
        image_bytes = buf.getvalue()

    return types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg")


async def user_query_schema_extraction(
    state: SupervisorState,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:
    # ── Runtime context ───────────────────────────────────────────────────────

    try:
        mcp_client = runtime.context.mcp_client
        llm_registry = runtime.context.llm_registry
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
        event_emitter.emit(ExtractionStartedEvent(), source_node=AGENT_NAME)

    # ── State ────────────────────────────────────────────────────────────────

    world_model: WorldModel = state["world_model"]
    images: dict[str, ImageSchema] | None = world_model.images

    if not images:
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message="No images available in world_model for extraction.",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.HIGH,
                recoverable=True,
            )
        )

    user_query: str = state["messages"][-1].content
    existing_zone_ids = list((world_model.zone_sessions or {}).keys())

    # ── LLM client ───────────────────────────────────────────────────────────

    try:
        llm_client = await llm_registry.get_llm({
            "model_provider": "gemini",
            "model_name": GEMINI_MODEL,
            "model_interface_framework_type": "gemini",
            "temperature": 0.1,
        })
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

    # ── Image preparation ────────────────────────────────────────────────────

    image_parts: List[types.Part] = []
    for image_idx, image_schema in images.items():
        image_path = image_schema.original_image.image_path
        try:
            image_parts.append(_prepare_image_for_gemini(image_path))
        except Exception:
            logger.warning(
                "Failed to prepare image at '%s' (index %s) — skipping.",
                image_path,
                image_idx,
                exc_info=True,
            )

    # ── System prompt ─────────────────────────────────────────────────────────

    try:
        system_prompt = await mcp_client.get_prompt(
            prompt_name="user_query_schema_extraction_sys_prompt",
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
                context={"prompt_name": "user_query_schema_extraction_sys_prompt"},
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
                context={"prompt_name": "user_query_schema_extraction_sys_prompt"},
            )
        )

    # ── LLM call ─────────────────────────────────────────────────────────────

    user_content_payload: List[types.Part | str] = [
        *image_parts,
        "Analyze these images based on the schema.",
        f"User Note: {user_query}",
        f"existing_zone_ids: {existing_zone_ids}",
    ]

    try:
        response = await llm_client.ainvoke(
            user_content_payload,
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=MultiZoneExtractionResult,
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

    # ── Response parsing ─────────────────────────────────────────────────────

    try:
        parsed = response.raw_response.parsed.model_dump(mode="json")
    except Exception as exc:
        return _error_return(
            AgentError.from_exception(
                exc=exc,
                agent_name=AGENT_NAME,
                code=ErrorCode.PARSING_FAILED,
                severity=ErrorSeverity.HIGH,
                recoverable=True,
                context={"response_type": type(response).__name__},
            )
        )

    if event_emitter:
        zones = parsed.get("zones", []) if isinstance(parsed, dict) else []
        global_constraints = parsed.get("global_constraints") if isinstance(parsed, dict) else None
        event_emitter.emit(
            ExtractionCompleteEvent(
                zone_count=len(zones),
                has_global_constraints=bool(global_constraints),
            ),
            source_node=AGENT_NAME,
        )

    return {
        "turn_extraction": TurnExtraction(raw_result=parsed),
        "metadata": ExecutionMetadata(llm_calls=1, tools_called=[AGENT_NAME]),
    }


if __name__ == "__main__":

    import asyncio
    from langchain_core.messages import HumanMessage
    from mcp_client_ops import MCPClients, FastMCPClientOps
    from llm_interface.llm_registry import get_llm_registry
    from recommender.graph_schema import ImageRecord

    async def main():
        state = SupervisorState(
            messages=[HumanMessage("Recommend plants for given rooms. I have pets.")],
            session=SessionContext(user_id="U2"),
            interaction=InteractionState(),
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
            registry.get_llm({
                "model_provider": "gemini",
                "model_name": GEMINI_MODEL,
                "model_interface_framework_type": "gemini",
                "temperature": 0.1,
            })
        )

        result = await user_query_schema_extraction(
            state=state,
            config={},
            runtime=RuntimeContext(
                lemma_model=None,
                replicate_client=None,
                mcp_client=fastmcp_client_ops,
                llm_registry=registry,
            ),
        )
        print(result)

    asyncio.run(main())
