from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from pydantic import BaseModel, Field
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.agents.tools.cores.placement_identification import core_perform_placement_identification
from typing import Annotated


class PlacementIdentificationInput(BaseModel):
    user_query: str = Field(
        ..., 
        description=(
            "The exact, raw message from the user requesting spatial analysis or spot detection "
            "(e.g., 'Where can I put plants in this room?', 'Find some spots for pots', 'Analyze the room')."
        )
    )


@tool(args_schema=PlacementIdentificationInput)
async def perform_placement_identification(
    user_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    state: Annotated[dict, InjectedState],
    config: RunnableConfig,
) -> Command:
    """
    Analyzes an uploaded image of the user's room (zone) to detect viable, physically accurate 
    placement spots for plants (e.g., floors, tables, shelves, islands).
    
    WHAT IT DOES:
    This tool extracts geometric data, coordinates (x, y), surface types, and spatial scale 
    (radius/size) from the image. It saves these 'placement_slots' into the system's world model 
    so that plants can later be recommended for or rendered into these exact spots.
    
    CRITICAL PREREQUISITES - DO NOT CALL THIS TOOL UNLESS BOTH CONDITIONS ARE MET:
    1. Zone Active: A specific target zone is actively selected in the system state.
    2. IMAGE UPLOADED (MANDATORY): The system MUST already have an image of the current zone 
       provided by the user. 
       
    WARNING: You cannot detect spots in a room you cannot see. If there is NO image 
    associated with the current zone, DO NOT call this tool. Instead, ask the user to upload 
    a photo of the space first.
    """
    context = config.get("configurable", {})['__pregel_runtime'].context
    world_model: WorldModel = state.get("world_model")
    interaction: InteractionState = state["interaction"]
    session_context = state["session"].model_dump(mode='json')

    final_result = await core_perform_placement_identification(
        user_query, world_model, interaction, session_context, context
    )

    if final_result is None or final_result.get("error") is not None:
        return Command(update={"messages": [ToolMessage(
            content=f"Placement identification failed: {final_result.get('error') if final_result else 'No result returned'}",
            tool_call_id=tool_call_id
        )]})

    current_zone_id = ZoneRequest.model_validate(interaction.current_zone).zone_id

    return Command(update={
        "world_model": WorldModel(placement_slots={
            current_zone_id: final_result["placement_slots"].model_dump(mode="json")
        }),
        "messages": [ToolMessage(
            content=f"Placement spots detected for zone {current_zone_id}.",
            tool_call_id=tool_call_id
        )]
    })