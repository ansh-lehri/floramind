from recommender.subagents.placement_strategist.graph import get_plant_placement_graph
from recommender.workflows.plant_recommendation_and_placement.schema import PlantRecommendationPlacementSchema
from langgraph.runtime import Runtime

async def perform_plant_placement_strategy(
        state: PlantRecommendationPlacementSchema,
        runtime: Runtime
):
    placement_strategy_graph = get_plant_placement_graph()

    async for event in placement_strategy_graph.astream_events(
        {
            "user_query": state.user_query,
            "zone_info": state.zone_info_data,
            "placement_slots": state.placement_slots,
            "plants_available": state.plants_available,            
        }
    ):
        if event["event"] == "on_chain_end" and event["name"] == "<graph-name>":
            final_state = event["data"]["output"]

        return {
            "plant_placement": {}
        }

    
