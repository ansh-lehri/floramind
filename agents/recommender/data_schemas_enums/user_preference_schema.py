from typing import Union, Optional, Dict, List
from pydantic import BaseModel, Field

from recommender.data_schemas_enums.enums import *

# class Meta(BaseModel):
#     room_scope_intent: Optional[str] = None

# class SpaceContext(BaseModel):
#     room_label: Optional[str] = None
#     room_scale: Optional[RoomScaleEnum] = Field(default = None, description = "Infer the room size based on descriptors like 'tiny', 'spacious', 'open-plan', or dimensions. Maps to physical volume constraints.")
#     layout_shape: Optional[str] = None

# class SpatialGeometry(BaseModel):
#     primary_surfaces: List[str] = Field(default=None)
#     surface_materials: List[str] = Field(default=None)
#     primary_micro_zones: List[str] = Field(default=None)
#     has_free_floor_space: Optional[FloorSpaceEnum] = Field(default = None, description = "Determine if the user has space for a floor pot based on cues like 'corner empty', 'no room on floor', or 'crowded'.")  # "yes"/"no"/None
#     object_refs: List[str] = Field(default=None)
#     anchor_points: List[str] = Field(default=None)

# class LightContext(BaseModel):
#     natural_vs_artificial: Optional[str] = None
#     direct_indirect: Optional[DirectIndirectEnum] = Field(default = None, description = "Classify the quality of light. 'Direct' implies sun rays hitting the plant; 'Indirect' implies bright but shaded; 'Shade' implies far from windows.")
#     brightness_level: Optional[BrightnessEnum] = Field(default = None, description = "Infer overall light intensity. 'Low' for basements/north windows, 'Medium' for standard rooms, 'High' for south windows/sunrooms.")
#     hours_of_direct_sun: Optional[SunHoursEnum] = Field(default = None, description = "Estimate duration of sun exposure. '0' for none, '1-3' for morning sun, '4+' for hot afternoon sun.")
#     light_direction: Optional[str] = None
#     shadow_hardness: Optional[str] = None
#     glare_risk: Optional[str] = None

# class StyleContext(BaseModel):
#     current_style_tags: List[str] = Field(default=None)
#     target_style_tags: List[str] = Field(default=None)
#     dominant_palette: List[str] = Field(default=None)
#     clutter_level_current: Optional[str] = None
#     desired_clutter_level: Optional[str] = None
#     vibe_keywords: List[str] = Field(default=None)

# class EnvironmentContext(BaseModel):
#     user_location_city: Optional[str] = None
#     user_location_country: Optional[str] = None
#     climate_zone_hint: Optional[ClimateZoneEnum] = Field(default = None, description = "If outdoor, infer the climate type (Tropical/Arid/Cold) based on location context like 'Arizona' vs 'London'.")
#     environment_type: Optional[EnvironmentTypeEnum] = Field(default = None, description = "Strictly categorize if the plant is for 'Indoor', 'Outdoor Balcony', or 'Outdoor Garden'")
#     humidity_hints: Optional[HumidityEnum] = Field(default = None, description = "Infer air moisture. 'Dry' for AC/Heaters, 'High' for bathrooms/greenhouses, 'Average' for standard rooms.")
#     wind_exposure_hints: Optional[WindExposureEnum] = Field(default = None, description = "If outdoor, assess wind risk. 'High' for balconies/rooftops, 'Protected' for walled patios.")

# class UsageContext(BaseModel):
#     primary_purpose: Optional[PrimaryPurposeEnum] = Field(default = None, description = "Identify the main goal. 'Edible' for cooking, 'Privacy' for screening, 'Air Purifying' for health, or default to 'Decor'.")
#     secondary_purposes: List[str] = Field(default=None)
#     room_function: Optional[str] = None

# class ConstraintsSafety(BaseModel):
#     placement_constraints: List[str] = Field(default=None)
#     pets_present: Optional[PetPresenceEnum] = Field(default = None, description = "Identify if cats or dogs are mentioned. Default to 'No' unless explicitly stated.")
#     pet_safety_required: Optional[PetSafetyReqEnum] = Field(default = None, description = "Determine strictness. 'Strict' if user says 'my cat eats everything', 'Tolerant' if user says 'my dog ignores plants'")
#     kids_present: Optional[KidPresenceEnum] = Field(default = None, description = "Identify presence of babies/toddlers which necessitates non-toxic and thorn-free plants.")
#     toxicity_sensitivity: Optional[ToxicitySensitivityEnum] = Field(default = None, description = "Specific fear level. 'Ingestion' for eating risks, 'Rash' for skin contact, or 'None'.")
#     allergy_constraints: Optional[AllergyEnum] = Field(default=None, description = "Extract specific allergens mentioned, such as 'pollen', 'latex', 'strong scents', or 'mold'.")
#     mess_tolerance: Optional[MessToleranceEnum] = Field(default=None, description = "Infer tolerance for dropped leaves/dirt. 'Pristine' for 'clean freaks', 'Chaotic' for 'I don't mind mess'.")

# class MaintenanceLifestyle(BaseModel):
#     maintenance_level: Optional[MaintenanceLevelEnum] = Field(default=None, description = "Assess user skill. 'Beginner' for 'I kill plants', 'Expert' for 'green thumb'.")
#     travel_pattern: Optional[str] = None
#     comfort_with_tasks: List[str] = Field(default=None)

# class BudgetQuantity(BaseModel):
#     budget_level: Optional[str] = None
#     budget_amount_min: Optional[str] = None
#     budget_amount_max: Optional[str] = None
#     plant_count_preference: Optional[str] = None

# class PlantPreferences(BaseModel):
#     plant_size_preference: Optional[PlantSizePrefEnum] = Field(default=None, description = "Map desired size from 'tiny desk plant' to 'huge statement tree'.")
#     leaf_size_preference: Optional[str] = None
#     growth_habit_preference: Optional[str] = None
#     flowering_preference: Optional[str] = None
#     plant_aesthetic_preference: Optional[str] = None

# class ExtractionResult(BaseModel):
#     meta: Meta = Field(default=Meta)
#     space_context: SpaceContext = Field(default=SpaceContext)
#     spatial_geometry: SpatialGeometry = Field(default=SpatialGeometry)
#     light_context: LightContext = Field(default=LightContext)
#     style_context: StyleContext = Field(default=StyleContext)
#     environment_context: EnvironmentContext = Field(default=EnvironmentContext)
#     usage_context: UsageContext = Field(default=UsageContext)
#     constraints_safety: ConstraintsSafety = Field(default=ConstraintsSafety)
#     maintenance_lifestyle: MaintenanceLifestyle = Field(default=MaintenanceLifestyle)
#     budget_quantity: BudgetQuantity = Field(default=BudgetQuantity)
#     plant_preferences: PlantPreferences = Field(default=PlantPreferences)


class Meta(BaseModel):
    room_scope_intent: Optional[str] = None

class SpaceContext(BaseModel):
    room_label: Optional[str] = None
    room_scale: Optional[RoomScaleEnum] = Field(default = None, description = "Infer the room size based on descriptors like 'tiny', 'spacious', 'open-plan', or dimensions. Maps to physical volume constraints.")
    layout_shape: Optional[str] = None

class SpatialGeometry(BaseModel):
    primary_surfaces: Optional[List[str]] = Field(default=None)
    surface_materials: Optional[List[str]] = Field(default=None)
    primary_micro_zones: Optional[List[str]] = Field(default=None)
    has_free_floor_space: Optional[FloorSpaceEnum] = Field(default = None, description = "Determine if the user has space for a floor pot based on cues like 'corner empty', 'no room on floor', or 'crowded'.")  # "yes"/"no"/None
    object_refs: Optional[List[str]] = Field(default=None)
    anchor_points: Optional[List[str]] = Field(default=None)

class LightContext(BaseModel):
    natural_vs_artificial: Optional[str] = None
    direct_indirect: Optional[DirectIndirectEnum] = Field(default = None, description = "Classify the quality of light. 'Direct' implies sun rays hitting the plant; 'Indirect' implies bright but shaded; 'Shade' implies far from windows.")
    brightness_level: Optional[BrightnessEnum] = Field(default = None, description = "Infer overall light intensity. 'Low' for basements/north windows, 'Medium' for standard rooms, 'High' for south windows/sunrooms.")
    hours_of_direct_sun: Optional[SunHoursEnum] = Field(default = None, description = "Estimate duration of sun exposure. '0' for none, '1-3' for morning sun, '4+' for hot afternoon sun.")
    light_direction: Optional[str] = None
    shadow_hardness: Optional[str] = None
    glare_risk: Optional[str] = None

class StyleContext(BaseModel):
    current_style_tags: Optional[List[str]] = Field(default=None)
    target_style_tags: Optional[List[str]] = Field(default=None)
    dominant_palette: Optional[List[str]] = Field(default=None)
    clutter_level_current: Optional[str] = None
    desired_clutter_level: Optional[str] = None
    vibe_keywords: Optional[List[str]] = Field(default=None)

class EnvironmentContext(BaseModel):
    user_location_city: Optional[str] = None
    user_location_country: Optional[str] = None
    climate_zone_hint: Optional[ClimateZoneEnum] = Field(default = None, description = "If outdoor, infer the climate type (Tropical/Arid/Cold) based on location context like 'Arizona' vs 'London'.")
    environment_type: Optional[EnvironmentTypeEnum] = Field(default = None, description = "Strictly categorize if the plant is for 'Indoor', 'Outdoor Balcony', or 'Outdoor Garden'")
    humidity_hints: Optional[HumidityEnum] = Field(default = None, description = "Infer air moisture. 'Dry' for AC/Heaters, 'High' for bathrooms/greenhouses, 'Average' for standard rooms.")
    wind_exposure_hints: Optional[WindExposureEnum] = Field(default = None, description = "If outdoor, assess wind risk. 'High' for balconies/rooftops, 'Protected' for walled patios.")

class UsageContext(BaseModel):
    primary_purpose: Optional[PrimaryPurposeEnum] = Field(default = None, description = "Identify the main goal. 'Edible' for cooking, 'Privacy' for screening, 'Air Purifying' for health, or default to 'Decor'.")
    secondary_purposes: Optional[List[str]] = Field(default=None)
    room_function: Optional[str] = None

class ConstraintsSafety(BaseModel):
    placement_constraints: Optional[List[str]] = Field(default=None)
    pets_present: Optional[PetPresenceEnum] = Field(default=None, description = "Identify if cats or dogs are mentioned. Default to 'No' unless explicitly stated.")
    pet_safety_required: Optional[PetSafetyReqEnum] = Field(default=None, description = "Determine strictness. 'Strict' if user says 'my cat eats everything', 'Tolerant' if user says 'my dog ignores plants'")
    kids_present: Optional[KidPresenceEnum] = Field(default=None, description = "Identify presence of babies/toddlers which necessitates non-toxic and thorn-free plants.")
    toxicity_sensitivity: Optional[ToxicitySensitivityEnum] = Field(default=None, description = "Specific fear level. 'Ingestion' for eating risks, 'Rash' for skin contact, or 'None'.")
    allergy_constraints: Optional[AllergyEnum] = Field(default=None, description = "Extract specific allergens mentioned, such as 'pollen', 'latex', 'strong scents', or 'mold'.")
    mess_tolerance: Optional[MessToleranceEnum] = Field(default=None, description = "Infer tolerance for dropped leaves/dirt. 'Pristine' for 'clean freaks', 'Chaotic' for 'I don't mind mess'.")

class MaintenanceLifestyle(BaseModel):
    maintenance_level: Optional[MaintenanceLevelEnum] = Field(default=None, description = "Assess user skill. 'Beginner' for 'I kill plants', 'Expert' for 'green thumb'.")
    max_watering_per_week: Optional[WateringFreqEnum] = Field(default=None, description = "Infer frequency. 'Monthly' for frequent travelers, 'Weekly' for standard, 'Daily' for hobbyists.")
    travel_pattern: Optional[str] = None
    comfort_with_tasks: Optional[List[str]] = Field(default=None)

class BudgetQuantity(BaseModel):
    budget_level: Optional[str] = None
    budget_amount_min: Optional[str] = None
    budget_amount_max: Optional[str] = None
    plant_count_preference: Optional[str] = None

class PlantPreferences(BaseModel):
    plant_size_preference: Optional[PlantSizePrefEnum] = Field(default=None, description = "Map desired size from 'tiny desk plant' to 'huge statement tree'.")
    leaf_size_preference: Optional[str] = None
    growth_habit_preference: Optional[str] = None
    flowering_preference: Optional[str] = None
    fragrance_preference: Optional[FragrancePrefEnum] = Field(default="unscented", description = "Extract scent desire. 'No Smell' for sensitive noses, 'Strong' if they specifically ask for scent.")
    plant_aesthetic_preference: Optional[str] = None

class UserLocation(BaseModel):
    country: Optional[str] = None
    state: Optional[str] = None
    city: Optional[str] = None
    longitude: Optional[str]= None
    latitude: Optional[str] = None


class WaterQualityAnalysisSchema(BaseModel):
    pass

class AirQualityAnalysisSchema(BaseModel):
    pass

class SoilQualityAnalysisSchema(BaseModel):
    pass


class LocationAnalyisSchema(BaseModel):
    # reasoning: str = Field(default = "", str = h)
    water_quality: Optional[WaterQualityAnalysisSchema] = Field(default=None)
    air_quality: Optional[AirQualityAnalysisSchema] = Field(default=None)
    soil_quality: Optional[SoilQualityAnalysisSchema] = Field(default=None)
    environment_context: Optional[EnvironmentContext] = Field(default=None)


class UserPreferences(BaseModel):
    reasoning: str = Field(default = "", description = "Reasoning of how user's query is broken down into preferences which gets used for recommendation.")
    style_context: Optional[StyleContext] = Field(default=None)
    usage_context: Optional[UsageContext] = Field(default=None)
    constraints_safety: Optional[ConstraintsSafety] = Field(default=None)
    maintenance_lifestyle: Optional[MaintenanceLifestyle] = Field(default=None)
    budget_quantity: Optional[BudgetQuantity] = Field(default=None)
    plant_preferences: Optional[PlantPreferences] = Field(default=None)


class SpatialAnalysis(BaseModel):
    reasoning: str = Field(default = "", description="Explanation of how the system percieves space where plants are to be kept.")
    space_context: Optional[SpaceContext] = Field(default=None)
    spatial_geometry: Optional[SpatialGeometry] = Field(default=None)
    light_context: Optional[LightContext] = Field(default=None)


class ExtractionResult(BaseModel):
    #reasoning: str
    user_preferences: UserPreferences
    spatial_analysis: SpatialAnalysis
    environment_context: EnvironmentContext
    user_location: Optional[UserLocation] = Field(default = None)
    meta: Optional[Meta] = Field(default=None)
    # space_context: Optional[SpaceContext] = Field(default=None)
    # spatial_geometry: Optional[SpatialGeometry] = Field(default=None)
    # light_context: Optional[LightContext] = Field(default=None)
    #style_context: Optional[StyleContext] = Field(default=None)
    # environment_context: Optional[EnvironmentContext] = Field(default=None)
    # usage_context: Optional[UsageContext] = Field(default=None)
    # constraints_safety: Optional[ConstraintsSafety] = Field(default=None)
    # maintenance_lifestyle: Optional[MaintenanceLifestyle] = Field(default=None)
    # budget_quantity: Optional[BudgetQuantity] = Field(default=None)
    # plant_preferences: Optional[PlantPreferences] = Field(default=None)


#kids_present,environment_type,pets_present,allergy_constraints,brightness_level,direct_indirect,


# light_max - brightness level
# direct_sun_hours_max - Effective_Hours = (Base_Hours × Direction_Weight) + Glare_Bonus + Environment_Bonus
# absolute_temp_min_c - Based on environemnet_type and climate_zone_hint
# heat_tolerance - Based on climate_zone_hint, brightness level
# toxicity_to_cats - pets_present
# toxicity_to_dogs - pets_present
# toxicity_to_kids - kids_present
# thorns_spines - kids_present
# allergen_risk - allergy_constraints
# rain_tolerance - Based on climate_zone_hint, brightness level
# wind_tolerance - Based on climate_zone_hint, brightness level