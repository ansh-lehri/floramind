from recommender.workflows.plant_recommendation_and_placement.schema import PlantRecommendationPlacementSchema

from recommender.subagents.design_engine.graph import get_design_engine_graph
from langgraph.runtime import Runtime

async def perform_plant_filtering(
        state: PlantRecommendationPlacementSchema,
        runtime: Runtime
):
    # design_graph = get_design_engine_graph()

    # async for chunk in design_graph.astream_events(
    #     {

    #     }
    # ):
    #     pass

    return {
        "plants_available": []
    }
