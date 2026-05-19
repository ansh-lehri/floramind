from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field
from recommender.agents.supervisor.state import WorldModel, InteractionState, SessionContext
from recommender.agents.tools.cores.plant_search import core_get_plants_inventory
from typing import Annotated


# 1. Define the input schema
class PlantSearchInput(BaseModel):
    user_query: str = Field(
        ..., 
        description=(
            "The exact, raw message from the user requesting plant ideas, specific plant information, "
            "or environmental filtering (e.g., 'What plants are good for a dark corner?', "
            "'Tell me about the Snake Plant', 'Find plants that survive well in Lucknow's climate')."
        )
    )


# Each tool becomes trivially thin — shown for one, same pattern for all 4
@tool(args_schema=PlantSearchInput)
async def get_plants_inventory(
    user_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    state: Annotated[dict, InjectedState],
    config: RunnableConfig,
) -> Command:
    """
    Searches the plant inventory to recommend suitable plants or retrieve details about a specific plant.
    
    WHAT IT DOES:
    This tool queries the database to find 'plant_candidates'. It filters based on the user's explicit 
    requests (e.g., lighting needs, pet safety, climate, aesthetic preferences) or pulls up biological/care 
    information if the user asks about a specific species. 
    
    CRITICAL PREREQUISITES - DO NOT CALL THIS TOOL UNLESS THE FOLLOWING IS MET:
    1. Zone Active: A specific target zone must be actively selected in the system state so the recommended 
       candidates can be saved to the correct room/area.
       
    WARNING: 
    - Do NOT use this tool to assign plants to specific coordinates (use the strategic placement tool).
    - Do NOT use this tool to scan an image for empty spots (use the placement identification tool).
    - This tool ONLY finds and lists potential plants. It does not place them.
    """

    context = config.get("configurable", {})['__pregel_runtime'].context
    world_model: WorldModel = state.get("world_model")
    interaction: InteractionState = state["interaction"]
    session_context = state["session"].model_dump(mode='json')

    final_result = await core_get_plants_inventory(
        user_query, world_model, interaction, session_context, context
    )

    if final_result.get("error") is not None:
        return Command(update={"messages": [ToolMessage(
            content=f"Plant search failed: {final_result['error']}",
            tool_call_id=tool_call_id
        )]})

    return Command(update={
        "world_model": WorldModel(plant_candidates={
            final_result["zone_id"]: final_result["plants_inventory"]
        }),
        "messages": [ToolMessage(
            content=f"Found {len(final_result['plants_inventory'])} plants",
            tool_call_id=tool_call_id
        )]
    })