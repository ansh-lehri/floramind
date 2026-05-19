from typing import List, Optional, Literal
from enum import Enum
from pydantic import BaseModel, Field
# Assuming you have your enums imported here:
# from recommender.data_schemas_enums.enums import *

# --- 1. REFACTORED SUB-SCHEMAS (The Building Blocks) ---

# A. SAFETY (Split into Global & Zone)
class GlobalSafety(BaseModel):
    """Safety constraints that apply to the entire household."""
    pets_present: Optional[str] = Field(default=None, description="Identify if cats or dogs are mentioned.")
    pet_safety_required: Optional[str] = Field(default=None, description="Determine strictness.")
    kids_present: Optional[str] = Field(default=None, description="Identify presence of babies/toddlers.")
    toxicity_sensitivity: Optional[str] = Field(default=None, description="Specific fear level e.g. 'Ingestion'.")
    allergy_constraints: Optional[str] = Field(default=None, description="Extract specific allergens.")
    mess_tolerance: Optional[str] = Field(default=None, description="Infer tolerance for dirt/leaves.")

class ZoneSpecificSafety(BaseModel):
    """Safety constraints specific to this room's layout."""
    placement_constraints: Optional[List[str]] = Field(default=None, description="e.g. 'high shelf only', 'hanging only'")

# B. ENVIRONMENT (Split into Global & Zone)
class GlobalLocationContext(BaseModel):
    """Geolocation and macro-climate."""
    user_location_city: Optional[str] = None
    user_location_country: Optional[str] = None
    climate_zone_hint: Optional[str] = Field(default=None, description="Tropical/Arid/Cold based on city.")

class ZoneEnvironment(BaseModel):
    """Micro-climate specific to the room/spot."""
    environment_type: Optional[str] = Field(default=None, description="'Indoor', 'Outdoor Balcony', etc.")
    humidity_hints: Optional[str] = Field(default=None, description="'Dry' (AC), 'High' (Bathroom), 'Average'.")
    wind_exposure_hints: Optional[str] = Field(default=None, description="Relevant for balconies.")

# C. BUDGET & QUANTITY (Split + NEW THRESHOLD LOGIC)
class GlobalBudget(BaseModel):
    budget_level: Optional[str] = None
    budget_amount_min: Optional[str] = None
    budget_amount_max: Optional[str] = None

class ZoneQuantity(BaseModel):
    plant_count_preference: int = 0
    
    # --- NEW: SECONDARY PLACEMENT THRESHOLD ---
    secondary_placement_threshold: float = Field(
        default=0.7,
        description=(
            "Controls how picky the system is when placing multiple plants. "
            "A value of 0.8 means Spot #2 will only be chosen if it is at least 80% as aesthetically "
            "beautiful/safe as Spot #1. If the user wants a dense, jungle look, lower this to 0.4. "
            "If they want a clean, minimalist look, raise it to 0.85."
        )
    )

# --- MAINTENANCE & CONTEXT ---
class MaintenanceLifestyle(BaseModel):
    maintenance_level: Optional[str] = Field(default=None, description = "Assess user skill.")
    max_watering_per_week: Optional[str] = Field(default=None, description = "Infer frequency.")
    travel_pattern: Optional[str] = None
    comfort_with_tasks: Optional[List[str]] = Field(default=None)

class SpaceContext(BaseModel):
    room_label: str = Field(default = None, description="The specific functional classification of the scene.")
    room_scale: Optional[str] = Field(default=None, description="Physical volume.")
    layout_shape: Optional[str] = None

class DetectedSurface(BaseModel):
    surface_name: str = Field(description="Furniture surfaces or ledges for placing objects.")
    archetype: str = Field(description="Classify the object's structure.")
    surface_size_cm: float = Field(description = "Estimate Real World Standard width of the surface.")
    surface_features: str = Field(description = "Key-value pair of physical features.")
    surface_objects: List[str] = Field(description="List ALL visible objects currently ON this surface.")
    pot_size_ranking: List[str] = Field(description="RANKED LIST OF SUITABLE POT SIZES.")
    pot_style_and_structure_description: str = Field(description = "DESCRIBE THE STYLE AND STRUCTURE OF THE POT.")
    number_of_plants_possible_to_keep: int = Field(description = "How many MORE plants can fit.")
    reason_for_plant_count: str = Field(description = "Reasoning behind the number.")
    group_id: Optional[str] = Field(description="Assign a shared ID to surfaces that form a visual cluster.")

# --- NEW: PHYSICAL OBSTACLE MODEL ---
class PhysicalObstacle(BaseModel):
    """Replaces raw strings to give the math engine physics and anchoring data."""
    object_name: str = Field(
        description="Name of the detected object (e.g., 'Sofa', 'Glass Sliding Door', 'TV Stand')."
    )
    clearance_type: Literal["RADIAL", "FRONTAL_ACCESS", "PERIMETER"] = Field(
        default="RADIAL",
        description=(
            "RADIAL: Standard objects (chairs, tables) that need a simple circular buffer. "
            "FRONTAL_ACCESS: Objects requiring human walking/viewing space in front (Sofas, TVs, Doors). "
            "PERIMETER: Boundary markers like Rugs or Fences."
        )
    )
    is_anchor: bool = Field(
        default=False,
        description=(
            "Set to TRUE if this object should act as an aesthetic focal point. "
            "The placement engine will magnetically pull plants toward objects marked True "
            "(e.g., flanking a TV or framing a Sofa). Leave False if it is just a solid obstacle to avoid."
        )
    )

class SpatialGeometry(BaseModel):
    primary_surfaces: List[DetectedSurface] = Field(default_factory=list)
    surface_materials: List[str] = Field(default_factory=list)
    primary_micro_zones: List[str] = Field(default_factory=list)
    has_free_floor_space: Optional[str] = Field(default = None)
    
    # --- UPDATED: REPLACED LIST[STR] WITH PHYSICALOBSTACLE ---
    object_refs: List[PhysicalObstacle] = Field(
        default_factory=list, 
        description=(
            "List major furniture items, architecture, and boundaries on the floor. "
            "These form the collision map so plants aren't placed inside furniture."
        )
    )
    
    anchor_points: Optional[List[str]] = Field(
        default_factory=list, 
        description="Abstract spatial anchors (e.g. 'Empty corner', 'Between armchairs')."
    )

class LightContext(BaseModel):
    natural_vs_artificial: Optional[str] = None
    direct_indirect: Optional[str] = None
    brightness_level: Optional[str] = None
    hours_of_direct_sun: Optional[str] = None
    light_direction: Optional[str] = None
    shadow_hardness: Optional[str] = None
    glare_risk: Optional[str] = None

class StyleContext(BaseModel):
    design_archetype: Optional[str] = Field(default="modern")
    current_style_tags: Optional[List[str]] = Field(default=None)
    target_style_tags: Optional[List[str]] = Field(default=None)
    dominant_palette: Optional[List[str]] = Field(default=None)
    clutter_level_current: Optional[str] = None
    desired_clutter_level: Optional[str] = None
    vibe_keywords: Optional[List[str]] = Field(default=None)

class UsageContext(BaseModel):
    primary_purpose: Optional[str] = None
    secondary_purposes: Optional[List[str]] = Field(default=None)
    room_function: Optional[str] = None

class PlantPreferences(BaseModel):
    plant_size_preference: Optional[str] = None
    leaf_size_preference: Optional[str] = None
    growth_habit_preference: Optional[str] = None
    flowering_preference: Optional[str] = None
    fragrance_preference: Optional[str] = Field(default="unscented")
    plant_aesthetic_preference: Optional[str] = None
    user_prefered_plants: List[str] = Field(default_factory = list)

# --- 2. THE MASTER CONTAINERS ---

class GlobalConstraints(BaseModel):
    user_location: Optional[GlobalLocationContext] = {}
    safety: Optional[GlobalSafety] = {}
    maintenance_lifestyle: Optional[MaintenanceLifestyle] = {}
    budget: Optional[GlobalBudget] = {}

class ZoneRequest(BaseModel):
    zone_id: str = Field(description="Unique ID for this zone")
    user_label: str = Field(description="User's name for the room, e.g., 'Kitchen'")
    linked_image_index: Optional[int] = Field(description="Index of the image matching this zone")
    source_type: str = Field(..., description="'linked_match', 'text_only', or 'image_auto'.")
    space_context: Optional[SpaceContext] = {}
    spatial_geometry: Optional[SpatialGeometry] = {} 
    light_context: Optional[LightContext] = {} 
    zone_environment: Optional[ZoneEnvironment] = {}
    zone_purpose: Optional[str] = Field(description = "Purpose for which the zone is used for.")
    usage_context: Optional[UsageContext] = {} 
    style_context: Optional[StyleContext] = {} 
    plant_preferences: Optional[PlantPreferences] = {}
    zone_safety: Optional[ZoneSpecificSafety] = {}
    quantity_preference: Optional[ZoneQuantity] = {}

# --- 3. THE ROOT EXTRACTION RESULT ---

class MultiZoneExtractionResult(BaseModel):
    analysis_trace: str = Field(...)
    intent: List[str] = Field(...)
    reasoning: str = Field(description="Global reasoning about the user's request and how zones were identified.")
    global_constraints: Optional[GlobalConstraints]
    zones: List[ZoneRequest] = Field(description="List of detected rooms/spaces.")

class ImageAnalysisContext(BaseModel):
    image_id: str = Field(description = "Id of image analysed.")
    space_context: Optional[SpaceContext] = {}
    spatial_geometry: Optional[SpatialGeometry] = {} 
    light_context: Optional[LightContext] = {} 

class ImageAnalysis(BaseModel):
    analysis_trace: str = Field(...)
    images: List[ImageAnalysisContext] = Field(description = "List of analysed images and features extracted")