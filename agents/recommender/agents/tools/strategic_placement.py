from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.agents.tools.cores.strategic_placement import core_get_plant_pot_recommendation_for_spots
from typing import Annotated


# 1. Define the input schema
class StrategicPlacementInput(BaseModel):
    user_query: str = Field(
        ..., 
        description=(
            "The exact, raw message from the user requesting plant assignments to specific spots "
            "(e.g., 'Which plant should go on the table?', 'Put the Monstera in the corner', 'Decide where these plants should go')."
        )
    )
    

@tool(args_schema=StrategicPlacementInput)
async def get_plant_pot_recommendation_for_spots(
    user_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    state: Annotated[dict, InjectedState],
    config: RunnableConfig,
) -> Command:
    """
    Assigns specific plants and pots to verified physical placement spots within the room.
    
    WHAT IT DOES:
    This tool acts as the strategic matchmaker. It takes the available placement spots (coordinates, sizes) 
    and the available plant inventory/recommendations, and decides exactly which plant/pot combination 
    belongs in which specific spot based on aesthetic and spatial logic.
    
    CRITICAL PREREQUISITES - DO NOT CALL THIS TOOL UNLESS ALL 3 CONDITIONS ARE MET:
    1. Zone Active: A specific target zone is actively selected in the system state.
    2. Spots Identified: The precise placement spots MUST already be calculated and stored in the 
       system state. This includes the exact spatial coordinates (x, y) and the radius/size constraints 
       (in cm and px) for the surfaces.
    3. Plants Available: The system MUST already have a list of recommended or available plants to 
       choose from.
       
    WARNING: Do NOT use this tool to find spots in an image (use the placement identification tool instead), 
    and do NOT use this tool to generate/render the final image (use the inpainting tool instead). 
    If you lack coordinates or a plant list, you must acquire them before calling this tool.
    """
    context = config.get("configurable", {})['__pregel_runtime'].context
    world_model: WorldModel = state.get("world_model")
    interaction: InteractionState = state["interaction"]
    session_context = state["session"].model_dump(mode='json')

    final_result = await core_get_plant_pot_recommendation_for_spots(
        user_query, world_model, interaction, session_context, context
    )

    if final_result is None or final_result.get("error") is not None:
        return Command(update={"messages": [ToolMessage(
            content=f"Strategic placement failed: {final_result.get('error') if final_result else 'No result returned'}",
            tool_call_id=tool_call_id
        )]})

    current_zone_id = ZoneRequest.model_validate(interaction.current_zone).zone_id

    return Command(update={
        "world_model": WorldModel(plant_placement={
            current_zone_id: final_result["plant_placement"]
        }),
        "messages": [ToolMessage(
            content=f"Plant and pot recommendations assigned to spots for zone {current_zone_id}.",
            tool_call_id=tool_call_id
        )]
    })