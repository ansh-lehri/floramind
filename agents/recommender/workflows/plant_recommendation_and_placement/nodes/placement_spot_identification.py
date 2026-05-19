from recommender.subagents.design_engine.graph import get_design_engine_graph
from recommender.workflows.plant_recommendation_and_placement.schema import PlantRecommendationPlacementSchema
from langgraph.runtime import Runtime

async def perform_spot_identification(
        state: PlantRecommendationPlacementSchema,
        runtime: Runtime
):
    
    user_query = state.user_query
    design_graph = get_design_engine_graph()

    async for event in design_graph.astream_events(
        {
            "user_query": user_query,
            "zone_info": state.zone_info_data,
            "image": state.image,
            "available_surfaces_in_zone_data": state.available_surfaces_in_zone_data
        },
        context = runtime.context
    ):
        if event["event"] == "on_chain_end" and event["name"] == "<graph-name>":
            final_state = event["data"]["output"]

    
    return {
        "placement_slots": {}
    }
