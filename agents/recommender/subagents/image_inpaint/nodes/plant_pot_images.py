import asyncio
import logging
import os

from langgraph.runtime import Runtime
from langchain_core.runnables import RunnableConfig

from recommender.replicate.replicate_client import ReplicateClient
from recommender.subagents.image_inpaint.schema import (
    PlantImageInpaintSchema, PlantPotImageRecord, RuntimeContext
)
from recommender.graph_schema import AgentError, ErrorSeverity, ErrorCode
from recommender.subagents.image_inpaint.services.plant_pot_image_generation import (
    ImageGenerationService, ImageGenerationConfig
)

logger = logging.getLogger("plant_recommender.inpaint.node")


async def _generate_spot(
    service: ImageGenerationService,
    spot_id: tuple[int, int],
    definition,
    agent_name: str,
) -> tuple[tuple[int, int], PlantPotImageRecord | AgentError]:
    """Thin wrapper: calls service, logs lifecycle events."""

    logger.info("image_generation_started", extra={
        "event":      "image_generation_started",
        "agent_name": agent_name,
        "spot_id":    spot_id,
    })

    # service now returns PlantPotImage | AgentError directly
    result = await service.generate(spot_id, definition, agent_name)

    if isinstance(result, PlantPotImageRecord):
        logger.info("image_generation_completed", extra={
            "event":      "image_generation_completed",
            "agent_name": agent_name,
            "spot_id":    spot_id,
            "image_path": result.plant_pot_image.original_image.image_path,
        })
    else:
        logger.warning("image_generation_failed", extra={
            "event":      "image_generation_failed",
            "agent_name": agent_name,
            "spot_id":    spot_id,
            "code":       result.code,
            "message":    result.message,
            "recoverable": result.recoverable,
        })

    return spot_id, result


async def get_plant_pot_images(
    state: PlantImageInpaintSchema,
    config: RunnableConfig,
    runtime: Runtime[RuntimeContext],
) -> dict:

    # ── Runtime context ──────────────────────────────────────────────────────
    try:
        agent_name      = runtime.context["agent_name"]
        replicate_token = os.environ.get("REPLICATE_API_TOKEN")
    except KeyError as e:
        print("PPPPP")
        return {
            "error": AgentError.from_exception(
                exc=e,
                agent_name="unknown",
                code=ErrorCode.MISSING_INPUT,
                severity=ErrorSeverity.FATAL,
                recoverable=False,
                context={"missing_key": str(e)},
                details="agent_name and replicate_api_token are required in runtime context.",
            )
        }

    # ── Service setup ────────────────────────────────────────────────────────
    config = ImageGenerationConfig(
        model = config["configurable"].get("image_genration_model","bytedance/seedream-4")
    )
    service = ImageGenerationService(
        replicate_client=ReplicateClient(api_token=replicate_token),
        config=config,
    )

    style_definitions = state.plant_inplacement_style_definitions or {}
    existing_images   = state.plant_inplacement_images or {}
    all_spot_ids      = style_definitions.keys() | existing_images.keys()

    # ── Classify spots ───────────────────────────────────────────────────────
    final_images      = dict(existing_images)
    spots_to_generate = []

    for spot_id in all_spot_ids:
        if spot_id in existing_images:
            pass
        elif spot_id in style_definitions:
            spots_to_generate.append(spot_id)
        else:
            logger.info("spot_skipped", extra={
                "event":      "spot_skipped",
                "agent_name": agent_name,
                "spot_id":    spot_id,
                "reason":     "neither image nor style definition provided",
            })

    if not spots_to_generate:
        print("PATREON")
        return {"plant_inplacement_images": final_images, "error": None}

    # ── Concurrent generation ────────────────────────────────────────────────
    tasks = [
        _generate_spot(service, spot_id, style_definitions[spot_id], agent_name)
        for spot_id in spots_to_generate
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    generation_errors = {}
    for res in results:
        if isinstance(res, Exception):
            # truly unexpected — unhandled exception escaped _generate_spot
            logger.error("spot_unexpected_exception", extra={
                "event":  "spot_unexpected_exception",
                "detail": str(res),
            })
            generation_errors[("unknown",)] = AgentError.from_exception(
                exc=res,
                agent_name=agent_name,
                code=ErrorCode.UNKNOWN,
                severity=ErrorSeverity.MEDIUM,
                recoverable=False,
            )
            continue

        spot_id, value = res
        if isinstance(value, AgentError):
            generation_errors[spot_id] = value
        else:
            final_images[spot_id] = value

    # ── Failure policy: partial success allowed, hard-fail only if all failed ─
    if generation_errors:
        logger.warning("partial_generation_failure", extra={
            "event":            "partial_generation_failure",
            "agent_name":       agent_name,
            "failed_spots":     [str(s) for s in generation_errors.keys()],
            "succeeded_spots":  [str(s) for s in final_images.keys()],
        })
        if not final_images:
            _, first_error = next(iter(generation_errors.items()))
            return {"error": first_error}

    return {
        "plant_inplacement_images": final_images, "error": None
    }


if __name__ == "__main__":

    from recommender.graph_schema import ImageSchema, Image
    from recommender.subagents.image_inpaint.schema import PlantImageInpaintSchema, PlantPotDesignStyleDefinition, PotStyleDefinition, PlantStyleDefinition
    async def main():

        state = PlantImageInpaintSchema(
            user_image = ImageSchema(
                original_image=ImageRecord(
                    image_id="user_img_123",
                    image_path="/path/to/user/image.jpg",
                    image_source="local",
                ),
                depth_image=None,
                mask_image=None,

            ),
            plant_inplacement_style_definitions = {
                (320,90): PlantPotDesignStyleDefinition(
                    pot_style = PotStyleDefinition(
                        pot_description="",
                        pot_base_size=10,
                        pot_height=20
                    ),
                    plant_style = PlantStyleDefinition(
                        plant_description="An upright Zamioculcas zamiifolia plant",
                        plant_leaf_width=5,
                        plant_height=15
                    )
                )
            }
        )

        await get_plant_pot_images(
            state = state,
            runtime = Runtime(
                context = {
                    "agent_name": "test_agent",
                    "image_generation_config": {
                        "model": "bytedance/seedream-4",
                        "output_dir": "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/recommender/outputs/generated_plant_images",
                        "download_timeout": 300
                    }
                }
            )
        )


    asyncio.run(main())