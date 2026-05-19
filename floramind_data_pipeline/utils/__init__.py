"""
utils — FloraMind Data Pipeline shared utilities.

Every component imports from this package. Do not reimplement anything
that utils already provides.

Import chain: component → utils → enums
"""

# ── Re-export all enum constants from enums.py ──────────────────────
from enums import (  # noqa: F401
    STYLE_TAGS, SILHOUETTE_TAGS, PLACEMENT_TAGS, CLIMATE_ZONES,
    COLOR_TAGS, TEXTURE_TAGS, LEAF_SIZE_ENUMS, SCORE_ENUMS,
    STABILITY_ENUMS, PRICE_TIER_ENUMS, PLANT_TYPE_ENUMS,
    LIFE_CYCLE_ENUMS, GROWTH_HABIT_ENUMS, SOIL_TEXTURE_ENUMS,
    SOIL_DRAINAGE_ENUMS, FERT_ENUMS, FLOWER_BEHAVIOR_ENUMS,
    FLOWER_SEASON_ENUMS, FRAGRANCE_LEVEL_ENUMS, FRAGRANCE_TIME_ENUMS,
    TOXICITY_ENUMS, BOOL_FIELDS, NEVER_FROM_CLAUDE,
    LIGHT_ENUMS, ENVIRONMENT_TYPE_ENUMS,
    ZONE_PURPOSE_ENUMS, SURFACE_ARCHETYPE_ENUMS,
    QUERY_INTENT_ENUMS, ZONE_SOURCE_TYPE_ENUMS,
    HUMIDITY_ZONE_ENUMS, WIND_EXPOSURE_ENUMS,
)

# ── File I/O ────────────────────────────────────────────────────────
from utils.io import load_json, save_json, _PROJECT_ROOT

# ── Checkpoint system ───────────────────────────────────────────────
from utils.checkpoint import (  # noqa: F401
    load_checkpoint, save_checkpoint, is_completed, mark_completed,
)

# ── Name matching ───────────────────────────────────────────────────
from utils.matching import normalize_name, fuzzy_match  # noqa: F401

# ── Enum validation & completeness ──────────────────────────────────
from utils.validation import (  # noqa: F401
    validate_enum, validate_plant_record,
    calculate_completeness, enforce_category4_nulls,
    CRITICAL_FIELDS, IMPORTANT_FIELDS,
)

# ── Field mappings ──────────────────────────────────────────────────
from utils.mappings import (  # noqa: F401
    map_trefle_light, map_perenual_watering, map_perenual_care,
)

# ── Logging ─────────────────────────────────────────────────────────
from utils.logging import log_error, log_conflict  # noqa: F401

# ── HTTP ────────────────────────────────────────────────────────────
from utils.http import RateLimitError, get_with_retry  # noqa: F401
