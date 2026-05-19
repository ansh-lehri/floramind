"""Enrich FloraMind-specific fields via 3-pass Claude workflow (6a/6b/6c)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (  # noqa: E402
    BOOL_FIELDS,
    COLOR_TAGS,
    FERT_ENUMS,
    FLOWER_BEHAVIOR_ENUMS,
    FLOWER_SEASON_ENUMS,
    FRAGRANCE_LEVEL_ENUMS,
    FRAGRANCE_TIME_ENUMS,
    LEAF_SIZE_ENUMS,
    LIFE_CYCLE_ENUMS,
    LIGHT_ENUMS,
    NEVER_FROM_CLAUDE,
    PLACEMENT_TAGS,
    PLANT_TYPE_ENUMS,
    PRICE_TIER_ENUMS,
    SCORE_ENUMS,
    SILHOUETTE_TAGS,
    SOIL_DRAINAGE_ENUMS,
    SOIL_TEXTURE_ENUMS,
    STABILITY_ENUMS,
    STYLE_TAGS,
    TEXTURE_TAGS,
    TOXICITY_ENUMS,
    _PROJECT_ROOT,
    load_checkpoint,
    load_json,
    log_error,
    mark_completed,
    save_json,
)

COMPONENT_NAME = 'floramind'
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_CARE_PATH = os.path.join(_PROJECT_ROOT, 'care', 'care_data.json')
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'floramind', 'floramind_fields.json')
DEFAULT_VALIDATION_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'floramind', 'validation_report.json')
DEFAULT_PROMPTS_DIR = os.path.join(_PROJECT_ROOT, 'floramind', 'prompts')

PROMPT_6A = 'pass_6a_template.txt'
PROMPT_6B_COMMON = 'pass_6b_common_template.txt'
PROMPT_6B_REGIONAL = 'pass_6b_regional_template.txt'
PROMPT_6C = 'pass_6c_template.txt'

DEFAULT_HAIKU_MODEL = 'claude-haiku-4-5'
DEFAULT_SONNET_MODEL = 'claude-sonnet-4-5'
DEFAULT_BATCH_SIZE_6A = 4
DEFAULT_BATCH_SIZE_6B_GLOBAL = 10
DEFAULT_BATCH_SIZE_6C = 10
DEFAULT_REQUEST_DELAY_SECONDS = 1
DEFAULT_MAX_TOKENS_6A = 4096
DEFAULT_MAX_TOKENS_6B = 3000
DEFAULT_MAX_TOKENS_6C = 1200
SOURCE_CLAUDE = 'claude'
SOURCE_RULE_DEFAULT = 'rule_default'

REQUIRED_NULL_PREFERENCE_LINE = (
    'A null is correct and expected. A wrong value is a critical error.'
)
FORBIDDEN_6B_FIELDS = [
    'preferred_ph_min',
    'preferred_ph_max',
    'comfort_temp_min_c',
    'comfort_temp_max_c',
    'absolute_temp_min_c',
    'direct_sun_hours_max',
]

_JSON_BLOCK_PATTERN = re.compile(
    r'```(?:json)?\s*(.*?)\s*```',
    flags=re.IGNORECASE | re.DOTALL,
)

PASS_6A_FIELDS = [
    'style_tags',
    'silhouette_tags',
    'suitable_placements',
    'mess_score_hint',
    'fragility_score_hint',
    'stability_score_hint',
    'air_purifying_score',
    'color_tags',
    'texture_tags',
    'leaf_size',
    'flowering_behavior',
    'flowering_season',
    'fragrance_level',
    'fragrance_time',
    'description',
    'price_tier',
    'typical_price_min',
    'typical_price_max',
    'common_in_nurseries',
    'plant_type',
    'life_cycle',
    'growth_habit',
    'hanging_required',
    'climbing_support_required',
    'min_clearance_width_cm',
    'recommended_pot_diameter_cm_min',
    'recommended_pot_diameter_cm_max',
    'wind_tolerance',
    'rain_tolerance',
    'foot_traffic_tolerance',
    'potting_mix_notes',
    'light_notes',
]

PASS_6B_FIELDS = [
    'water_need',
    'light_min',
    'light_max',
    'humidity_pref',
    'dry_air_tolerance',
    'waterlogging_tolerance',
    'drought_tolerance',
    'heat_tolerance',
    'growth_rate',
    'fertilizer_frequency',
    'beginner_friendly',
    'care_difficulty',
    'soil_texture',
    'soil_drainage',
    'salt_tolerance',
    'toxicity_to_kids',
    'irritant_sap',
    'thorns_spines',
    'choking_hazard',
    'allergen_risk',
    'pest_attraction_risk',
    'is_edible',
    'edible_parts',
]

PASS_6B_FIELDS_EFFECTIVE = [field for field in PASS_6B_FIELDS if field not in NEVER_FROM_CLAUDE]

_SINGLE_ENUM_FIELDS: dict[str, list[str]] = {
    'mess_score_hint': SCORE_ENUMS,
    'fragility_score_hint': SCORE_ENUMS,
    'stability_score_hint': STABILITY_ENUMS,
    'air_purifying_score': SCORE_ENUMS,
    'leaf_size': LEAF_SIZE_ENUMS,
    'flowering_behavior': FLOWER_BEHAVIOR_ENUMS,
    'flowering_season': FLOWER_SEASON_ENUMS,
    'fragrance_level': FRAGRANCE_LEVEL_ENUMS,
    'fragrance_time': FRAGRANCE_TIME_ENUMS,
    'price_tier': PRICE_TIER_ENUMS,
    'plant_type': PLANT_TYPE_ENUMS,
    'life_cycle': LIFE_CYCLE_ENUMS,
    'growth_habit': [
        'trailing',
        'upright',
        'spreading',
        'climbing',
        'clumping',
        'rosette',
    ],
    'wind_tolerance': SCORE_ENUMS,
    'rain_tolerance': SCORE_ENUMS,
    'foot_traffic_tolerance': SCORE_ENUMS,
    'water_need': SCORE_ENUMS,
    'light_min': LIGHT_ENUMS,
    'light_max': LIGHT_ENUMS,
    'humidity_pref': SCORE_ENUMS,
    'dry_air_tolerance': SCORE_ENUMS,
    'waterlogging_tolerance': SCORE_ENUMS,
    'drought_tolerance': SCORE_ENUMS,
    'heat_tolerance': SCORE_ENUMS,
    'growth_rate': SCORE_ENUMS,
    'fertilizer_frequency': FERT_ENUMS,
    'care_difficulty': SCORE_ENUMS,
    'soil_texture': SOIL_TEXTURE_ENUMS,
    'soil_drainage': SOIL_DRAINAGE_ENUMS,
    'salt_tolerance': SCORE_ENUMS,
    'toxicity_to_kids': TOXICITY_ENUMS,
    'allergen_risk': SCORE_ENUMS,
    'pest_attraction_risk': SCORE_ENUMS,
}

_LIST_ENUM_FIELD_RULES: dict[str, tuple[list[str], int, int]] = {
    'style_tags': (STYLE_TAGS, 1, 3),
    'silhouette_tags': (SILHOUETTE_TAGS, 1, 2),
    'suitable_placements': (PLACEMENT_TAGS, 1, 4),
    'color_tags': (COLOR_TAGS, 1, 3),
    'texture_tags': (TEXTURE_TAGS, 1, 2),
}

_FREE_TEXT_FIELDS = {'description', 'potting_mix_notes', 'light_notes'}
_NUMERIC_FIELDS = {
    'typical_price_min',
    'typical_price_max',
    'min_clearance_width_cm',
    'recommended_pot_diameter_cm_min',
    'recommended_pot_diameter_cm_max',
}
_INT_BOOLEAN_FIELDS = set(BOOL_FIELDS)
_SCORE_FIELDS = {
    field
    for field, allowed in _SINGLE_ENUM_FIELDS.items()
    if allowed is SCORE_ENUMS
}


def _status(message: str) -> None:
    print(message, flush=True)


def load_existing_json(path: str, default: list[dict[str, Any]] | dict[str, Any]) -> list[dict[str, Any]] | dict[str, Any]:
    if os.path.exists(path):
        try:
            return load_json(path)
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            _status(
                f'WARNING: existing JSON at {path} is invalid '
                f'({exc.__class__.__name__}); starting with default'
            )
            return default
    return default


def _records_by_plant_id(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        record['plant_id']: dict(record)
        for record in records
        if isinstance(record, dict) and record.get('plant_id')
    }


def _ordered_records(
    plants: list[dict[str, Any]],
    records_by_plant_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for plant in plants:
        plant_id = plant.get('plant_id')
        if isinstance(plant_id, str) and plant_id in records_by_plant_id:
            ordered.append(records_by_plant_id[plant_id])
            seen.add(plant_id)
    for plant_id in sorted(records_by_plant_id):
        if plant_id not in seen:
            ordered.append(records_by_plant_id[plant_id])
    return ordered


def _build_lookup(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        row['plant_id']: row
        for row in records
        if isinstance(row, dict) and row.get('plant_id')
    }


def _safe_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(int(value))
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _clean_string(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r'\s+', ' ', value).strip()
    if not cleaned:
        return None
    return cleaned


def _normalize_bool_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        if value in (0, 1):
            return value
        return None
    if isinstance(value, float):
        if value in (0.0, 1.0):
            return int(value)
        return None
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in {'1', 'true', 'yes', 'y'}:
            return 1
        if cleaned in {'0', 'false', 'no', 'n'}:
            return 0
    return None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        cleaned = _clean_string(item)
        if cleaned is None:
            continue
        if cleaned not in out:
            out.append(cleaned)
    return out


def _normalize_list_enum(
    value: Any,
    allowed: list[str],
    min_size: int,
    max_size: int,
) -> list[str]:
    values = _normalize_string_list(value)
    filtered: list[str] = []
    for item in values:
        canonical = _canonicalize_enum(item, allowed)
        if canonical is None:
            continue
        if canonical not in filtered:
            filtered.append(canonical)
    if max_size > 0:
        filtered = filtered[:max_size]
    if len(filtered) < min_size:
        return []
    return filtered


def _canonicalize_enum(value: Any, allowed: list[str]) -> str | None:
    cleaned = _clean_string(value)
    if cleaned is None:
        return None
    for item in allowed:
        if cleaned.lower() == item.lower():
            return item
    return None


def _normalize_score_value(value: Any) -> str | None:
    cleaned = _clean_string(value)
    if cleaned is None:
        return None
    normalized = cleaned.lower()
    if normalized in {'low', 'slow', 'minimum', 'easy'}:
        return 'Low'
    if normalized in {'medium', 'moderate', 'average'}:
        return 'Medium'
    if normalized in {'high', 'hard', 'difficult', 'maximum', 'fast', 'frequent'}:
        return 'High'
    return _canonicalize_enum(cleaned, SCORE_ENUMS)


def _normalize_light_value(value: Any) -> str | None:
    cleaned = _clean_string(value)
    if cleaned is None:
        return None
    normalized = cleaned.lower()
    if 'deep shade' in normalized:
        return 'Deep Shade'
    if any(token in normalized for token in ('low light', 'shade')):
        return 'Low Light'
    if any(token in normalized for token in ('indirect', 'part shade', 'filtered', 'medium')):
        return 'Medium Light'
    if any(token in normalized for token in ('high', 'bright')):
        return 'High'
    if any(token in normalized for token in ('direct', 'full sun')):
        return 'Direct Sunlight'
    return _canonicalize_enum(cleaned, LIGHT_ENUMS)


def _normalize_toxicity_value(value: Any) -> str | None:
    if isinstance(value, bool):
        return 'Yes' if value else 'No'
    if isinstance(value, int):
        if value == 1:
            return 'Yes'
        if value == 0:
            return 'No'
    cleaned = _clean_string(value)
    if cleaned is None:
        return None
    normalized = cleaned.lower()
    if normalized in {'yes', 'toxic', 'unsafe', 'harmful'}:
        return 'Yes'
    if normalized in {'no', 'safe', 'non-toxic', 'nontoxic'}:
        return 'No'
    if normalized in {'unknown', 'uncertain'}:
        return 'Unknown'
    return _canonicalize_enum(cleaned, TOXICITY_ENUMS)


def _normalize_soil_drainage_value(value: Any) -> str | None:
    cleaned = _clean_string(value)
    if cleaned is None:
        return None
    normalized = cleaned.lower()
    if 'poor' in normalized:
        return 'poor'
    if 'moderate' in normalized:
        return 'moderate'
    if 'excellent' in normalized:
        return 'excellent'
    if any(token in normalized for token in ('good', 'well-draining', 'well draining', 'draining')):
        return 'good'
    return _canonicalize_enum(cleaned, SOIL_DRAINAGE_ENUMS)


def _normalize_description(value: Any) -> str | None:
    text = _clean_string(value)
    if text is None:
        return None
    chunks = [
        chunk.strip()
        for chunk in re.split(r'(?<=[.!?])\s+', text)
        if chunk.strip()
    ]
    if len(chunks) < 2:
        return None
    two = chunks[:2]
    normalized = ' '.join(two)
    if normalized and normalized[-1] not in '.!?':
        normalized += '.'
    return normalized


def _normalize_field_value(field: str, value: Any) -> Any:
    if field in NEVER_FROM_CLAUDE:
        return None

    if field in _INT_BOOLEAN_FIELDS:
        return _normalize_bool_int(value)

    if field in _SINGLE_ENUM_FIELDS:
        if field in _SCORE_FIELDS:
            return _normalize_score_value(value)
        if field in {'light_min', 'light_max'}:
            return _normalize_light_value(value)
        if field == 'toxicity_to_kids':
            return _normalize_toxicity_value(value)
        if field == 'soil_drainage':
            return _normalize_soil_drainage_value(value)
        cleaned = _clean_string(value)
        if cleaned is None:
            return None
        return _canonicalize_enum(cleaned, _SINGLE_ENUM_FIELDS[field])

    if field in _LIST_ENUM_FIELD_RULES:
        allowed, min_size, max_size = _LIST_ENUM_FIELD_RULES[field]
        return _normalize_list_enum(value, allowed, min_size, max_size)

    if field == 'edible_parts':
        return _normalize_string_list(value)

    if field == 'description':
        return _normalize_description(value)

    if field in _FREE_TEXT_FIELDS:
        return _clean_string(value)

    if field in _NUMERIC_FIELDS:
        return _safe_float(value)

    return value


def _extract_text_from_claude_response(response: Any) -> str:
    content = getattr(response, 'content', None)
    if not isinstance(content, list):
        return ''

    parts: list[str] = []
    for block in content:
        text = getattr(block, 'text', None)
        if isinstance(text, str):
            parts.append(text)
            continue
        if isinstance(block, dict) and isinstance(block.get('text'), str):
            parts.append(block['text'])
    return '\n'.join(parts).strip()


def parse_json_list_from_text(text: str) -> list[dict[str, Any]]:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError('Claude response text is empty')

    def _parse(candidate: str) -> list[dict[str, Any]] | None:
        try:
            parsed = json.loads(candidate)
        except ValueError:
            return None
        if isinstance(parsed, list):
            return [row for row in parsed if isinstance(row, dict)]
        if isinstance(parsed, dict):
            return [parsed]
        return None

    direct = _parse(cleaned)
    if direct is not None:
        return direct

    fenced_match = _JSON_BLOCK_PATTERN.search(cleaned)
    if fenced_match:
        fenced = _parse(fenced_match.group(1).strip())
        if fenced is not None:
            return fenced

    start = cleaned.find('[')
    end = cleaned.rfind(']')
    if start != -1 and end != -1 and end > start:
        extracted = _parse(cleaned[start:end + 1])
        if extracted is not None:
            return extracted

    start_obj = cleaned.find('{')
    end_obj = cleaned.rfind('}')
    if start_obj != -1 and end_obj != -1 and end_obj > start_obj:
        extracted_obj = _parse(cleaned[start_obj:end_obj + 1])
        if extracted_obj is not None:
            return extracted_obj

    raise ValueError('Unable to parse JSON array from Claude response')


def call_claude_json_array(
    client: Any,
    model: str,
    prompt: str,
    max_tokens: int,
) -> list[dict[str, Any]]:
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=0,
        messages=[{'role': 'user', 'content': prompt}],
    )
    stop_reason = getattr(response, 'stop_reason', None)
    if stop_reason == 'max_tokens':
        raise ValueError(
            'Claude response likely truncated at max_tokens; '
            'increase token budget or reduce batch size'
        )
    text = _extract_text_from_claude_response(response)
    return parse_json_list_from_text(text)


def _load_prompt(path: str) -> str:
    with open(path, 'r', encoding='utf-8') as file:
        return file.read()


def _load_prompts(prompts_dir: str) -> dict[str, str]:
    mapping = {
        '6a': os.path.join(prompts_dir, PROMPT_6A),
        '6b_common': os.path.join(prompts_dir, PROMPT_6B_COMMON),
        '6b_regional': os.path.join(prompts_dir, PROMPT_6B_REGIONAL),
        '6c': os.path.join(prompts_dir, PROMPT_6C),
    }
    prompts: dict[str, str] = {}
    for key, path in mapping.items():
        if not os.path.exists(path):
            raise FileNotFoundError(f'Prompt template missing: {path}')
        prompts[key] = _load_prompt(path)
    return prompts


def _ensure_prompt_contracts(prompts: dict[str, str]) -> None:
    for key in ('6a', '6b_common', '6b_regional'):
        text = prompts[key]
        if REQUIRED_NULL_PREFERENCE_LINE not in text:
            raise ValueError(
                f'Prompt {key} missing required null-preference line: '
                f'"{REQUIRED_NULL_PREFERENCE_LINE}"'
            )

    combined = prompts['6b_common'] + '\n' + prompts['6b_regional']
    for field in FORBIDDEN_6B_FIELDS:
        if field not in combined:
            raise ValueError(f'Prompt contract violated: 6b prompt must mention forbidden field "{field}"')


def _validate_plant_list_schema(plants: list[Any], input_path: str) -> None:
    missing_plant_id_indices: list[int] = []
    for idx, row in enumerate(plants):
        if not isinstance(row, dict):
            raise ValueError(
                f'Plant list row at index {idx} is not an object in {input_path}'
            )
        plant_id = row.get('plant_id')
        if not isinstance(plant_id, str) or not plant_id.strip():
            missing_plant_id_indices.append(idx)

    if missing_plant_id_indices:
        sample = ', '.join(str(i) for i in missing_plant_id_indices[:5])
        raise ValueError(
            'Plant list input is missing required "plant_id" values '
            f'for {len(missing_plant_id_indices)} row(s) '
            f'(sample indices: {sample}). '
            f'Use {_PROJECT_ROOT}/plant_list/plant_list.json '
            'or run curation first.'
        )


def _render_prompt(template: str, **kwargs: Any) -> str:
    rendered = template
    for key, value in kwargs.items():
        rendered = rendered.replace('{' + key + '}', str(value))
    return rendered


def _default_record(plant: dict[str, Any], scientific_name: str) -> dict[str, Any]:
    return {
        'plant_id': plant['plant_id'],
        'scientific_name': scientific_name,
        'style_tags': [],
        'silhouette_tags': [],
        'suitable_placements': [],
        'mess_score_hint': None,
        'fragility_score_hint': None,
        'stability_score_hint': None,
        'air_purifying_score': None,
        'color_tags': [],
        'texture_tags': [],
        'leaf_size': None,
        'flowering_behavior': None,
        'flowering_season': None,
        'fragrance_level': None,
        'fragrance_time': None,
        'description': None,
        'price_tier': None,
        'typical_price_min': None,
        'typical_price_max': None,
        'common_in_nurseries': None,
        'plant_type': None,
        'life_cycle': None,
        'growth_habit': None,
        'hanging_required': None,
        'climbing_support_required': None,
        'min_clearance_width_cm': None,
        'recommended_pot_diameter_cm_min': None,
        'recommended_pot_diameter_cm_max': None,
        'wind_tolerance': None,
        'rain_tolerance': None,
        'foot_traffic_tolerance': None,
        'potting_mix_notes': None,
        'light_notes': None,
        'water_need': None,
        'light_min': None,
        'light_max': None,
        'humidity_pref': None,
        'dry_air_tolerance': None,
        'waterlogging_tolerance': None,
        'drought_tolerance': None,
        'heat_tolerance': None,
        'growth_rate': None,
        'fertilizer_frequency': None,
        'beginner_friendly': None,
        'care_difficulty': None,
        'soil_texture': None,
        'soil_drainage': None,
        'salt_tolerance': None,
        'toxicity_to_kids': None,
        'irritant_sap': None,
        'thorns_spines': None,
        'choking_hazard': None,
        'allergen_risk': None,
        'pest_attraction_risk': None,
        'is_edible': None,
        'edible_parts': None,
        '_pass_6a_model': None,
        '_pass_6b_model': None,
        '_6c_issues': [],
        '_sources': {},
    }


def _build_context_record(
    plant: dict[str, Any],
    taxonomy_row: dict[str, Any],
    care_row: dict[str, Any],
    record: dict[str, Any],
) -> dict[str, Any]:
    accepted_name = taxonomy_row.get('accepted_scientific_name')
    scientific_name = (
        accepted_name.strip()
        if isinstance(accepted_name, str) and accepted_name.strip()
        else str(plant.get('scientific_name') or '').strip()
    )
    return {
        'plant_id': plant.get('plant_id'),
        'scientific_name': scientific_name,
        'common_name': plant.get('common_name'),
        'region': plant.get('region'),
        'native_distribution': (
            taxonomy_row.get('native_distribution')
            if isinstance(taxonomy_row.get('native_distribution'), list)
            else []
        ),
        'known_care_fields': {
            'water_need': record.get('water_need') or care_row.get('water_need'),
            'light_min': record.get('light_min') or care_row.get('light_min'),
            'light_max': record.get('light_max') or care_row.get('light_max'),
            'humidity_pref': record.get('humidity_pref') or care_row.get('humidity_pref'),
            'care_difficulty': record.get('care_difficulty') or care_row.get('care_difficulty'),
        },
    }


def _apply_row_fields(
    record: dict[str, Any],
    row: dict[str, Any],
    fields: list[str],
    source: str,
    only_if_empty: bool,
    plant_id: str,
) -> int:
    changed = 0
    for field in fields:
        if field not in row:
            continue
        if field in NEVER_FROM_CLAUDE:
            log_error(COMPONENT_NAME, plant_id, f'Field ignored by policy: {field}')
            continue
        if only_if_empty and record.get(field) is not None:
            continue

        normalized = _normalize_field_value(field, row.get(field))
        if normalized is None and row.get(field) is not None:
            log_error(COMPONENT_NAME, plant_id, f'Invalid value rejected for {field}: {row.get(field)!r}')
            continue
        record[field] = normalized
        if normalized is not None:
            record['_sources'][field] = source
        changed += 1

    return changed


def _rows_by_identity(rows: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_plant: dict[str, dict[str, Any]] = {}
    by_name: dict[str, dict[str, Any]] = {}
    for row in rows:
        plant_id = row.get('plant_id')
        if isinstance(plant_id, str) and plant_id.strip():
            by_plant[plant_id.strip()] = row
        scientific_name = row.get('scientific_name')
        if isinstance(scientific_name, str) and scientific_name.strip():
            by_name[scientific_name.strip().lower()] = row
    return by_plant, by_name


def _merge_validation_entries(
    existing: list[dict[str, Any]],
    new_entries: list[dict[str, Any]],
    target_ids: set[str],
) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    replaceable_flags = {'6c_inconsistency', 'toxicity_to_kids_manual_review'}
    for row in existing:
        plant_id = row.get('plant_id')
        flag_type = row.get('flag_type')
        if (
            isinstance(plant_id, str)
            and plant_id in target_ids
            and isinstance(flag_type, str)
            and flag_type in replaceable_flags
        ):
            continue
        kept.append(row)
    kept.extend(new_entries)
    return kept


def _resolve_care_path(path: str) -> str:
    if os.path.exists(path):
        return path
    fallback = os.path.join(_PROJECT_ROOT, 'care_data.json')
    if path == DEFAULT_CARE_PATH and os.path.exists(fallback):
        _status(
            'WARNING: default care input care/care_data.json not found. '
            f'Using fallback: {fallback}'
        )
        return fallback
    return path


class FloraMindEnricher:
    """Programmatic FloraMind enricher for pipeline stitching and CLI execution."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        care_input: str = DEFAULT_CARE_PATH,
        output_path: str = DEFAULT_OUTPUT_PATH,
        validation_output_path: str = DEFAULT_VALIDATION_OUTPUT_PATH,
        prompts_dir: str = DEFAULT_PROMPTS_DIR,
        only_missing: bool = False,
        plant_id: str | None = None,
        verify_only: bool = False,
        skip_6c: bool = False,
        haiku_model: str = DEFAULT_HAIKU_MODEL,
        sonnet_model: str = DEFAULT_SONNET_MODEL,
        batch_size_6a: int = DEFAULT_BATCH_SIZE_6A,
        batch_size_6b_global: int = DEFAULT_BATCH_SIZE_6B_GLOBAL,
        request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
        anthropic_api_key: str | None = None,
    ) -> None:
        self.plant_list_input = plant_list_input
        self.taxonomy_input = taxonomy_input
        self.care_input = _resolve_care_path(care_input)
        self.output_path = output_path
        self.validation_output_path = validation_output_path
        self.prompts_dir = prompts_dir
        self.only_missing = only_missing
        self.plant_id = plant_id
        self.verify_only = verify_only
        self.skip_6c = skip_6c
        self.haiku_model = haiku_model
        self.sonnet_model = sonnet_model
        self.batch_size_6a = max(1, batch_size_6a)
        self.batch_size_6b_global = max(1, batch_size_6b_global)
        self.batch_size_6c = DEFAULT_BATCH_SIZE_6C
        self.request_delay_seconds = max(0, request_delay_seconds)
        self.anthropic_api_key = anthropic_api_key

    def _build_anthropic_client(self) -> Any | None:
        load_dotenv()
        api_key = self.anthropic_api_key or os.getenv('ANTHROPIC_API_KEY')
        if not api_key:
            _status(
                'WARNING: ANTHROPIC_API_KEY not found. '
                'Claude passes will be skipped (records remain API/default driven).'
            )
            return None
        try:
            import anthropic  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                'anthropic package is required; install requirements or use project .venv'
            ) from exc
        try:
            return anthropic.Anthropic(api_key=api_key)
        except Exception as exc:  # pragma: no cover
            _status(
                'WARNING: Anthropic client initialization failed. '
                f'Claude passes will be skipped ({exc.__class__.__name__}: {exc})'
            )
            log_error(
                COMPONENT_NAME,
                'system',
                f'Anthropic client init failed: {exc.__class__.__name__}: {exc}',
            )
            return None

    def _call_with_delay(self, fn, *args, **kwargs):
        result = fn(*args, **kwargs)
        if self.request_delay_seconds > 0:
            time.sleep(self.request_delay_seconds)
        return result

    def execute(self) -> list[dict[str, Any]]:
        plants = load_json(self.plant_list_input)
        if not isinstance(plants, list):
            raise ValueError(f'Plant list input must be a list: {self.plant_list_input}')
        _validate_plant_list_schema(plants, self.plant_list_input)

        taxonomy_rows = load_json(self.taxonomy_input)
        if not isinstance(taxonomy_rows, list):
            raise ValueError(f'Taxonomy input must be a list: {self.taxonomy_input}')

        care_rows = load_existing_json(self.care_input, [])
        if not isinstance(care_rows, list):
            raise ValueError(f'Care input must be a list: {self.care_input}')

        prompts = _load_prompts(self.prompts_dir)
        _ensure_prompt_contracts(prompts)

        mode = 'VERIFY ONLY' if self.verify_only else 'RUN'
        _status(f'Starting FloraMind enrichment {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Care input: {self.care_input}')
        _status(f'Output path: {self.output_path}')
        _status(f'Validation output path: {self.validation_output_path}')
        _status(f'Prompts dir: {self.prompts_dir}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'plant_id={self.plant_id}, '
            f'verify_only={self.verify_only}, '
            f'skip_6c={self.skip_6c}, '
            f'haiku_model={self.haiku_model}, '
            f'sonnet_model={self.sonnet_model}, '
            f'batch_size_6a={self.batch_size_6a}, '
            f'batch_size_6b_global={self.batch_size_6b_global}, '
            f'request_delay_seconds={self.request_delay_seconds}'
        )

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        existing_records = load_existing_json(self.output_path, [])
        records_by_plant_id = _records_by_plant_id(
            existing_records if isinstance(existing_records, list) else []
        )
        existing_validation = load_existing_json(self.validation_output_path, [])
        if not isinstance(existing_validation, list):
            existing_validation = []

        taxonomy_lookup = _build_lookup(taxonomy_rows)
        care_lookup = _build_lookup(care_rows)
        _status(
            f"Loaded {len(plants)} plants, {len(taxonomy_lookup)} taxonomy rows, "
            f"{len(care_lookup)} care rows, {len(records_by_plant_id)} existing Floramind rows"
        )

        selected_plants = plants
        if self.plant_id is not None:
            selected_plants = [plant for plant in plants if plant.get('plant_id') == self.plant_id]
            _status(f'Plant filter: {self.plant_id}')
            if not selected_plants:
                _status(f'No plant found with plant_id={self.plant_id}')

        completed = load_checkpoint(COMPONENT_NAME) if not self.verify_only else set()
        queued: list[dict[str, Any]] = []
        skipped = 0
        for plant in selected_plants:
            plant_identifier = plant.get('plant_id')
            if not self.verify_only and plant_identifier in completed:
                has_existing_row = (
                    isinstance(plant_identifier, str) and plant_identifier in records_by_plant_id
                )
                if has_existing_row:
                    skipped += 1
                    _status(f'SKIP: {plant_identifier} already in checkpoint')
                    continue
                _status(
                    f'REPROCESS: {plant_identifier} in checkpoint but missing FloraMind row; re-queueing'
                )
            queued.append(plant)
        _status(f'Queued {len(queued)} plants; skipped {skipped} from checkpoint')

        # Ensure all selected plants have a working record object.
        for plant in selected_plants:
            plant_id = plant.get('plant_id')
            if not isinstance(plant_id, str) or not plant_id:
                continue
            taxonomy_row = taxonomy_lookup.get(plant_id, {})
            care_row = care_lookup.get(plant_id, {})
            accepted = taxonomy_row.get('accepted_scientific_name')
            scientific_name = (
                accepted.strip()
                if isinstance(accepted, str) and accepted.strip()
                else str(plant.get('scientific_name') or '').strip()
            )
            base = _default_record(plant, scientific_name)
            existing = records_by_plant_id.get(plant_id)
            if isinstance(existing, dict):
                base.update(existing)
            if base.get('scientific_name') is None:
                base['scientific_name'] = scientific_name
            if not isinstance(base.get('_sources'), dict):
                base['_sources'] = {}
            if not isinstance(base.get('_6c_issues'), list):
                base['_6c_issues'] = []

            # Overlay care values for pass 6b fields when empty.
            for field in PASS_6B_FIELDS_EFFECTIVE:
                if base.get(field) is None and care_row.get(field) is not None:
                    base[field] = care_row.get(field)

            care_sources = care_row.get('_sources')
            if isinstance(care_sources, dict):
                for field, source in care_sources.items():
                    if (
                        isinstance(field, str)
                        and field in PASS_6B_FIELDS_EFFECTIVE
                        and base.get(field) is not None
                        and field not in base['_sources']
                    ):
                        base['_sources'][field] = source

            records_by_plant_id[plant_id] = base

        if not queued:
            ordered = _ordered_records(plants, records_by_plant_id)
            if self.verify_only:
                _status('Verify-only mode: no files were written')
                return ordered
            _status(f'Writing output: {self.output_path}')
            save_json(self.output_path, ordered)
            _status(f'Writing validation report: {self.validation_output_path}')
            save_json(self.validation_output_path, existing_validation)
            _status('FloraMind enrichment complete')
            return ordered

        client = self._build_anthropic_client()
        claude_enabled = client is not None
        queued_ids = [str(plant['plant_id']) for plant in queued if plant.get('plant_id')]
        validation_entries: list[dict[str, Any]] = []
        execution_error: Exception | None = None

        processed_6a = 0
        processed_6b = 0
        processed_6c = 0

        try:
            # Pass 6a
            _status('PASS 6a: Category 1 inferred fields')
            if not claude_enabled:
                _status('PASS 6a: skipped because Claude client unavailable')
            else:
                contexts_6a = []
                for plant in queued:
                    plant_id = plant['plant_id']
                    record = records_by_plant_id[plant_id]
                    taxonomy_row = taxonomy_lookup.get(plant_id, {})
                    care_row = care_lookup.get(plant_id, {})
                    contexts_6a.append(
                        _build_context_record(
                            plant=plant,
                            taxonomy_row=taxonomy_row,
                            care_row=care_row,
                            record=record,
                        )
                    )
                for start in range(0, len(contexts_6a), self.batch_size_6a):
                    batch = contexts_6a[start:start + self.batch_size_6a]
                    _status(
                        f'PASS 6a: batch {start // self.batch_size_6a + 1} '
                        f'size={len(batch)} model={self.haiku_model}'
                    )
                    plants_json = json.dumps(batch, ensure_ascii=False, indent=2)
                    prompt = _render_prompt(prompts['6a'], plants_json=plants_json)
                    try:
                        rows = self._call_with_delay(
                            call_claude_json_array,
                            client,
                            self.haiku_model,
                            prompt,
                            DEFAULT_MAX_TOKENS_6A,
                        )
                    except Exception as exc:
                        _status('PASS 6a batch failed; keeping existing/default values')
                        for context in batch:
                            log_error(COMPONENT_NAME, context['plant_id'], f'Pass 6a failed: {exc}')
                        continue
                    by_plant, by_name = _rows_by_identity(rows)
                    for context in batch:
                        plant_id = context['plant_id']
                        record = records_by_plant_id[plant_id]
                        row = by_plant.get(plant_id) or by_name.get(
                            str(context.get('scientific_name') or '').lower()
                        )
                        if row is None:
                            log_error(COMPONENT_NAME, plant_id, 'Pass 6a: no row returned for plant')
                            record['_pass_6a_model'] = self.haiku_model
                            continue
                        _apply_row_fields(
                            record=record,
                            row=row,
                            fields=PASS_6A_FIELDS,
                            source=SOURCE_CLAUDE,
                            only_if_empty=False,
                            plant_id=plant_id,
                        )
                        record['_pass_6a_model'] = self.haiku_model
                        processed_6a += 1

            # Pass 6b
            _status('PASS 6b: factual gaps only')
            global_contexts: list[dict[str, Any]] = []
            regional_contexts: list[dict[str, Any]] = []
            for plant in queued:
                plant_id = plant['plant_id']
                record = records_by_plant_id[plant_id]
                missing_fields = [
                    field
                    for field in PASS_6B_FIELDS_EFFECTIVE
                    if record.get(field) is None
                ]
                if not missing_fields:
                    continue
                context = {
                    'plant_id': plant_id,
                    'scientific_name': record.get('scientific_name'),
                    'common_name': plant.get('common_name'),
                    'region': plant.get('region'),
                    'native_distribution': (
                        taxonomy_lookup.get(plant_id, {}).get('native_distribution')
                        if isinstance(taxonomy_lookup.get(plant_id, {}).get('native_distribution'), list)
                        else []
                    ),
                    'fields_to_fill': missing_fields,
                    'existing_values': {
                        field: record.get(field)
                        for field in PASS_6B_FIELDS_EFFECTIVE
                        if record.get(field) is not None
                    },
                }
                if str(plant.get('region') or '').lower() == 'global':
                    global_contexts.append(context)
                else:
                    regional_contexts.append(context)

            if not claude_enabled:
                _status('PASS 6b: skipped because Claude client unavailable')
            else:
                for start in range(0, len(global_contexts), self.batch_size_6b_global):
                    batch = global_contexts[start:start + self.batch_size_6b_global]
                    _status(
                        f'PASS 6b global: batch {start // self.batch_size_6b_global + 1} '
                        f'size={len(batch)} model={self.haiku_model}'
                    )
                    plants_json = json.dumps(batch, ensure_ascii=False, indent=2)
                    prompt = _render_prompt(prompts['6b_common'], plants_json=plants_json)
                    try:
                        rows = self._call_with_delay(
                            call_claude_json_array,
                            client,
                            self.haiku_model,
                            prompt,
                            DEFAULT_MAX_TOKENS_6B,
                        )
                    except Exception as exc:
                        _status('PASS 6b global batch failed; leaving missing fields as null/default')
                        for ctx in batch:
                            log_error(COMPONENT_NAME, ctx['plant_id'], f'Pass 6b global failed: {exc}')
                        continue

                    by_plant, by_name = _rows_by_identity(rows)
                    for ctx in batch:
                        plant_id = ctx['plant_id']
                        record = records_by_plant_id[plant_id]
                        row = by_plant.get(plant_id) or by_name.get(
                            str(ctx.get('scientific_name') or '').lower()
                        )
                        if row is None:
                            log_error(COMPONENT_NAME, plant_id, 'Pass 6b global: no row returned')
                            record['_pass_6b_model'] = self.haiku_model
                            continue
                        _apply_row_fields(
                            record=record,
                            row=row,
                            fields=ctx['fields_to_fill'],
                            source=SOURCE_CLAUDE,
                            only_if_empty=True,
                            plant_id=plant_id,
                        )
                        record['_pass_6b_model'] = self.haiku_model
                        processed_6b += 1

                for ctx in regional_contexts:
                    plant_id = ctx['plant_id']
                    record = records_by_plant_id[plant_id]
                    _status(f'PASS 6b regional: processing {plant_id} model={self.sonnet_model}')
                    prompt = _render_prompt(
                        prompts['6b_regional'],
                        plant_json=json.dumps(ctx, ensure_ascii=False, indent=2),
                        target_fields_json=json.dumps(ctx['fields_to_fill'], ensure_ascii=False, indent=2),
                    )
                    try:
                        rows = self._call_with_delay(
                            call_claude_json_array,
                            client,
                            self.sonnet_model,
                            prompt,
                            DEFAULT_MAX_TOKENS_6B,
                        )
                    except Exception as exc:
                        log_error(COMPONENT_NAME, plant_id, f'Pass 6b regional failed: {exc}')
                        continue
                    row = rows[0] if rows else None
                    if not isinstance(row, dict):
                        log_error(COMPONENT_NAME, plant_id, 'Pass 6b regional: empty/invalid row')
                        record['_pass_6b_model'] = self.sonnet_model
                        continue
                    _apply_row_fields(
                        record=record,
                        row=row,
                        fields=ctx['fields_to_fill'],
                        source=SOURCE_CLAUDE,
                        only_if_empty=True,
                        plant_id=plant_id,
                    )
                    record['_pass_6b_model'] = self.sonnet_model
                    processed_6b += 1

            # Enforce toxicity_to_kids conservative default.
            for plant_id in queued_ids:
                record = records_by_plant_id[plant_id]
                if record.get('toxicity_to_kids') is None:
                    record['toxicity_to_kids'] = 'Yes'
                    record['_sources']['toxicity_to_kids'] = SOURCE_RULE_DEFAULT

            # Pass 6c
            _status('PASS 6c: self-validation')
            if self.skip_6c:
                _status('PASS 6c skipped by flag')
                for plant_id in queued_ids:
                    records_by_plant_id[plant_id]['_6c_issues'] = []
            elif not claude_enabled:
                _status('PASS 6c skipped because Claude client unavailable')
                for plant_id in queued_ids:
                    records_by_plant_id[plant_id]['_6c_issues'] = []
            else:
                review_contexts = [
                    records_by_plant_id[plant_id]
                    for plant_id in queued_ids
                ]
                by_plant_issues: dict[str, list[str]] = {}
                for start in range(0, len(review_contexts), self.batch_size_6c):
                    batch = review_contexts[start:start + self.batch_size_6c]
                    _status(
                        f'PASS 6c: batch {start // self.batch_size_6c + 1} '
                        f'size={len(batch)} model={self.haiku_model}'
                    )
                    prompt = _render_prompt(
                        prompts['6c'],
                        plants_json=json.dumps(batch, ensure_ascii=False, indent=2),
                    )
                    try:
                        rows = self._call_with_delay(
                            call_claude_json_array,
                            client,
                            self.haiku_model,
                            prompt,
                            DEFAULT_MAX_TOKENS_6C,
                        )
                    except Exception as exc:
                        for item in batch:
                            log_error(COMPONENT_NAME, item['plant_id'], f'Pass 6c failed: {exc}')
                        continue

                    for row in rows:
                        plant_id = row.get('plant_id')
                        if not isinstance(plant_id, str):
                            continue
                        issues = _normalize_string_list(row.get('issues'))
                        by_plant_issues[plant_id] = issues

                for plant_id in queued_ids:
                    issues = by_plant_issues.get(plant_id, [])
                    records_by_plant_id[plant_id]['_6c_issues'] = issues
                    if issues:
                        validation_entries.append(
                            {
                                'plant_id': plant_id,
                                'flag_type': '6c_inconsistency',
                                'issues': issues,
                            }
                        )
                    processed_6c += 1

            # Manual review flags for toxicity_to_kids=No
            for plant_id in queued_ids:
                record = records_by_plant_id[plant_id]
                if record.get('toxicity_to_kids') == 'No':
                    validation_entries.append(
                        {
                            'plant_id': plant_id,
                            'flag_type': 'toxicity_to_kids_manual_review',
                            'issues': ['toxicity_to_kids is "No"; review before DB load'],
                        }
                    )

            if not self.verify_only:
                for plant_id in queued_ids:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'CHECKPOINT: marked {plant_id} as completed')
        except Exception as exc:
            execution_error = exc
            _status('FloraMind run interrupted; writing partial output before re-raising error')

        # Final record normalization before write/return.
        for plant_id in queued_ids:
            record = records_by_plant_id[plant_id]
            if record.get('edible_parts') is None:
                record['edible_parts'] = []
            if not isinstance(record.get('_6c_issues'), list):
                record['_6c_issues'] = []
            for bool_field in _INT_BOOLEAN_FIELDS:
                if bool_field in record and record.get(bool_field) is not None:
                    normalized = _normalize_bool_int(record.get(bool_field))
                    record[bool_field] = normalized if normalized is not None else record.get(bool_field)

        merged_validation = _merge_validation_entries(
            existing=existing_validation,
            new_entries=validation_entries,
            target_ids=set(queued_ids),
        )
        ordered_records = _ordered_records(plants, records_by_plant_id)

        _status(
            f'FLORAMIND {mode}: processed_6a={processed_6a}, '
            f'processed_6b={processed_6b}, processed_6c={processed_6c}, '
            f'skipped={skipped}, flagged={len(validation_entries)}'
        )

        if self.verify_only:
            _status('Verify-only mode: no files were written')
            if execution_error is not None:
                raise execution_error
            return ordered_records

        _status(f'Writing FloraMind output: {self.output_path}')
        save_json(self.output_path, ordered_records)
        _status(f'Writing validation report: {self.validation_output_path}')
        save_json(self.validation_output_path, merged_validation)
        _status('FloraMind enrichment complete')
        if execution_error is not None:
            raise execution_error
        return ordered_records


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    care_input: str = DEFAULT_CARE_PATH,
    output_path: str = DEFAULT_OUTPUT_PATH,
    validation_output_path: str = DEFAULT_VALIDATION_OUTPUT_PATH,
    prompts_dir: str = DEFAULT_PROMPTS_DIR,
    only_missing: bool = False,
    plant_id: str | None = None,
    verify_only: bool = False,
    skip_6c: bool = False,
    haiku_model: str = DEFAULT_HAIKU_MODEL,
    sonnet_model: str = DEFAULT_SONNET_MODEL,
    batch_size_6a: int = DEFAULT_BATCH_SIZE_6A,
    batch_size_6b_global: int = DEFAULT_BATCH_SIZE_6B_GLOBAL,
    request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
    anthropic_api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Programmatic entry-point for FloraMind enrichment."""
    enricher = FloraMindEnricher(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        care_input=care_input,
        output_path=output_path,
        validation_output_path=validation_output_path,
        prompts_dir=prompts_dir,
        only_missing=only_missing,
        plant_id=plant_id,
        verify_only=verify_only,
        skip_6c=skip_6c,
        haiku_model=haiku_model,
        sonnet_model=sonnet_model,
        batch_size_6a=batch_size_6a,
        batch_size_6b_global=batch_size_6b_global,
        request_delay_seconds=request_delay_seconds,
        anthropic_api_key=anthropic_api_key,
    )
    return enricher.execute()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--plant-list-input',
        default=DEFAULT_PLANT_LIST_PATH,
        help='Path to plant_list JSON',
    )
    parser.add_argument(
        '--taxonomy-input',
        default=DEFAULT_TAXONOMY_PATH,
        help='Path to taxonomy JSON',
    )
    parser.add_argument(
        '--care-input',
        default=DEFAULT_CARE_PATH,
        help='Path to care_data JSON',
    )
    parser.add_argument(
        '--output',
        default=DEFAULT_OUTPUT_PATH,
        help='Path for floramind_fields output JSON',
    )
    parser.add_argument(
        '--validation-output',
        default=DEFAULT_VALIDATION_OUTPUT_PATH,
        help='Path for validation_report JSON',
    )
    parser.add_argument(
        '--prompts-dir',
        default=DEFAULT_PROMPTS_DIR,
        help='Directory containing pass_6a/6b/6c prompt templates',
    )
    parser.add_argument(
        '--only-missing',
        action='store_true',
        help='Resume mode alias; currently all runs skip completed checkpoint IDs',
    )
    parser.add_argument(
        '--plant-id',
        help='Limit processing to a single plant_id',
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='Run full enrichment flow without writing output/checkpoint files',
    )
    parser.add_argument(
        '--skip-6c',
        action='store_true',
        help='Skip pass 6c self-validation',
    )
    parser.add_argument(
        '--haiku-model',
        default=DEFAULT_HAIKU_MODEL,
        help='Anthropic model id for pass 6a and global pass 6b',
    )
    parser.add_argument(
        '--sonnet-model',
        default=DEFAULT_SONNET_MODEL,
        help='Anthropic model id for regional pass 6b',
    )
    parser.add_argument(
        '--batch-size-6a',
        type=int,
        default=DEFAULT_BATCH_SIZE_6A,
        help='Plants per Claude request in pass 6a',
    )
    parser.add_argument(
        '--batch-size-6b-global',
        type=int,
        default=DEFAULT_BATCH_SIZE_6B_GLOBAL,
        help='Plants per Claude request in global pass 6b',
    )
    parser.add_argument(
        '--request-delay-seconds',
        type=int,
        default=DEFAULT_REQUEST_DELAY_SECONDS,
        help='Delay between Claude requests',
    )
    args = parser.parse_args()

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        care_input=args.care_input,
        output_path=args.output,
        validation_output_path=args.validation_output,
        prompts_dir=args.prompts_dir,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        verify_only=args.verify_only,
        skip_6c=args.skip_6c,
        haiku_model=args.haiku_model,
        sonnet_model=args.sonnet_model,
        batch_size_6a=max(1, args.batch_size_6a),
        batch_size_6b_global=max(1, args.batch_size_6b_global),
        request_delay_seconds=max(0, args.request_delay_seconds),
    )


if __name__ == '__main__':
    main()
