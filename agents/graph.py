import asyncio

from clients.llm_clients import build_llm_registry
# from llm_interface.llm_client import get_llm_chain
from langgraph.graph import StateGraph, START, END
from recommender.nodes.user_requirement_extractor.user_preference_extractor import extract_user_preference
from recommender.nodes.location_analyser.air_quality_analyser import analyse_air_quality
from recommender.nodes.location_analyser.water_quality_analyser import analyse_water_quality
from recommender.nodes.location_analyser.soil_analyser import analyse_soil_quality
from recommender.nodes.location_analyser.location_hil import location_hil
from recommender.nodes.location_analyser.location_analysis_merge import location_filter_merge
from recommender.nodes.plant_filter_and_recommendation.plant_filter import fetch_available_plants
from recommender.nodes.pre_filter_merge import pre_filter_merge
from recommender.graph_schema import PlantRecommenderInputSchema
from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps

def check_location_analysis_needed(state: PlantRecommenderInputSchema):

    user_preference = state.get("user_preference")

    if user_preference == None:
        return "extract_user_preference"
    
    need_location = False
    environment_context = user_preference.get("environment_context",None)
    if environment_context != None:
        environment_type = environment_context.get("environment_type","")
        if "outdoor" in environment_type.lower():
            need_location = True

    user_location = user_preference.get("user_location")

    if user_location == None:
        return "location_hil" if need_location else "pre_filter_merge"

    longitude = user_location.get("longitude")
    latitude = user_location.get("latitude")
    country = user_location.get("country")
    state_lo = user_location.get("state")
    city = user_location.get("city")

    if (country == None and state_lo == None and city == None) and (longitude == None and latitude == None):
        return "location_hil" if need_location else "pre_filter_merge"
    
    if state_lo == None:
        return END
    
    if longitude == None or latitude == None:
        return "location_hil"
    
    if country == None or state_lo == None or city == None:
        return "location_hil"
    
    return ["analyse_water_quality","analyse_soil_quality","analyse_water_quality"]


graph = StateGraph(PlantRecommenderInputSchema)

graph.add_node(extract_user_preference)
graph.add_node(analyse_water_quality)
graph.add_node(analyse_air_quality)
graph.add_node(analyse_soil_quality)
graph.add_node(location_hil)
graph.add_node(pre_filter_merge, defer = True)
graph.add_node(location_filter_merge, defer = True)
graph.add_node(fetch_available_plants)

graph.add_edge(START, "extract_user_preference")
graph.add_edge("extract_user_preference",END)
graph.add_edge(["analyse_water_quality", "analyse_air_quality", "analyse_soil_quality"],"location_filter_merge")
graph.add_edge("location_filter_merge","pre_filter_merge")
graph.add_edge("pre_filter_merge","fetch_available_plants")
graph.add_conditional_edges("extract_user_preference",check_location_analysis_needed)


async def main():

    plant = graph.compile()

    llm_registry = await build_llm_registry()
    mcp_clients = MCPClients(config = {
            "mcpServers": {
                "aesthetic_plant_recommender": {
                    "transport": "streamable-http",
                    "url": "http://127.0.0.1:8000/mcp"
                },
            }
        })
    await mcp_clients.initialize_clients()
    fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)
    
    async for chunk in plant.astream(
        {
            "user_query": """Living room corner plant ideas: medium room, decent free floor space, indirect bright light most of the day. Kids at home and one person has pollen allergies, so avoid anything likely to trigger allergies. Want 1 statement plant, not too fragile.""",
            "new_image_loaded": False,
            "image": None,
            "image_id": ""   
        },
        context = {
            "llm_registry": llm_registry,
            "fastmcp_client_ops": fastmcp_client_ops
        }
    ):
        pass
        #print("             --------              ",chunk)


asyncio.run(main())