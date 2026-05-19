from recommender.graph_schema import PlantRecommenderInputSchema, ContextSchema
from recommender.data_schemas_enums.location_analyser_schema import SoilQualityAnalysisSchema, LocationAnalyisSchema
from langgraph.runtime import Runtime

async def analyse_soil_quality(
        state: PlantRecommenderInputSchema,
        runtime: Runtime[ContextSchema]
) -> LocationAnalyisSchema:
    
    return {
        "soil_quality": SoilQualityAnalysisSchema
    }