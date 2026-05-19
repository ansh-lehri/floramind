from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from recommender.data_schemas_enums.location_analyser_schema import AirQualityAnalysisSchema, LocationAnalyisSchema
from langgraph.runtime import Runtime

async def analyse_air_quality(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> LocationAnalyisSchema:
    
    return {
        "air_quality": AirQualityAnalysisSchema
    }