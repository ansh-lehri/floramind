import json
import logging
import simplemma

from langchain_core.runnables import RunnableConfig
from langgraph.runtime import Runtime

from recommender.agents.supervisor.schema import RuntimeContext
from recommender.agents.supervisor.state import (
    ExecutionMetadata,
    InteractionState,
    SupervisorState,
    WorldModel,
    ZoneSession,
)
from recommender.graph_schema import (
    AgentError,
    ErrorCode,
    ErrorSeverity,
    ImageRecord,
    ImageSchema,
)
from recommender.agents.events import ImageAnalysisStartedEvent, ImageAnalysisCompleteEvent
from recommender.graph_schema import ImageRecord
from recommender.replicate.models import ReplicateError, ReplicateResult
from recommender.replicate.replicate_client import ReplicateClient
from recommender.replicate.utils import save_replicate_output

logger = logging.getLogger(__name__)

AGENT_NAME = "image_analysis"
DEPTH_MAP_MODEL = "zedge/zoedepth:fd85428545f04150f59856dab2a51a7be2ca5003a331920b0e4303b17b411332"
BBOX_MODEL = "franz-biz/yolo-world-xl:fd1305d3fc19e81540542f51c2530cf8f393e28cc6ff4976337c3e2b75c7c292"
DEFAULT_OUTPUT_DIR = "/tmp/plant_depth_maps"


def _error_return(error: AgentError) -> dict:
    return {
        "metadata": ExecutionMetadata(
            errors_log=[error.model_dump()],
            tools_called=[AGENT_NAME],
        )
    }


async def _generate_image_depth_map(
    replicate_client: ReplicateClient,
    image_path: str,
    output_dir: str,
) -> str:
    """Generate a depth map for the given image. Returns the saved file path, or '' on failure."""
    image_file_name = image_path.split("/")[-1]
    depth_map_filename = f"{image_file_name}_depth_map.png"

    try:
        result: ReplicateResult | ReplicateError = await replicate_client.run_async(
            model=DEPTH_MAP_MODEL,
            input_payload={"image": open(image_path, "rb")},
        )
        if isinstance(result, ReplicateError):
            logger.warning(
                "Depth map model returned error for %s: %s", image_path, result.detail
            )
            return ""

        save_replicate_output(
            result=result,
            output_dir=output_dir,
            filename=depth_map_filename,
        )
        return f"{output_dir}/{depth_map_filename}"

    except Exception:
        logger.exception("Unexpected error generating depth map for %s", image_path)
        return ""


async def _generate_image_bboxes(
    replicate_client: ReplicateClient,
    image_path: str,
    objects_to_box: list[str],
) -> dict:
    """Generate bounding boxes for the specified objects in the image. Returns {} on failure or empty input."""
    if not objects_to_box:
        return {}

    try:
        result: ReplicateResult | ReplicateError = await replicate_client.run_async(
            model=BBOX_MODEL,
            input_payload={
                "input_media": open(image_path, "rb"),
                "class_names": ",".join(objects_to_box),
                "score_thr": 0.05,
                "return_json": True,
            },
        )
        if isinstance(result, ReplicateError):
            logger.warning(
                "BBox model returned error for %s: %s", image_path, result.detail
            )
            return {}

        return json.loads(result.output["json_str"])

    except Exception:
        logger.exception("Unexpected error generating bboxes for %s", image_path)
        return {}


async def image_analysis(
    state: SupervisorState,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:
    interaction_state: InteractionState = state["interaction"]
    world_model: WorldModel = state["world_model"]
    active_zone_id: str = interaction_state.active_zone_id
    zone_session: ZoneSession | None = (world_model.zone_sessions or {}).get(active_zone_id)
    if zone_session is None:
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message=f"No ZoneSession found for active zone '{active_zone_id}'.",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"active_zone_id": active_zone_id},
            )
        )
    zone_image_index = zone_session.image_index

    zone_image_schema: ImageSchema | None = (
        world_model.images.get(zone_image_index) if world_model.images else None
    )
    if zone_image_schema is None:
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message=f"No ImageSchema found for zone '{active_zone_id}' at index '{zone_image_index}'.",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"active_zone_id": active_zone_id, "image_index": zone_image_index},
            )
        )

    original_image: ImageRecord = zone_image_schema.original_image
    if original_image.image_analysed:
        logger.info("Image '%s' already analysed — skipping.", original_image.image_id)
        return {}

    try:
        lemma_client = runtime.context.lemma_model
        replicate_client: ReplicateClient = runtime.context.replicate_client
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
        event_emitter.emit(
            ImageAnalysisStartedEvent(zone_id=active_zone_id or ""),
            source_node=AGENT_NAME,
        )

    output_dir: str = (
        config.get("configurable", {}).get("image_output_dir", DEFAULT_OUTPUT_DIR)
    )

    # ── Depth map ────────────────────────────────────────────────────────────

    depth_map_path = await _generate_image_depth_map(
        replicate_client=replicate_client,
        image_path=original_image.image_path,
        output_dir=output_dir,
    )
    if not depth_map_path:
        return _error_return(
            AgentError.from_logic(
                agent_name=AGENT_NAME,
                message=f"Depth map generation failed for image '{original_image.image_id}'.",
                code=ErrorCode.EXTERNAL_SERVICE_FAILED,
                severity=ErrorSeverity.MEDIUM,
                recoverable=True,
                context={
                    "image_id": original_image.image_id,
                    "image_path": original_image.image_path,
                },
            )
        )

    depth_image = ImageRecord(
        image_id=f"{original_image.image_id}_depthmap",
        image_path=depth_map_path,
    )

    # ── Bounding boxes ───────────────────────────────────────────────────────

    zone_request: dict | None = zone_session.zone_request or world_model.current_extraction
    objects_to_bbox: list[str] = []

    if zone_request is not None and zone_request != {}:
        try:
            primary_surfaces: list = (
                zone_request
                .get("spatial_geometry", {})
                .get("primary_surfaces", [])
            )
            objects_to_bbox = list({
                simplemma.lemmatize(surface, lemma_client)
                for surface in primary_surfaces
                if isinstance(surface, str) and surface.strip()
            })
        except Exception:
            logger.warning(
                "Failed to lemmatize surface objects for zone '%s'; proceeding without bbox classes.",
                active_zone_id,
                exc_info=True,
            )

    image_bboxes: dict = await _generate_image_bboxes(
        replicate_client=replicate_client,
        image_path=original_image.image_path,
        objects_to_box=objects_to_bbox,
    )

    # ── Build state update ───────────────────────────────────────────────────

    updated_image_schema = ImageSchema(
        original_image=original_image.model_copy(update={"image_analysed": True}),
        depth_image=depth_image,
        mask_image=zone_image_schema.mask_image,
        compressed_image=zone_image_schema.compressed_image,
    )

    if event_emitter:
        # Count unique surface names detected in bboxes as proxy for surface_count
        surface_count = len(image_bboxes) if isinstance(image_bboxes, dict) else 0
        event_emitter.emit(
            ImageAnalysisCompleteEvent(zone_id=active_zone_id or "", surface_count=surface_count),
            source_node=AGENT_NAME,
        )


    print("TESTSTST: : :     ",{**world_model.images, zone_image_index: updated_image_schema})
    return {
        "world_model": WorldModel(
            images={**world_model.images, zone_image_index: updated_image_schema},
            zones_surface_objects_bbox={active_zone_id: image_bboxes},
        ),
        "metadata": ExecutionMetadata(tools_called=[AGENT_NAME]),
    }
