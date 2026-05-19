from langgraph.graph import StateGraph, START, END
from recommender.subagents.design_engine.schema import DesignEngineSchema

from recommender.subagents.design_engine import nodes


def route_after_dispatch(state: DesignEngineSchema) -> list[str]:
    """
    Checks the state to see which pipelines need to run.
    Returning a list tells LangGraph to run these branches in parallel.
    """
    routes = []
    # Using dot notation assuming Pydantic/dataclass schema; 
    # use .get() if state is typed as a dict.
    if getattr(state, "macro_zone_request", None) is not None:
        routes.append("macro_math_engine")
        
    if getattr(state, "micro_zone_request", None) is not None:
        routes.append("available_area")
        
    # Failsafe: If no surfaces were found at all, skip straight to aggregation
    if not routes:
        return ["aggregate_spots"]
        
    return routes


def get_design_engine_graph() -> StateGraph:

    ### This netire graph structrue will change and get branching once logci for floor, ceieling type larger areas is done.

    graph = StateGraph(
        state_schema = DesignEngineSchema
    )

    graph.add_node(
        "dispatcher",
        nodes.dispatcher_node, # Ensure this is added to your nodes package
        input_schema = DesignEngineSchema
    )

    graph.add_node(
        "available_area",
        nodes.get_possible_area_for_plants,
        input_schema = DesignEngineSchema
    )

    graph.add_node(
        "possible_placement_slots",
        nodes.get_possible_placement_slots,
        input_schema = DesignEngineSchema
    )

    graph.add_node(
        "best_placement_slots",
        nodes.get_best_placement_slots,
        input_schema = DesignEngineSchema
    )

    graph.add_node(
        "aggregate_spots",
        nodes.aggregate_spots_node, # Merges macro_spots and micro_spots into final_spots
        input_schema = DesignEngineSchema
    )


    graph.add_edge(START, "dispatcher")
    graph.add_conditional_edges(
        "dispatcher",
        route_after_dispatch,
        {
            "macro_math_engine": "macro_math_engine",
            "available_area": "available_area",
            "aggregate_spots": "aggregate_spots" # Direct jump if empty
        }
    )
    graph.add_edge("available_area", "possible_placement_slots")
    graph.add_edge("possible_placement_slots", "best_placement_slots")
    graph.add_edge("best_placement_slots","aggregate_spots")
    graph.add_edge("macro_math_engine","aggregate_spots")
    graph.add_edge("aggregate_spots", END)

    return graph.compile()




if __name__ == "__main__":

    import asyncio
    from recommender.data_schemas_enums.enums import *
    from recommender.data_schemas_enums.user_schema  import MultiZoneExtractionResult
    from image_processor_tool import create_service
    import json, sys, os
    from recommender.graph_schema import ImageRecord
    from recommender.subagents.design_engine.schema import DesignEngineSchema
    from recommender.subagents.design_engine.nodes.slots_and_groups_calculator import get_slots_and_groups
    from image_analyser.goog.gemini_test_2 import analyse_image
    from recommender.subagents.design_engine.nodes.slots_and_groups_calculator import get_slots_and_groups
    async def main():
        
        #user_req = analyse_ImageRecord()
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        
        # user_requirement_schema = MultiZoneExtractionResult(
        #     analysis_trace="I0: type=outdoor balcony, furniture=[chair, plant stands], windows=none, light=bright, notes=[rug, many plants].\n\nTEXT ANALYSIS:\nThe user is asking for plant suggestions for 'this room'. Since the user uploaded an image, I will link the text to the image.\n\nENTITY RESOLUTION & LINKING:\n*   T1 (this room) = {coarse_type=UNKNOWN, location_clues=[], light_clues=[], size_clues=[], usage_clues=[], unique_items=[]}\n*   I0 (balcony image) = {coarse_type=balcony, location_clues=[], light_clues=[bright], size_clues=[], usage_clues=[leisure], unique_items=[rug, many plants]}\n*   T1 (this room) vs I0 (balcony image) => HIGH MATCH (light, unique_items)\n\nSUPREME COURT LOGIC:\nNo conflicts detected." intent=[<QueryIntent.RECOMMENDATION: 'recommendation'>] reasoning='The user is asking for plant suggestions for the space shown in the image. The image shows a balcony with many plants. I will provide plant suggestions suitable for a balcony environment.' global_constraints=None zones=[ZoneRequest(zone_id='balcony_1', user_label='this room', linked_image_index=0, source_type=<ZoneSourceType.LINKED_MATCH: 'linked_match'>, space_context=SpaceContext(room_label='Patio_Terrace', room_scale='small', layout_shape='rectangular'), spatial_geometry=SpatialGeometry(primary_surfaces=[DetectedSurface(surface_name='floor', archetype=<SurfaceArchetypeEnum.FLOOR_ZONE: 'floor_zone'>, surface_size_cm=150.0, surface_features='wood slats', pot_size_ranking=['OUTDOOR_60_cm', 'OUTDOOR_44.5_cm', 'OUTDOOR_34.5_cm', 'OUTDOOR_24.5_cm', 'INDOOR_40_cm', 'INDOOR_34.5_cm', 'INDOOR_24.5_cm', 'INDOOR_14.5_cm', 'INDOOR_7_cm'], spatial_reasoning='The floor occupies the bottom half of the image. It is partially occluded by plants. The floor is approximately 50% up from the bottom of the image. The chair sits on the floor.', surface_bounding_box=(500, 0, 999, 999), group_id='balcony_zone'), DetectedSurface(surface_name='shelf', archetype=<SurfaceArchetypeEnum.TIERED_SHELF: 'tiered_shelf'>, surface_size_cm=20.0, surface_features='black metal', pot_size_ranking=['INDOOR_14.5_cm', 'INDOOR_7_cm', 'OUTDOOR_24.5_cm', 'OUTDOOR_24.5_cm', 'OUTDOOR_34.5_cm', 'OUTDOOR_44.5_cm', 'OUTDOOR_60_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], spatial_reasoning='The shelf is in the top third of the image. It is behind the plants. The shelf is approximately 70% up from the bottom of the image. The shelf is attached to the wall.', surface_bounding_box=(100, 450, 250, 600), group_id='balcony_zone')], surface_materials=['wood', 'metal'], primary_micro_zones=['sunny balcony'], has_free_floor_space=<FloorSpaceEnum.LIMITED: 'limited'>, object_refs=['chair', 'plant stands'], anchor_points=None), light_context=LightContext(natural_vs_artificial='Sun', direct_indirect=<DirectIndirectEnum.DIRECT: 'direct_sun'>, brightness_level=<BrightnessEnum.HIGH: 'High'>, hours_of_direct_sun=<SunHoursEnum.AFTERNOON: '4_plus_hours'>, light_direction='south', shadow_hardness='hard', glare_risk='high'), zone_environment=ZoneEnvironment(environment_type=<EnvironmentTypeEnum.OUTDOOR_BALCONY: 'outdoor_balcony'>, humidity_hints=<HumidityEnum.AVERAGE: 'average'>, wind_exposure_hints=<WindExposureEnum.BREEZY: 'breezy'>), zone_purpose=<ZonePurposeEnum.BALCONY: 'balcony'>, usage_context=UsageContext(primary_purpose=<PrimaryPurposeEnum.DECOR: 'aesthetic'>, secondary_purposes=[], room_function='relaxation'), style_context=StyleContext(design_archetype=<DesignArchetypeEnum.URBAN_JUNGLE: 'urban_jungle'>, current_style_tags=[], target_style_tags=[], dominant_palette=['green', 'brown'], clutter_level_current='high', desired_clutter_level='high', vibe_keywords=['lush', 'green', 'relaxing']), plant_preferences=PlantPreferences(plant_size_preference=<PlantSizePrefEnum.SMALL: 'small_pot'>, leaf_size_preference=None, growth_habit_preference=None, flowering_preference=None, fragrance_preference=None, plant_aesthetic_preference=None, user_prefered_plants=[]), zone_safety=None, quantity_preference=None)]
        # )


        images = [
            "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/dark_living.jpeg",
            "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kitchen_1.jpeg",
            "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kids_room_1.jpeg"
        ]

        images = [
            ImageRecord(
                image_id = "0",
                image_path = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_2.jpg"
            ),
            # ImageRecord(
            #     image_id = "1",
            #     image_path = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kitchen_1.jpeg"
            # ),
            # ImageRecord(
            #     image_id = "2",
            #     image_path = "/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/kids_room_1.jpeg"
            # )
        ]
        service = create_service()

        image_objects = {}

        for image in images:

            image_path = image.image_path

            image_split = image_path.split(".")

            compressed_image_path = image_split[0] + "_641_compressed." + image_split[1]

            result = service.execute({
                "image_path": image_path,
                "operation": "get_dimensions"
            })
            image_original_dimensions = result["dimensions"]

            service.execute({
                "image_path": image_path,
                "operation": "compress",
                "max_dimension": 640,
                "quality": 85,
                "output_path": compressed_image_path,
                "resize_mode": "longer_dimension",
                "add_padding": True,
                "padding_color": (0,0,0)
            })

            result = service.execute({
                "image_path": compressed_image_path,
                "operation": "get_dimensions"
            })
            image_current_dimensions = result["dimensions"]

            image_objects[image.image_id] = ImageRecord(
                    image_id = image.image_id,
                    image_path = image_path,
                    compressed_image_path = compressed_image_path,
                    image_original_dimensions = image_original_dimensions,
                    image_current_dimensions = image_current_dimensions
                )
            
        print(image_objects)
            
        # design_engine_schema = DesignEngineSchema(
        #     user_query = "",
        #     user_requirements_schema = user_req,
        #     images = image_objects
        # )

        # print(user_req)
        # await get_slots_and_groups(
        #     state = design_engine_schema,
        #     runtime = Runtime(
        #         context = {}
        #     )
        # )


    asyncio.run(main())


    # extraction_result = MultiZoneExtractionResult(
    #     intent=[QueryIntent.RECOMMENDATION],
    #     reasoning=(
    #         "The user is asking for plant recommendations for two different zones: "
    #         "a bathroom and a south-facing bedroom. Image 0 is linked to the bedroom, "
    #         "so visual grounding will be performed for that zone."
    #     ),
    #     global_constraints=None,
    #     zones=[
    #         {
    #             "zone_id": "bathroom_1",
    #             "user_label": "bathroom",
    #             "linked_image_index": None,
    #             "space_context": {
    #                 "room_label": "bathroom",
    #                 "room_scale": None,
    #                 "layout_shape": None
    #             },
    #             "spatial_geometry": None,
    #             "light_context": None,
    #             "zone_environment": {
    #                 "environment_type": EnvironmentTypeEnum.INDOOR,
    #                 "humidity_hints": None,
    #                 "wind_exposure_hints": None
    #             },
    #             "usage_context": None,
    #             "style_context": None,
    #             "plant_preferences": {
    #                 "plant_size_preference": None,
    #                 "leaf_size_preference": None,
    #                 "growth_habit_preference": None,
    #                 "flowering_preference": None,
    #                 "fragrance_preference": FragrancePrefEnum.NO_SMELL,
    #                 "plant_aesthetic_preference": None,
    #                 "user_prefered_plants": ["fern"]
    #             },
    #             "zone_safety": None,
    #             "quantity_preference": {
    #                 "plant_count_preference": 3
    #             }
    #         },
    #         {
    #             "zone_id": "bedroom_1",
    #             "user_label": "south-facing bedroom",
    #             "linked_image_index": 1,
    #             "space_context": {
    #                 "room_label": "bedroom",
    #                 "room_scale": None,
    #                 "layout_shape": None
    #             },
    #             "spatial_geometry": None,
    #             "light_context": {
    #                 "natural_vs_artificial": None,
    #                 "direct_indirect": DirectIndirectEnum.DIRECT,
    #                 "brightness_level": BrightnessEnum.HIGH,
    #                 "hours_of_direct_sun": None,
    #                 "light_direction": None,
    #                 "shadow_hardness": None,
    #                 "glare_risk": None
    #             },
    #             "zone_environment": {
    #                 "environment_type": EnvironmentTypeEnum.INDOOR,
    #                 "humidity_hints": None,
    #                 "wind_exposure_hints": None
    #             },
    #             "usage_context": None,
    #             "style_context": None,
    #             "plant_preferences": {
    #                 "plant_size_preference": None,
    #                 "leaf_size_preference": None,
    #                 "growth_habit_preference": None,
    #                 "flowering_preference": None,
    #                 "fragrance_preference": FragrancePrefEnum.NO_SMELL,
    #                 "plant_aesthetic_preference": None,
    #                 "user_prefered_plants": ["cactus"]
    #             },
    #             "zone_safety": None,
    #             "quantity_preference": {
    #                 "plant_count_preference": 3
    #             }
    #         }
    #     ]
    # )

    # async def main():

    #     db_config = {
    #             "host": "localhost",
    #             "user": "root",
    #             "password": "Lehri@525",
    #             "database": "plant_recommendation"
    #     }

    #     connection = mysql.connector.connect(**db_config)
    #     async for chunk in plant_search.astream(
    #         {
    #             "user_query": "",
    #             "action_type": "recommendation",
    #             "multi_zone_extraction_result": extraction_result
    #         },
    #         context = {
    #             "db_connection": connection
    #         }
    #     ):
    #         print(chunk)

    # asyncio.run(main())