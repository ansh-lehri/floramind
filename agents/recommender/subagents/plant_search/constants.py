PLANT_HARD_FILTERS = [
    "room_scale",
    "has_free_floor_space",
    "direct_indirect",
    "brightness_level",
    "hours_of_direct_sun",
    "climate_zone_hint",
    "environment_type",
    "humidity_hints",
    "wind_exposure_hints",
    "primary_purpose",
    "placement_constraints",
    "pets_present",
    "pet_safety_required",
    "kids_present",
    "toxicity_sensitivity",
    "allergy_constraints",
    "mess_tolerance",
    "maintenance_level",
    "max_watering_per_week",
    "plant_size_preference",
    "fragrance_preference",
]


FILTERS_TO_DROP = [
    "fragrance_level",
    "care_difficulty",
    "recommended_pot_diameter_cm_max",
    "rain_tolerance",
    "heat_tolerance",
    "thorns_spines",
    "allergen_risk",
    "light_min"
]

ZONE_FIELDS_NEEDED_FOR_FILTERING = [
    "brightness_level",
    "environment_type",
    # "glare_risk",
    # "light_direction",
    # "hours_of_direct_sun",
    "direct_indirect"
]

GLOBAL_CONSTRAINTS_GOOD_TO_HAVE = [
    "allergy_contraints",
    "climate_zone_hint",
    "pets_present",
    "kids_present"
]