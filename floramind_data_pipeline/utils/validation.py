"""Enum validation, completeness scoring, and Category 4 enforcement."""

from enums import (
    LIGHT_ENUMS, SCORE_ENUMS, PLANT_TYPE_ENUMS, LIFE_CYCLE_ENUMS,
    GROWTH_HABIT_ENUMS, SOIL_TEXTURE_ENUMS, SOIL_DRAINAGE_ENUMS,
    FERT_ENUMS, FLOWER_BEHAVIOR_ENUMS, FLOWER_SEASON_ENUMS,
    FRAGRANCE_LEVEL_ENUMS, FRAGRANCE_TIME_ENUMS, LEAF_SIZE_ENUMS,
    STABILITY_ENUMS, PRICE_TIER_ENUMS, TOXICITY_ENUMS,
    STYLE_TAGS, SILHOUETTE_TAGS, COLOR_TAGS, TEXTURE_TAGS,
    PLACEMENT_TAGS, CLIMATE_ZONES, NEVER_FROM_CLAUDE,
)
from utils.logging import log_conflict

# ── Completeness scoring field lists ────────────────────────────────

CRITICAL_FIELDS = [
    'scientific_name', 'common_name', 'care_difficulty', 'water_need',
    'light_min', 'light_max', 'toxicity_to_cats', 'toxicity_to_dogs',
    'suitable_placements', 'image_url',
]

IMPORTANT_FIELDS = [
    'description', 'style_tags', 'humidity_pref', 'growth_rate',
    'soil_texture', 'color_tags', 'price_tier', 'availability_regions',
    'outdoor_suitable_climates', 'allergen_risk',
]

# ── Field → enum mapping ───────────────────────────────────────────

_SINGLE_ENUM_FIELDS = {
    'light_min': LIGHT_ENUMS,
    'light_max': LIGHT_ENUMS,
    'water_need': SCORE_ENUMS,
    'care_difficulty': SCORE_ENUMS,
    'growth_rate': SCORE_ENUMS,
    'humidity_pref': SCORE_ENUMS,
    'drought_tolerance': SCORE_ENUMS,
    'heat_tolerance': SCORE_ENUMS,
    'allergen_risk': SCORE_ENUMS,
    'wind_tolerance': SCORE_ENUMS,
    'rain_tolerance': SCORE_ENUMS,
    'foot_traffic_tolerance': SCORE_ENUMS,
    'mess_score_hint': SCORE_ENUMS,
    'fragility_score_hint': SCORE_ENUMS,
    'air_purifying_score': SCORE_ENUMS,
    'salt_tolerance': SCORE_ENUMS,
    'plant_type': PLANT_TYPE_ENUMS,
    'life_cycle': LIFE_CYCLE_ENUMS,
    'growth_habit': GROWTH_HABIT_ENUMS,
    'soil_texture': SOIL_TEXTURE_ENUMS,
    'soil_drainage': SOIL_DRAINAGE_ENUMS,
    'fertilizer_frequency': FERT_ENUMS,
    'flowering_behavior': FLOWER_BEHAVIOR_ENUMS,
    'flowering_season': FLOWER_SEASON_ENUMS,
    'fragrance_level': FRAGRANCE_LEVEL_ENUMS,
    'fragrance_time': FRAGRANCE_TIME_ENUMS,
    'leaf_size': LEAF_SIZE_ENUMS,
    'stability_score_hint': STABILITY_ENUMS,
    'price_tier': PRICE_TIER_ENUMS,
    'toxicity_to_cats': TOXICITY_ENUMS,
    'toxicity_to_dogs': TOXICITY_ENUMS,
}

_LIST_ENUM_FIELDS = {
    'style_tags': STYLE_TAGS,
    'silhouette_tags': SILHOUETTE_TAGS,
    'color_tags': COLOR_TAGS,
    'texture_tags': TEXTURE_TAGS,
    'suitable_placements': PLACEMENT_TAGS,
    'outdoor_suitable_climates': CLIMATE_ZONES,
}


def validate_enum(value, allowed: list[str]) -> bool:
    """Returns True if value is None or in allowed list. Case-sensitive."""
    if value is None:
        return True
    return value in allowed


def validate_plant_record(record: dict) -> list[str]:
    """Validate all enum fields in a plant record. Returns list of errors."""
    errors = []

    for field, allowed in _SINGLE_ENUM_FIELDS.items():
        value = record.get(field)
        if not validate_enum(value, allowed):
            errors.append(f"invalid_enum: {field}={value!r} not in {allowed}")

    for field, allowed in _LIST_ENUM_FIELDS.items():
        values = record.get(field)
        if values is None:
            continue
        if not isinstance(values, list):
            errors.append(f"invalid_type: {field} should be list, got {type(values).__name__}")
            continue
        for v in values:
            if not validate_enum(v, allowed):
                errors.append(f"invalid_enum: {field} contains {v!r} not in {allowed}")

    return errors


def calculate_completeness(plant: dict) -> int:
    """Calculate completeness score (0-100). Critical=7pts, Important=3pts."""
    def filled(v):
        if v is None:
            return False
        if isinstance(v, list) and len(v) == 0:
            return False
        return True

    score = 0
    for field in CRITICAL_FIELDS:
        if filled(plant.get(field)):
            score += 7
    for field in IMPORTANT_FIELDS:
        if filled(plant.get(field)):
            score += 3
    return min(score, 100)


def enforce_category4_nulls(plant: dict) -> dict:
    """Nullify NEVER_FROM_CLAUDE fields if source is 'claude'."""
    sources = plant.get('_sources', {})
    for field in NEVER_FROM_CLAUDE:
        if sources.get(field) == 'claude' and plant.get(field) is not None:
            log_conflict(
                plant_id=plant.get('plant_id', 'unknown'),
                field=field,
                source_a='claude',
                value_a=plant[field],
                source_b='rejected',
                value_b=None,
            )
            plant[field] = None
    return plant
