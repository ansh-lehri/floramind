from recommender.graph_schema import AgentError, ErrorCode, ErrorSeverity
from recommender.data_schemas_enums.user_schema import *
from recommender.subagents.image_inpaint.schema import PlantImageInpaintSchema, RuntimeContext
from recommender.graph_schema import ImageSchema, ImageRecord
from langgraph.runtime import Runtime


from typing import Any


async def get_user_ImageRecord(
    state: PlantImageInpaintSchema,
    runtime: Runtime[RuntimeContext]
):
    
    user_image: ImageSchema = state.user_image

    original_image: ImageRecord = user_image.original_image
    image_path = original_image.image_path
    image_source = original_image.image_source

    image_on_local_path = fetch_image_to_local(
        image_path = image_path,
        image_source = image_source
    )
    
    state.user_image.original_image.image_path = image_on_local_path
    return state
