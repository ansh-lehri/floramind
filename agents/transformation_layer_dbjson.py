# transformation_layer_dbjson.py
from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("plant.transform")
logger.setLevel(logging.INFO)


# ------------------------------------------------------------
# 1) EXACT DB JSON STRUCTURE TEMPLATE (do not deviate)
# ------------------------------------------------------------
DB_SCHEMA_TEMPLATE: Dict[str, Any] = {
    "plants": {
        "identity": {
            "plant_id": None,
            "scientific_name": None,
            "common_name": None,
            "plant_type": None,
            "life_cycle": None,
            "growth_habit": None,
            "description": None,
        }
    },
    "plant_aliases": {
        "aliases": [
            {
                "alias": None,
                "locale": None,
                "alias_type": None,
            }
        ]
    },
    "plant_care_profile": {
        "light": {
            "light_min": None,
            "light_max": None,
            "direct_sun_hours_max": None,
            "light_notes": None,
        },
        "water": {
            "water_need": None,
            "drought_tolerance": None,
            "waterlogging_tolerance": None,
        },
        "soil": {
            "soil_texture": None,
            "soil_drainage": None,
            "potting_mix_notes": None,
            "preferred_ph_min": None,
            "preferred_ph_max": None,
            "salt_tolerance": None,
        },
        "humidity_air": {
            "humidity_pref": None,
            "dry_air_tolerance": None,
            "ventilation_need": None,
        },
        "temperature": {
            "comfort_temp_min_c": None,
            "comfort_temp_max_c": None,
            "absolute_temp_min_c": None,
            "heat_tolerance": None,
        },
        "care_difficulty": {
            "beginner_friendly": None,
            "care_difficulty": None,
            "growth_rate": None,
            "fertilizer_frequency": None,
        },
    },
    "plant_safety_profile": {
        "toxicity": {
            "toxicity_to_cats": None,
            "toxicity_to_dogs": None,
            "toxicity_to_kids": None,
        },
        "physical_risks": {
            "irritant_sap": None,
            "thorns_spines": None,
            "choking_hazard": None,
        },
        "health_risks": {
            "allergen_risk": None,
            "pest_attraction_risk": None,
        },
    },
    "plant_placement_profile": {
        "placement_modes": {
            "suitable_placements": [],
            "hanging_required": None,
            "climbing_support_required": None,
        },
        "space_requirements": {
            "min_clearance_width_cm": None,
            "recommended_pot_diameter_cm_min": None,
            "recommended_pot_diameter_cm_max": None,
        },
        "practicality_risks": {
            "stability_score_hint": None,
            "mess_score_hint": None,
            "fragility_score_hint": None,
        },
        "exposure_tolerance": {
            "wind_tolerance": None,
            "rain_tolerance": None,
            "foot_traffic_tolerance": None,
        },
    },
    "plant_function_profile": {
        "edible": {
            "is_edible": None,
            "edible_parts": [],
        }
    },
    "plant_aesthetic_profile": {
        "style_alignment": {
            "style_tags": [],
            "silhouette_tags": [],
            "air_purifying_score": None,
        },
        "visual_characteristics": {
            "color_tags": [],
            "leaf_size": None,
            "texture_tags": [],
        },
        "sensory_traits": {
            "flowering_behavior": None,
            "fragrance_level": None,
            "fragrance_time": None,
        },
    },
    "plant_market_profile": {
        "pricing": {
            "price_tier": None,
            "typical_price_min": None,
            "typical_price_max": None,
        },
        "availability": {
            "availability_regions": [],
            "common_in_nurseries": None,
        },
    },
}


# ------------------------------------------------------------
# 2) Helpers: safe get + enum normalization + strict set
# ------------------------------------------------------------
def _get(obj: Any, path: str, default=None):
    cur = obj
    for part in path.split("."):
        if cur is None:
            return default
        if hasattr(cur, part):
            cur = getattr(cur, part)
        elif isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur if cur is not None else default


def _enum_value(v: Any) -> Optional[str]:
    """
    Accepts:
      - Enum (str Enum): returns .value
      - plain string: returns as-is
    """
    if v is None:
        return None
    if hasattr(v, "value"):
        return getattr(v, "value")
    if isinstance(v, str):
        return v
    return str(v)


def _set_path_strict(root: Dict[str, Any], dotted_path: str, value: Any):
    """
    Strictly sets only existing paths (no new keys).
    dotted_path examples:
      'plant_care_profile.light.light_min'
      'plant_safety_profile.toxicity.toxicity_to_cats'
    """
    parts = dotted_path.split(".")
    cur: Any = root
    for p in parts[:-1]:
        if p not in cur:
            raise KeyError(f"Invalid path segment '{p}' in '{dotted_path}'")
        cur = cur[p]
    leaf = parts[-1]
    if leaf not in cur:
        raise KeyError(f"Invalid leaf '{leaf}' in '{dotted_path}'")
    cur[leaf] = value


def _append_unique_list_path(root: Dict[str, Any], dotted_path: str, items: List[Any]):
    # list field must exist already
    parts = dotted_path.split(".")
    cur: Any = root
    for p in parts:
        if p not in cur:
            raise KeyError(f"Invalid path segment '{p}' in '{dotted_path}'")
        cur = cur[p]
    if not isinstance(cur, list):
        raise TypeError(f"Path '{dotted_path}' is not a list field.")
    for it in items:
        if it not in cur:
            cur.append(it)


def _log(db_path: str, value: Any, sources: List[str], reasoning: str):
    logger.info("MAP %s = %r | sources=%s | %s", db_path, value, sources, reasoning)


# ------------------------------------------------------------
# 3) Mapping rules using YOUR enums (values)
# ------------------------------------------------------------

def _map_light(extraction: Any, out: Dict[str, Any]):
    """
    Uses:
      DirectIndirectEnum -> direct/indirect/shade
      BrightnessEnum -> low_light/medium_light/high_light
      SunHoursEnum -> 0_hours/1_3_hours/4_plus_hours
    Writes:
      plant_care_profile.light.light_min
      plant_care_profile.light.light_max
      plant_care_profile.light.direct_sun_hours_max
      plant_care_profile.light.light_notes
    """
    direct_indirect = _enum_value(_get(extraction, "light_context.direct_indirect"))
    brightness = _enum_value(_get(extraction, "light_context.brightness_level"))
    sun_hours = _enum_value(_get(extraction, "light_context.hours_of_direct_sun"))

    sources = []
    if direct_indirect: sources.append("light_context.direct_indirect")
    if brightness: sources.append("light_context.brightness_level")
    if sun_hours: sources.append("light_context.hours_of_direct_sun")

    if not sources:
        return

    # DB enums are your choice; here we store the same enum tokens from user POV
    # so your DB and recommender stay consistent.
    # Interpretation:
    # - light_min/light_max come from brightness
    # - direct/indirect/shade refines notes (and can bias min/max if you want later)
    light_min = None
    light_max = None

    # brightness -> min/max range
    if brightness == "low_light":
        light_min, light_max = "low_light", "low_light"
    elif brightness == "medium_light":
        light_min, light_max = "low_light", "medium_light"
    elif brightness == "high_light":
        light_min, light_max = "medium_light", "high_light"

    # direct_indirect can override expectations in a controlled way
    # (example: SHADE should never be high_light)
    if direct_indirect == "shade":
        light_min, light_max = "low_light", "low_light"
    elif direct_indirect == "indirect":
        # keep range; note will carry the nuance
        pass
    elif direct_indirect == "direct_sun":
        # allow high-light; keep brightness-based range
        pass

    # sun_hours maps directly
    if sun_hours:
        _set_path_strict(out, "plant_care_profile.light.direct_sun_hours_max", sun_hours)
        _log("plant_care_profile.light.direct_sun_hours_max", sun_hours, sources,
             "Directly mapped from SunHoursEnum")

    if light_min:
        _set_path_strict(out, "plant_care_profile.light.light_min", light_min)
        _log("plant_care_profile.light.light_min", light_min, sources,
             "Derived from BrightnessEnum (with DirectIndirectEnum guard)")

    if light_max:
        _set_path_strict(out, "plant_care_profile.light.light_max", light_max)
        _log("plant_care_profile.light.light_max", light_max, sources,
             "Derived from BrightnessEnum (with DirectIndirectEnum guard)")

    note = f"direct_indirect={direct_indirect}, brightness={brightness}, sun_hours={sun_hours}"
    _set_path_strict(out, "plant_care_profile.light.light_notes", note)
    _log("plant_care_profile.light.light_notes", note, sources, "Composed note for traceability")


def _map_environment_placement(extraction: Any, out: Dict[str, Any]):
    """
    EnvironmentTypeEnum -> placement_modes.suitable_placements
    WindExposureEnum -> exposure_tolerance.wind_tolerance
    """
    env_type = _enum_value(_get(extraction, "environment_context.environment_type"))
    wind = _enum_value(_get(extraction, "environment_context.wind_exposure_hints"))

    if env_type:
        _append_unique_list_path(out, "plant_placement_profile.placement_modes.suitable_placements", [env_type])
        _log("plant_placement_profile.placement_modes.suitable_placements", [env_type],
             ["environment_context.environment_type"],
             "Mapped EnvironmentTypeEnum to suitable_placements")

    if wind:
        _set_path_strict(out, "plant_placement_profile.exposure_tolerance.wind_tolerance", wind)
        _log("plant_placement_profile.exposure_tolerance.wind_tolerance", wind,
             ["environment_context.wind_exposure_hints"],
             "Mapped WindExposureEnum to wind_tolerance")


def _map_floor_space_to_placement(extraction: Any, out: Dict[str, Any]):
    """
    FloorSpaceEnum impacts placement_modes.suitable_placements + space hints.
    You said:
      AVAILABLE=yes => allows floor plants
      LIMITED=limited => tall/narrow floor plants only
      NONE=no => tabletop/hanging only

    Since your DB schema doesn't have "tabletop" explicitly,
    we log the intent by setting:
      - space_requirements.min_clearance_width_cm
      - hanging_required possibly (only if constraints allow)
    """
    floor_space = _enum_value(_get(extraction, "spatial_geometry.has_free_floor_space"))
    if not floor_space:
        return

    src = ["spatial_geometry.has_free_floor_space"]

    # These numeric defaults are only "hints" for query/ranking; tune later.
    if floor_space == "yes":
        _set_path_strict(out, "plant_placement_profile.space_requirements.min_clearance_width_cm", 30)
        _log("plant_placement_profile.space_requirements.min_clearance_width_cm", 30, src,
             "FloorSpaceEnum=AVAILABLE -> allow floor pots; set modest clearance hint")
    elif floor_space == "limited":
        _set_path_strict(out, "plant_placement_profile.space_requirements.min_clearance_width_cm", 20)
        _log("plant_placement_profile.space_requirements.min_clearance_width_cm", 20, src,
             "FloorSpaceEnum=LIMITED -> prefer narrower footprint; set smaller clearance hint")
    elif floor_space == "no":
        _set_path_strict(out, "plant_placement_profile.space_requirements.min_clearance_width_cm", 0)
        _log("plant_placement_profile.space_requirements.min_clearance_width_cm", 0, src,
             "FloorSpaceEnum=NONE -> no floor space; clearance hint 0 (rank compact/tabletop/hanging higher)")


def _map_size_and_room_scale(extraction: Any, out: Dict[str, Any]):
    """
    Uses:
      RoomScaleEnum: compact/standard/spacious
      PlantSizePrefEnum: desktop/small_pot/floor_plant/statement

    Writes:
      recommended_pot_diameter_cm_min/max
    """
    room_scale = _enum_value(_get(extraction, "space_context.room_scale"))
    size_pref = _enum_value(_get(extraction, "plant_preferences.plant_size_preference"))

    sources = []
    if room_scale: sources.append("space_context.room_scale")
    if size_pref: sources.append("plant_preferences.plant_size_preference")
    if not sources:
        return

    # base pot size from plant_size_preference
    pot_min = pot_max = None
    if size_pref == "desktop":
        pot_min, pot_max = 6, 10
    elif size_pref == "small_pot":
        pot_min, pot_max = 10, 18
    elif size_pref == "floor_plant":
        pot_min, pot_max = 18, 30
    elif size_pref == "statement":
        pot_min, pot_max = 30, 50

    # room_scale can cap the max (compact rooms discourage statement)
    if room_scale == "compact" and size_pref == "statement":
        pot_min, pot_max = 18, 30  # cap to floor_plant-ish
        _log("plant_placement_profile.space_requirements.recommended_pot_diameter_cm_max", pot_max, sources,
             "RoomScaleEnum=COMPACT caps statement preference to manageable pot sizes")

    if pot_min is not None:
        _set_path_strict(out, "plant_placement_profile.space_requirements.recommended_pot_diameter_cm_min", pot_min)
        _log("plant_placement_profile.space_requirements.recommended_pot_diameter_cm_min", pot_min, sources,
             "Derived pot diameter min from PlantSizePrefEnum (+ RoomScaleEnum cap)")

    if pot_max is not None:
        _set_path_strict(out, "plant_placement_profile.space_requirements.recommended_pot_diameter_cm_max", pot_max)
        _log("plant_placement_profile.space_requirements.recommended_pot_diameter_cm_max", pot_max, sources,
             "Derived pot diameter max from PlantSizePrefEnum (+ RoomScaleEnum cap)")


def _map_maintenance_and_watering(extraction: Any, out: Dict[str, Any]):
    """
    MaintenanceLevelEnum -> care_difficulty.beginner_friendly + care_difficulty.care_difficulty
    WateringFreqEnum -> drought_tolerance (and optionally water_need)
    """
    maint = _enum_value(_get(extraction, "maintenance_lifestyle.maintenance_level"))
    watering = _enum_value(_get(extraction, "maintenance_lifestyle.max_watering_per_week"))

    if maint:
        src = ["maintenance_lifestyle.maintenance_level"]
        if maint == "beginner":
            _set_path_strict(out, "plant_care_profile.care_difficulty.beginner_friendly", True)
            _set_path_strict(out, "plant_care_profile.care_difficulty.care_difficulty", "easy")
            _log("plant_care_profile.care_difficulty.care_difficulty", "easy", src,
                 "MaintenanceLevelEnum=BEGINNER -> easy + beginner_friendly")
        elif maint == "intermediate":
            _set_path_strict(out, "plant_care_profile.care_difficulty.beginner_friendly", False)
            _set_path_strict(out, "plant_care_profile.care_difficulty.care_difficulty", "medium")
            _log("plant_care_profile.care_difficulty.care_difficulty", "medium", src,
                 "MaintenanceLevelEnum=INTERMEDIATE -> medium difficulty")
        elif maint == "expert":
            _set_path_strict(out, "plant_care_profile.care_difficulty.beginner_friendly", False)
            _set_path_strict(out, "plant_care_profile.care_difficulty.care_difficulty", "any")
            _log("plant_care_profile.care_difficulty.care_difficulty", "any", src,
                 "MaintenanceLevelEnum=EXPERT -> no restriction (token 'any')")

    if watering:
        src = ["maintenance_lifestyle.max_watering_per_week"]
        # You explicitly said FORGETFUL=monthly => hard filter must have high drought tolerance.
        if watering == "monthly":
            _set_path_strict(out, "plant_care_profile.water.drought_tolerance", "high")
            _set_path_strict(out, "plant_care_profile.water.water_need", "low")
            _log("plant_care_profile.water.drought_tolerance", "high", src,
                 "WateringFreqEnum=FORGETFUL(monthly) -> require high drought tolerance")
        elif watering == "weekly":
            _set_path_strict(out, "plant_care_profile.water.drought_tolerance", "medium")
            _set_path_strict(out, "plant_care_profile.water.water_need", "medium")
            _log("plant_care_profile.water.water_need", "medium", src,
                 "WateringFreqEnum=WEEKEND(weekly) -> medium water need/tolerance")
        elif watering == "daily":
            _set_path_strict(out, "plant_care_profile.water.drought_tolerance", "low")
            _set_path_strict(out, "plant_care_profile.water.water_need", "high")
            _log("plant_care_profile.water.water_need", "high", src,
                 "WateringFreqEnum=ROUTINE(daily) -> allow high-thirst plants")


def _map_humidity(extraction: Any, out: Dict[str, Any]):
    """
    HumidityEnum -> humidity_pref + dry_air_tolerance
    """
    humidity = _enum_value(_get(extraction, "environment_context.humidity_hints"))
    if not humidity:
        return
    src = ["environment_context.humidity_hints"]

    _set_path_strict(out, "plant_care_profile.humidity_air.humidity_pref", humidity)
    _log("plant_care_profile.humidity_air.humidity_pref", humidity, src, "Mapped HumidityEnum to humidity_pref")

    if humidity == "dry_air":
        _set_path_strict(out, "plant_care_profile.humidity_air.dry_air_tolerance", "high")
        _log("plant_care_profile.humidity_air.dry_air_tolerance", "high", src,
             "HumidityEnum=DRY -> require high dry_air_tolerance")
    elif humidity == "average":
        _set_path_strict(out, "plant_care_profile.humidity_air.dry_air_tolerance", "medium")
        _log("plant_care_profile.humidity_air.dry_air_tolerance", "medium", src,
             "HumidityEnum=AVERAGE -> medium dry_air_tolerance")
    elif humidity == "high_humidity":
        _set_path_strict(out, "plant_care_profile.humidity_air.dry_air_tolerance", "low")
        _log("plant_care_profile.humidity_air.dry_air_tolerance", "low", src,
             "HumidityEnum=HIGH -> low dry_air_tolerance acceptable")


def _map_safety(extraction: Any, out: Dict[str, Any]):
    """
    PetPresenceEnum + PetSafetyReqEnum -> toxicity constraints
    KidPresenceEnum -> kid toxicity + thorns/choking
    ToxicitySensitivityEnum -> irritant sap constraints
    AllergyEnum -> allergen_risk + optionally flowering/fragrance preferences
    """
    pets = _enum_value(_get(extraction, "constraints_safety.pets_present"))
    pet_req = _enum_value(_get(extraction, "constraints_safety.pet_safety_required"))
    kids = _enum_value(_get(extraction, "constraints_safety.kids_present"))
    tox_sens = _enum_value(_get(extraction, "constraints_safety.toxicity_sensitivity"))
    allergy = _enum_value(_get(extraction, "constraints_safety.allergy_constraints"))

    # Pets
    if pets and pet_req:
        src = ["constraints_safety.pets_present", "constraints_safety.pet_safety_required"]
        strict = (pet_req == "strict_safety")
        if pets in {"cats", "both"} and strict:
            _set_path_strict(out, "plant_safety_profile.toxicity.toxicity_to_cats", "non_toxic")
            _log("plant_safety_profile.toxicity.toxicity_to_cats", "non_toxic", src,
                 "PetPresenceEnum includes cats + STRICT -> non_toxic")
        if pets in {"dogs", "both"} and strict:
            _set_path_strict(out, "plant_safety_profile.toxicity.toxicity_to_dogs", "non_toxic")
            _log("plant_safety_profile.toxicity.toxicity_to_dogs", "non_toxic", src,
                 "PetPresenceEnum includes dogs + STRICT -> non_toxic")
        if not strict:
            # tolerant: we still store preference-ish token if you want; keeping it mild:
            _log("plant_safety_profile.toxicity", None, src,
                 "PetSafetyReqEnum=TOLERANT -> no hard non_toxic enforcement in DB JSON")

    # Kids
    if kids == "yes":
        src = ["constraints_safety.kids_present"]
        _set_path_strict(out, "plant_safety_profile.toxicity.toxicity_to_kids", "non_toxic")
        _set_path_strict(out, "plant_safety_profile.physical_risks.thorns_spines", False)
        _set_path_strict(out, "plant_safety_profile.physical_risks.choking_hazard", False)
        _log("plant_safety_profile.toxicity.toxicity_to_kids", "non_toxic", src,
             "KidPresenceEnum=YES -> non-toxic + no thorns + no choking hazard")

    # Toxicity sensitivity
    if tox_sens == "skin_irritant":
        src = ["constraints_safety.toxicity_sensitivity"]
        _set_path_strict(out, "plant_safety_profile.physical_risks.irritant_sap", False)
        _log("plant_safety_profile.physical_risks.irritant_sap", False, src,
             "ToxicitySensitivityEnum=RASH -> avoid irritant sap")
    elif tox_sens == "poisonous":
        src = ["constraints_safety.toxicity_sensitivity"]
        # express via kid toxicity if present; otherwise log only (DB has no single 'general toxicity' field)
        _log("plant_safety_profile.toxicity", None, src,
             "ToxicitySensitivityEnum=INGESTION -> should prefer non-toxic; apply via pet/kid fields when available")

    # Allergy
    if allergy and allergy != "none":
        src = ["constraints_safety.allergy_constraints"]
        _set_path_strict(out, "plant_safety_profile.health_risks.allergen_risk", "low")
        _log("plant_safety_profile.health_risks.allergen_risk", "low", src,
             f"AllergyEnum={allergy} -> allergen_risk=low")

        # Optional: allergy impacts sensory traits (still within schema)
        if allergy == "scent":
            _set_path_strict(out, "plant_aesthetic_profile.sensory_traits.fragrance_level", "unscented")
            _log("plant_aesthetic_profile.sensory_traits.fragrance_level", "unscented", src,
                 "AllergyEnum=FRAGRANCE -> fragrance_level=unscented")
        if allergy == "pollen":
            _set_path_strict(out, "plant_aesthetic_profile.sensory_traits.flowering_behavior", "non_flowering")
            _log("plant_aesthetic_profile.sensory_traits.flowering_behavior", "non_flowering", src,
                 "AllergyEnum=POLLEN -> prefer non-flowering")


def _map_mess_tolerance(extraction: Any, out: Dict[str, Any]):
    """
    MessToleranceEnum -> practicality_risks.mess_score_hint
    """
    mess = _enum_value(_get(extraction, "constraints_safety.mess_tolerance"))
    if not mess:
        return
    src = ["constraints_safety.mess_tolerance"]
    _set_path_strict(out, "plant_placement_profile.practicality_risks.mess_score_hint", mess)
    _log("plant_placement_profile.practicality_risks.mess_score_hint", mess, src,
         "Mapped MessToleranceEnum to mess_score_hint")


def _map_fragrance_pref(extraction: Any, out: Dict[str, Any]):
    """
    FragrancePrefEnum -> sensory_traits.fragrance_level
    """
    frag = _enum_value(_get(extraction, "plant_preferences.fragrance_preference"))
    if not frag:
        return
    src = ["plant_preferences.fragrance_preference"]

    # Store your enum token directly or normalize to DB enum values.
    # Your enum values are: unscented / light_scent / strong_scent
    _set_path_strict(out, "plant_aesthetic_profile.sensory_traits.fragrance_level", frag)
    _log("plant_aesthetic_profile.sensory_traits.fragrance_level", frag, src,
         "Mapped FragrancePrefEnum to fragrance_level")


def _map_primary_purpose(extraction: Any, out: Dict[str, Any]):
    """
    PrimaryPurposeEnum:
      - edible -> is_edible=True
      - health (air-purifying) -> air_purifying_score boost token
      - aesthetic -> style-only (no hard fields)
      - privacy -> stored via silhouette_tags (bushy/tall) as schema-legal hint
      - gift -> availability/common_in_nurseries hint
    """
    purpose = _enum_value(_get(extraction, "usage_context.primary_purpose"))
    if not purpose:
        return
    src = ["usage_context.primary_purpose"]

    if purpose == "edible":
        _set_path_strict(out, "plant_function_profile.edible.is_edible", True)
        _log("plant_function_profile.edible.is_edible", True, src, "PrimaryPurposeEnum=EDIBLE -> hard edible")
    elif purpose == "health":
        _set_path_strict(out, "plant_aesthetic_profile.style_alignment.air_purifying_score", "high")
        _log("plant_aesthetic_profile.style_alignment.air_purifying_score", "high", src,
             "PrimaryPurposeEnum=AIR_PURIFYING -> boost air_purifying_score")
    elif purpose == "privacy":
        # within schema: silhouette tags hint
        _append_unique_list_path(out, "plant_aesthetic_profile.style_alignment.silhouette_tags", ["bushy", "tall"])
        _log("plant_aesthetic_profile.style_alignment.silhouette_tags", ["bushy", "tall"], src,
             "PrimaryPurposeEnum=PRIVACY -> silhouette tags hint bushy+tall")
    elif purpose == "gift":
        _set_path_strict(out, "plant_market_profile.availability.common_in_nurseries", True)
        _log("plant_market_profile.availability.common_in_nurseries", True, src,
             "PrimaryPurposeEnum=GIFTING -> prefer common_in_nurseries")


def _map_location_availability(extraction: Any, out: Dict[str, Any]):
    """
    Uses user_location (country/state/city) to fill availability_regions.
    (Only schema field available is a list of strings.)
    """
    country = _get(extraction, "user_location.country") or _get(extraction, "environment_context.user_location_country")
    if country:
        _append_unique_list_path(out, "plant_market_profile.availability.availability_regions", [str(country)])
        _log("plant_market_profile.availability.availability_regions", [str(country)],
             ["user_location.country", "environment_context.user_location_country"],
             "Mapped country to availability_regions")


# ------------------------------------------------------------
# 4) Main transformer
# ------------------------------------------------------------
class UserPOVToDBSchemaTransformer:
    """
    Input: ExtractionResult (user POV with your enums)
    Output: dict that matches DB_SCHEMA_TEMPLATE exactly.
    Reasoning: logged.
    """

    def transform(self, extraction_result: Any) -> Dict[str, Any]:
        out = deepcopy(DB_SCHEMA_TEMPLATE)

        # Apply mappings (order matters a bit)
        _map_light(extraction_result, out)
        _map_environment_placement(extraction_result, out)
        _map_floor_space_to_placement(extraction_result, out)
        _map_size_and_room_scale(extraction_result, out)

        _map_maintenance_and_watering(extraction_result, out)
        _map_humidity(extraction_result, out)

        _map_safety(extraction_result, out)
        _map_mess_tolerance(extraction_result, out)

        _map_fragrance_pref(extraction_result, out)
        _map_primary_purpose(extraction_result, out)
        _map_location_availability(extraction_result, out)

        return out


def transform_extraction_result_to_db_json(extraction_result: Any) -> Dict[str, Any]:
    """
    Convenience wrapper.
    """
    return UserPOVToDBSchemaTransformer().transform(extraction_result)
