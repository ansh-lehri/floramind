from typing import List, Optional, Literal
from enum import Enum
from pydantic import BaseModel, Field
from recommender.data_schemas_enums.enums import *

# --- 1. REFACTORED SUB-SCHEMAS (The Building Blocks) ---

# A. SAFETY (Split into Global & Zone)
class GlobalSafety(BaseModel):
    """Safety constraints that apply to the entire household."""
    pets_present: Optional[PetPresenceEnum] = Field(default=None, description="Identify if cats or dogs are mentioned.")
    pet_safety_required: Optional[PetSafetyReqEnum] = Field(default=None, description="Determine strictness.")
    kids_present: Optional[KidPresenceEnum] = Field(default=None, description="Identify presence of babies/toddlers.")
    toxicity_sensitivity: Optional[ToxicitySensitivityEnum] = Field(default=None, description="Specific fear level e.g. 'Ingestion'.")
    allergy_constraints: Optional[AllergyEnum] = Field(default=None, description="Extract specific allergens.")
    mess_tolerance: Optional[MessToleranceEnum] = Field(default=None, description="Infer tolerance for dirt/leaves.")

class ZoneSpecificSafety(BaseModel):
    """Safety constraints specific to this room's layout."""
    placement_constraints: Optional[List[str]] = Field(default=None, description="e.g. 'high shelf only', 'hanging only'")

# B. ENVIRONMENT (Split into Global & Zone)
class GlobalLocationContext(BaseModel):
    """Geolocation and macro-climate."""
    user_location_city: Optional[str] = None
    user_location_country: Optional[str] = None
    climate_zone_hint: Optional[ClimateZoneEnum] = Field(default=None, description="Tropical/Arid/Cold based on city.")
    # (Optional: Lat/Long can sit here or in a separate UserLocation object)

class ZoneEnvironment(BaseModel):
    """Micro-climate specific to the room/spot."""
    environment_type: Optional[EnvironmentTypeEnum] = Field(default=None, description="'Indoor', 'Outdoor Balcony', etc.")
    humidity_hints: Optional[HumidityEnum] = Field(default=None, description="'Dry' (AC), 'High' (Bathroom), 'Average'.")
    wind_exposure_hints: Optional[WindExposureEnum] = Field(default=None, description="Relevant for balconies.")

# C. BUDGET & QUANTITY (Split)
class GlobalBudget(BaseModel):
    budget_level: Optional[str] = None
    budget_amount_min: Optional[str] = None
    budget_amount_max: Optional[str] = None

class ZoneQuantity(BaseModel):
    plant_count_preference: int = 0

#  ---- Not Chnaged ----
class MaintenanceLifestyle(BaseModel):
    maintenance_level: Optional[MaintenanceLevelEnum] = Field(default=None, description = "Assess user skill. 'Beginner' for 'I kill plants', 'Expert' for 'green thumb'.")
    max_watering_per_week: Optional[WateringFreqEnum] = Field(default=None, description = "Infer frequency. 'Monthly' for frequent travelers, 'Weekly' for standard, 'Daily' for hobbyists.")
    travel_pattern: Optional[str] = None
    comfort_with_tasks: Optional[List[str]] = Field(default=None)


class SpaceContext(BaseModel):
    room_label: Literal[
        # Residential
        "Kitchen", "Bedroom", "Bathroom", "Living_Room", "Dining_Room", 
        # Commercial / Office
        "Private_Office", "Open_Plan_Office", "Conference_Room", "Reception", "Work_Station_Desk",
        # Outdoor / Grounds
        "Open_Ground", "Garden", "Patio_Terrace", "Parking_Lot", "Building_Exterior",
        # Zones / Other
        "Corridor_Hallway", "Storage_Utility",
        # The Filter
        "DISCARD"
    ] = Field(default = None, description="The specific functional classification of the scene.")

    room_scale: Optional[Literal["tiny", "small", "standard", "spacious", "warehouse-size"]] = Field(
        default=None, 
        description="Physical volume. A desk view is 'tiny'. An open ground is 'spacious'."
    )
    layout_shape: Optional[str] = None


class PhysicalObstacle(BaseModel):

    """Replaces raw strings to give the math engine physics and anchoring data."""
    object_name: str = Field(
        description=(
            "MANDATORY: List ALL visible objects currently residing ON this surface OR hanging within its perimeter.\n"
            "EXAMPLES of objects to detect:\n"
            "\nIf the surface appears completely empty with NO objects visible, only then return an empty list.\n"
            "CRITICAL: Look carefully at the surface - even small items count and must be listed."
        )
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
        description=(
            "Used to indicate if the object kept on the surface must be used as an anchor point to keep pots and plants around it."
            "Pplays very important role in deciding design and look of the room."
            "Set to TRUE if this object should act as an aesthetic focal point. "
            "The placement engine will magnetically pull plants toward objects marked True "
            "(e.g., flanking a TV or framing a Sofa). Leave False if it is just a solid obstacle to avoid."
        )
    )


class DetectedSurface(BaseModel):
    surface_name: str = Field(description=" specific furniture surfaces or architectural ledges suitable for placing objects. "
            "Examples: 'Coffee Table Top', 'Window Sill', 'Bookshelf', 'Sideboard', 'Kitchen Counter', 'FLOOR', etc. "
            "IMPORTANT THING TO NOTE: Qualify a surface as DETECTED SURFACE ONLY AND ONLY IF IT HAS SPACE FOR KEEPING OR ADDING MORE PLANTS. IF A SURFACE DOES NOT HAVE THAT CAPACITY, IGNORE THAT SURFACE."
            "ALSO IF A SURFACE IS ALREADY VERY CLUTTERED FOR ADDING MORE PLANTS, IGNORE SUCH SURFACES AS WELL."
            )
    archetype: SurfaceArchetypeEnum = Field(
        description="Classify the object's structure into one of the fixed archetypes."
    )

    surface_size_cm: float = Field(
        description = """Estimate WReal World Standard width of the surface with respect to the area it is placed in. Example: A kitche island in large kitchen can be say 300 cm but in small kitchen can be 180 cm wide."""
    )

    surface_features: str = Field(description = """key-value pair of physical features of the object which help in distinguishing between 2 similar objects like 2 simialr tables. \
                                  These features can be color, design, height etc.. Not necessarily only these features, it depends on physicality of the object""")

    # surface_objects: List[str] = Field(
    #     description=(
    #         "MANDATORY: List ALL visible objects currently residing ON this surface OR hanging within its perimeter.\n"
    #         "EXAMPLES of objects to detect:\n"
    #         "\nIf the surface appears completely empty with NO objects visible, only then return an empty list.\n"
    #         "CRITICAL: Look carefully at the surface - even small items count and must be listed."
    #     )
    # )

    surface_objects: List[PhysicalObstacle] = Field(
        description = (
            "List of objects or obstacles present on the surface"
            "MANDATORY: List ALL visible objects currently residing ON this surface OR hanging within its perimeter.\n"
            "\nIf the surface appears completely empty with NO objects visible, only then return an empty list.\n"
            "CRITICAL: Look carefully at the surface - even small items count and must be listed."
        )
    )

    is_macro_surface: bool = Field(description = "True if surface is like floor, wall, ceiling, patio floor tec.. ro of such dimesnions. False if surfaces are small like table top, vanity ecounter etc.. which are of smaller dimensions.")

    pot_size_ranking: List[str] = Field(
        description=(
            "RANKED LIST OF SUITABLE POT SIZES (Most to Least Suitable).\n\n"
            "TASK: Rank ALL provided pot sizes in DESCENDING order of suitability for THIS specific surface.\n\n"
            "RANKING CRITERIA (Apply in order):\n"
            "1. PHYSICAL FIT: Pot diameter must be ≤70% of surface width (surface_size_cm) to ensure stability.\n"
            "2. VISUAL PROPORTION: Pot height should complement surface height and room scale.\n"
            "3. ARCHETYPE MATCH: Consider surface type (e.g., Window Sills favor small pots, Floor favors large pots).\n"
            "4. CONTEXT HARMONY: Account for room_scale, design_archetype, and surrounding objects.\n\n"
            "INPUT POT SIZES:\n"
            "- Indoor: ['7_cm', '14.5_cm', '24.5_cm', '34.5_cm', '40_cm']\n"
            "- Outdoor: ['24.5_cm', '24.5_cm', '34.5_cm', '44.5_cm', '60_cm']\n\n"
            "OUTPUT FORMAT: Return a python list with pot sizes ordered from MOST to LEAST suitable and append each size with either INDOOR_ or OUTDOOR_ based on location of the room or space.\n"
            "Example: ['INDOOR_8_inch', 'INDOOR_6_inch', 'INDOOR_10_inch', 'INDOOR_4_inch', 'OUTDOOR_12_inch'] for a medium desk.\n\n"
            "EDGE CASES:\n"
            "- If NO pot fits (surface too small), return ['NONE'] with explanation in spatial_reasoning.\n"
            "- For floor surfaces, prioritize larger outdoor pots first.\n"
            "- For elevated surfaces (shelves, tables), prioritize indoor pots first."
        )
    )

    pot_style_and_structure_description: str = Field(
        description = (
            "DESCRIBE THE STYLE AND STRUCTURE OF THE POT THAT WOULD BEST SUIT THIS SURFACE. \n"
            "Consider teh surface's material, color, design\n"
            "Alos consider room's design archetype, style, brightness, clutter level, vibe etc..\n"
            "REMEMBER TO JUST DESCRIBE POT STYLE AND STRUCTURE. DO NOT DESCRIBE PLANT OR ROOM OR THE SURFACE WHERE PLANT POT IS TO BE KEPT. ONLY POT."
            "Example: For a sleek black metal side table in a modern living room with medium brightness and low clutter, a 'Matte White Ceramic Pot with Clean Lines' would create a striking contrast while complementing the minimalist aesthetic. The pot's simplicity would enhance the table's design without overwhelming it, making it an ideal choice for this setting.\n"
            "Example 2: For a rustic wooden bookshelf in a cozy boho bedroom with warm lighting and high clutter, a 'Textured Terracotta Pot with Earthy Tones' would blend seamlessly with the natural materials and eclectic vibe. The pot's warm colors and tactile surface would add to the layered, collected feel of the space while providing a harmonious home for the plant.\n"
        )
    )

    number_of_plants_possible_to_keep: int = Field(
        description = (
            "Number telling that given the detected surface and traffic on the surface, how many MORE plants can be possibly kept on the surface.\n"
            "Traffic means how cluttered the surface is and how many objects are on the surface. For example, if a surface can fit 3 medium pots but there are already 2 objects on the surface, then the number would be 1. If there are already 3 or more objects on the surface, then the number would be 0.\n"
            "The number is meant to show HOW MANY MORE PLANT POTS ARE POSSIBLE TO KEEP ON THE SURFACE. It could be the max number of less tahn maximum which could have kept. Ex: Say a surface can have 3 pots given its size and clutternes but if 1 pot is already kept then the number would be 2 because 2 more pots are possible to keep on the surface.\n"
            "Take into consideration THE SIZE OF DETECTED SURFACE, ROOM SIZE, ROOM TYPE, FUNCTIONALITY OF THE SURFACE DETECTED, OBJECTS KEPT ON SURFACE.\n"
            "ALWAYS Take into account the function of the surface and the room. For example, if it is a kitchen counter which is used for cooking and has a lot of objects on it, then the number would be low because there is a lot of traffic and the surface is not meant for keeping plants. On the other hand, if it is a side table in the living room which is used for decoration and has only a few objects on it, then the number would be higher because there is less traffic and the surface is meant for keeping plants.\n"
            "WHILE TRYING TO COME UP WITH A NUMBER, WRITE DOWN YOUR REASONS AND ASSUMPTIONS.\n"
        )
    )

    reason_for_plant_count: str = Field(
        description = (
            "EXPLAIN THE REASONING BEHIND THE NUMBER PROVIDED IN 'number_of_plants_possible_to_keep'.\n"
        )
    )

    group_id: Optional[str] = Field(
        description=(
            "Assign a shared ID to surfaces that form a single visual cluster. "
            "Rules: "
            "1. Objects physically touching (e.g. Nesting Tables) share an ID. "
            "2. Objects functionally linked (e.g. 'Nightstand' + 'Bed') share an ID. "
            "3. Isolated objects get a unique ID. "
            "Example values: 'window_zone', 'seating_cluster_A', 'bedside_group'."
        )
    )


class SpatialGeometry(BaseModel):
    # primary_surfaces: List[str] = Field(
    #     default_factory=list,
    #     description=(
    #         "List specific furniture surfaces or architectural ledges suitable for placing objects. "
    #         "Examples: 'Coffee Table Top', 'Window Sill', 'Bookshelf', 'Sideboard', 'Kitchen Counter'. "
    #         "Exclude floors and walls."
    #     )
    # )
    primary_surfaces: List[DetectedSurface] = Field(
        default_factory=list,
        description=(
            "List specific furniture surfaces or architectural ledges suitable for placing objects. "
            "Examples: 'Coffee Table Top', 'Window Sill', 'Bookshelf', 'Sideboard', 'Kitchen Counter'. "
            "Exclude floors and walls."
        )
    )
    surface_materials: List[str] = Field(
        default_factory=list,
        description=(
            "Identify the dominant material of the `primary_surfaces` listed. "
            "Examples: 'Oak Wood', 'White Marble', 'Glass', 'Metal', 'Laminate'."
        )
    )
    primary_micro_zones: List[str] = Field(
        default_factory=list,
        description=(
            "Identify distinct sub-areas within the room based on light or function. "
            "Examples: 'Sunny Window Nook', 'Dark Reading Corner', 'Bright Kitchen Island', 'Shaded Sofa Area'."
        )
    )
    has_free_floor_space: Optional[FloorSpaceEnum] = Field(default = None, description = "Determine if the user has space for a floor pot based on cues like 'corner empty', 'no room on floor', or 'crowded'.")  # "yes"/"no"/None
    object_refs: List[str] = Field(
        default_factory=list, 
        description=(
            "List major furniture items that create physical boundaries. "
            "Examples: 'L-Shaped Sofa', 'Large TV Unit', 'King Size Bed', 'Dining Table'."
        )
    )
    anchor_points: Optional[List[str]] = Field(
        default_factory=list, 
        description=(
            "Identify specific locations that naturally draw the eye or feel empty. "
            "Examples: 'Empty corner next to TV', 'Space between two armchairs', 'Blank wall beside window'."
        )
    )

class LightContext(BaseModel):
    natural_vs_artificial: Optional[str] = Field(default = None, description="Source: 'Sun' or 'Lamp/LED'.")
    direct_indirect: Optional[DirectIndirectEnum] = Field(default = None, description = "Classify the quality of light. 'Direct' implies sun rays hitting the plant; 'Indirect' implies bright but shaded; 'Shade' implies far from windows.")
    brightness_level: Optional[BrightnessEnum] = Field(default = None, description = "Infer overall light intensity. 'Low' for basements/north windows, 'Medium' for standard rooms, 'High' for south windows/sunrooms.")
    hours_of_direct_sun: Optional[SunHoursEnum] = Field(default = None, description = "Estimate duration of sun exposure. '0' for none, '1-3' for morning sun, '4+' for hot afternoon sun.")
    light_direction: Optional[str] = Field(default = None, description = "Direction from which natural light if at all seems to be coming. North, west, south, east, north-west etc..")
    shadow_hardness: Optional[str] = None
    glare_risk: Optional[str] = None


class StyleContext(BaseModel):
    design_archetype: Optional[DesignArchetypeEnum] = Field(
        default="modern", 
        description=(
            "The distinct interior design category that best fits the user's wish. "
            "This determines plant density and layout constraints. "
            "e.g. 'Minimalist' -> Low Density (1 plant), 'Boho' -> High Density (Cluster plants)."
        )
    )
    current_style_tags: Optional[List[str]] = Field(default=None)
    target_style_tags: Optional[List[str]] = Field(default=None)
    dominant_palette: Optional[List[str]] = Field(default=None)
    clutter_level_current: Optional[str] = None
    desired_clutter_level: Optional[str] = None
    vibe_keywords: Optional[List[str]] = Field(default=None)


class UsageContext(BaseModel):
    primary_purpose: Optional[PrimaryPurposeEnum] = Field(default = None, description = "Identify the main goal. 'Edible' for cooking, 'Privacy' for screening, 'Air Purifying' for health, or default to 'Decor'.")
    secondary_purposes: Optional[List[str]] = Field(default=None)
    room_function: Optional[str] = None


class PlantPreferences(BaseModel):
    plant_size_preference: Optional[PlantSizePrefEnum] = Field(default=None, description = "Map desired size from 'tiny desk plant' to 'huge statement tree'.")
    leaf_size_preference: Optional[str] = None
    growth_habit_preference: Optional[str] = None
    flowering_preference: Optional[str] = None
    fragrance_preference: Optional[FragrancePrefEnum] = Field(default="unscented", description = "Extract scent desire. 'No Smell' for sensitive noses, 'Strong' if they specifically ask for scent.")
    plant_aesthetic_preference: Optional[str] = None
    user_prefered_plants: List[str] = Field(default_factory = list, description = "List of plants mentioned by user in query.")
# --- 2. THE MASTER CONTAINERS ---

class GlobalConstraints(BaseModel):
    """
    Constraints that apply to the USER, regardless of the room.
    """
    user_location: Optional[GlobalLocationContext] = {}
    safety: Optional[GlobalSafety] = {}
    maintenance_lifestyle: Optional[MaintenanceLifestyle] = {}# (Kept original class as it is fully global)
    budget: Optional[GlobalBudget] = {}

class ZoneRequest(BaseModel):
    """
    Context specific to ONE distinct space (Room/Corner).
    """
    # Identification
    zone_id: str = Field(description="Unique ID for this zone")
    user_label: str = Field(description="User's name for the room, e.g., 'Kitchen'")
    linked_image_index: Optional[int] = Field(description="Index of the image matching this zone")

    source_type: ZoneSourceType = Field(
        ..., 
        description="Explains how this zone was derived: 'linked_match' (Text+Image), 'text_only' (Text), or 'image_auto' (Unlinked Image)."
    )

    # Spatial & Light (The Physics)
    space_context: Optional[SpaceContext] = {}# (Kept original)
    spatial_geometry: Optional[SpatialGeometry] = {} # (Kept original)
    light_context: Optional[LightContext] = {} # (Kept original)
    
    # Micro-Environment
    zone_environment: Optional[ZoneEnvironment] = {}
    zone_purpose: Optional[ZonePurposeEnum] = Field(description = "Purpose for which the zone is used for.")
    
    # Usage & Style
    usage_context: Optional[UsageContext] = {} # (Kept original)
    style_context: Optional[StyleContext] = {} # (Kept original)
    
    # Plants & Constraints
    plant_preferences: Optional[PlantPreferences] = {}# (Kept original - specific to this spot)
    zone_safety: Optional[ZoneSpecificSafety] = {}
    quantity_preference: Optional[ZoneQuantity] = 3

# --- 3. THE ROOT EXTRACTION RESULT ---

class MultiZoneExtractionResult(BaseModel):
    """
    The final output structure from the LLM.
    """
    analysis_trace: str = Field(
        ..., 
        description=(
            "CRITICAL: WRITE THIS FIRST.\n"
            "Step-by-step reasoning process:\n"
            "1. VISUAL INVENTORY: Briefly list visible objects/colors in each image (e.g., Image 0: Bed, Navy Walls).\n"
            "2. ENTITY LINKING: Match user text entities (e.g. 'Bedroom') to Image Indices based on physical objects.\n"
            "3. CONFLICT CHECK: Explicitly calculate the 'Dark Room Penalty' if applicable.\n"
            "4. GLOBAL VS LOCAL: Decide what applies to the whole home vs specific zones."
        )
    )
    intent: List[QueryIntent] = Field(
        ..., 
        description="List of ALL user goals detected.. Infer from text and image context."
    )
    reasoning: str = Field(description="Global reasoning about the user's request and how zones were identified.")
    global_constraints: Optional[GlobalConstraints]
    zones: List[ZoneRequest] = Field(description="List of detected rooms/spaces.")


class ImageAnalysisContext(BaseModel):

    # Identification
    image_id: str = Field(description = "Id of image analysed. If not given as input generate a random string")

    # Spatial & Light (The Physics)
    space_context: Optional[SpaceContext] = {}# (Kept original)
    spatial_geometry: Optional[SpatialGeometry] = {} # (Kept original)
    light_context: Optional[LightContext] = {} # (Kept original)


class ImageAnalysis(BaseModel):

    # analysis_trace: str = Field(
    #     ..., 
    #     description=(
    #         "STRICT DATA LOG. NO CHAT. Follow this format for every image:\n"
    #         "IMG_0:\n"
    #         "  > INVENTORY: [List objects. e.g. 'L-Sofa, Stone Fireplace, Glass Wall']\n"
    #         "  > WINDOWS: [Count & Scale. e.g. 'Floor-to-Ceiling', 'Porthole', 'None']\n"
    #         "  > SHADOWS: [Type. 'Hard/Sharp' (implies High Sun) OR 'Soft/None' (implies Low/Cloudy)]\n"
    #         "  > LOGIC: 'Hard Shadows = High Brightness', 'No Window = Low Brightness'\n"
    #         "  > VERDICT: [Room Type]"
    #     )
    # )

    analysis_trace: str = Field(
        ...,
        description=(
            "MANDATORY REASONING STEP:\n"
            "1. List visible Anchors (e.g., 'I see a Monitor and Keyboard -> Office').\n"
            "2. Verify distinct features (e.g., 'I see a Bed, so it is NOT a Sofa').\n"
            "3. Analyze Light (e.g., 'Sharp shadows on floor -> Direct Sun')."
        )
    )

    images: List[ImageAnalysisContext] = Field(description = "List of analysed images and features extracted")
