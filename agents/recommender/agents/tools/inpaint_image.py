from langchain_core.tools import tool
from langchain_core.messages import ToolMessage
from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from langgraph.types import Command
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field
from recommender.agents.supervisor.state import WorldModel, InteractionState
from recommender.data_schemas_enums.user_schema import ZoneRequest
from recommender.agents.tools.cores.inpaint import core_perform_inpaint
from typing import Annotated

# 1. Define the input schema
class InpaintInput(BaseModel):
    user_query: str = Field(
        ..., 
        description=(
            "The exact, raw message from the user requesting the visual render "
            "(e.g., 'Show me what it looks like', 'Render the monstera by the window', 'Do it')."
        )
    )

@tool(args_schema=InpaintInput)
async def perform_inpaint(
    user_query: str,
    tool_call_id: Annotated[str, InjectedToolCallId],
    state: Annotated[dict, InjectedState],
    config: RunnableConfig,
) -> Command:
    """
    Generates a visual rendering (inpainting) of the selected plants into the user's space.
    
    CRITICAL PREREQUISITES - DO NOT CALL THIS TOOL UNLESS ALL 3 CONDITIONS ARE MET:
    1. Zone Active: A specific target zone is actively selected in the system state.
    2. Plants Decided: The exact plant(s) to be placed have been finalized.
    3. Spots Calculated: The precise placement details (exact coordinates and size/radius in cm or px) 
       for each plant are already established in the system's knowledge/state.
    
    WARNING: This tool DOES NOT calculate spots or pick plants. It only renders based on existing 
    data. If the coordinates, spot sizes, or plant selections are missing or ambiguous, DO NOT 
    call this tool. Instead, use the appropriate tools to find spots/recommend plants, or ask 
    the user for clarification first.
    """
    context = config.get("configurable", {})['__pregel_runtime'].context
    world_model: WorldModel = state.get("world_model")
    interaction: InteractionState = state["interaction"]
    session_context = state["session"].model_dump(mode='json')

    final_result = await core_perform_inpaint(
        user_query, world_model, interaction, session_context, context
    )

    if final_result is None or final_result.get("error") is not None:
        return Command(update={"messages": [ToolMessage(
            content=f"Inpainting failed: {final_result.get('error') if final_result else 'No result returned'}",
            tool_call_id=tool_call_id
        )]})

    current_zone_id = ZoneRequest.model_validate(interaction.current_zone).zone_id

    return Command(update={
        "world_model": WorldModel(inpainted_images={
            current_zone_id: final_result["inpainted_image"]
        }),
        "messages": [ToolMessage(
            content=f"Inpainting complete. Visual render generated for zone {current_zone_id}.",
            tool_call_id=tool_call_id
        )]
    })
        
