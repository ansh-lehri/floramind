from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.agents.tools.cores.inpaint import core_perform_inpaint
from recommender.agents.tools.cores.placement_identification import core_perform_placement_identification
from recommender.agents.tools.cores.strategic_placement import core_get_plant_pot_recommendation_for_spots
from recommender.agents.tools.cores.plant_search import core_get_plants_inventory
from recommender.agents.events import (
    PipelineStartedEvent,
    PipelineStepCompleteEvent,
    PipelineCompleteEvent,
    PipelineErrorEvent,
)
from typing import Annotated

# 1. Define the input schema
class FullPipelineInput(BaseModel):
    user_query: str = Field(
        ..., 
        description=(
            "The exact, raw message from the user requesting a complete aesthetic recommendation for their space "
            "(e.g., 'What plants would look good in this room?', 'Recommend and place some plants for me here', "
            "'Make this space greener')."
        )
    )


@tool(args_schema=FullPipelineInput)
async def run_full_plant_recommendation_pipeline(
    user_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    state: Annotated[dict, InjectedState],
    config: RunnableConfig,
) -> Command:
    """
    Executes the complete, end-to-end plant recommendation and aesthetic placement pipeline 
    (Search -> Detect Spots -> Assign -> Render Inpainting) in a single action.
    
    WHEN TO USE THIS TOOL (The "Magic Button"):
    Use this tool when the user makes a broad, open-ended request for plant recommendations 
    for their space AND they have provided an image. The platform assumes that users asking 
    for recommendations for a room inherently want to see them aesthetically placed.
    
    CRITICAL PREREQUISITES - DO NOT CALL UNLESS BOTH ARE MET:
    1. Zone Active: A specific target zone is actively selected.
    2. IMAGE UPLOADED (MANDATORY): The system MUST already have an image of the current zone. 
       You cannot run a visual pipeline without a photo.
       
    WHEN *NOT* TO USE THIS TOOL (Use individual tools instead):
    - NO IMAGE: If the user just wants text recommendations and hasn't uploaded a photo, use 
      `get_plants_inventory` instead.
    - SPECIFIC REQUESTS: If the user already knows exactly which plants they want and just 
      needs them rendered, DO NOT use this pipeline. Use the individual placement and 
      inpainting tools.
    - REVISIONS: If the user says "Change the pot color" or "Move that plant to the left", 
      DO NOT run this full pipeline again. Use the specific individual tool to adjust the state.
    """
    context = config.get("configurable", {})['__pregel_runtime'].context
    world_model: WorldModel = state.get("world_model")
    interaction: InteractionState = state["interaction"]
    session_context = state["session"].model_dump(mode='json')
    current_zone_id = ZoneRequest.model_validate(interaction.current_zone).zone_id
    event_emitter = getattr(context, "event_emitter", None)
    TOTAL_STEPS = 4

    if event_emitter:
        event_emitter.emit(
            PipelineStartedEvent(zone_id=current_zone_id, total_steps=TOTAL_STEPS),
            source_node="pipeline_tool",
        )

    # Step 1: Plant Search
    plant_search_result = await core_get_plants_inventory(
        user_query, world_model, interaction, session_context, context
    )
    if plant_search_result is None or plant_search_result.get("error") is not None:
        if event_emitter:
            event_emitter.emit(
                PipelineErrorEvent(zone_id=current_zone_id, failed_step="plant_search",
                                   error_msg=str(plant_search_result.get("error") if plant_search_result else "No result")),
                source_node="pipeline_tool",
            )
        return Command(update={"messages": [ToolMessage(
            content=f"Pipeline failed at plant search: {plant_search_result.get('error') if plant_search_result else 'No result'}",
            tool_call_id=tool_call_id
        )]})
    world_model = world_model.model_copy(update={
        "plant_candidates": {current_zone_id: plant_search_result["plants_inventory"]}
    })
    if event_emitter:
        event_emitter.emit(
            PipelineStepCompleteEvent(zone_id=current_zone_id, step_name="plant_search", steps_done=1, total_steps=TOTAL_STEPS),
            source_node="pipeline_tool",
        )

    # Step 2: Placement Spot Detection
    placement_detection_result = await core_perform_placement_identification(
        user_query, world_model, interaction, session_context, context
    )
    if placement_detection_result is None or placement_detection_result.get("error") is not None:
        if event_emitter:
            event_emitter.emit(
                PipelineErrorEvent(zone_id=current_zone_id, failed_step="placement_detection",
                                   error_msg=str(placement_detection_result.get("error") if placement_detection_result else "No result")),
                source_node="pipeline_tool",
            )
        return Command(update={"messages": [ToolMessage(
            content=f"Pipeline failed at placement detection: {placement_detection_result.get('error') if placement_detection_result else 'No result'}",
            tool_call_id=tool_call_id
        )]})
    world_model = world_model.model_copy(update={
        "placement_slots": {current_zone_id: placement_detection_result["placement_slots"].model_dump(mode="json")}
    })
    if event_emitter:
        event_emitter.emit(
            PipelineStepCompleteEvent(zone_id=current_zone_id, step_name="placement_detection", steps_done=2, total_steps=TOTAL_STEPS),
            source_node="pipeline_tool",
        )

    # Step 3: Strategic Plant & Pot Assignment
    plant_pot_assignment_result = await core_get_plant_pot_recommendation_for_spots(
        user_query, world_model, interaction, session_context, context
    )
    if plant_pot_assignment_result is None or plant_pot_assignment_result.get("error") is not None:
        if event_emitter:
            event_emitter.emit(
                PipelineErrorEvent(zone_id=current_zone_id, failed_step="plant_pot_assignment",
                                   error_msg=str(plant_pot_assignment_result.get("error") if plant_pot_assignment_result else "No result")),
                source_node="pipeline_tool",
            )
        return Command(update={"messages": [ToolMessage(
            content=f"Pipeline failed at plant-pot assignment: {plant_pot_assignment_result.get('error') if plant_pot_assignment_result else 'No result'}",
            tool_call_id=tool_call_id
        )]})
    world_model = world_model.model_copy(update={
        "plant_placement": {current_zone_id: plant_pot_assignment_result["plant_placement"]}
    })
    if event_emitter:
        event_emitter.emit(
            PipelineStepCompleteEvent(zone_id=current_zone_id, step_name="plant_pot_assignment", steps_done=3, total_steps=TOTAL_STEPS),
            source_node="pipeline_tool",
        )

    # Step 4: Visual Inpainting
    inpainting_result = await core_perform_inpaint(
        user_query, world_model, interaction, session_context, context
    )
    if inpainting_result is None or inpainting_result.get("error") is not None:
        if event_emitter:
            event_emitter.emit(
                PipelineErrorEvent(zone_id=current_zone_id, failed_step="visual_inpainting",
                                   error_msg=str(inpainting_result.get("error") if inpainting_result else "No result")),
                source_node="pipeline_tool",
            )
        return Command(update={"messages": [ToolMessage(
            content=f"Pipeline failed at visual inpainting: {inpainting_result.get('error') if inpainting_result else 'No result'}",
            tool_call_id=tool_call_id
        )]})
    if event_emitter:
        event_emitter.emit(
            PipelineStepCompleteEvent(zone_id=current_zone_id, step_name="visual_inpainting", steps_done=4, total_steps=TOTAL_STEPS),
            source_node="pipeline_tool",
        )
        event_emitter.emit(
            PipelineCompleteEvent(zone_id=current_zone_id),
            source_node="pipeline_tool",
        )

    return Command(update={
        "world_model": WorldModel(
            plant_candidates={current_zone_id: plant_search_result["plants_inventory"]},
            placement_slots={current_zone_id: placement_detection_result["placement_slots"].model_dump(mode="json")},
            plant_placement={current_zone_id: plant_pot_assignment_result["plant_placement"]},
            inpainted_images={current_zone_id: inpainting_result["inpainted_image"]}
        ),
        "messages": [ToolMessage(
            content="Full pipeline complete. Plants recommended, placed, and rendered into the zone image.",
            tool_call_id=tool_call_id
        )]
    })