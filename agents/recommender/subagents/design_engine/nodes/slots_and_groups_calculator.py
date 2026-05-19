from langgraph.runtime import Runtime
from recommender.subagents.design_engine.schema import DesignEngineSchema, RuntimeContext, SpotFilterSchema
from recommender.subagents.design_engine.constants import CAPACITY_RULES, STYLE_DENSITY_MAP, ROOM_SCALE_DENSITY_MAPPING, MAINTENANCE_DENSITY_MAPPING
from recommender.graph_schema import Image
from recommender.constants import POT_SIZE_MAPPING
from typing import List, Dict, Any
from itertools import product
from image_analyser.goog.image_circle_overlay import generate_probe_image
from recommender.data_schemas_enums.user_schema import *
from recommender.subagents.design_engine.utils.spots_filtering_metadata import prepare_llm_batch_input
from recommender.subagents.design_engine.spot_filtering_llm_call import filter_spots

def highlight_image_for_open_space(
        zone_id: str,
        zone_surface_metadata: List[Dict[str, Any]],
        image_object: Image
):
    image_current_dimensions = image_object.image_current_dimensions
    image_original_dimensions = image_object.image_original_dimensions

    if image_original_dimensions != image_current_dimensions:
        image_compressed = True
    else:
        image_compressed = False

    if image_compressed and image_object.compressed_image_path == None:
        print(f"Skipping Zone {zone_id} as image is compressed but compressed image path is not given")
        return None
    
    image_path = image_object.compressed_image_path if image_compressed else image_object.image_path

    all_coordinates_of_a_zone: List[tuple[int, int, int]] = []
    coordinate_index_map = {}
    primary_surface_grid_points_map = {}

    for surface_metadata in zone_surface_metadata:
        bounding_box = surface_metadata["normalized_bounding_box"]

        ymin, xmin, ymax, xmax = bounding_box["ymin"],bounding_box["xmin"],bounding_box["ymax"],bounding_box["xmax"]

        height_gap = ymax - ymin
        width_gap = xmax - xmin

        pot_size_px_radius = surface_metadata["smallest_pot_size_px_radius"]
        step_size = pot_size_px_radius * 4 # (*2 for dia, *0.5 fro margin)

        print("pot_size_px_radius:  : : : :    ",pot_size_px_radius)
        print("STEP SIZE: : : : : :     ",step_size)
        rows_available = []
        current_row_coord = ymin
        while current_row_coord < ymax:
            rows_available.append(current_row_coord)
            current_row_coord += step_size

        blocks_available = []
        current_block = xmin
        while current_block < xmax:
            blocks_available.append(current_block)
            current_block += step_size


        bounding_coordinates = list(product(rows_available, blocks_available))
        # max_cord = min(40, len(bounding_coordinates))
        # bounding_coordinates = bounding_coordinates[:max_cord]
        all_coordinates_of_a_zone.extend(bounding_coordinates)
        print(surface_metadata)
        print(type(surface_metadata))
        primary_surface_grid_points_map[surface_metadata["surface"].surface_name] = bounding_coordinates

    # for coord_index, coord in enumerate(all_coordinates_of_a_zone):
    #     coordinate_index_map[coord_index + 1] = coord

    overlay_image_bits_pil, grid_point_slot_id_map = generate_probe_ImageRecord(
        image_path=image_path,
        grid_points=all_coordinates_of_a_zone,
        radius=pot_size_px_radius
    )

    overlay_image_bits_pil.save(f"{image_path}")

    return image_path, grid_point_slot_id_map, primary_surface_grid_points_map


def _get_bounding_box_normalized_coordinates(
        surface_bounding_box_coordinates: tuple,
        image_object: Image
):  
    analysis_matrix_dimesnion = image_object.image_analysis_matrix_dimesnion
    analysis_matrix_height = analysis_matrix_dimesnion[1]
    analysis_matrix_width = analysis_matrix_dimesnion[0]

    current_dimension = image_object.image_current_dimensions
    current_height = current_dimension["height"]
    current_width = current_dimension["width"]

    height_scale_factor = current_height/analysis_matrix_height
    width_scale_factor = current_width/analysis_matrix_width

    coordinates_sequence = image_object.bounding_box_coordinates_sequence
    coordinates = dict(zip(coordinates_sequence, surface_bounding_box_coordinates))

    return {
        "ymin": height_scale_factor * coordinates["ymin"],
        "xmin": width_scale_factor * coordinates["xmin"],
        "ymax": height_scale_factor * coordinates["ymax"],
        "xmax": width_scale_factor * coordinates["xmax"]
    }


def _get_expanded_bounding_box(bbox, percent=0.3, img_width=640, img_height=640):
    """Expand bbox by percentage, automatically clips to valid bounds."""
    #xmin, ymin, xmax, ymax = bbox
    print("BBOX: : : ::    ",bbox)
    ymin, xmin, ymax, xmax = bbox
    
    # Calculate expansion
    width, height = xmax - xmin, ymax - ymin
    expand_x, expand_y = width * percent, height * percent
    
    # Expand in all directions
    xmin = xmin - expand_x
    ymin = ymin - expand_y
    xmax = xmax + expand_x
    ymax = ymax + expand_y
    
    # Clip to valid image bounds (CRITICAL!)
    xmin = max(0, xmin)           # Never below 0
    ymin = max(0, ymin)           # Never below 0
    xmax = min(img_width, xmax)   # Never above width
    ymax = min(img_height, ymax)  # Never above height
    
    return {
        "xmin": xmin,
        "ymin": ymin,
        "xmax": xmax,
        "ymax": ymax
    }
    return (xmin, ymin, xmax, ymax)

def build_image_mapping_text(metadata: Dict) -> str:
    """
    Create the IMAGE-TO-ZONE MAPPING section for the prompt.
    """
    lines = []
    for zone in metadata["zones"]:
        line = (
            f"- Image {zone['image_index']} → "
            f"'{zone['zone_id']}' ({zone['zone_label']})"
        )
        lines.append(line)
    
    return "\n".join(lines)

async def get_slots_and_groups(
        state: DesignEngineSchema,
        runtime: Runtime[RuntimeContext]
) -> DesignEngineSchema:
    user_requirements_schema = state.user_requirements_schema
    zones = user_requirements_schema.zones

    default_group_id = "default"
    global_constraints = user_requirements_schema.global_constraints
    surface_clusters_slots_available = {}

    image_objects = state.images
    zones_surface_metadata_map = {}
    zone_info = {}

    for zone in zones:

        primary_surfaces = zone.spatial_geometry.primary_surfaces
        if primary_surfaces == None or primary_surfaces == []:
            continue
        surfaces_metadata = {}
        image_object = image_objects[str(zone.linked_image_index)]
        if image_object.image_current_dimensions == None:
            print(f"Skipping {zone} as current dimensions of image not given")
            continue
        zones_surface_metadata_map[str(zone.zone_id)] = []
        zone_info[str(zone.zone_id)] = zone

        for primary_surface in primary_surfaces:
            # detected_surface_name = primary_surface.surface_name
            # archetype = primary_surface.archetype.value
            # group_id = primary_surface.group_id if primary_surface.group_id != None else default_group_id
            pot_size_ranking = primary_surface.pot_size_ranking
            surface_size_cm = primary_surface.surface_size_cm
            surface_bounding_box_coordinates = primary_surface.surface_bounding_box

            # surface_bounding_box_normalized_coordiates = _get_bounding_box_normalized_coordinates(
            #     surface_bounding_box_coordinates,
            #     img_width = image_object.image_current_dimensions["width"],
            #     img_height = image_object.image_current_dimensions["height"]
            # )

            expanded_bounding_box = _get_expanded_bounding_box(
                surface_bounding_box_coordinates,
                img_width = image_object.image_current_dimensions["width"],
                img_height = image_object.image_current_dimensions["height"]
            )
            print("EXPANDED BOUNDING BOX::: : : : : ",expanded_bounding_box)
            px_per_cm = (surface_bounding_box_coordinates[3] - surface_bounding_box_coordinates[1]) / surface_size_cm

            top_pots_available_to_size_map = {
                pot_size: POT_SIZE_MAPPING[pot_size] for pot_size in pot_size_ranking[:3]
            }

            smallest_pot_size = 10000
            size_to_top_pots_available_map = {}

            for pot, size in top_pots_available_to_size_map.items():
                if size < smallest_pot_size:
                    smallest_pot_size = size
                size_to_top_pots_available_map[size] = pot

            zones_surface_metadata_map[str(zone.zone_id)].append(
                {   
                    "surface": primary_surface,
                    "image_id": zone.linked_image_index,
                    "normalized_bounding_box": expanded_bounding_box,
                    "px_per_cm": px_per_cm,
                    "top_pots_available_to_size_map": top_pots_available_to_size_map,
                    "size_to_top_pots_available_map": size_to_top_pots_available_map,
                    "smallest_pot_size_px_radius": (smallest_pot_size * px_per_cm)/2
                }
            )

        print("ZONES SURFACE METATDAAAAA: : : :  : :    ",zones_surface_metadata_map)

    images_marked_for_space = {}
    for zone_id, zone_surface_metadata in zones_surface_metadata_map.items():
            # print(zone_surface_metadata)
            # print(zone_surface_metadata["image_id"])
            # print(type(zone_surface_metadata["image_id"]))
            image_path, grid_point_slot_id_map, primary_surface_grid_points_map = highlight_image_for_open_space(
                zone_id,
                zone_surface_metadata,
                image_object
            )

            images_marked_for_space[zone_id] = {
                "image_path": image_path,
                "grid_point_slot_id_map": grid_point_slot_id_map,
                "primary_surface_grid_points_map": primary_surface_grid_points_map,
                "zones": zone
            }

    #print(images_marked_for_space)

    metadata, image_index_to_path = prepare_llm_batch_input(images_marked_for_space)
    print(metadata)
    print(type(metadata))
    image_zone_mapping = build_image_mapping_text(metadata)
    print(metadata)

    filter_spots(
        metadata=metadata,
        image_index_to_path=image_index_to_path,
        image_zone_mapping=image_zone_mapping
    )



if __name__ == "__main__":

    user_requirements_schema = MultiZoneExtractionResult(
    analysis_trace=(
        "I0: type=outdoor balcony, furniture=[chair, plant stands], windows=none, light=bright, notes=[rug, many plants].\n\n"
        "TEXT ANALYSIS:\n"
        "The user is asking for plant suggestions for 'this room'. Since the user uploaded an image, I will assume they are referring to the space in the image.\n\n"
        "ENTITY RESOLUTION & LINKING:\n"
        "*   T1 (this room) = {coarse_type=UNKNOWN, location_clues=none, light_clues=none, size_clues=none, usage_clues=decor, unique_items=none}\n"
        "*   I0 (balcony image) = {coarse_type=balcony, location_clues=none, light_clues=bright, size_clues=small, usage_clues=leisure/decor, unique_items=rug}\n"
        "*   T1 (this room) vs I0 (balcony image) => HIGH MATCH (usage+light match)\n\n"
        "SUPREME COURT LOGIC:\n"
        "No conflicts detected."
    ),
    intent=[QueryIntent.RECOMMENDATION],
    reasoning="The user is asking for plant suggestions and has provided an image of a balcony. I am linking the text request to the image to provide relevant plant recommendations.",
    global_constraints=GlobalConstraints(
        user_location=GlobalLocationContext(),
        safety=GlobalSafety(),
        maintenance_lifestyle=MaintenanceLifestyle(),
        budget=GlobalBudget()
    ),
    zones=[
        ZoneRequest(
            zone_id='balcony_1',
            user_label='this room',
            linked_image_index=0,
            source_type=ZoneSourceType.LINKED_MATCH,
            space_context=SpaceContext(
                room_label='Patio_Terrace',
                room_scale='small',
                layout_shape='rectangular'
            ),
            spatial_geometry=SpatialGeometry(
                primary_surfaces=[
                    DetectedSurface(
                        surface_name='Floor',
                        archetype=SurfaceArchetypeEnum.FLOOR_ZONE,
                        surface_size_cm=100.0,
                        surface_features='wooden slats',
                        pot_size_ranking=[
                            'OUTDOOR_60_cm', 'OUTDOOR_44.5_cm', 'OUTDOOR_34.5_cm', 
                            'OUTDOOR_24.5_cm', 'INDOOR_40_cm', 'INDOOR_34.5_cm', 
                            'INDOOR_24.5_cm', 'INDOOR_14.5_cm', 'INDOOR_7_cm'
                        ],
                        spatial_reasoning=(
                            "The floor occupies the bottom half of the image. It is partially "
                            "occluded by plants. The floor is approximately 50% up from the "
                            "bottom of the image. The chair is behind the floor surface and the "
                            "plants are in front."
                        ),
                        surface_bounding_box=(500, 0, 999, 999),
                        group_id='balcony_zone'
                    ),
                    DetectedSurface(
                        surface_name='Shelf',
                        archetype=SurfaceArchetypeEnum.TIERED_SHELF,
                        surface_size_cm=20.0,
                        surface_features='black metal',
                        pot_size_ranking=[
                            'INDOOR_14.5_cm', 'INDOOR_7_cm', 'INDOOR_24.5_cm', 
                            'OUTDOOR_24.5_cm', 'INDOOR_34.5_cm', 'OUTDOOR_34.5_cm', 
                            'INDOOR_40_cm', 'OUTDOOR_44.5_cm', 'OUTDOOR_60_cm'
                        ],
                        spatial_reasoning=(
                            "The shelf is in the upper part of the image, attached to the wall. "
                            "It is behind the plants. The shelf is approximately 70% up from the "
                            "bottom of the image. The wall is behind the shelf."
                        ),
                        surface_bounding_box=(100, 450, 250, 600),
                        group_id='balcony_zone'
                    ),
                    DetectedSurface(
                        surface_name='Plant Stand',
                        archetype=SurfaceArchetypeEnum.SPOT_SURFACE,
                        surface_size_cm=25.0,
                        surface_features='black metal',
                        pot_size_ranking=[
                            'INDOOR_14.5_cm', 'INDOOR_7_cm', 'INDOOR_24.5_cm', 
                            'OUTDOOR_24.5_cm', 'INDOOR_34.5_cm', 'OUTDOOR_34.5_cm', 
                            'INDOOR_40_cm', 'OUTDOOR_44.5_cm', 'OUTDOOR_60_cm'
                        ],
                        spatial_reasoning=(
                            "The plant stand is in the middle of the image. It is behind the plants. "
                            "The plant stand is approximately 40% up from the bottom of the image. "
                            "The wall is behind the plant stand."
                        ),
                        surface_bounding_box=(300, 250, 500, 400),
                        group_id='balcony_zone'
                    )
                ],
                surface_materials=['wood', 'metal'],
                primary_micro_zones=['sunny balcony'],
                has_free_floor_space=FloorSpaceEnum.LIMITED,
                object_refs=['chair', 'plant stands'],
                anchor_points=None
            ),
            light_context=LightContext(
                natural_vs_artificial='Sun',
                direct_indirect=DirectIndirectEnum.DIRECT,
                brightness_level=BrightnessEnum.HIGH,
                hours_of_direct_sun=SunHoursEnum.AFTERNOON,
                light_direction='south',
                shadow_hardness='hard',
                glare_risk='high'
            ),
            zone_environment=ZoneEnvironment(
                environment_type=EnvironmentTypeEnum.OUTDOOR_BALCONY,
                humidity_hints=HumidityEnum.AVERAGE,
                wind_exposure_hints=WindExposureEnum.BREEZY
            ),
            zone_purpose=ZonePurposeEnum.BALCONY,
            usage_context=UsageContext(
                primary_purpose=PrimaryPurposeEnum.DECOR,
                secondary_purposes=['decor'],
                room_function='relaxation'
            ),
            style_context=StyleContext(
                design_archetype=DesignArchetypeEnum.BOHO,
                current_style_tags=['eclectic', 'colorful'],
                target_style_tags=['lush', 'vibrant'],
                dominant_palette=['green', 'brown', 'purple'],
                clutter_level_current='medium',
                desired_clutter_level='medium',
                vibe_keywords=['relaxing', 'natural']
            ),
            plant_preferences=PlantPreferences(
                plant_size_preference=PlantSizePrefEnum.SMALL,
                leaf_size_preference='small',
                growth_habit_preference='bushy',
                flowering_preference='no',
                fragrance_preference=FragrancePrefEnum.NO_SMELL,
                plant_aesthetic_preference='tropical',
                user_prefered_plants=[]
            ),
            zone_safety=None,
            quantity_preference=ZoneQuantity(
                plant_count_preference=10
                )
            )
        ]
    )





    user_requirements_schema = MultiZoneExtractionResult(
    analysis_trace=(
        "I0: type=indoor, furniture=[bathtub, vanity, shower], windows=1 large, light=bright, notes=[tile walls, chandelier].\n\n"
        "TEXT ANALYSIS:\n"
        "The user is asking for plant suggestions for this room.\n\n"
        "ENTITY RESOLUTION & LINKING:\n"
        "STEP A: ISOLATE ENTITIES\n"
        "- Image Entities:\n"
        "  - I0 = {coarse_type=bathroom, location_clues=none, light_clues=bright, size_clues=standard, usage_clues=hygiene, unique_items=bathtub, shower}.\n\n"
        "STEP B: SIMILARITY MATRIX\n"
        "- There is no text entity, so no linking is needed.\n\n"
        "STEP C: ASSIGNMENT RULES\n"
        "- Since there is no text entity, the image remains unlinked.\n"
    ),
    intent=[QueryIntent.RECOMMENDATION],
    reasoning="The user is asking for plant suggestions for the bathroom in the image. Since there is only one image, I will create one zone for the bathroom.",
    global_constraints=None,
    zones=[
        ZoneRequest(
            zone_id='bathroom_1',
            user_label='bathroom',
            linked_image_index=0,
            source_type=ZoneSourceType.IMAGE_AUTO,
            space_context=SpaceContext(
                room_label='Bathroom',
                room_scale='standard',
                layout_shape=None
            ),
            spatial_geometry=SpatialGeometry(
                primary_surfaces=[
                    DetectedSurface(
                        surface_name='window sill',
                        archetype=SurfaceArchetypeEnum.LINEAR_LEDGE,
                        surface_size_cm=120.0,
                        surface_features='black frame, marble sill',
                        pot_size_ranking=[
                            'INDOOR_14.5_cm', 'INDOOR_7_cm', 'INDOOR_24.5_cm', 
                            'INDOOR_34.5_cm', 'INDOOR_40_cm', 'OUTDOOR_24.5_cm', 
                            'OUTDOOR_24.5_cm', 'OUTDOOR_34.5_cm', 'OUTDOOR_44.5_cm', 
                            'OUTDOOR_60_cm'
                        ],
                        spatial_reasoning=(
                            "The window sill is located in the middle of the image, above the bathtub. "
                            "It is partially occluded by the bathtub. The window sill is approximately 50% "
                            "up from the floor. The window sill is a good location for a plant."
                        ),
                        surface_bounding_box=(235, 300, 400, 690),
                        group_id='window_zone'
                    ),
                    DetectedSurface(
                        surface_name='vanity counter',
                        archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
                        surface_size_cm=150.0,
                        surface_features='gray cabinets, white countertop',
                        pot_size_ranking=[
                            'INDOOR_24.5_cm', 'INDOOR_14.5_cm', 'INDOOR_34.5_cm', 
                            'INDOOR_7_cm', 'INDOOR_40_cm', 'OUTDOOR_24.5_cm', 
                            'OUTDOOR_24.5_cm', 'OUTDOOR_34.5_cm', 'OUTDOOR_44.5_cm', 
                            'OUTDOOR_60_cm'
                        ],
                        spatial_reasoning=(
                            "The vanity counter is located on the right side of the image. "
                            "It is partially occluded by a vase. The vanity counter is approximately 30% "
                            "up from the floor. The vanity counter is a good location for a plant."
                        ),
                        surface_bounding_box=(450, 690, 580, 950),
                        group_id='vanity_zone'
                    )
                ],
                surface_materials=['marble', 'wood'],
                primary_micro_zones=[],
                has_free_floor_space=FloorSpaceEnum.NONE,
                object_refs=['bathtub', 'vanity', 'shower'],
                anchor_points=[]
            ),
            light_context=LightContext(
                natural_vs_artificial='string',
                direct_indirect=DirectIndirectEnum.INDIRECT,
                brightness_level=BrightnessEnum.MEDIUM,
                hours_of_direct_sun=SunHoursEnum.MORNING,
                light_direction='west',
                shadow_hardness=None,
                glare_risk=None
            ),
            zone_environment=ZoneEnvironment(
                environment_type=EnvironmentTypeEnum.INDOOR,
                humidity_hints=HumidityEnum.HIGH,
                wind_exposure_hints=None
            ),
            zone_purpose=ZonePurposeEnum.HYGIENE,
            usage_context=UsageContext(
                primary_purpose=PrimaryPurposeEnum.DECOR,
                secondary_purposes=[],
                room_function=None
            ),
            style_context=StyleContext(
                design_archetype=DesignArchetypeEnum.MODERN,
                current_style_tags=[],
                target_style_tags=[],
                dominant_palette=['blue', 'gray', 'white'],
                clutter_level_current=None,
                desired_clutter_level=None,
                vibe_keywords=[]
            ),
            plant_preferences=PlantPreferences(
                plant_size_preference=PlantSizePrefEnum.SMALL,
                leaf_size_preference=None,
                growth_habit_preference=None,
                flowering_preference=None,
                fragrance_preference=None,
                plant_aesthetic_preference=None,
                user_prefered_plants=[]
            ),
            zone_safety=None,
            quantity_preference=None
        )
    ]
)


    user_requirements_schema = MultiZoneExtractionResult(
    analysis_trace=(
        "I0: type=indoor, furniture=[desk, shelves, chair], windows=1 large, light=bright, notes=[office setting].\n"
        "TEXT ANALYSIS:\n"
        "The user is asking for plant suggestions for the room in the image.\n"
        "ENTITY RESOLUTION & LINKING:\n"
        "STEP A: ISOLATE ENTITIES\n"
        "- Image Entities:\n"
        "  - I0 = {coarse_type=office, location_clues=desk, light_clues=bright, size_clues=standard, usage_clues=work, unique_items=large desk, shelves}\n"
        "STEP B: SIMILARITY MATRIX\n"
        "Since there is only one image and the user is asking for plant suggestions for the room in the image, we can assume that the image is the room that the user is asking about.\n"
        "STEP C: ASSIGNMENT RULES\n"
        "Since there is only one image, we can link the text entity to the image entity.\n"
        "SUPREME COURT LOGIC:\n"
        "No conflicts between text and image."
    ),
    intent=[QueryIntent.RECOMMENDATION],
    reasoning=(
        "The user is asking for plant suggestions for the room in the image. "
        "Since there is only one image, we can assume that the image is the room that the user is asking about. "
        "Therefore, we can link the text entity to the image entity and provide plant suggestions for the room in the image."
    ),
    global_constraints=None,
    zones=[
        ZoneRequest(
            zone_id='office_1',
            user_label='office',
            linked_image_index=0,
            source_type=ZoneSourceType.LINKED_MATCH,
            space_context=SpaceContext(
                room_label='Private_Office',
                room_scale='standard',
                layout_shape='rectangular'
            ),
            spatial_geometry=SpatialGeometry(
                primary_surfaces=[
                    DetectedSurface(
                        surface_name='Desk Top',
                        archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
                        surface_size_cm=200.0,
                        surface_features='black and wood finish',
                        pot_size_ranking=[
                            'INDOOR_14.5_cm', 'INDOOR_7_cm', 'INDOOR_24.5_cm', 
                            'INDOOR_34.5_cm', 'INDOOR_40_cm'
                        ],
                        spatial_reasoning=(
                            "The desk occupies the middle of the image. The desk is in front of the window "
                            "and the shelves. The desk is about 40% up from the floor."
                        ),
                        surface_bounding_box=(425, 500, 600, 950),
                        group_id='desk_group'
                    )
                ],
                surface_materials=['Wood', 'Laminate'],
                primary_micro_zones=['Bright Desk Area', 'Shelved Display Area'],
                has_free_floor_space=FloorSpaceEnum.AVAILABLE,
                object_refs=['Large Desk', 'Built-in Shelves'],
                anchor_points=['Empty shelf space', 'Corner of desk']
            ),
            light_context=LightContext(
                natural_vs_artificial='Sun',
                direct_indirect=DirectIndirectEnum.INDIRECT,
                brightness_level=BrightnessEnum.HIGH,
                hours_of_direct_sun=SunHoursEnum.MORNING,
                light_direction='south',
                shadow_hardness='soft',
                glare_risk='low'
            ),
            zone_environment=ZoneEnvironment(
                environment_type=EnvironmentTypeEnum.INDOOR,
                humidity_hints=HumidityEnum.AVERAGE,
                wind_exposure_hints=None
            ),
            zone_purpose=ZonePurposeEnum.WORK,
            usage_context=UsageContext(
                primary_purpose=PrimaryPurposeEnum.DECOR,
                secondary_purposes=['health'],
                room_function='office'
            ),
            style_context=StyleContext(
                design_archetype=DesignArchetypeEnum.MODERN,
                current_style_tags=['clean', 'organized'],
                target_style_tags=['calm', 'productive'],
                dominant_palette=['gray', 'wood'],
                clutter_level_current='low',
                desired_clutter_level='low',
                vibe_keywords=['professional', 'serene']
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
                plant_count_preference=3
            )
        )
    ]
)
    
    user_requirements_schema = MultiZoneExtractionResult(
    analysis_trace=(
        "I0: type=indoor, furniture=[desk, drawers], light=medium, notes=[office desk].\n\n"
        "TEXT ANALYSIS:\n"
        "The user is asking for plant suggestions for the room.\n\n"
        "ENTITY RESOLUTION & LINKING:\n"
        "I0 (desk image) => T1 (room) => HIGH MATCH (type+usage match)\n\n"
        "SUPREME COURT LOGIC:\n"
        "No conflicts detected."
    ),
    intent=[QueryIntent.RECOMMENDATION],
    reasoning=(
        "The user is asking for plant suggestions for the room. The image shows a desk, "
        "which is likely in an office or study. I will suggest plants that are suitable "
        "for an office environment."
    ),
    global_constraints=None,
    zones=[
        ZoneRequest(
            zone_id='office_1',
            user_label='room',
            linked_image_index=0,
            source_type=ZoneSourceType.LINKED_MATCH,
            space_context=SpaceContext(
                room_label='Private_Office',
                room_scale='small',
                layout_shape=None
            ),
            spatial_geometry=SpatialGeometry(
                primary_surfaces=[
                    DetectedSurface(
                        surface_name='Desk Top',
                        archetype=SurfaceArchetypeEnum.BROAD_SURFACE,
                        surface_size_cm=100.0,
                        surface_features='Wood, brown, rectangular',
                        pot_size_ranking=[
                            'INDOOR_14.5_cm', 'INDOOR_7_cm', 'INDOOR_24.5_cm', 
                            'INDOOR_34.5_cm', 'INDOOR_40_cm'
                        ],
                        spatial_reasoning=(
                            "The desk occupies the majority of the image. There are no objects in front "
                            "of the desk surface. The desk is approximately 20% up from the floor. "
                            "The drawers are behind the desk surface."
                        ),
                        surface_bounding_box=(15, 10, 320, 490),
                        group_id=None
                    )
                ],
                surface_materials=['Wood'],
                primary_micro_zones=[],
                has_free_floor_space=FloorSpaceEnum.AVAILABLE,
                object_refs=['Desk'],
                anchor_points=None
            ),
            light_context=LightContext(
                natural_vs_artificial=None,
                direct_indirect=DirectIndirectEnum.INDIRECT,
                brightness_level=BrightnessEnum.MEDIUM,
                hours_of_direct_sun=SunHoursEnum.NONE,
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
                secondary_purposes=None,
                room_function=None
            ),
            style_context=StyleContext(
                design_archetype=None,
                current_style_tags=None,
                target_style_tags=None,
                dominant_palette=None,
                clutter_level_current=None,
                desired_clutter_level=None,
                vibe_keywords=None
            ),
            plant_preferences=PlantPreferences(
                plant_size_preference=PlantSizePrefEnum.TINY,
                leaf_size_preference=None,
                growth_habit_preference=None,
                flowering_preference=None,
                fragrance_preference=None,
                plant_aesthetic_preference=None,
                user_prefered_plants=[]
            ),
            zone_safety=None,
            quantity_preference=None
        )
    ]
)




    async def main():
        design_engine_schema = DesignEngineSchema(
                user_query = "",
                user_requirements_schema = user_requirements_schema,
                images = {'0': ImageRecord(image_id='0', image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_2.jpg', image_analysis_matrix_dimesnion=(1000, 1000), compressed_image_path='/Users/ansh/Desktop/plants/plant_aesthetic_recommendation/image_analyser/goog/office_table_2_641_compressed.jpg', image_base64=None, image_original_dimensions={'width': 1080, 'height': 1080, 'aspect_ratio': 1.0, 'format': 'JPEG', 'mode': 'RGB', 'file_size_bytes': 77667, 'exif_data': None}, image_current_dimensions={'width': 640, 'height': 640, 'aspect_ratio': 1.0, 'format': 'JPEG', 'mode': 'RGB', 'file_size_bytes': 29947, 'exif_data': None}, bounding_box_coordinates_sequence=('ymin', 'xmin', 'ymax', 'xmax'))}
            )
        await get_slots_and_groups(
            state = design_engine_schema,
            runtime = Runtime(
                context = {}
            )
        )

    import asyncio
    asyncio.run(main())





    #         room_scale = zone.space_context.room_scale if zone.space_context.room_scale != None else "standard"
    #         if global_constraints == None:
    #             maintenance_level = "intermediate"
    #         else:
    #             maintenance_level = global_constraints.maintenance_lifestyle.maintenance_lifestyle if global_constraints.maintenance_lifestyle.maintenance_lifestyle != None else "intermediate"

    #         user_design_style = zone.style_context.design_archetype

    #         total_slots_available = CAPACITY_RULES[archetype]["base_slots"]
    #         slots_size = CAPACITY_RULES[archetype]["slot_size"]

    #         zone_slot_density = STYLE_DENSITY_MAP.get(user_design_style, 0.40) * ROOM_SCALE_DENSITY_MAPPING.get(room_scale) * MAINTENANCE_DENSITY_MAPPING.get(maintenance_level)

    #         slots_allowed = total_slots_available * zone_slot_density

    #         if group_id not in surface_clusters_slots_available.keys():
    #             surface_clusters_slots_available[group_id] = {}

    #         surface_clusters_slots_available[group_id].update({
    #             detected_surface_name: {
    #                 "total_slots_available": total_slots_available,
    #                 "slots_allowed": slots_allowed,
    #                 "zone_slot_density": zone_slot_density,
    #                 "slots_size": slots_size,
    #                 "archetype": archetype,
    #                 "anchor_points": zone.spatial_geometry.anchor_points,
    #                 "zone_id": zone.zone_id,
    #                 "zone_purpose": zone.zone_purpose
    #             }
    #         })

    # return {
    #     "surface_clusters_slots_available": surface_clusters_slots_available
    # }


