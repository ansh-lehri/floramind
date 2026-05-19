from typing import Optional, List, Dict
from recommender.data_schemas_enums.enums import (
    BrightnessEnum,
    DirectIndirectEnum,
    SunHoursEnum,
    EnvironmentTypeEnum,
    HumidityEnum,
    WindExposureEnum,
    PrimaryPurposeEnum,
    PetPresenceEnum,
    PetSafetyReqEnum,
    KidPresenceEnum,
    ToxicitySensitivityEnum,
    AllergyEnum,
    MessToleranceEnum,
    MaintenanceLevelEnum,
    WateringFreqEnum,
    PlantSizePrefEnum,
    FragrancePrefEnum,
    ClimateZoneEnum,
    FloorSpaceEnum
)
from recommender.data_schemas_enums.user_preference_schema import ExtractionResult

# ---- LIGHT ----

def map_light_min_max(
    brightness: Optional[BrightnessEnum],
    directness: Optional[DirectIndirectEnum],
):
    """
    Map user light context -> plant_care_profile.light.light_min / light_max.
    Returns DB enums as simple strings.
    """
    if not brightness and not directness:
        return None, None

    # Base on brightness first
    if brightness == BrightnessEnum.LOW:
        light_min = "very_low_light"
        light_max = "low_light"
    elif brightness == BrightnessEnum.MEDIUM:
        light_min = "low_light"
        light_max = "medium_light"
    elif brightness == BrightnessEnum.HIGH:
        light_min = "medium_light"
        light_max = "high_light"
    else:
        light_min = light_max = None

    # Refine upper bound using directness
    if directness == DirectIndirectEnum.DIRECT:
        light_max = "full_sun"   # if your DB supports this value
    elif directness == DirectIndirectEnum.SHADE:
        light_max = "low_light"

    return light_min, light_max


def map_direct_sun_hours_max(hours: Optional[SunHoursEnum]) -> Optional[str]:
    if not hours:
        return None
    if hours == SunHoursEnum.NONE:
        return "none"
    if hours == SunHoursEnum.MORNING:
        return "up_to_3_hours"
    if hours == SunHoursEnum.AFTERNOON:
        return "four_plus_hours"
    return None


# ---- WATER ----

def map_water_need(freq: Optional[WateringFreqEnum]) -> Optional[str]:
    if not freq:
        return None
    if freq == WateringFreqEnum.FORGETFUL:
        return "low"
    if freq == WateringFreqEnum.WEEKEND:
        return "medium"
    if freq == WateringFreqEnum.ROUTINE:
        return "high"
    return None


def map_drought_tolerance(freq: Optional[WateringFreqEnum]) -> Optional[str]:
    if not freq:
        return None
    if freq == WateringFreqEnum.FORGETFUL:
        return "high"
    if freq == WateringFreqEnum.WEEKEND:
        return "medium"
    if freq == WateringFreqEnum.ROUTINE:
        return "low"
    return None


# ---- HUMIDITY ----

def map_humidity_pref(h: Optional[HumidityEnum]) -> Optional[str]:
    if not h:
        return None
    if h == HumidityEnum.DRY:
        return "low_humidity"
    if h == HumidityEnum.AVERAGE:
        return "medium_humidity"
    if h == HumidityEnum.HIGH:
        return "high_humidity"
    return None


def map_dry_air_tolerance(h: Optional[HumidityEnum]) -> Optional[str]:
    if not h:
        return None
    if h == HumidityEnum.DRY:
        return "high"
    if h == HumidityEnum.AVERAGE:
        return "medium"
    if h == HumidityEnum.HIGH:
        return "low"
    return None


# ---- TEMPERATURE ----

def map_temperature_from_climate(
    env_type: Optional[EnvironmentTypeEnum],
    climate: Optional[ClimateZoneEnum],
) -> Dict[str, Optional[float] | Optional[str]]:
    """
    Very coarse defaults – you can wire in real climate data later.
    """
    if env_type == EnvironmentTypeEnum.INDOOR:
        return {
            "comfort_temp_min_c": 18.0,
            "comfort_temp_max_c": 26.0,
            "absolute_temp_min_c": 10.0,
            "heat_tolerance": "medium",
        }

    if climate == ClimateZoneEnum.TROPICAL:
        return {
            "comfort_temp_min_c": 20.0,
            "comfort_temp_max_c": 32.0,
            "absolute_temp_min_c": 15.0,
            "heat_tolerance": "high",
        }
    if climate == ClimateZoneEnum.ARID:
        return {
            "comfort_temp_min_c": 15.0,
            "comfort_temp_max_c": 32.0,
            "absolute_temp_min_c": 5.0,
            "heat_tolerance": "high",
        }
    if climate == ClimateZoneEnum.TEMPERATE:
        return {
            "comfort_temp_min_c": 10.0,
            "comfort_temp_max_c": 28.0,
            "absolute_temp_min_c": 0.0,
            "heat_tolerance": "medium",
        }
    if climate == ClimateZoneEnum.COLD:
        return {
            "comfort_temp_min_c": 5.0,
            "comfort_temp_max_c": 24.0,
            "absolute_temp_min_c": -10.0,
            "heat_tolerance": "low",
        }

    # Fallback
    return {
        "comfort_temp_min_c": None,
        "comfort_temp_max_c": None,
        "absolute_temp_min_c": None,
        "heat_tolerance": None,
    }


# ---- CARE DIFFICULTY ----

def map_beginner_friendly(level: Optional[MaintenanceLevelEnum]) -> Optional[bool]:
    if not level:
        return None
    return level == MaintenanceLevelEnum.BEGINNER


def map_care_difficulty(level: Optional[MaintenanceLevelEnum]) -> Optional[str]:
    if not level:
        return None
    # Directly reuse labels in DB
    return level.value


def map_growth_rate(primary_purpose: Optional[PrimaryPurposeEnum]) -> Optional[str]:
    if not primary_purpose:
        return None
    if primary_purpose == PrimaryPurposeEnum.PRIVACY:
        return "fast"
    return "medium"


def map_fertilizer_frequency(freq: Optional[WateringFreqEnum]) -> Optional[str]:
    if not freq:
        return None
    if freq == WateringFreqEnum.FORGETFUL:
        return "low"
    if freq == WateringFreqEnum.WEEKEND:
        return "medium"
    if freq == WateringFreqEnum.ROUTINE:
        return "high"
    return None


# ---- SAFETY / TOXICITY ----

def map_toxicity_constraints(
    pets: Optional[PetPresenceEnum],
    pet_req: Optional[PetSafetyReqEnum],
    kids: Optional[KidPresenceEnum],
) -> Dict[str, Optional[str]]:
    """
    This expresses *desired maximum toxicity* level for filtering.
    """
    tox_cats = tox_dogs = tox_kids = None

    if pets and pets != PetPresenceEnum.NO_PETS:
        if pet_req == PetSafetyReqEnum.STRICT:
            tox_cats = tox_dogs = "non_toxic"
        else:
            tox_cats = tox_dogs = "mild"

    if kids and kids != KidPresenceEnum.NO_KIDS:
        tox_kids = "non_toxic"

    return {
        "toxicity_to_cats": tox_cats,
        "toxicity_to_dogs": tox_dogs,
        "toxicity_to_kids": tox_kids,
    }


def map_allergen_risk(allergy: Optional[AllergyEnum]) -> Optional[str]:
    if not allergy or allergy == AllergyEnum.NONE:
        return None
    # Use allergy type as the risk tag directly
    return allergy.value


# ---- PLACEMENT ----

def map_suitable_placements(
    env_type: Optional[EnvironmentTypeEnum],
    has_floor_space: Optional[FloorSpaceEnum],
    primary_surfaces: Optional[List[str]],
) -> List[str]:
    placements: List[str] = []

    if env_type == EnvironmentTypeEnum.INDOOR:
        if has_floor_space in (FloorSpaceEnum.AVAILABLE, FloorSpaceEnum.LIMITED):
            placements.append("indoor_floor")
        if primary_surfaces and any(s in ["desk", "table", "shelf"] for s in primary_surfaces):
            placements.append("tabletop")
        placements.append("windowsill")  # safe default for most indoor

    elif env_type in (EnvironmentTypeEnum.OUTDOOR_BALCONY, EnvironmentTypeEnum.OUTDOOR_GARDEN):
        placements.append("outdoor_container")
        if env_type == EnvironmentTypeEnum.OUTDOOR_GARDEN:
            placements.append("in_ground")

    return list(dict.fromkeys(placements))  # dedupe


def map_space_requirements(size_pref: Optional[PlantSizePrefEnum]) -> Dict[str, Optional[float]]:
    if not size_pref:
        return {
            "min_clearance_width_cm": None,
            "recommended_pot_diameter_cm_min": None,
            "recommended_pot_diameter_cm_max": None,
        }

    if size_pref == PlantSizePrefEnum.TINY:
        return {"min_clearance_width_cm": 15.0, "recommended_pot_diameter_cm_min": 8.0, "recommended_pot_diameter_cm_max": 15.0}
    if size_pref == PlantSizePrefEnum.SMALL:
        return {"min_clearance_width_cm": 30.0, "recommended_pot_diameter_cm_min": 12.0, "recommended_pot_diameter_cm_max": 20.0}
    if size_pref == PlantSizePrefEnum.MEDIUM:
        return {"min_clearance_width_cm": 45.0, "recommended_pot_diameter_cm_min": 20.0, "recommended_pot_diameter_cm_max": 30.0}
    if size_pref == PlantSizePrefEnum.LARGE:
        return {"min_clearance_width_cm": 70.0, "recommended_pot_diameter_cm_min": 30.0, "recommended_pot_diameter_cm_max": 45.0}

    return {
        "min_clearance_width_cm": None,
        "recommended_pot_diameter_cm_min": None,
        "recommended_pot_diameter_cm_max": None,
    }


def map_mess_score(mess: Optional[MessToleranceEnum]) -> Optional[str]:
    if not mess:
        return None
    if mess == MessToleranceEnum.PRISTINE:
        return "low"
    if mess == MessToleranceEnum.AVERAGE:
        return "medium"
    if mess == MessToleranceEnum.CHAOTIC:
        return "high"
    return None


def map_wind_tolerance(w: Optional[WindExposureEnum]) -> Optional[str]:
    if not w:
        return None
    if w == WindExposureEnum.PROTECTED:
        return "low"
    if w == WindExposureEnum.BREEZY:
        return "medium"
    if w == WindExposureEnum.EXPOSED:
        return "high"
    return None



def user_to_plant_profiles(extraction: ExtractionResult) -> dict:
    """
    Convert user POV (ExtractionResult) into the subset of plant DB schema
    that can be inferred directly from user inputs.
    """
    lc = extraction.light_context
    env = extraction.environment_context
    usage = extraction.usage_context
    cons = extraction.constraints_safety
    maint = extraction.maintenance_lifestyle
    space = extraction.space_context
    geom = extraction.spatial_geometry
    style = extraction.style_context
    prefs = extraction.plant_preferences
    budget = extraction.budget_quantity
    loc = extraction.user_location

    # ---------- plant_care_profile ----------

    light_min, light_max = map_light_min_max(
        brightness=lc.brightness_level if lc else None,
        directness=lc.direct_indirect if lc else None,
    )
    direct_sun_max = map_direct_sun_hours_max(
        lc.hours_of_direct_sun if lc else None
    )

    light_notes_parts = []
    if lc and lc.natural_vs_artificial:
        light_notes_parts.append(lc.natural_vs_artificial)
    if lc and lc.light_direction:
        light_notes_parts.append(f"direction: {lc.light_direction}")
    if lc and lc.glare_risk:
        light_notes_parts.append(f"glare: {lc.glare_risk}")
    light_notes = "; ".join(light_notes_parts) if light_notes_parts else None

    water_need = map_water_need(
        maint.max_watering_per_week if maint else None
    )
    drought_tolerance = map_drought_tolerance(
        maint.max_watering_per_week if maint else None
    )

    humidity_pref = map_humidity_pref(
        env.humidity_hints if env else None
    )
    dry_air_tol = map_dry_air_tolerance(
        env.humidity_hints if env else None
    )

    temp_data = map_temperature_from_climate(
        env_type=env.environment_type if env else None,
        climate=env.climate_zone_hint if env else None,
    )

    beginner_friendly = map_beginner_friendly(
        maint.maintenance_level if maint else None
    )
    care_difficulty = map_care_difficulty(
        maint.maintenance_level if maint else None
    )
    growth_rate = map_growth_rate(
        usage.primary_purpose if usage else None
    )
    fertilizer_freq = map_fertilizer_frequency(
        maint.max_watering_per_week if maint else None
    )

    plant_care_profile = {
        "light": {
            "light_min": light_min,
            "light_max": light_max,
            "direct_sun_hours_max": direct_sun_max,
            "light_notes": light_notes,
        },
        "water": {
            "water_need": water_need,
            "drought_tolerance": drought_tolerance,
            # no direct signal in user schema → omit waterlogging_tolerance
        },
        "soil": {
            # user schema has no explicit soil info → omit all soil-specific fields
        },
        "humidity_air": {
            "humidity_pref": humidity_pref,
            "dry_air_tolerance": dry_air_tol,
            # ventilation_need only weakly inferred from allergy; can be added if desired
        },
        "temperature": {
            "comfort_temp_min_c": temp_data["comfort_temp_min_c"],
            "comfort_temp_max_c": temp_data["comfort_temp_max_c"],
            "absolute_temp_min_c": temp_data["absolute_temp_min_c"],
            "heat_tolerance": temp_data["heat_tolerance"],
        },
        "care_difficulty": {
            "beginner_friendly": beginner_friendly,
            "care_difficulty": care_difficulty,
            "growth_rate": growth_rate,
            "fertilizer_frequency": fertilizer_freq,
        },
    }

    # Remove empty sub-objects for cleanliness
    plant_care_profile["soil"] = {
        k: v for k, v in plant_care_profile["soil"].items() if v is not None
    }

    # ---------- plant_safety_profile ----------

    tox_map = map_toxicity_constraints(
        pets=cons.pets_present if cons else None,
        pet_req=cons.pet_safety_required if cons else None,
        kids=cons.kids_present if cons else None,
    )
    allergen_risk = map_allergen_risk(
        cons.allergy_constraints if cons else None
    )

    plant_safety_profile = {
        "toxicity": {
            "toxicity_to_cats": tox_map["toxicity_to_cats"],
            "toxicity_to_dogs": tox_map["toxicity_to_dogs"],
            "toxicity_to_kids": tox_map["toxicity_to_kids"],
        },
        "physical_risks": {
            # user schema doesn’t say the plant WILL have these;
            # here we encode user requirements as constraints:
            "irritant_sap": True if cons and cons.toxicity_sensitivity == ToxicitySensitivityEnum.RASH else None,
            "thorns_spines": True if cons and cons.kids_present == KidPresenceEnum.YES_KIDS else None,
            # choking_hazard not derivable → omit
        },
        "health_risks": {
            "allergen_risk": allergen_risk,
            # pest_attraction_risk not specified in user schema
        },
    }

    # ---------- plant_placement_profile ----------

    suitable_placements = map_suitable_placements(
        env_type=env.environment_type if env else None,
        has_floor_space=geom.has_free_floor_space if geom else None,
        primary_surfaces=geom.primary_surfaces if geom else None,
    )

    # Hanging / climbing from preferences + geometry
    hanging_required = (
        prefs.growth_habit_preference == "trailing"
        if prefs and geom and geom.has_free_floor_space == FloorSpaceEnum.NONE
        else None
    )
    climbing_required = (
        prefs.growth_habit_preference == "climbing"
        if prefs
        else None
    )

    space_req = map_space_requirements(
        prefs.plant_size_preference if prefs else None
    )

    mess_score = map_mess_score(
        cons.mess_tolerance if cons else None
    )
    wind_tol = map_wind_tolerance(
        env.wind_exposure_hints if env else None
    )

    plant_placement_profile = {
        "placement_modes": {
            "suitable_placements": suitable_placements,
            "hanging_required": hanging_required,
            "climbing_support_required": climbing_required,
        },
        "space_requirements": {
            "min_clearance_width_cm": space_req["min_clearance_width_cm"],
            "recommended_pot_diameter_cm_min": space_req["recommended_pot_diameter_cm_min"],
            "recommended_pot_diameter_cm_max": space_req["recommended_pot_diameter_cm_max"],
        },
        "practicality_risks": {
            "stability_score_hint": None,  # not directly in user schema
            "mess_score_hint": mess_score,
            "fragility_score_hint": None,  # not directly in user schema
        },
        "exposure_tolerance": {
            "wind_tolerance": wind_tol,
            "rain_tolerance": None,        # no direct signal
            "foot_traffic_tolerance": None # no direct signal
        },
    }

    # ---------- plant_function_profile ----------

    is_edible = usage.primary_purpose == PrimaryPurposeEnum.EDIBLE if usage else None

    plant_function_profile = {
        "edible": {
            "is_edible": is_edible,
            # edible_parts not given by user schema → omit
        }
    }

    # ---------- plant_aesthetic_profile ----------

    style_tags: List[str] = []
    if style and style.current_style_tags:
        style_tags.extend(style.current_style_tags)
    if style and style.target_style_tags:
        style_tags.extend(style.target_style_tags)

    silhouette_tags: List[str] = []
    if prefs and prefs.growth_habit_preference:
        silhouette_tags.append(prefs.growth_habit_preference)

    air_purifying_score = None
    if usage and usage.primary_purpose == PrimaryPurposeEnum.AIR_PURIFYING:
        air_purifying_score = "high"

    color_tags = style.dominant_palette if style and style.dominant_palette else []
    leaf_size = prefs.leaf_size_preference if prefs else None
    texture_tags = style.vibe_keywords if style and style.vibe_keywords else []

    flowering_behavior = prefs.flowering_preference if prefs else None

    fragrance_level = prefs.fragrance_preference.value if prefs and prefs.fragrance_preference else None
    fragrance_time = None
    if usage and usage.room_function:
        # Light heuristic: if bedroom, prefer evening/no strong scent
        if usage.room_function.lower() == "bedroom":
            fragrance_time = "evening"
        else:
            fragrance_time = "day"

    plant_aesthetic_profile = {
        "style_alignment": {
            "style_tags": style_tags or None,
            "silhouette_tags": silhouette_tags or None,
            "air_purifying_score": air_purifying_score,
        },
        "visual_characteristics": {
            "color_tags": color_tags or None,
            "leaf_size": leaf_size,
            "texture_tags": texture_tags or None,
        },
        "sensory_traits": {
            "flowering_behavior": flowering_behavior,
            "fragrance_level": fragrance_level,
            "fragrance_time": fragrance_time,
        },
    }

    # ---------- plant_market_profile ----------

    price_tier = budget.budget_level if budget else None
    try:
        typical_min = float(budget.budget_amount_min) if budget and budget.budget_amount_min else None
    except ValueError:
        typical_min = None
    try:
        typical_max = float(budget.budget_amount_max) if budget and budget.budget_amount_max else None
    except ValueError:
        typical_max = None

    availability_regions: List[str] = []
    if loc:
        for x in [loc.country, loc.state, loc.city]:
            if x:
                availability_regions.append(x)

    plant_market_profile = {
        "pricing": {
            "price_tier": price_tier,
            "typical_price_min": typical_min,
            "typical_price_max": typical_max,
        },
        "availability": {
            "availability_regions": availability_regions or None,
            # common_in_nurseries cannot be inferred from user schema → omit
        },
    }

    # Return only non-empty sections
    return {
        "plant_care_profile": plant_care_profile,
        "plant_safety_profile": plant_safety_profile,
        "plant_placement_profile": plant_placement_profile,
        "plant_function_profile": plant_function_profile,
        "plant_aesthetic_profile": plant_aesthetic_profile,
        "plant_market_profile": plant_market_profile,
    }
