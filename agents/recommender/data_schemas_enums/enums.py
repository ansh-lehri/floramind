from enum import Enum

class DesignArchetypeEnum(str, Enum):
    # TIER 1: SCULPTURAL (Low Density)
    MINIMALIST = "minimalist"       # Strict, sparse, negative space.
    ZEN = "zen"                     # Japanese/Meditative, very few plants.
    INDUSTRIAL = "industrial"       # Raw, warehouse vibe, sparse greenery.

    # TIER 2: BALANCED (Medium Density)
    MODERN = "modern"               # Clean lines, functional placement.
    SCANDINAVIAN = "scandinavian"   # Cozy but uncluttered (Hygge).
    TRANSITIONAL = "transitional"   # Mix of traditional and modern. Safe.
    MID_CENTURY = "mid_century"     # Statement plants, structured.

    # TIER 3: LUSH (High Density)
    BOHO = "boho"                   # Bohemian, layered, trailing plants.
    RUSTIC = "rustic"               # Farmhouse, cottage, messy/cozy.
    ECLECTIC = "eclectic"           # Collected look, high variety.
    
    # TIER 4: SATURATED (Extreme Density)
    MAXIMALIST = "maximalist"       # More is more.
    URBAN_JUNGLE = "urban_jungle"   # Plant-dominant environment.


class ZonePurposeEnum(str, Enum):

    COOKING = "cooking"           # Heat, knives, oil splatters.
    WORK = "work",              # Laptops, papers, focus required.
    EXERCISE = "exercise",          # Yoga mats, weights, flailing limbs.
    LAUNDRY = "laundry",           # Heavy baskets, chemicals, high humidity/spill risk.
    WORKSHOP = "workshop",          # Power tools, sawdust, chemicals.
    PLAYROOM = "playroom",          # Kids running, throwing toys. High plant casualty risk.
    ART_STUDIO = "art_studio",        # Paint, easels, messy materials.
    GAMING = "gaming",            # VR (movement) or expensive electronics (water risk).
    CRAFTING = "crafting",          # Scissors, glue, beads, large surface area needed.
    GARAGE = "garage",            # Vehicles, fumes, heavy storage access.

    # --- LEVEL 2: MODERATE FRICTION (Traffic, Service, Hygiene) ---
    # Logic: Space is needed for movement or access, but not constant "tool" use.
    DINING = "dining",            # Serving food, passing dishes.
    HYGIENE = "hygiene",           # Brushing teeth, reaching for towels.
    ENTRYWAY = "entryway",          # Putting on shoes, bags, heavy foot traffic.
    MUDROOM = "mudroom",           # Wet coats, boots, dirt.
    CORRIDOR = "corridor",          # Walkway. Trip hazard is the main concern.
    STAIRCASE = "staircase",         # Safety critical. No obstacles allowed.
    DRESSING = "dressing",          # Opening wardrobe doors, trying on clothes.
    MAKEUP = "makeup",            # Vanity usage, powders, sprays.
    PET_ZONE = "pet_zone",          # Feeding bowls, litter boxes (access required).

    # --- LEVEL 1: LOW FRICTION (Passive Habitation) ---
    # Logic: People exist here, but they are mostly sitting or lying down.
    SLEEPING = "sleeping",          # Passive.
    SOCIAL = "social",            # Sitting on sofas, chatting.
    ENTERTAINMENT = "entertainment",     # Watching TV.
    LISTENING = "listening",         # Hi-fi / Music listening nook.
    RECEPTION = "reception",         # Waiting area (Commercial).
    BREAKROOM = "breakroom",         # Coffee drinking, relaxing (Commercial).
    GUEST_ROOM = "guest_room",        # Occasional use.
    SUNROOM = "sunroom",           # Often crowded with furniture, but passive use.
    
    # --- LEVEL 0: ZERO FRICTION (Static / Visual / Contemplative) ---
    # Logic: The space exists primarily to be looked at or enjoyed quietly.
    DECOR = "decor",             # Pure aesthetic intent.
    READING = "reading",           # Static sitting.
    MEDITATION = "meditation",        # Stillness.
    PRIVACY = "privacy",           # Screening.
    STORAGE = "storage",           # (If deep storage). shelves are static.
    GARDEN = "garden",            # The plant IS the purpose.
    BALCONY = "balcony",           # Usually dedicated to plants/sitting.
    FOYER = "foyer",             # (If large/decorative vs 'entryway' functional).
    DISPLAY = "display",           # Museum/Gallery style.
    ATRIUM = "atrium"      



class RoomScaleEnum(str, Enum):
    # Maps to: plant_placement_profile.space_requirements
    COMPACT = "compact"       # < 10 sqm (e.g., small bedroom, bath) -> Filter out "Large/Extra Large" plants
    STANDARD = "standard"     # 10-25 sqm -> Allows most sizes
    SPACIOUS = "spacious"     # > 25 sqm (e.g., open plan) -> Allows "Statement Trees"

class FloorSpaceEnum(str, Enum):
    # Maps to: plant_placement_profile.suitable_placements
    AVAILABLE = "yes"         # Allows Floor plants
    LIMITED = "limited"       # Allows Tall/Narrow Floor plants only
    NONE = "no"               # Filters out ALL Floor plants (Tabletop/Hanging only)


class DirectIndirectEnum(str, Enum):
    # Maps to: plant_care_profile.light.direct_sun_hours_max
    DIRECT = "direct_sun"     # Unobstructed sun hitting the plant
    INDIRECT = "indirect"     # Bright but no harsh rays (sheer curtain, offset)
    SHADE = "shade"           # Far from window or obstructed

class BrightnessEnum(str, Enum):
    # Maps to: plant_care_profile.light.light_min
    LOW = "Low Light"         # "Reading is difficult" (North window/Corner)
    MEDIUM = "Medium Light"   # "Good reading light" (East/West window)
    HIGH = "High"       # "Bright daylight" (South window)
    DEEPSHADE = "Deep Shade"
    DIRECTSUNLIGHT = "Direct Sunlight"

class SunHoursEnum(str, Enum):
    # Maps to: plant_care_profile.light.direct_sun_hours_max
    NONE = "0_hours"          # No direct beams
    MORNING = "1_3_hours"     # Gentle sun (East)
    AFTERNOON = "4_plus_hours"# Harsh sun (West/South) -> Filters out shade lovers


class EnvironmentTypeEnum(str, Enum):
    # CRITICAL SWITCH: Splits DB between Indoor/Outdoor plants
    INDOOR = "indoor"
    OUTDOOR_BALCONY = "outdoor_balcony" # Implies wind/potted
    OUTDOOR_GARDEN = "outdoor_ground"   # Implies drainage/soil variation
    GREENHOUSE = "greenhouse"

class ClimateZoneEnum(str, Enum):
    # Maps to: plant_care_profile.temperature
    # Only relevant if Environment == OUTDOOR
    TROPICAL = "tropical"     # Humid, hot, no frost
    ARID = "arid"             # Dry, hot, cold nights
    TEMPERATE = "temperate"   # Distinct seasons, frost likely
    COLD = "cold"             # Short growing season, hard freeze

class HumidityEnum(str, Enum):
    # Maps to: plant_care_profile.humidity_air
    DRY = "dry_air"           # < 30% (AC/Heater/Desert) -> Filters Calatheas
    AVERAGE = "average"       # 30-50% (Standard home)
    HIGH = "high_humidity"    # > 60% (Bathroom/Greenhouse/Tropics)

class WindExposureEnum(str, Enum):
    # Maps to: plant_placement_profile.exposure_tolerance.wind_tolerance
    PROTECTED = "protected"   # Indoor or walled patio
    BREEZY = "breezy"         # Occasional wind
    EXPOSED = "high_wind"     # High floor balcony / Open rooftop -> Filters fragile stems

class PrimaryPurposeEnum(str, Enum):
    DECOR = "aesthetic"       # Soft Filter (Ranking only)
    AIR_PURIFYING = "health"  # Soft Filter (Ranking boost)
    EDIBLE = "edible"         # HARD FILTER: Must be is_edible=True
    PRIVACY = "privacy"       # HARD FILTER: Must be bushy/tall
    GIFTING = "gift"          # Soft Filter (Boost generic/popular plants)

class PetPresenceEnum(str, Enum):
    NO_PETS = "none"
    CATS = "cats"             # Filters toxicity_to_cats
    DOGS = "dogs"             # Filters toxicity_to_dogs
    BOTH = "both"             # Filters both

class PetSafetyReqEnum(str, Enum):
    STRICT = "strict_safety"  # User wants 0 risk -> Non-toxic only
    TOLERANT = "monitor_pet"  # User accepts risk -> Allow mild toxicity

class KidPresenceEnum(str, Enum):
    NO_KIDS = "no"
    YES_KIDS = "yes"          # Filters Thorns + High Toxicity

class ToxicitySensitivityEnum(str, Enum):
    NONE = "none"
    RASH = "skin_irritant"    # Filter sap/irritants (e.g., Dieffenbachia)
    INGESTION = "poisonous"   # Filter internal toxins

class AllergyEnum(str, Enum):
    NONE = "none"
    POLLEN = "pollen"         # Filter flowering plants
    LATEX = "latex"           # Filter Ficus/Euphorbia
    FRAGRANCE = "scent"       # Filter strong smellers
    MOLD = "mold"             # Filter high-humidity soil lovers

class MessToleranceEnum(str, Enum):
    # Maps to: plant_placement_profile.practicality_risks.mess_score_hint
    PRISTINE = "low_mess"     # Filter shedding/dropping plants
    AVERAGE = "medium"
    CHAOTIC = "high_tolerance"# Allow anything

class MaintenanceLevelEnum(str, Enum):
    # Maps to: plant_care_profile.care_difficulty
    BEGINNER = "beginner"     # Filter 'Expert' & 'Hard'
    INTERMEDIATE = "intermediate"
    EXPERT = "expert"         # No filters

class WateringFreqEnum(str, Enum):
    # Maps to: plant_care_profile.water.drought_tolerance
    FORGETFUL = "monthly"     # Hard Filter: Must have high drought tolerance
    WEEKEND = "weekly"        # Standard
    ROUTINE = "daily"         # Allows high-thirst plants (Ferns)


class PlantSizePrefEnum(str, Enum):
    TINY = "desktop"          # < 30cm
    SMALL = "small_pot"       # 30-60cm
    MEDIUM = "floor_plant"    # 60cm - 1.2m
    LARGE = "statement"       # > 1.2m

class FragrancePrefEnum(str, Enum):
    NO_SMELL = "unscented"    # Filter highly fragrant plants
    LIGHT = "light_scent"
    STRONG = "strong_scent"   # Filter non-fragrant (if user specifically asked for scent)


class QueryIntent(str, Enum):
    RECOMMENDATION = "recommendation"   # "Help me find a plant"
    VALIDATION = "validation"           # "Will this specific plant survive here?"
    PLACEMENT = "placement"             # "Where do I put these plants?"
    STYLING = "styling"                 # "What pot looks good?"
    DIAGNOSIS = "diagnosis"             # "Why is it yellow?" (Q&A)
    KNOWLEDGE = "knowledge"             # "How do I water X?" (Q&A)


class SurfaceArchetypeEnum(str, Enum):
    SPOT_SURFACE = "spot_surface"       # Small, singular (Side table)
    LINEAR_LEDGE = "linear_ledge"       # Long, narrow (Sill, Mantel)
    BROAD_SURFACE = "broad_surface"     # Large flat area (Dining table)
    TIERED_SHELF = "tiered_shelf"       # Vertical storage (Bookshelf)
    FLOOR_ZONE = "floor_zone"           # Ground level

class ZoneSourceType(str, Enum):
    TEXT_ONLY = "text_only"          # User described it, no image found
    LINKED_MATCH = "linked_match"    # User described it + Image found
    IMAGE_AUTO = "image_auto"  