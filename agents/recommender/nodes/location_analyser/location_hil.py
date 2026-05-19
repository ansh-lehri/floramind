from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from langgraph.runtime import Runtime

async def location_hil(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
):
    return