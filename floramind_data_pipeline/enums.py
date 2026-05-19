# floramind_data_pipeline/enums.py
# ─────────────────────────────────────────────────────────────────────
# SINGLE SOURCE OF TRUTH FOR ALL PIPELINE ENUM CONSTANTS
# HOW TO USE:
#   from enums import STYLE_TAGS, CLIMATE_ZONES, PLACEMENT_TAGS ...
# BEFORE RUNNING ON 200 PLANTS:
#   Verify every list below against your actual DB schema enum classes.
#   Fields marked VERIFY are inferred — they may need correction.
#   Change values here only. Do not change constants in utils.py directly.
# ─────────────────────────────────────────────────────────────────────

# ── CONFIRMED FROM DesignArchetypeEnum ───────────────────────────────
# Source: enum class provided. These are correct.
STYLE_TAGS = [
    'minimalist', 'zen', 'industrial',                          # Tier 1 Sculptural
    'modern', 'scandinavian', 'transitional', 'mid_century',    # Tier 2 Balanced
    'boho', 'rustic', 'eclectic',                               # Tier 3 Lush
    'maximalist', 'urban_jungle',                               # Tier 4 Saturated
]

# ── CONFIRMED FROM ClimateZoneEnum ───────────────────────────────────
# Source: enum class provided. These are correct.
CLIMATE_ZONES = ['tropical', 'arid', 'temperate', 'cold']

# ── CONFIRMED FROM BrightnessEnum ────────────────────────────────────
# Source: enum class provided. Maps to light_min / light_max in plant record.
LIGHT_ENUMS = ['Deep Shade', 'Low Light', 'Medium Light', 'High', 'Direct Sunlight']

# ── CONFIRMED FROM EnvironmentTypeEnum ───────────────────────────────
# Source: enum class provided.
ENVIRONMENT_TYPE_ENUMS = ['indoor', 'outdoor_balcony', 'outdoor_ground', 'greenhouse']

# ── INFERRED FROM DB RECORD — VERIFY BEFORE PRODUCTION RUN ──────────

# plant_type: record shows 'vine'. Other values inferred.
# VERIFY: check your plant_type enum or DB column definition.
PLANT_TYPE_ENUMS = [
    'vine', 'shrub', 'tree', 'herb', 'grass', 'fern', 'palm',
    'succulent', 'cactus', 'aquatic', 'climber', 'bulb',
]

# life_cycle: record shows 'perennial'. Others inferred.
# VERIFY.
LIFE_CYCLE_ENUMS = ['annual', 'biennial', 'perennial', 'evergreen']

# growth_habit: record shows 'trailing'. Others inferred.
# VERIFY.
GROWTH_HABIT_ENUMS = [
    'trailing', 'upright', 'spreading', 'climbing', 'clumping', 'rosette',
]

# soil_texture: record shows 'silty'. Others inferred.
# VERIFY.
SOIL_TEXTURE_ENUMS = ['sandy', 'silty', 'clay', 'loamy', 'peaty', 'chalky']

# soil_drainage: record shows 'moderate'. Others inferred.
# VERIFY.
SOIL_DRAINAGE_ENUMS = ['poor', 'moderate', 'good', 'excellent']

# fertilizer_frequency: record shows 'semiannually'. Others inferred.
# VERIFY.
FERT_ENUMS = [
    'weekly', 'biweekly', 'monthly', 'bimonthly',
    'quarterly', 'semiannually', 'annually',
]

# flowering_behavior: record shows 'Repeat Bloomer'. Others inferred.
# VERIFY.
FLOWER_BEHAVIOR_ENUMS = [
    'Non-Blooming', 'One-Time', 'Repeat Bloomer', 'Non-Stop', 'Life-Cycle Finisher',
]

# flowering_season: record shows 'Late Winter'. Others inferred.
# VERIFY.
FLOWER_SEASON_ENUMS = [
    'Late Winter', 'Early Spring', 'Late Spring', 'Summer',
    'Late Summer/Fall', 'Winter', 'Year-Round', 'N/A',
]

# fragrance_level: record shows 'Low'. Others inferred.
# VERIFY.
FRAGRANCE_LEVEL_ENUMS = ['None', 'Low', 'Medium', 'High']

# fragrance_time: record shows 'Day'. Others inferred.
# VERIFY.
FRAGRANCE_TIME_ENUMS = ['Morning', 'Evening', 'Day', 'Night', 'Continuous', 'N/A']

# leaf_size: record shows 'Giant'. Others inferred.
# VERIFY.
LEAF_SIZE_ENUMS = ['Tiny', 'Small', 'Medium', 'Large', 'Giant']

# silhouette_tags: record shows 'rosette', 'trailing'. Others inferred.
# VERIFY.
SILHOUETTE_TAGS = [
    'upright', 'cascading', 'spreading', 'rosette', 'columnar',
    'weeping', 'bushy', 'architectural', 'trailing', 'mounding',
]

# color_tags: record shows 'dark_green', 'red', 'lime'. Others inferred.
# VERIFY. Note: snake_case format.
COLOR_TAGS = [
    'dark_green', 'light_green', 'variegated', 'yellow_green', 'silver',
    'purple', 'red', 'white', 'bronze', 'blue_green', 'lime', 'golden',
]

# texture_tags: record shows 'waxy', 'leathery'. Others inferred.
# VERIFY.
TEXTURE_TAGS = [
    'glossy', 'matte', 'fuzzy', 'waxy', 'rough',
    'smooth', 'leathery', 'papery', 'succulent', 'spiny',
]

# suitable_placements: record shows 'garden','balcony','floor','hanging'.
# VERIFY the full set.
PLACEMENT_TAGS = [
    'floor', 'shelf', 'hanging', 'windowsill', 'desk',
    'tabletop', 'corner', 'balcony', 'garden', 'bathroom',
]

# ── SCORE FIELDS (Low/Medium/High) ──────────────────────────────────
# Used by: water_need, care_difficulty, growth_rate, humidity_pref,
# drought_tolerance, heat_tolerance, allergen_risk, wind_tolerance,
# rain_tolerance, foot_traffic_tolerance, mess_score_hint,
# fragility_score_hint, air_purifying_score, salt_tolerance
# Record confirms: 'Low', 'Medium', 'High'. VERIFY these are the only 3.
SCORE_ENUMS = ['Low', 'Medium', 'High']

# stability_score_hint: record shows 'Dynamic'. Others inferred.
# VERIFY.
STABILITY_ENUMS = ['Static', 'Dynamic', 'Unstable']

# price_tier: record shows 'Affordable'. Full set inferred.
# VERIFY. Note: 'Affordable' not 'Mid'.
PRICE_TIER_ENUMS = ['Budget', 'Affordable', 'Premium']

# toxicity values used by ASPCA matcher and Claude
# VERIFY: are these string fields or an enum in your DB?
TOXICITY_ENUMS = ['Yes', 'No', 'Unknown']

# ── BOOLEAN FIELDS ──────────────────────────────────────────────────
# These are stored as INTEGER 0 or 1 in the DB, not Python True/False.
BOOL_FIELDS = [
    'hanging_required', 'climbing_support_required', 'beginner_friendly',
    'irritant_sap', 'thorns_spines', 'choking_hazard',
    'is_edible', 'common_in_nurseries',
]

# ── CATEGORY 4 — NEVER FROM CLAUDE ─────────────────────────────────
# Precision numerical fields. APIs only. Merger hard-blocks Claude values.
# min_clearance_width_cm and pot_diameter ARE filled by Claude (Cat 1).
NEVER_FROM_CLAUDE = [
    'preferred_ph_min', 'preferred_ph_max',
    'comfort_temp_min_c', 'comfort_temp_max_c',
    'absolute_temp_min_c', 'direct_sun_hours_max',
]

# ── ZONE-LEVEL ENUMS (used by AI agent, not stored in plant records) ─
# Source: enum classes provided. Confirmed correct.
ZONE_PURPOSE_ENUMS = [
    'cooking', 'work', 'exercise', 'laundry', 'workshop', 'playroom',
    'art_studio', 'gaming', 'crafting', 'garage', 'dining', 'hygiene',
    'entryway', 'mudroom', 'corridor', 'staircase', 'dressing', 'makeup',
    'pet_zone', 'sleeping', 'social', 'entertainment', 'listening',
    'reception', 'breakroom', 'guest_room', 'sunroom', 'decor', 'reading',
    'meditation', 'privacy', 'storage', 'garden', 'balcony', 'foyer',
    'display', 'atrium',
]

SURFACE_ARCHETYPE_ENUMS = [
    'spot_surface', 'linear_ledge', 'broad_surface',
    'tiered_shelf', 'floor_zone',
]

QUERY_INTENT_ENUMS = [
    'recommendation', 'validation', 'placement',
    'styling', 'diagnosis', 'knowledge',
]

ZONE_SOURCE_TYPE_ENUMS = ['text_only', 'linked_match', 'image_auto']
HUMIDITY_ZONE_ENUMS = ['dry_air', 'average', 'high_humidity']
WIND_EXPOSURE_ENUMS = ['protected', 'breezy', 'high_wind']
