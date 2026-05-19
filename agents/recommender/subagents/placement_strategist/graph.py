
# from langgraph.runtime import Runtime
# from langgraph.types import Command, Send
# # from global_entities.nodes.tool_executor import create_tool_executor_node
# from langchain_core.callbacks import dispatch_custom_event


# # from clients.llm_clients import build_llm_clients, build_llm_registry
# from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps
# from llm_interface.llm_client import get_llm_chain
# from llm_interface.llm_registry import get_llm_registry
# from langgraph.checkpoint.memory import InMemorySaver
# from typing import Any, List, Dict
# from recommender.subagents.placement_strategist.nodes.placement_strategist import get_pot_plant_placement
# from recommender.data_schemas_enums.user_schema import *

from recommender.subagents.placement_strategist.schema import PlacementStrategistSchema, PlacementStrategistOutputSchema
from langgraph.graph import StateGraph, START, END
from recommender.subagents.placement_strategist import nodes


def get_plant_placement_graph() -> StateGraph:

    graph = StateGraph(
        state_schema = PlacementStrategistSchema,
        output_schema = PlacementStrategistOutputSchema
    )

    graph.add_node(
        "pot_plant_placement",
        nodes.get_pot_plant_placement,
        input_schema = PlacementStrategistSchema,
        metadata = {
            "description": ""
        }
    )   

    graph.add_edge(START, "pot_plant_placement")
    graph.add_edge("pot_plant_placement", END)

    return graph.compile()





# if __name__ == "__main__":

#     from langgraph.runtime import Runtime
#     from langgraph.types import Command, Send
#     # from global_entities.nodes.tool_executor import create_tool_executor_node
#     from langchain_core.callbacks import dispatch_custom_event


#     # from clients.llm_clients import build_llm_clients, build_llm_registry
#     from mcp_client_ops import MCPClients, FastMCPClientOps, LangchainMCPClientOps
#     from llm_interface.llm_client import get_llm_chain
#     from llm_interface.llm_registry import get_llm_registry
#     from langgraph.checkpoint.memory import InMemorySaver
#     from typing import Any, List, Dict
#     from langgraph.graph import StateGraph, START, END
#     from recommender.subagents.placement_strategist.schema import PlacementStrategistSchema, RuntimeContext, PlacementStrategistOutputSchema
#     from recommender.subagents.placement_strategist.nodes.placement_strategist import get_pot_plant_placement
#     from recommender.data_schemas_enums.user_schema import *

#     import asyncio

#     placement_slots_living = {
#         "windowsill": [
#             {
#                 "zone_id": (320, 90),
#                 "radius": 15,
#                 "description": "Left end of the windowsill, receives full morning sun.",
#             },
#             {
#                 "zone_id": (480, 90),
#                 "radius": 15,
#                 "description": "Right end of the windowsill, partially shaded by curtain.",
#             },
#         ],
#         "floor": [
#             {
#                 "zone_id": (200, 600),
#                 "radius": 40,
#                 "description": "Corner spot beside the sofa, next to a floor lamp.",
#             }
#         ],
#     }


#     zone_info_living = ZoneRequest(
#             zone_id="office_1",
#             user_label="office",
#             linked_image_index=0,
#             source_type=ZoneSourceType.LINKED_MATCH,

#             space_context=SpaceContext(
#                 room_label="Private_Office",
#                 room_scale="standard",
#                 layout_shape=None
#             ),

#             spatial_geometry=SpatialGeometry(
#                 primary_surfaces=[
#                     DetectedSurface(
#                         surface_name="desk",
#                         archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
#                         surface_size_cm=200.0,
#                         surface_features="black and wood finish",
#                         surface_objects=[
#                             "laptop",
#                             "book",
#                             "cup",
#                             "paper"
#                         ],
#                         pot_size_ranking=[
#                             "INDOOR_7_cm",
#                             "INDOOR_14.5_cm",
#                             "INDOOR_24.5_cm",
#                             "INDOOR_34.5_cm",
#                             "INDOOR_40_cm"
#                         ],
#                         pot_style_and_structure_description = "",
#                         number_of_plants_possible_to_keep = 2,
#                         reason_for_plant_count = "",
#                         group_id=None
#                     ),
#                     DetectedSurface(
#                         surface_name="shelves",
#                         archetype=SurfaceArchetypeEnum.TIERED_SHELF,
#                         surface_size_cm=50.0,
#                         surface_features="wood and black finish",
#                         surface_objects=[
#                             "books",
#                             "vases",
#                             "decorative objects"
#                         ],
#                         pot_size_ranking=[
#                             "INDOOR_7_cm",
#                             "INDOOR_14.5_cm",
#                             "INDOOR_24.5_cm",
#                             "INDOOR_34.5_cm",
#                             "INDOOR_40_cm"
#                         ],
#                         pot_style_and_structure_description = "",
#                         number_of_plants_possible_to_keep = 2,
#                         reason_for_plant_count = "",
#                         group_id=None
#                     ),
#                     DetectedSurface(
#                         surface_name="cabinets",
#                         archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
#                         surface_size_cm=60.0,
#                         surface_features="wood finish",
#                         surface_objects=[
#                             "books"
#                         ],
#                         pot_size_ranking=[
#                             "INDOOR_7_cm",
#                             "INDOOR_14.5_cm",
#                             "INDOOR_24.5_cm",
#                             "INDOOR_34.5_cm",
#                             "INDOOR_40_cm"
#                         ],
#                         pot_style_and_structure_description = "",
#                         number_of_plants_possible_to_keep = 2,
#                         reason_for_plant_count = "",
#                         group_id=None
#                     )
#                 ],
#                 surface_materials=[
#                     "wood",
#                     "laminate"
#                 ],
#                 primary_micro_zones=[],
#                 has_free_floor_space=FloorSpaceEnum.AVAILABLE,
#                 object_refs=[
#                     "desk",
#                     "chair",
#                     "shelves",
#                     "cabinets"
#                 ],
#                 anchor_points=[]
#             ),

#             light_context=LightContext(
#                 natural_vs_artificial="Sun",
#                 direct_indirect=DirectIndirectEnum.DIRECT,
#                 brightness_level=BrightnessEnum.HIGH,
#                 hours_of_direct_sun=SunHoursEnum.AFTERNOON,
#                 light_direction=None,
#                 shadow_hardness=None,
#                 glare_risk=None
#             ),

#             zone_environment=ZoneEnvironment(
#                 environment_type=EnvironmentTypeEnum.INDOOR,
#                 humidity_hints=HumidityEnum.AVERAGE,
#                 wind_exposure_hints=None
#             ),

#             zone_purpose=ZonePurposeEnum.WORK,

#             usage_context=UsageContext(
#                 primary_purpose=PrimaryPurposeEnum.DECOR,
#                 secondary_purposes=[],
#                 room_function=None
#             ),

#             style_context=StyleContext(
#                 design_archetype=DesignArchetypeEnum.MODERN,
#                 current_style_tags=[],
#                 target_style_tags=[],
#                 dominant_palette=[],
#                 clutter_level_current=None,
#                 desired_clutter_level=None,
#                 vibe_keywords=[]
#             ),

#             plant_preferences=PlantPreferences(
#                 plant_size_preference=PlantSizePrefEnum.TINY,
#                 leaf_size_preference=None,
#                 growth_habit_preference=None,
#                 flowering_preference=None,
#                 fragrance_preference=FragrancePrefEnum.NO_SMELL,
#                 plant_aesthetic_preference=None,
#                 user_prefered_plants=[]
#             ),

#             zone_safety=None,

#             quantity_preference=ZoneQuantity(
#                 plant_count_preference=0
#             )
#         )

#     available_plants_living = {
#         "plant_monstera_001": {
#             "scientific_name": "Monstera deliciosa",
#             "growth_habit": "Climbing",
#             "silhouette_tags": ["Spreading", "Architectural"],
#             "leaf_size": "Giant",
#             "recommended_pot_diameter_cm_min": 20,
#             "recommended_pot_diameter_cm_max": 45,
#             "style_tags": ["Tropical", "Boho", "Modern"],
#             "color_tags": ["Deep green"],
#             "texture_tags": ["Fenestrated", "Glossy"],
#             "care_difficulty": "Medium",
#             "growth_rate": "Fast",
#             "mess_score_hint": "Medium",
#         },
#         "plant_zz_002": {
#             "scientific_name": "Zamioculcas zamiifolia",
#             "growth_habit": "Upright",
#             "silhouette_tags": ["Vase-shaped"],
#             "leaf_size": "Medium",
#             "recommended_pot_diameter_cm_min": 15,
#             "recommended_pot_diameter_cm_max": 35,
#             "style_tags": ["Minimalist", "Modern", "Industrial"],
#             "color_tags": ["Dark glossy green"],
#             "texture_tags": ["Waxy", "Smooth"],
#             "care_difficulty": "Low",
#             "growth_rate": "Slow",
#             "mess_score_hint": "Low",
#         },
#     }



#     async def main():

#         llm_registry = get_llm_registry()
#         await asyncio.gather(
#             llm_registry.get_llm(
#                 {
#                     "model_provider": "groqcloud",
#                     "model_name": "openai/gpt-oss-20b",
#                     "model_interface_framework_type": "langchain",
#                     "temperature": 0.7,
#                     "streaming": True,
#                     "tool_calling": True,
#                     "tools": []
#                 }
#             ),
#             llm_registry.get_llm(
#                 {
#                     "model_provider": "groqcloud",
#                     "model_name": "openai/gpt-oss-120b",
#                     "model_interface_framework_type": "langchain",
#                     "temperature": 0.1,
#                 }
#             ),
#         )


#         mcp_clients = MCPClients(config = {
#             "mcpServers": {
#                 "prompts_server": {
#                     "transport": "streamable-http",
#                     "url": "http://127.0.0.1:9001/mcp"
#                 }
#             }
#         })
#         await mcp_clients.initialize_clients()

#         fastmcp_client_ops = FastMCPClientOps(fastmcp_client = mcp_clients.fastmcp_client)

#         graph = StateGraph(PlacementStrategistSchema, output_schema=PlacementStrategistOutputSchema)
#         graph.add_node("get_pot_plant_placement",get_pot_plant_placement)

#         graph.add_edge(START, "get_pot_plant_placement")
#         graph.add_edge("get_pot_plant_placement", END)

#         placement_strategy_graph = graph.compile()

#         async for chunk in placement_strategy_graph.astream_events(
#             {
#                 "user_query": "I want to place a medium sized snake plant in the living room near the window.",
#                 "zone_info": zone_info_living,
#                 "placement_slots": placement_slots_living,
#                 "plants_available": available_plants_living
#             },
#             context = {
#                 "agent_name": "placement_strategist",
#                 "mcp_connection": fastmcp_client_ops,
#                 "llm_registry": llm_registry
#             }
#         ):
#             print("CHUNK: : : : : :     ",chunk)

#     asyncio.run(main())

