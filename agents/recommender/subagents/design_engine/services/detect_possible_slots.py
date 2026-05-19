import  math

from typing import Any
from recommender.subagents.design_engine.constants import POT_PLACEMENT_STYLE_WEIGHTS, PLACEMENT_TYPE_POT_COUNT
#from recommender.data_schemas_enums.user_schema import MultiZoneExtractionResult, GlobalConstraints, ZoneRequest, DetectedSurface, StyleContext
from recommender.data_schemas_enums.user_schema import *




def get_possible_spots(
    pot_size,
    placement_type,
    area_coordinates: tuple[float, float],
    area_radius_cm: float | int
):
    if placement_type == "solitaire":
        return [area_coordinates]
    
    if placement_type == "duo":
        offset_distance = area_radius_cm / 2
        return [
            (area_coordinates[0] - offset_distance, area_coordinates[1]),
            (area_coordinates[0] + offset_distance, area_coordinates[1])
        ]
    if placement_type == "trio":
        offset_distance = area_radius_cm / 2
        top_corner = (area_coordinates[0], area_coordinates[1] - offset_distance)
        bottom_left = (
            area_coordinates[0] - offset_distance * math.sin(math.radians(60)),
            area_coordinates[1] + offset_distance * math.cos(math.radians(60))
        )

        bottom_right = (
            area_coordinates[0] + offset_distance * math.sin(math.radians(60)),
            area_coordinates[1] + offset_distance * math.cos(math.radians(60))
        )

        return [top_corner, bottom_left, bottom_right]


def get_ideal_pot_placement_type(
    possible_placement_types_for_pot_sizes: dict[str, list[str]],
    possible_pot_sizes_for_surface: dict[str, float | int],
    design_type: str,
    surface_size_cm: int | float
) -> dict[str, Any]:
    ideal_pot_placement_type = {}

    best_placement_type_score = 0
    best_placement_type = ""
    ideal_pot_size_type = ""

    for pot_size_type, pot_placement_types in possible_placement_types_for_pot_sizes.items():
        pot_size = possible_pot_sizes_for_surface[pot_size_type]
        for placement_type in pot_placement_types:
            total_pots_possible = PLACEMENT_TYPE_POT_COUNT[placement_type]
            total_width_needed = total_pots_possible * pot_size  ### SEE HOW TO INCLUDE MARGIN HERE>> IT CAN ONLY BE INCLUDED IF WE TAKE IT INTO ACCOUNT DURING get_pot_possible_placement_types

            pots_width_to_surface_ratio = total_width_needed / surface_size_cm

            placement_style_weight = POT_PLACEMENT_STYLE_WEIGHTS.get(design_type).get(placement_type)
            placement_type_score = placement_style_weight * pots_width_to_surface_ratio * 100

            if placement_type_score > best_placement_type_score:
                best_placement_type_score = placement_type_score
                best_placement_type = placement_type
                ideal_pot_size_type = pot_size_type

            #elif placement_type_score == best_placement_type_score:

    ideal_pot_placement_type["ideal_placement_type"] = best_placement_type
    ideal_pot_placement_type["ideal_pot_size_type"] = ideal_pot_size_type
    ideal_pot_placement_type["placement_type_score"] = best_placement_type_score

    return ideal_pot_size_type, best_placement_type


def get_pot_possible_placement_types(
        pot_sizes: dict[str, float | int], # key is some name to denote size. Ex: large
        circle_raidus: int | float
) -> dict[str, list[str]]: # key is the size name and value is the list of possible placement types for that size

    pot_size_placement_types = {}

    for pot_size_name, pot_size in pot_sizes.items():
        possible_placement_types = []
        if pot_size / 2 <= circle_raidus:
            possible_placement_types.append("solitaire")
        if pot_size / 2 <= (circle_raidus / 2):
            possible_placement_types.append("duo")
        if pot_size / 2 <= (circle_raidus / 2.55):
            possible_placement_types.append("trio")
        
        pot_size_placement_types[pot_size_name] = possible_placement_types

    return pot_size_placement_types