import uuid
import logging
from langgraph.runtime import Runtime
from langchain_core.runnables import RunnableConfig

from recommender.subagents.image_inpaint.schema import (
    PlantImageInpaintSchema, ImageSchema, ImageRecord as ImageModel, RuntimeContext
)
from recommender.graph_schema import AgentError, ErrorSeverity, ErrorCode
from recommender.subagents.image_inpaint.services.inpainting_service import (
    InpaintingService, InpaintingConfig
)
from recommender.agents.events import InpaintSpotDoneEvent

logger = logging.getLogger("plant_recommender.inpaint.node")


async def inpainting(
    state: PlantImageInpaintSchema,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:

    # ── Runtime context ──────────────────────────────────────────────────────
    try:
        agent_name = runtime.context["agent_name"]
    except KeyError as e:
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name="unknown",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                details="agent_name is required in runtime context.",
            )
        }
    
    print("MISS")

    # ── Guard: need images to inpaint ────────────────────────────────────────
    plant_images = state.plant_inplacement_images
    if not plant_images:
        print("YES")
        return {
            "error": AgentError.from_logic(
                agent_name=agent_name,
                message="No plant images available to inpaint.",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
            )
        }

    # ── Resolve source image paths ───────────────────────────────────────────
    room_image_path = state.user_image.original_image.image_path
    depth_map_path  = (
        state.user_image.depth_image.image_path
        if state.user_image.depth_image else None
    )

    # ── Build spot dict: spot_id -> (PlantPotImage, StyleDefinition | None) ──
    style_definitions = state.plant_inplacement_style_definitions or {}
    spots = {
        spot_id: (plant_pot_image, style_definitions.get(spot_id))
        for spot_id, plant_pot_image in plant_images.items()
    }

    # ── Service setup ────────────────────────────────────────────────────────
    config = InpaintingConfig(
        output_dir=""
        #config["configurable"].get("inpainting_config",{})
        #**runtime.context.get("inpainting_config", {})
    )
    service = InpaintingService(config=config)

    logger.info("inpainting_started", extra={
        "event":       "inpainting_started",
        "agent_name":  agent_name,
        "spot_count":  len(spots),
        "spot_ids":    [str(s) for s in spots.keys()],
        "has_depth":   depth_map_path is not None,
    })

    # ── Run composite ────────────────────────────────────────────────────────
    try:
        output_path, spot_results = service.composite_all_spots(
            room_image_path=room_image_path,
            depth_map_path=depth_map_path,
            spots=spots,
            spot_surface_metadata=state.spot_surface_metadata,
        )
    except Exception as e:
        logger.error("inpainting_fatal_error", extra={
            "event":      "inpainting_fatal_error",
            "agent_name": agent_name,
            "detail":     str(e),
        })
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name=agent_name,
                code=ErrorCode.UNKNOWN,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"room_image_path": room_image_path},
            )
        }

    # ── Log per-spot results ─────────────────────────────────────────────────
    event_emitter = getattr(runtime.context, "event_emitter", None)
    if event_emitter:
        for r in spot_results:
            spot_id = r.spot_id
            spot_x, spot_y = (spot_id[0], spot_id[1]) if isinstance(spot_id, (tuple, list)) and len(spot_id) >= 2 else (0, 0)
            surface_name = state.spot_surface_metadata.get(spot_id, {}).get("surface", "")
            event_emitter.emit(
                InpaintSpotDoneEvent(zone_id="", spot_x=spot_x, spot_y=spot_y, surface_name=surface_name, success=r.success),
                source_node="inpainting",
            )

    failed  = [r for r in spot_results if not r.success]
    success = [r for r in spot_results if r.success]

    if failed:
        logger.warning("partial_inpainting_failure", extra={
            "event":          "partial_inpainting_failure",
            "agent_name":     agent_name,
            "failed_spots":   [str(r.spot_id) for r in failed],
            "succeeded_spots": [str(r.spot_id) for r in success],
            "failure_details": {str(r.spot_id): r.error_detail for r in failed},
        })

    if not success:
        return {
            "error": AgentError.from_logic(
                agent_name=agent_name,
                message="All spots failed during inpainting.",
                code=ErrorCode.UNKNOWN,
                severity=ErrorSeverity.HIGH,
                recoverable=False,
                context={"failures": {str(r.spot_id): r.error_detail for r in failed}},
            )
        }

    logger.info("inpainting_completed", extra={
        "event":        "inpainting_completed",
        "agent_name":   agent_name,
        "output_path":  output_path,
        "spots_ok":     len(success),
        "spots_failed": len(failed),
    })

    # ── Build inpainted ImageSchema ──────────────────────────────────────────
    inpainted_image = ImageSchema(
        original_image=ImageModel(
            image_id=f"inpainted_{uuid.uuid4().hex[:8]}",
            image_path=output_path,
            image_source="local",
        ),
        depth_image=None,
        mask_image=None,
    )

    print("IMAPAINTED IMAGE: : : :   ",inpainted_image)

    return {
        "inpainted_image": inpainted_image,
        "error": None,
    }


if __name__ == "__main__":

    import asyncio
    from recommender.graph_schema import ImageSchema, ImageRecord
    from recommender.subagents.image_inpaint.schema import PlantImageInpaintSchema, PlantPotDesignStyleDefinition, PotStyleDefinition, PlantStyleDefinition, PlantPotImageRecord
    async def main():

        state = PlantImageInpaintSchema(
            user_image = ImageSchema(
                original_image=ImageRecord(
                    image_id="user_img_123",
                    image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/bathroom-1.jpg",
                    image_source="local",
                ),
                depth_image=ImageRecord(
                            image_id=f"depth_320_90_{uuid.uuid4().hex[:6]}",
                            image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/replicate-prediction-202kcg0371rga0cw561vz9vcpm.png",
                            image_source="local",
                        ),
                mask_image=None,

            ),
            plant_inplacement_style_definitions = {
                (600,360): PlantPotDesignStyleDefinition(
                    pot_style = PotStyleDefinition(
                        pot_description="",
                        pot_base_size=10,
                        pot_height=50
                    ),
                    plant_style = PlantStyleDefinition(
                        plant_description="An upright Zamioculcas zamiifolia plant",
                        plant_leaf_width=5,
                        plant_height=15
                    )
                )
            },
            plant_inplacement_images = {
                (600,360): PlantPotImageRecord(
                    plant_pot_image=ImageSchema(
                        original_image=ImageRecord(
                            image_id=f"generated_320_90_{uuid.uuid4().hex[:6]}",
                            image_path="/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/recommender/outputs/generated_plant_images/spot_320_90_4bb9a967.png",
                            image_source="local",
                        ),
                        depth_image=None,
                        mask_image=None,
                    )
                )
            },
            spot_surface_metadata = {
                (600,360): {
                    "surface": "desk",
                    "surface_size": 120,
                    "spot_description": "",
                    "radius": 25,
                }
            }
        )

        ansh = await inpainting(
            state = state,
            runtime = Runtime(
                context = {
                    "agent_name": "test_agent",
                }
            )
        )


        print(ansh)


    asyncio.run(main())