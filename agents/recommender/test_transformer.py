from recommender.data_schemas_enums.enums import *
from recommender.data_schemas_enums.user_preference_schema import *

# extraction = ExtractionResult(
#     reasoning = "",
#     user_location=UserLocation(
#         country="India",
#         city="Bangalore"
#     ),

#     space_context=SpaceContext(
#         room_scale=RoomScaleEnum.COMPACT
#     ),

#     spatial_geometry=SpatialGeometry(
#         has_free_floor_space=FloorSpaceEnum.NONE
#     ),

#     light_context=LightContext(
#         direct_indirect=DirectIndirectEnum.INDIRECT,
#         brightness_level=BrightnessEnum.HIGH,
#         hours_of_direct_sun=SunHoursEnum.NONE
#     ),

#     environment_context=EnvironmentContext(
#         environment_type=EnvironmentTypeEnum.INDOOR,
#         humidity_hints=HumidityEnum.DRY,
#         wind_exposure_hints=WindExposureEnum.PROTECTED
#     ),

#     constraints_safety=ConstraintsSafety(
#         pets_present=PetPresenceEnum.CATS,
#         pet_safety_required=PetSafetyReqEnum.STRICT,
#         kids_present=KidPresenceEnum.NO_KIDS,
#         mess_tolerance=MessToleranceEnum.PRISTINE
#     ),

#     maintenance_lifestyle=MaintenanceLifestyle(
#         maintenance_level=MaintenanceLevelEnum.BEGINNER,
#         max_watering_per_week=WateringFreqEnum.WEEKEND
#     ),

#     plant_preferences=PlantPreferences(
#         plant_size_preference=PlantSizePrefEnum.SMALL,
#         fragrance_preference=FragrancePrefEnum.NO_SMELL
#     ),

#     usage_context=UsageContext(
#         primary_purpose=PrimaryPurposeEnum.DECOR
#     )
# )

# from transformation_layer_dbjson import transform_extraction_result_to_db_json
# import json

# db_json = transform_extraction_result_to_db_json(extraction)

# print(json.dumps(db_json, indent=2))

example_extraction = ExtractionResult(
    reasoning="User has a bright south-facing living room, wants easy, pet-safe decor plants.",
    user_location=UserLocation(
        country="India",
        state="Karnataka",
        city="Bengaluru",
    ),
    light_context=LightContext(
        natural_vs_artificial="natural",
        direct_indirect=DirectIndirectEnum.INDIRECT,
        brightness_level=BrightnessEnum.HIGH,
        hours_of_direct_sun=SunHoursEnum.MORNING,
        light_direction="south",
        shadow_hardness="soft",
        glare_risk="medium",
    ),
    environment_context=EnvironmentContext(
        user_location_city="Bengaluru",
        user_location_country="India",
        climate_zone_hint=ClimateZoneEnum.TROPICAL,
        environment_type=EnvironmentTypeEnum.INDOOR,
        humidity_hints=HumidityEnum.AVERAGE,
        wind_exposure_hints=WindExposureEnum.PROTECTED,
    ),
    usage_context=UsageContext(
        primary_purpose=PrimaryPurposeEnum.DECOR,
        secondary_purposes=["air_purifying"],
        room_function="Living Room",
    ),
    constraints_safety=ConstraintsSafety(
        pets_present=PetPresenceEnum.BOTH,
        pet_safety_required=PetSafetyReqEnum.STRICT,
        kids_present=KidPresenceEnum.NO_KIDS,
        toxicity_sensitivity=ToxicitySensitivityEnum.INGESTION,
        allergy_constraints=AllergyEnum.NONE,
        mess_tolerance=MessToleranceEnum.AVERAGE,
    ),
    maintenance_lifestyle=MaintenanceLifestyle(
        maintenance_level=MaintenanceLevelEnum.BEGINNER,
        max_watering_per_week=WateringFreqEnum.WEEKEND,
        travel_pattern="Travels 1–2 weekends a month",
        comfort_with_tasks=["watering", "occasional pruning"],
    ),
    budget_quantity=BudgetQuantity(
        budget_level="medium",
        budget_amount_min="300",
        budget_amount_max="800",
        plant_count_preference="2-3",
    ),
    plant_preferences=PlantPreferences(
        plant_size_preference=PlantSizePrefEnum.MEDIUM,
        leaf_size_preference="large",
        growth_habit_preference="upright",
        flowering_preference="neutral",
        fragrance_preference=FragrancePrefEnum.NO_SMELL,
        plant_aesthetic_preference="lush, tropical",
    ),
    spatial_geometry=SpatialGeometry(
        primary_surfaces=["floor", "desk"],
        surface_materials=["wood"],
        primary_micro_zones=["near_window", "corner"],
        has_free_floor_space="yes",
        object_refs=["sofa", "TV_unit"],
        anchor_points=["window_ledge"],
    ),
    style_context=StyleContext(
        current_style_tags=["modern", "minimal"],
        target_style_tags=["cozy"],
        dominant_palette=["green", "beige", "wood"],
        clutter_level_current="low",
        desired_clutter_level="medium",
        vibe_keywords=["calm", "warm"],
    ),
    space_context=None,  # optional
)


from recommender.test import user_to_plant_profiles

profiles = user_to_plant_profiles(example_extraction)
print(profiles)
