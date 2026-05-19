from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.data_schemas_enums.user_schema import *
from recommender.subagents.image_inpaint.schema import PlantImageInpaintSchema, RuntimeContext
from recommender.graph_schema import ImageSchema
from langgraph.runtime import Runtime


from typing import Any


async def data_quality_checker(
    state: PlantImageInpaintSchema,
    runtime: Runtime[RuntimeContext]
):
    
    try:
        agent_name = runtime.context["agent_name"]
    except Exception as error:
        return {
            "error": AgentError.from_logic(
                agent_name = agent_name,
                message = f"Error while extracting necessary connections from runtime context: {str(error)}",
                severity = ErrorSeverity.HIGH,
                code = ErrorCode.MISSING_INPUT,
                details = f"agent_name is required in runtime context."
            )
        }
    
    user_image: ImageSchema = state.user_image
    