from dataclasses import dataclass
from typing import Any
import re
import xml.etree.ElementTree as ET
from xml.dom import minidom


def build_plant_placement_xml(
    placement_slots: dict,
    zone_info,
    plants_available: dict[str, dict[str, Any]]
) -> str:
    
    root = ET.Element("PlantPlacementInput")

    # ─── <Space> ────────────────────────────────────────────────────────────────
    space_el = ET.SubElement(root, "Space")
    
    room_type = (
        zone_info.space_context.room_label
        if zone_info.space_context and zone_info.space_context.room_label
        else "Unknown"
    )
    ET.SubElement(space_el, "RoomType").text = room_type

    room_function = (
        zone_info.usage_context.room_function
        if zone_info.usage_context and zone_info.usage_context.room_function
        else _infer_room_function(zone_info)
    )
    ET.SubElement(space_el, "RoomFunction").text = room_function

    # ─── <Spots> ────────────────────────────────────────────────────────────────
    spots_el = ET.SubElement(root, "Spots")

    # Build a surface lookup from zone_info for enriching spot data
    surface_lookup = {}
    if zone_info.spatial_geometry and zone_info.spatial_geometry.primary_surfaces:
        for surface in zone_info.spatial_geometry.primary_surfaces:
            surface_lookup[surface.surface_name.lower()] = surface

    for surface_name, spots in placement_slots.items():
        surface_data = surface_lookup.get(surface_name.lower())

        for spot in spots:
            zone_id = spot.get("zone_id", (0, 0))
            x, y = zone_id if isinstance(zone_id, (tuple, list)) else (zone_id, 0)
            spot_id = f"{surface_name}_{x}_{y}"

            spot_el = ET.SubElement(spots_el, "Spot")
            ET.SubElement(spot_el, "id").text = spot_id

            chars_el = ET.SubElement(spot_el, "Characteristics")
            ET.SubElement(chars_el, "Radius").text = str(spot.get("radius", ""))

            surface_el = ET.SubElement(chars_el, "SpotSurface")

            # SurfaceType: prefer archetype from zone_info, fallback to surface_name
            if surface_data and surface_data.archetype:
                archetype_val = (
                    surface_data.archetype.value
                    if hasattr(surface_data.archetype, "value")
                    else str(surface_data.archetype)
                )
                # Convert enum value to a title-case surface type label
                surface_type = _archetype_to_surface_type(surface_name, archetype_val)
            else:
                surface_type = surface_name.replace("_", " ").title()
            ET.SubElement(surface_el, "SurfaceType").text = surface_type

            # SurfaceDesign: archetype value
            if surface_data and surface_data.archetype:
                design = (
                    surface_data.archetype.value
                    if hasattr(surface_data.archetype, "value")
                    else str(surface_data.archetype)
                )
            else:
                design = "unknown"
            ET.SubElement(surface_el, "SurfaceDesign").text = design

            # SurfaceSize
            if surface_data and surface_data.surface_size_cm:
                size_str = f"{surface_data.surface_size_cm}cm"
            else:
                size_str = "unknown"
            ET.SubElement(surface_el, "SurfaceSize").text = size_str

            # SurfaceFeatures: combine features + objects
            features_parts = []
            if surface_data:
                if surface_data.surface_features:
                    features_parts.append(
                        surface_data.surface_features.replace(" ", "_").replace(",", "")
                    )
                if surface_data.surface_objects:
                    obj_str = ", ".join(
                        f"contains_{object.object_name}" if "laptop" in object.object_name or "monitor" in object.object_name else object.object_name
                        for object in surface_data.surface_objects
                    )
                    features_parts.append(obj_str)
            ET.SubElement(surface_el, "SurfaceFeatures").text = ", ".join(features_parts) or "none"

            ET.SubElement(chars_el, "SpotSurroundingDescription").text = spot.get("description", "")

            # AvailablePotSizes: sourced from surface pot_size_ranking
            if surface_data and surface_data.pot_size_ranking:
                pot_sizes = ", ".join(
                    _format_pot_size(p) for p in surface_data.pot_size_ranking
                )
            else:
                pot_sizes = "unknown"
            ET.SubElement(spot_el, "AvailablePotSizes").text = pot_sizes

    # ─── <UserStylePreference> ──────────────────────────────────────────────────
    style_el = ET.SubElement(root, "UserStylePreference")

    design_archetype = (
        zone_info.style_context.design_archetype.value
        if zone_info.style_context
        and zone_info.style_context.design_archetype
        and hasattr(zone_info.style_context.design_archetype, "value")
        else (
            str(zone_info.style_context.design_archetype)
            if zone_info.style_context and zone_info.style_context.design_archetype
            else "Modern"
        )
    )
    ET.SubElement(style_el, "DesignArchetype").text = design_archetype.title()

    vibe_keywords = (
        ", ".join(zone_info.style_context.vibe_keywords)
        if zone_info.style_context and zone_info.style_context.vibe_keywords
        else ""
    )
    ET.SubElement(style_el, "VibeKeywords").text = vibe_keywords

    primary_purpose = (
        zone_info.usage_context.primary_purpose.value
        if zone_info.usage_context
        and zone_info.usage_context.primary_purpose
        and hasattr(zone_info.usage_context.primary_purpose, "value")
        else "Decoration"
    )
    ET.SubElement(style_el, "PrimaryPurpose").text = primary_purpose.replace("_", " ").title()

    plant_size_pref = (
        zone_info.plant_preferences.plant_size_preference.value
        if zone_info.plant_preferences
        and zone_info.plant_preferences.plant_size_preference
        and hasattr(zone_info.plant_preferences.plant_size_preference, "value")
        else "Medium"
    )
    ET.SubElement(style_el, "PreferredPlantSize").text = plant_size_pref.replace("_", " ").title()

    # ─── <AvailablePlants> ──────────────────────────────────────────────────────
    plants_available_el = ET.SubElement(root, "AvailablePlants")

    # Field mapping: XML tag -> list of possible dict keys to try (in order)
    FIELD_MAP = [
        ("ScientificName",    ["scientific_name"]),
        ("GrowthHabit",       ["growth_habit"]),
        ("Silhouette",        ["silhouette_tags", "silhouette"]),
        ("LeafSize",          ["leaf_size"]),
        ("MinPotSize",        ["recommended_pot_diameter_cm_min", "min_pot_size"]),
        ("MaxPotSize",        ["recommended_pot_diameter_cm_max", "max_pot_size"]),
        ("StylePreferences",  ["style_tags", "style_preferences"]),
        ("ColorTexture",      ["color_tags", "color_texture", "texture_tags"]),
        ("CareDifficulty",    ["care_difficulty"]),
        ("GrowthRate",        ["growth_rate"]),
        ("MessScoreHint",     ["mess_score_hint"]),
    ]

    for plant_id, plant_data in plants_available.items():
        plant_el = ET.SubElement(plants_available_el, "Plant")
        ET.SubElement(plant_el, "id").text = plant_id

        for xml_tag, keys in FIELD_MAP:
            value = _first_found(plant_data, keys)
            ET.SubElement(plant_el, xml_tag).text = _normalize_value(value)

    return _pretty_print_xml(root)


# ─── Helpers ────────────────────────────────────────────────────────────────────

def _first_found(data: dict, keys: list[str]) -> Any:
    """Return the first non-None value found from a list of keys."""
    for key in keys:
        val = data.get(key)
        if val is not None:
            return val
    return ""


def _normalize_value(value: Any) -> str:
    """Convert any value type to a clean string for XML text content."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(
            v.value if hasattr(v, "value") else str(v) for v in value
        )
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _format_pot_size(pot_str: str) -> str:
    """Convert 'INDOOR_7_cm' -> '7_cm'"""
    return re.sub(r"^INDOOR_", "", pot_str)


def _archetype_to_surface_type(surface_name: str, archetype_val: str) -> str:
    """
    Map surface name + archetype to a human-readable SurfaceType label.
    Prefers a curated mapping, falls back to title-cased surface name.
    """
    curated = {
        "desk": "Work_Station_Desk",
        "shelves": "tiered_shelf",
        "shelf": "tiered_shelf",
        "cabinet": "Cabinet",
        "cabinets": "Cabinet",
        "windowsill": "Windowsill",
        "floor": "Floor",
        "table": "Table",
        "countertop": "Countertop",
    }
    return curated.get(surface_name.lower(), surface_name.replace("_", " ").title())


def _infer_room_function(zone_info) -> str:
    """Infer a room function description from available zone context."""
    parts = []
    if zone_info.zone_purpose:
        purpose = (
            zone_info.zone_purpose.value
            if hasattr(zone_info.zone_purpose, "value")
            else str(zone_info.zone_purpose)
        )
        parts.append(purpose)
    if zone_info.usage_context and zone_info.usage_context.primary_purpose:
        p = zone_info.usage_context.primary_purpose
        parts.append(p.value if hasattr(p, "value") else str(p))
    return ", ".join(parts).capitalize() if parts else "General use"


# def _pretty_print_xml(root: ET.Element) -> str:
#     """Return a pretty-printed XML string."""
#     raw = ET.tostring(root, encoding="unicode")
#     parsed = minidom.parseString(raw)
#     return parsed.toprettyxml(indent="    ", encoding=None).replace(
#         '<?xml version="1.0" ?>\n', ""
#     )

def _pretty_print_xml(root: ET.Element) -> str:
    """Return a pretty-printed XML string with explicit open/close tags for empty elements."""
    raw = ET.tostring(root, encoding="unicode")
    parsed = minidom.parseString(raw)
    result = parsed.toprettyxml(indent="    ", encoding=None).replace(
        '<?xml version="1.0" ?>\n', ""
    )
    # Convert self-closing empty tags <Tag/> → <Tag></Tag>
    result = re.sub(r'<(\w+)/>', r'<\1></\1>', result)
    return result



if __name__ == "__main__":

    from recommender.data_schemas_enums.user_schema import *

    placement_slots_living = {
        "windowsill": [
            {
                "zone_id": (320, 90),
                "radius": 15,
                "description": "Left end of the windowsill, receives full morning sun.",
            },
            {
                "zone_id": (480, 90),
                "radius": 15,
                "description": "Right end of the windowsill, partially shaded by curtain.",
            },
        ],
        "floor": [
            {
                "zone_id": (200, 600),
                "radius": 40,
                "description": "Corner spot beside the sofa, next to a floor lamp.",
            }
        ],
    }

    zone_info_living = ZoneRequest(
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
                        number_of_plants_possible_to_keep = 2,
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
                        number_of_plants_possible_to_keep = 2,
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
                        number_of_plants_possible_to_keep = 2,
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

    plants_available_living = {
    "plant_monstera_001": {
        "scientific_name": "Monstera deliciosa",
        "growth_habit": "Climbing",
        "silhouette_tags": ["Spreading", "Architectural"],
        "leaf_size": "Giant",
        "recommended_pot_diameter_cm_min": 20,
        "recommended_pot_diameter_cm_max": 45,
        "style_tags": ["Tropical", "Boho", "Modern"],
        "color_tags": ["Deep green"],
        "texture_tags": ["Fenestrated", "Glossy"],
        "care_difficulty": "Medium",
        "growth_rate": "Fast",
        "mess_score_hint": "Medium",
    },
    "plant_zz_002": {
        "scientific_name": "Zamioculcas zamiifolia",
        "growth_habit": "Upright",
        "silhouette_tags": ["Vase-shaped"],
        "leaf_size": "Medium",
        "recommended_pot_diameter_cm_min": 15,
        "recommended_pot_diameter_cm_max": 35,
        "style_tags": ["Minimalist", "Modern", "Industrial"],
        "color_tags": ["Dark glossy green"],
        "texture_tags": ["Waxy", "Smooth"],
        "care_difficulty": "Low",
        "growth_rate": "Slow",
        "mess_score_hint": "Low",
    },
}

    test_xml = build_plant_placement_xml(
        placement_slots = placement_slots_living,
        zone_info = zone_info_living,
        plants_available = plants_available_living
    )


    print(test_xml)