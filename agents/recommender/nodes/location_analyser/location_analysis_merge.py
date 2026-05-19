from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from recommender.data_schemas_enums.location_analyser_schema import LocationAnalyisSchema
from langgraph.runtime import Runtime

async def location_filter_merge(
        state: LocationAnalyisSchema,
        runtime: Runtime[ContextSchema]
) -> PlantRecommenderInputSchema:
    
    return {
        'location_analysis': state
    }