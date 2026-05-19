from recommender.constants import POT_SIZE_MAPPING
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext, PlacementSlots
from recommender.subagents.design_engine.services.detect_possible_slots import get_possible_spots, get_ideal_pot_placement_type, get_pot_possible_placement_types
from recommender.data_schemas_enums.user_schema import *

from langgraph.runtime import Runtime


async def get_possible_placement_slots(
        state: DesignEngineSchema,
        runtime: Runtime[RuntimeContext]
) -> DesignEngineSchema:
    
    zone_info: ZoneRequest = state.zone_info

    detected_surfaces = zone_info.spatial_geometry.primary_surfaces
    style_info: StyleContext = zone_info.style_context
    possible_areas: PlacementSlots = state.micro_placement_slots.possible_areas

    surface_area_spot_corrdinates = {}

    print(possible_areas)
    print()

    #detected_surfaces = [DetectedSurface(surface_name='desk', archetype='broad_surface', surface_size_cm=200.0, surface_features='black and wood finish', surface_objects=['laptop', 'book', 'cup', 'paper'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None), DetectedSurface(surface_name='shelves', archetype='tiered_shelf', surface_size_cm=50.0, surface_features='wood and black finish', surface_objects=['books', 'vases', 'decorative objects'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None), DetectedSurface(surface_name='cabinets', archetype=<SurfaceArchetypeEnum.BROAD_SURFACE: 'broad_surface'>, surface_size_cm=60.0, surface_features='wood finish', surface_objects=['books'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None)]

    for detected_surface in detected_surfaces:

        surface_name = detected_surface.surface_name
        surface_area_spot_corrdinates[surface_name] = {}
        surface_size_cm = detected_surface.surface_size_cm
        pot_size_top_3_ranking = detected_surface.pot_size_ranking[:3]
        pot_sizes = [ POT_SIZE_MAPPING.get(pot_size, 10) for pot_size in pot_size_top_3_ranking ]

        possible_pot_sizes_for_surface = {}
        #large_size, medium_size, small_size = pot_sizes.sort(reversed = True)
        pot_sizes.sort(reverse = True)

        possible_pot_sizes_for_surface["large"] = pot_sizes[0]
        possible_pot_sizes_for_surface["medium"] = pot_sizes[1]
        possible_pot_sizes_for_surface["small"] = pot_sizes[2]


        for area_surface, possible_area in possible_areas.items():
            if area_surface != surface_name:
                continue
            for area in possible_area['areas']:
                #print(area)
                radius_cm = area["radius_cm"]
                possible_placement_types_for_pot_sizes = get_pot_possible_placement_types(
                    possible_pot_sizes_for_surface, 
                    radius_cm
                )
                ideal_pot_size_type, ideal_placement_type = get_ideal_pot_placement_type(
                    possible_placement_types_for_pot_sizes,
                    possible_pot_sizes_for_surface,
                    style_info.design_archetype.value,
                    surface_size_cm
                )

                
                if ideal_placement_type == "" or ideal_pot_size_type == "":
                    print(f"No valid placement type or pot size type found for surface {surface_name} and area {area}. Skipping this area.")
                    continue
                
                coordinates_of_spots_in_circle = get_possible_spots(
                    possible_pot_sizes_for_surface[ideal_pot_size_type],
                    ideal_placement_type,
                    area_coordinates = (area['x'], area['y']),
                    area_radius_cm = radius_cm
                )

                if (area['x'], area['y']) not in surface_area_spot_corrdinates[surface_name]:
                    surface_area_spot_corrdinates[surface_name][(area['x'], area['y'])] = {}
                
                surface_area_spot_corrdinates[surface_name][(area['x'], area['y'])]['spots'] = (coordinates_of_spots_in_circle)
                surface_area_spot_corrdinates[surface_name][(area['x'], area['y'])]['placement_type'] = ideal_placement_type
                surface_area_spot_corrdinates[surface_name][(area['x'], area['y'])]['pot_size_type'] = ideal_pot_size_type
                surface_area_spot_corrdinates[surface_name][(area['x'], area['y'])]['pot_size_cm'] = possible_pot_sizes_for_surface[ideal_pot_size_type]

    state.micro_placement_slots.available_slots_per_surface = surface_area_spot_corrdinates
    
    return state
    

            
if __name__ == "__main__":
    
    # multi_zone = MultiZoneExtractionResult(
    # analysis_trace="I0: type=indoor, furniture=[desk, chair, shelves, cabinets], windows=1 large, light=bright, notes=[city view], surface_objects={desk: [laptop, book, cup, paper], shelves: [books, vases, decorative objects], cabinets: [books]}, T1 (office) vs I0 (office image, bright) => HIGH MATCH (type+light+usage match)",
    # intent=[
    #     QueryIntent.RECOMMENDATION
    # ],
    # reasoning="The user is looking for plant suggestions for the room in the image. The image shows an office space with a large desk, shelves, and cabinets. The room has a large window providing bright light. I will suggest plants that are suitable for an office environment with bright light.",
    # global_constraints=None,
    # zones=[
#         ZoneRequest(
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
# #                 anchor_points=[]
# #             ),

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
#                 fragrance_preference=FragrancePrefEnum.UNSCENTED,
#                 plant_aesthetic_preference=None,
#                 user_prefered_plants=[]
#             ),

#             zone_safety=None,

#             quantity_preference=ZoneQuantity(
#                 plant_count_preference=0
#             )
#         )
#     ]
# )

    zone_info = ZoneRequest(
            zone_id="office_1",
            user_label="office",
            linked_image_index=0,
            source_type=ZoneSourceType.LINKED_MATCH,

            space_context=SpaceContext(
                room_label="Private_Office",
                room_scale="standard",
                layout_shape=None
            ),

            spatial_geometry=SpatialGeometry(
                primary_surfaces=[
                    DetectedSurface(
                        surface_name="desk",
                        archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
                        surface_size_cm=200.0,
                        surface_features="black and wood finish",
                        surface_objects=[
                            "laptop",
                            "book",
                            "cup",
                            "paper"
                        ],
                        pot_size_ranking=[
                            "INDOOR_7_cm",
                            "INDOOR_14.5_cm",
                            "INDOOR_24.5_cm",
                            "INDOOR_34.5_cm",
                            "INDOOR_40_cm"
                        ],
                        pot_style_and_structure_description = "",
                        number_of_plants_possible_to_keep = 0,
                        reason_for_plant_count = "",
                        group_id=None
                    ),
                    DetectedSurface(
                        surface_name="shelves",
                        archetype=SurfaceArchetypeEnum.TIERED_SHELF,
                        surface_size_cm=50.0,
                        surface_features="wood and black finish",
                        surface_objects=[
                            "books",
                            "vases",
                            "decorative objects"
                        ],
                        pot_size_ranking=[
                            "INDOOR_7_cm",
                            "INDOOR_14.5_cm",
                            "INDOOR_24.5_cm",
                            "INDOOR_34.5_cm",
                            "INDOOR_40_cm"
                        ],
                        pot_style_and_structure_description = "",
                        number_of_plants_possible_to_keep = 0,
                        reason_for_plant_count = "",
                        group_id=None
                    ),
                    DetectedSurface(
                        surface_name="cabinets",
                        archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
                        surface_size_cm=60.0,
                        surface_features="wood finish",
                        surface_objects=[
                            "books"
                        ],
                        pot_size_ranking=[
                            "INDOOR_7_cm",
                            "INDOOR_14.5_cm",
                            "INDOOR_24.5_cm",
                            "INDOOR_34.5_cm",
                            "INDOOR_40_cm"
                        ],
                        pot_style_and_structure_description = "",
                        number_of_plants_possible_to_keep = 0,
                        reason_for_plant_count = "",
                        group_id=None
                    )
                ],
                surface_materials=[
                    "wood",
                    "laminate"
                ],
                primary_micro_zones=[],
                has_free_floor_space=FloorSpaceEnum.AVAILABLE,
                object_refs=[
                    "desk",
                    "chair",
                    "shelves",
                    "cabinets"
                ],
                anchor_points=[]
            ),

            light_context=LightContext(
                natural_vs_artificial="Sun",
                direct_indirect=DirectIndirectEnum.DIRECT,
                brightness_level=BrightnessEnum.HIGH,
                hours_of_direct_sun=SunHoursEnum.AFTERNOON,
                light_direction=None,
                shadow_hardness=None,
                glare_risk=None
            ),

            zone_environment=ZoneEnvironment(
                environment_type=EnvironmentTypeEnum.INDOOR,
                humidity_hints=HumidityEnum.AVERAGE,
                wind_exposure_hints=None
            ),

            zone_purpose=ZonePurposeEnum.WORK,

            usage_context=UsageContext(
                primary_purpose=PrimaryPurposeEnum.DECOR,
                secondary_purposes=[],
                room_function=None
            ),

            style_context=StyleContext(
                design_archetype=DesignArchetypeEnum.MODERN,
                current_style_tags=[],
                target_style_tags=[],
                dominant_palette=[],
                clutter_level_current=None,
                desired_clutter_level=None,
                vibe_keywords=[]
            ),

            plant_preferences=PlantPreferences(
                plant_size_preference=PlantSizePrefEnum.TINY,
                leaf_size_preference=None,
                growth_habit_preference=None,
                flowering_preference=None,
                fragrance_preference=FragrancePrefEnum.NO_SMELL,
                plant_aesthetic_preference=None,
                user_prefered_plants=[]
            ),

            zone_safety=None,

            quantity_preference=ZoneQuantity(
                plant_count_preference=0
            )
        )
    
    design_schema = DesignEngineSchema(
        user_query = "",
        zone_info = zone_info,
        placement_slots = PlacementSlots(
            possible_areas = {'desk': {'num_areas': 3, 'areas': [{'x': 847, 'y': 717, 'radius_px': 65, 'radius_cm': 14.2}, {'x': 606, 'y': 712, 'radius_px': 49, 'radius_cm': 10.7}, {'x': 706, 'y': 669, 'radius_px': 5, 'radius_cm': 1.1}]}, 'shelves': {'num_areas': 2, 'areas': [{'x': 514, 'y': 47, 'radius_px': 20, 'radius_cm': 4.0}, {'x': 565, 'y': 47, 'radius_px': 20, 'radius_cm': 4.0}]}}
        )
    )

    async def main():
        possible_slots = await get_possible_placement_slots(design_schema, None)
        print(possible_slots)

        # for key in possible_slots.keys():
        #     print(key,"      ",len(possible_slots[key].keys()))


    import asyncio
    asyncio.run(main())

    # circles = {'desk': {'num_areas': 3, 'areas': [{'x': 847, 'y': 717, 'radius_px': 65, 'radius_cm': 14.2}, {'x': 606, 'y': 712, 'radius_px': 49, 'radius_cm': 10.7}, {'x': 706, 'y': 669, 'radius_px': 5, 'radius_cm': 1.1}]}, 'shelves': {'num_areas': 2, 'areas': [{'x': 514, 'y': 47, 'radius_px': 20, 'radius_cm': 4.0}, {'x': 565, 'y': 47, 'radius_px': 20, 'radius_cm': 4.0}]}}
    # zone_info = ZoneRequest(zone_id='office_1', user_label='office', linked_image_index=0, source_type=<ZoneSourceType.LINKED_MATCH: 'linked_match'>, space_context=SpaceContext(room_label='Private_Office', room_scale='standard', layout_shape=None), spatial_geometry=SpatialGeometry(primary_surfaces=[DetectedSurface(surface_name='desk', archetype=<SurfaceArchetypeEnum.BROAD_SURFACE: 'broad_surface'>, surface_size_cm=200.0, surface_features='black and wood finish', surface_objects=['laptop', 'book', 'cup', 'paper'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None), DetectedSurface(surface_name='shelves', archetype=<SurfaceArchetypeEnum.TIERED_SHELF: 'tiered_shelf'>, surface_size_cm=50.0, surface_features='wood and black finish', surface_objects=['books', 'vases', 'decorative objects'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None), DetectedSurface(surface_name='cabinets', archetype=<SurfaceArchetypeEnum.BROAD_SURFACE: 'broad_surface'>, surface_size_cm=60.0, surface_features='wood finish', surface_objects=['books'], pot_size_ranking=['INDOOR_7_cm', 'INDOOR_14.5_cm', 'INDOOR_24.5_cm', 'INDOOR_34.5_cm', 'INDOOR_40_cm'], group_id=None)], surface_materials=['wood', 'laminate'], primary_micro_zones=[], has_free_floor_space=<FloorSpaceEnum.AVAILABLE: 'yes'>, object_refs=['desk', 'chair', 'shelves', 'cabinets'], anchor_points=[]), light_context=LightContext(natural_vs_artificial='Sun', direct_indirect=<DirectIndirectEnum.DIRECT: 'direct_sun'>, brightness_level=<BrightnessEnum.HIGH: 'High'>, hours_of_direct_sun=<SunHoursEnum.AFTERNOON: '4_plus_hours'>, light_direction=None, shadow_hardness=None, glare_risk=None), zone_environment=ZoneEnvironment(environment_type=<EnvironmentTypeEnum.INDOOR: 'indoor'>, humidity_hints=<HumidityEnum.AVERAGE: 'average'>, wind_exposure_hints=None), zone_purpose=<ZonePurposeEnum.WORK: 'work'>, usage_context=UsageContext(primary_purpose=<PrimaryPurposeEnum.DECOR: 'aesthetic'>, secondary_purposes=[], room_function=None), style_context=StyleContext(design_archetype=<DesignArchetypeEnum.MODERN: 'modern'>, current_style_tags=[], target_style_tags=[], dominant_palette=[], clutter_level_current=None, desired_clutter_level=None, vibe_keywords=[]), plant_preferences=PlantPreferences(plant_size_preference=<PlantSizePrefEnum.TINY: 'desktop'>, leaf_size_preference=None, growth_habit_preference=None, flowering_preference=None, fragrance_preference=None, plant_aesthetic_preference=None, user_prefered_plants=[]), zone_safety=None, quantity_preference=None)

