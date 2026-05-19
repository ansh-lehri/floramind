from langgraph.graph import StateGraph, START, END

from recommender.subagents.plant_search.schema import (
    #PlantSearchSchema,
    RuntimeContext,
    #PlantSearchOutputSchema,
    PlantInventorySchema,
    PlantInventoryOutput
)
from recommender.subagents.plant_search import nodes


def recommend_or_search(state: PlantInventorySchema):
    """Route based on action type."""
    if state.action_type == "recommendation":
        return "check_zone_info_validity"
    else:
        return END


def get_plant_search_graph() -> StateGraph:
    """
    Build and return the plant search subagent graph.

    Graph Flow:
        START -> [conditional: recommendation or search?]
              -> check_data_quality -> recommend_plants -> END
    """
    graph = StateGraph(
        state_schema=PlantInventorySchema,
        output_schema=PlantInventoryOutput,
        context_schema=RuntimeContext,
    )

    # ── Add nodes with metadata ───────────────────────────────────────────────
    graph.add_node(
        "check_zone_info_validity",
        nodes.check_zone_info_validity,
        metadata={
            "description": (
                "Checks the quality of input data for plant recommendation. "
                "Validates that required fields are present and identifies "
                "missing global constraints and zones that may need to be skipped."
            ),
        }
    )

    graph.add_node(
        "recommend_plants",
        nodes.recommend_plants,
        metadata={
            "description": (
                "Filters and recommends plants based on user requirements and zone constraints. "
                "Uses database queries with progressive filter relaxation to find suitable plants "
                "that match light, temperature, safety, and maintenance requirements."
            ),
        }
    )

    # ── Add edges ─────────────────────────────────────────────────────────────
    graph.add_conditional_edges(START, recommend_or_search)
    graph.add_edge("check_zone_info_validity", "recommend_plants")
    graph.add_edge("recommend_plants", END)

    return graph.compile()


# Compile the graph for direct use
# plant_search_graph = get_plant_search_graph()
# plant_search = plant_search_graph.compile()


# if __name__ == "__main__":

#     import asyncio
#     import mysql.connector
#     from recommender.data_schemas_enums.enums import *
#     from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult

#     extraction_result = MultiZoneExtractionResult(
#         analysis_trace=(
#             "1) VISUAL INVENTORY: No explicit visual inventory available in the input; "
#             "only a reference that Image 0/1 is linked to the south-facing bedroom zone.\n"
#             "2) ENTITY LINKING: 'bathroom' is mapped to zone_id='bathroom_1' (text-only); "
#             "'south-facing bedroom' is mapped to zone_id='bedroom_1' and linked_image_index=1.\n"
#             "3) CONFLICT CHECK: Light conflicts are not indicated. The bedroom is explicitly "
#             "described as high-brightness, direct light; bathroom light is unspecified.\n"
#             "4) GLOBAL VS LOCAL: No global (user-wide) constraints were given, so all "
#             "constraints are kept zone-specific (bathroom vs bedroom)."
#         ),
#         intent=[QueryIntent.RECOMMENDATION],
#         reasoning=(
#             "The user is asking for plant recommendations for two different indoor zones: "
#             "a bathroom and a south-facing bedroom. Image index 1 is associated with the "
#             "bedroom, so any visual reasoning would apply there. Preferences include unscented "
#             "plants, ferns in the bathroom zone, and cacti in the bedroom zone, with a desired "
#             "count of three plants per zone."
#         ),
#         global_constraints=GlobalConstraints(
#             user_location=GlobalLocationContext(
#                 user_location_city=None,
#                 user_location_country=None,
#                 climate_zone_hint=None,
#             ),
#             safety=GlobalSafety(
#                 pets_present=None,
#                 pet_safety_required=None,
#                 kids_present=None,
#                 toxicity_sensitivity=None,
#                 allergy_constraints=None,
#                 mess_tolerance=None,
#             ),
#             maintenance_lifestyle=MaintenanceLifestyle(
#                 maintenance_level=None,
#                 max_watering_per_week=None,
#                 travel_pattern=None,
#                 comfort_with_tasks=None,
#             ),
#             budget=GlobalBudget(
#                 budget_level=None,
#                 budget_amount_min=None,
#                 budget_amount_max=None,
#             ),
#         ),
#         zones=[
#             ZoneRequest(
#                 zone_id="bathroom_1",
#                 user_label="bathroom",
#                 linked_image_index=None,
#                 source_type=ZoneSourceType.TEXT_ONLY,
#                 space_context=SpaceContext(
#                     room_label="Bathroom",
#                     room_scale=None,
#                     layout_shape=None,
#                 ),
#                 spatial_geometry=SpatialGeometry(
#                     primary_surfaces=[],
#                     surface_materials=[],
#                     primary_micro_zones=[],
#                     has_free_floor_space=None,
#                     object_refs=[],
#                     anchor_points=[],
#                 ),
#                 light_context=LightContext(
#                     natural_vs_artificial=None,
#                     direct_indirect=None,
#                     brightness_level=None,
#                     hours_of_direct_sun=None,
#                     light_direction=None,
#                     shadow_hardness=None,
#                     glare_risk=None,
#                 ),
#                 zone_environment=ZoneEnvironment(
#                     environment_type=EnvironmentTypeEnum.INDOOR,
#                     humidity_hints=None,
#                     wind_exposure_hints=None,
#                 ),
#                 zone_purpose=None,
#                 usage_context=UsageContext(
#                     primary_purpose=None,
#                     secondary_purposes=None,
#                     room_function=None,
#                 ),
#                 style_context=StyleContext(
#                     design_archetype="modern",
#                     current_style_tags=None,
#                     target_style_tags=None,
#                     dominant_palette=None,
#                     clutter_level_current=None,
#                     desired_clutter_level=None,
#                     vibe_keywords=None,
#                 ),
#                 plant_preferences=PlantPreferences(
#                     plant_size_preference=None,
#                     leaf_size_preference=None,
#                     growth_habit_preference=None,
#                     flowering_preference=None,
#                     fragrance_preference=FragrancePrefEnum.NO_SMELL,
#                     plant_aesthetic_preference=None,
#                     user_prefered_plants=["fern"],
#                 ),
#                 zone_safety=ZoneSpecificSafety(
#                     placement_constraints=None,
#                 ),
#                 quantity_preference=ZoneQuantity(
#                     plant_count_preference=3,
#                 ),
#             ),
#             ZoneRequest(
#                 zone_id="bedroom_1",
#                 user_label="south-facing bedroom",
#                 linked_image_index=1,
#                 source_type=ZoneSourceType.LINKED_MATCH,
#                 space_context=SpaceContext(
#                     room_label="Bedroom",
#                     room_scale=None,
#                     layout_shape=None,
#                 ),
#                 spatial_geometry=SpatialGeometry(
#                     primary_surfaces=[],
#                     surface_materials=[],
#                     primary_micro_zones=[],
#                     has_free_floor_space=None,
#                     object_refs=[],
#                     anchor_points=[],
#                 ),
#                 light_context=LightContext(
#                     natural_vs_artificial=None,
#                     direct_indirect=DirectIndirectEnum.DIRECT,
#                     brightness_level=BrightnessEnum.HIGH,
#                     hours_of_direct_sun=None,
#                     light_direction=None,
#                     shadow_hardness=None,
#                     glare_risk=None,
#                 ),
#                 zone_environment=ZoneEnvironment(
#                     environment_type=EnvironmentTypeEnum.INDOOR,
#                     humidity_hints=None,
#                     wind_exposure_hints=None,
#                 ),
#                 zone_purpose=None,
#                 usage_context=UsageContext(
#                     primary_purpose=None,
#                     secondary_purposes=None,
#                     room_function=None,
#                 ),
#                 style_context=StyleContext(
#                     design_archetype="modern",
#                     current_style_tags=None,
#                     target_style_tags=None,
#                     dominant_palette=None,
#                     clutter_level_current=None,
#                     desired_clutter_level=None,
#                     vibe_keywords=None,
#                 ),
#                 plant_preferences=PlantPreferences(
#                     plant_size_preference=None,
#                     leaf_size_preference=None,
#                     growth_habit_preference=None,
#                     flowering_preference=None,
#                     fragrance_preference=FragrancePrefEnum.NO_SMELL,
#                     plant_aesthetic_preference=None,
#                     user_prefered_plants=["cactus"],
#                 ),
#                 zone_safety=ZoneSpecificSafety(
#                     placement_constraints=None,
#                 ),
#                 quantity_preference=ZoneQuantity(
#                     plant_count_preference=3,
#                 ),
#             ),
#         ],
#     )

#     async def main():
#         db_config = {
#             "host": "localhost",
#             "user": "root",
#             "password": "Lehri@525",
#             "database": "plant_recommendation"
#         }

#         connection = mysql.connector.connect(**db_config)

#         async for chunk in plant_search.astream(
#             {
#                 "user_query": "",
#                 "action_type": "recommendation",
#                 "multi_zone_extraction_result": extraction_result
#             },
#             context={
#                 "agent_name": "plant_search_test",
#                 "db_connection": connection,
#             }
#         ):
#             print(chunk)

#         connection.close()

#     asyncio.run(main())
