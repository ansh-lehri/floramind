from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from recommender.data_schemas_enums.location_analyser_schema import WaterQualityAnalysisSchema, LocationAnalyisSchema
from langgraph.runtime import Runtime

async def analyse_water_quality(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> LocationAnalyisSchema:
    
    return {
        "water_quality": WaterQualityAnalysisSchema()
    }