"""Merge all component outputs into final plants + aliases + validation report."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Any

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (  # noqa: E402
    _PROJECT_ROOT,
    calculate_completeness,
    enforce_category4_nulls,
    load_checkpoint,
    load_json,
    log_conflict,
    log_error,
    mark_completed,
    save_json,
    validate_plant_record,
)

COMPONENT_NAME = 'merge'

DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_IMAGES_PATH = os.path.join(_PROJECT_ROOT, 'images', 'image_index.json')
DEFAULT_CARE_PATH = os.path.join(_PROJECT_ROOT, 'care', 'care_data.json')
DEFAULT_SAFETY_PATH = os.path.join(_PROJECT_ROOT, 'safety', 'safety.json')
DEFAULT_GEOGRAPHY_PATH = os.path.join(_PROJECT_ROOT, 'geography', 'geography.json')
DEFAULT_FLORAMIND_PATH = os.path.join(_PROJECT_ROOT, 'floramind', 'floramind_fields.json')
DEFAULT_ALIASES_PATH = os.path.join(_PROJECT_ROOT, 'aliases', 'aliases.json')

DEFAULT_OUTPUT_FINAL_PATH = os.path.join(_PROJECT_ROOT, 'merge', 'plants_final.json')
DEFAULT_OUTPUT_ALIASES_PATH = os.path.join(_PROJECT_ROOT, 'merge', 'plants_aliases.json')
DEFAULT_OUTPUT_VALIDATION_PATH = os.path.join(_PROJECT_ROOT, 'merge', 'validation_report.json')

FALLBACK_INPUTS = {
    DEFAULT_CARE_PATH: os.path.join(_PROJECT_ROOT, 'care_data.json'),
    DEFAULT_SAFETY_PATH: os.path.join(_PROJECT_ROOT, 'plant_list', 'safety.json'),
    DEFAULT_GEOGRAPHY_PATH: os.path.join(_PROJECT_ROOT, 'geography', 'geo_enrich.json'),
    DEFAULT_FLORAMIND_PATH: os.path.join(_PROJECT_ROOT, 'floramind', 'enriched.json'),
    DEFAULT_ALIASES_PATH: os.path.join(_PROJECT_ROOT, 'aliases', 'alias.json'),
}

CARE_PERENUAL_PRIORITY_FIELDS = {
    'water_need',
    'care_difficulty',
    'growth_rate',
    'fertilizer_frequency',
}
CARE_LIGHT_PRIORITY_FIELDS = {'light_min', 'light_max'}
CARE_SOIL_PRIORITY_FIELDS = {'soil_texture', 'soil_drainage'}

TOXICITY_FIELDS = ('toxicity_to_cats', 'toxicity_to_dogs')
PH_FIELDS = ('preferred_ph_min', 'preferred_ph_max')
EVIDENCE_COMPONENTS = (
    'taxonomy',
    'images',
    'care',
    'safety',
    'geography',
    'floramind',
    'aliases',
)

META_FIELDS = {
    'plant_id',
    'scientific_name',
    '_sources',
    '_evidence_urls',
    '_trefle_found',
    '_perenual_found',
    '_aspca_found',
    '_powo_found',
    '_image_found',
    '_source',
}


def _status(message: str) -> None:
    print(message, flush=True)


def _resolve_input_path(path: str) -> str:
    fallback = FALLBACK_INPUTS.get(path)
    if fallback and not os.path.exists(path) and os.path.exists(fallback):
        _status(f'WARNING: input not found at {path}; using fallback {fallback}')
        return fallback
    return path


def _load_json_rows(
    path: str,
    *,
    label: str,
    strict_inputs: bool,
    required: bool = False,
) -> list[dict[str, Any]]:
    if not os.path.exists(path):
        if required or strict_inputs:
            raise FileNotFoundError(f'{label} file not found: {path}')
        _status(f'WARNING: {label} file missing: {path}. Using empty list.')
        return []
    try:
        payload = load_json(path)
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        if strict_inputs:
            raise
        _status(
            f'WARNING: invalid JSON in {label} file {path} '
            f'({exc.__class__.__name__}); using empty list'
        )
        return []
    if not isinstance(payload, list):
        if strict_inputs:
            raise ValueError(f'{label} must be a JSON list: {path}')
        _status(f'WARNING: {label} is not a list at {path}; using empty list')
        return []
    return [row for row in payload if isinstance(row, dict)]


def _load_existing_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        return load_json(path)
    except (json.JSONDecodeError, OSError, ValueError):
        return default


def _rows_by_plant_id(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        row['plant_id']: row
        for row in rows
        if isinstance(row.get('plant_id'), str) and row.get('plant_id')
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


def _clean_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    return value


def _safe_stripped(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None


def _clean_url_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    output: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        output.append(cleaned)
    return output


def _build_evidence_map(
    taxonomy_row: dict[str, Any],
    image_row: dict[str, Any],
    care_row: dict[str, Any],
    safety_row: dict[str, Any],
    geography_row: dict[str, Any],
    floramind_row: dict[str, Any],
    aliases_row: dict[str, Any],
) -> dict[str, list[str]]:
    source_rows = {
        'taxonomy': taxonomy_row,
        'images': image_row,
        'care': care_row,
        'safety': safety_row,
        'geography': geography_row,
        'floramind': floramind_row,
        'aliases': aliases_row,
    }
    evidence: dict[str, list[str]] = {}
    for component in EVIDENCE_COMPONENTS:
        row = source_rows.get(component) or {}
        urls = _clean_url_list(row.get('_evidence_urls'))
        evidence[component] = urls
    return evidence


def _resolve_scientific_name(plant: dict[str, Any], taxonomy_row: dict[str, Any]) -> str:
    accepted = _safe_stripped(taxonomy_row.get('accepted_scientific_name'))
    if accepted:
        return accepted
    source = _safe_stripped(plant.get('scientific_name'))
    return source or ''


def _rank_source(field: str, source: str | None) -> int:
    normalized = (source or '').strip().lower()
    if field in CARE_PERENUAL_PRIORITY_FIELDS:
        if normalized == 'perenual':
            return 3
        if normalized == 'trefle':
            return 2
        if normalized in {'claude', 'rule_default'}:
            return 1
        return 2
    if field in CARE_LIGHT_PRIORITY_FIELDS:
        if normalized == 'trefle':
            return 3
        if normalized == 'perenual':
            return 2
        if normalized in {'claude', 'rule_default'}:
            return 1
        return 2
    if field in CARE_SOIL_PRIORITY_FIELDS:
        if normalized == 'trefle':
            return 3
        if normalized in {'claude', 'rule_default'}:
            return 1
        if normalized == 'perenual':
            return 2
        return 2
    if normalized in {'perenual', 'trefle', 'aspca', 'taxonomy', 'gbif'}:
        return 2
    if normalized in {'claude', 'rule_default'}:
        return 1
    return 1


def _prefer_new_value(field: str, old_source: str | None, new_source: str | None) -> bool:
    return _rank_source(field, new_source) > _rank_source(field, old_source)


def _merge_floramind(
    record: dict[str, Any],
    floramind_row: dict[str, Any],
) -> None:
    sources = floramind_row.get('_sources')
    source_lookup = sources if isinstance(sources, dict) else {}
    for field, value in floramind_row.items():
        if field in {'plant_id', 'scientific_name', '_sources'}:
            continue
        if field.startswith('_') and field not in {'_6c_issues'}:
            continue
        record[field] = value
        if value is not None:
            source = source_lookup.get(field)
            if isinstance(source, str):
                record['_sources'][field] = source


def _merge_care(
    record: dict[str, Any],
    care_row: dict[str, Any],
    plant_id: str,
) -> None:
    sources = care_row.get('_sources')
    source_lookup = sources if isinstance(sources, dict) else {}
    for field, value in care_row.items():
        if field in META_FIELDS:
            continue
        if value is None:
            continue
        care_source = source_lookup.get(field)
        if not isinstance(care_source, str):
            care_source = 'care'
        existing = record.get(field)
        existing_source = record['_sources'].get(field)

        if existing is None:
            record[field] = value
            record['_sources'][field] = care_source
            continue

        if existing != value and _prefer_new_value(field, existing_source, care_source):
            log_conflict(
                plant_id=plant_id,
                field=field,
                source_a=str(existing_source or 'unknown'),
                value_a=existing,
                source_b=care_source,
                value_b=value,
            )
            record[field] = value
            record['_sources'][field] = care_source
            continue

        if existing != value and field in (CARE_PERENUAL_PRIORITY_FIELDS | CARE_LIGHT_PRIORITY_FIELDS):
            # Conflict kept by priority; still log for auditability.
            log_conflict(
                plant_id=plant_id,
                field=field,
                source_a=str(existing_source or 'unknown'),
                value_a=existing,
                source_b=care_source,
                value_b=value,
            )


def _merge_safety(
    record: dict[str, Any],
    safety_row: dict[str, Any],
    plant_id: str,
) -> None:
    for field in TOXICITY_FIELDS:
        incoming = safety_row.get(field)
        if incoming is None:
            continue
        current = record.get(field)
        current_source = record['_sources'].get(field)
        if current is not None and current != incoming:
            log_conflict(
                plant_id=plant_id,
                field=field,
                source_a=str(current_source or 'unknown'),
                value_a=current,
                source_b='aspca',
                value_b=incoming,
            )
        record[field] = incoming
        record['_sources'][field] = 'aspca'

    for field in ('aspca_match_type', 'aspca_common_name'):
        value = safety_row.get(field)
        if value is not None:
            record[field] = value


def _merge_taxonomy(
    record: dict[str, Any],
    taxonomy_row: dict[str, Any],
) -> None:
    for field in ('family', 'genus', 'native_distribution', 'powo_id'):
        value = taxonomy_row.get(field)
        if value is not None:
            record[field] = value
            record['_sources'][field] = 'taxonomy'


def _merge_image(
    record: dict[str, Any],
    image_row: dict[str, Any],
) -> None:
    mapping = {
        'image_url': 'image_url',
        'image_license': 'license',
        'image_attribution': 'attribution',
        'image_source': 'source',
        'image_width': 'width',
        'image_height': 'height',
        'image_local_path': 'local_path',
    }
    for target, source in mapping.items():
        value = image_row.get(source)
        if value is not None:
            record[target] = value
            record['_sources'][target] = 'images'


def _merge_geography(
    record: dict[str, Any],
    geography_row: dict[str, Any],
) -> None:
    for field in ('availability_regions', 'outdoor_suitable_climates', 'invasive_in_regions'):
        if field in geography_row:
            record[field] = _clean_list(geography_row.get(field))
            record['_sources'][field] = 'geography'

    signal = geography_row.get('gbif_occurrence_signal')
    if isinstance(signal, dict):
        record['gbif_occurrence_signal'] = signal


def _parse_invalid_field(error: str) -> str | None:
    if error.startswith('invalid_enum: '):
        body = error[len('invalid_enum: '):]
        if ' contains ' in body:
            return body.split(' contains ', 1)[0].strip()
        if '=' in body:
            return body.split('=', 1)[0].strip()
        return None
    if error.startswith('invalid_type: '):
        body = error[len('invalid_type: '):]
        return body.split(' ', 1)[0].strip()
    return None


def _load_action_for_score(score: int) -> str:
    if score >= 90:
        return 'auto_load'
    if score >= 75:
        return 'load_with_note'
    if score >= 60:
        return 'manual_review'
    return 'do_not_load'


def _make_flag(plant_id: str, flag_type: str, issues: list[str]) -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'flag_type': flag_type,
        'issues': issues,
    }


def _flatten_aliases(
    plants: list[dict[str, Any]],
    final_by_plant_id: dict[str, dict[str, Any]],
    aliases_lookup: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for plant in plants:
        plant_id = plant.get('plant_id')
        if not isinstance(plant_id, str):
            continue
        alias_parent = aliases_lookup.get(plant_id) or {}
        aliases = alias_parent.get('aliases')
        if not isinstance(aliases, list):
            continue
        scientific_name = (
            _safe_stripped((final_by_plant_id.get(plant_id) or {}).get('scientific_name'))
            or _safe_stripped(alias_parent.get('scientific_name'))
            or _safe_stripped(plant.get('scientific_name'))
            or ''
        )
        for alias_row in aliases:
            if not isinstance(alias_row, dict):
                log_error(COMPONENT_NAME, plant_id, f'Invalid alias row type: {type(alias_row).__name__}')
                continue
            alias = _safe_stripped(alias_row.get('alias'))
            locale = _safe_stripped(alias_row.get('locale'))
            alias_type = _safe_stripped(alias_row.get('alias_type'))
            if not alias or not locale or not alias_type:
                log_error(COMPONENT_NAME, plant_id, f'Invalid alias row skipped: {alias_row!r}')
                continue
            rows.append(
                {
                    'plant_id': plant_id,
                    'scientific_name': scientific_name,
                    'alias': alias,
                    'locale': locale,
                    'alias_type': alias_type,
                }
            )
    return rows


def _existing_flags_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        flags = payload.get('flags')
        if isinstance(flags, list):
            return [row for row in flags if isinstance(row, dict)]
        return []
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


class MergeValidator:
    """Programmatic merger/validator for CLI and pipeline stitching."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        images_input: str = DEFAULT_IMAGES_PATH,
        care_input: str = DEFAULT_CARE_PATH,
        safety_input: str = DEFAULT_SAFETY_PATH,
        geography_input: str = DEFAULT_GEOGRAPHY_PATH,
        floramind_input: str = DEFAULT_FLORAMIND_PATH,
        aliases_input: str = DEFAULT_ALIASES_PATH,
        output_final: str = DEFAULT_OUTPUT_FINAL_PATH,
        output_aliases: str = DEFAULT_OUTPUT_ALIASES_PATH,
        output_validation: str = DEFAULT_OUTPUT_VALIDATION_PATH,
        only_missing: bool = False,
        plant_id: str | None = None,
        verify_only: bool = False,
        strict_inputs: bool = False,
    ) -> None:
        self.plant_list_input = _resolve_input_path(plant_list_input)
        self.taxonomy_input = _resolve_input_path(taxonomy_input)
        self.images_input = _resolve_input_path(images_input)
        self.care_input = _resolve_input_path(care_input)
        self.safety_input = _resolve_input_path(safety_input)
        self.geography_input = _resolve_input_path(geography_input)
        self.floramind_input = _resolve_input_path(floramind_input)
        self.aliases_input = _resolve_input_path(aliases_input)

        self.output_final = output_final
        self.output_aliases = output_aliases
        self.output_validation = output_validation

        self.only_missing = only_missing
        self.plant_id = plant_id
        self.verify_only = verify_only
        self.strict_inputs = strict_inputs

    def execute(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        mode = 'VERIFY ONLY' if self.verify_only else 'RUN'
        _status(f'Starting merge+validate {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Images input: {self.images_input}')
        _status(f'Care input: {self.care_input}')
        _status(f'Safety input: {self.safety_input}')
        _status(f'Geography input: {self.geography_input}')
        _status(f'FloraMind input: {self.floramind_input}')
        _status(f'Aliases input: {self.aliases_input}')
        _status(f'Final output: {self.output_final}')
        _status(f'Aliases output: {self.output_aliases}')
        _status(f'Validation output: {self.output_validation}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'plant_id={self.plant_id}, '
            f'verify_only={self.verify_only}, '
            f'strict_inputs={self.strict_inputs}'
        )

        plants = _load_json_rows(
            self.plant_list_input,
            label='plant_list',
            strict_inputs=True,
            required=True,
        )
        taxonomy_rows = _load_json_rows(self.taxonomy_input, label='taxonomy', strict_inputs=self.strict_inputs)
        image_rows = _load_json_rows(self.images_input, label='images', strict_inputs=self.strict_inputs)
        care_rows = _load_json_rows(self.care_input, label='care', strict_inputs=self.strict_inputs)
        safety_rows = _load_json_rows(self.safety_input, label='safety', strict_inputs=self.strict_inputs)
        geography_rows = _load_json_rows(self.geography_input, label='geography', strict_inputs=self.strict_inputs)
        floramind_rows = _load_json_rows(self.floramind_input, label='floramind', strict_inputs=self.strict_inputs)
        aliases_rows = _load_json_rows(self.aliases_input, label='aliases', strict_inputs=self.strict_inputs)

        taxonomy_lookup = _rows_by_plant_id(taxonomy_rows)
        image_lookup = _rows_by_plant_id(image_rows)
        care_lookup = _rows_by_plant_id(care_rows)
        safety_lookup = _rows_by_plant_id(safety_rows)
        geography_lookup = _rows_by_plant_id(geography_rows)
        floramind_lookup = _rows_by_plant_id(floramind_rows)
        aliases_lookup = _rows_by_plant_id(aliases_rows)

        _status(
            f'Loaded {len(plants)} plants, '
            f'{len(taxonomy_lookup)} taxonomy, '
            f'{len(image_lookup)} images, '
            f'{len(care_lookup)} care, '
            f'{len(safety_lookup)} safety, '
            f'{len(geography_lookup)} geography, '
            f'{len(floramind_lookup)} floramind, '
            f'{len(aliases_lookup)} aliases rows'
        )

        selected_plants = plants
        if self.plant_id is not None:
            selected_plants = [plant for plant in plants if plant.get('plant_id') == self.plant_id]
            _status(f'Plant filter: {self.plant_id}')
            if not selected_plants:
                _status(f'No plant found with plant_id={self.plant_id}')

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        existing_final_rows = _load_existing_json(self.output_final, [])
        existing_final_lookup = _rows_by_plant_id(existing_final_rows if isinstance(existing_final_rows, list) else [])
        existing_validation_payload = _load_existing_json(self.output_validation, {'summary': {}, 'flags': []})
        existing_flags = _existing_flags_from_payload(existing_validation_payload)
        existing_flags_by_plant: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in existing_flags:
            plant_id = row.get('plant_id')
            if isinstance(plant_id, str):
                existing_flags_by_plant[plant_id].append(row)

        completed = load_checkpoint(COMPONENT_NAME) if not self.verify_only else set()
        queued: list[dict[str, Any]] = []
        skipped = 0
        final_by_plant_id: dict[str, dict[str, Any]] = {}
        flags_by_plant_id: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for plant in selected_plants:
            plant_id = plant.get('plant_id')
            if (
                self.only_missing
                and not self.verify_only
                and isinstance(plant_id, str)
                and plant_id in completed
            ):
                skipped += 1
                _status(f'SKIP: {plant_id} already in checkpoint (only-missing)')
                if plant_id in existing_final_lookup:
                    final_by_plant_id[plant_id] = existing_final_lookup[plant_id]
                flags_by_plant_id[plant_id].extend(existing_flags_by_plant.get(plant_id, []))
                continue
            queued.append(plant)
        _status(f'Queued {len(queued)} plants; skipped {skipped} from checkpoint')

        processed = 0
        execution_error: Exception | None = None
        try:
            for idx, plant in enumerate(queued, start=1):
                plant_id = str(plant.get('plant_id') or '')
                taxonomy_row = taxonomy_lookup.get(plant_id, {})
                image_row = image_lookup.get(plant_id, {})
                care_row = care_lookup.get(plant_id, {})
                safety_row = safety_lookup.get(plant_id, {})
                geography_row = geography_lookup.get(plant_id, {})
                floramind_row = floramind_lookup.get(plant_id, {})
                aliases_row = aliases_lookup.get(plant_id, {})

                scientific_name = _resolve_scientific_name(plant, taxonomy_row)
                record: dict[str, Any] = {
                    'plant_id': plant_id,
                    'scientific_name': scientific_name,
                    'common_name': plant.get('common_name'),
                    'category': plant.get('category'),
                    'region': plant.get('region'),
                    '_sources': {},
                    '_evidence_urls': _build_evidence_map(
                        taxonomy_row=taxonomy_row,
                        image_row=image_row,
                        care_row=care_row,
                        safety_row=safety_row,
                        geography_row=geography_row,
                        floramind_row=floramind_row,
                        aliases_row=aliases_row,
                    ),
                    '_6c_issues': [],
                }
                record['_sources']['scientific_name'] = (
                    'taxonomy'
                    if _safe_stripped(taxonomy_row.get('accepted_scientific_name'))
                    else 'plant_list'
                )

                _status(f'[{idx}/{len(queued)}] Processing {plant_id} - {scientific_name}')

                if taxonomy_row:
                    _merge_taxonomy(record, taxonomy_row)
                if image_row:
                    _merge_image(record, image_row)
                if geography_row:
                    _merge_geography(record, geography_row)
                if floramind_row:
                    _merge_floramind(record, floramind_row)
                if care_row:
                    _merge_care(record, care_row, plant_id)
                if safety_row:
                    _merge_safety(record, safety_row, plant_id)

                if not isinstance(record.get('_6c_issues'), list):
                    record['_6c_issues'] = []

                ph_before = {field: record.get(field) for field in PH_FIELDS}
                sources_before = dict(record.get('_sources') or {})
                record = enforce_category4_nulls(record)
                plant_flags: list[dict[str, Any]] = []

                ph_rejected = any(
                    ph_before.get(field) is not None
                    and record.get(field) is None
                    and sources_before.get(field) == 'claude'
                    for field in PH_FIELDS
                )
                if ph_rejected:
                    plant_flags.append(
                        _make_flag(plant_id, 'ph_from_claude', ['Claude-sourced pH value was nullified by policy'])
                    )

                enum_errors = validate_plant_record(record)
                nulled_fields: set[str] = set()
                for error in enum_errors:
                    field = _parse_invalid_field(error)
                    if field and field in record and field not in nulled_fields:
                        if isinstance(record.get(field), list):
                            record[field] = []
                        else:
                            record[field] = None
                        record['_sources'].pop(field, None)
                        nulled_fields.add(field)
                    plant_flags.append(_make_flag(plant_id, 'invalid_enum', [error]))

                if any(record.get(field) == 'Unknown' for field in TOXICITY_FIELDS):
                    plant_flags.append(
                        _make_flag(plant_id, 'unknown_toxicity', ['toxicity_to_cats/toxicity_to_dogs includes Unknown'])
                    )
                if record.get('toxicity_to_kids') == 'No':
                    plant_flags.append(
                        _make_flag(plant_id, 'toxicity_kids_no', ['toxicity_to_kids is "No"; review recommended'])
                    )
                if not _safe_stripped(record.get('image_url')):
                    plant_flags.append(_make_flag(plant_id, 'no_image', ['image_url is missing']))
                if not _safe_stripped(record.get('description')):
                    plant_flags.append(_make_flag(plant_id, 'no_description', ['description is missing']))
                if _clean_list(record.get('_6c_issues')):
                    plant_flags.append(
                        _make_flag(plant_id, '6c_inconsistency', [str(item) for item in record.get('_6c_issues')])
                    )

                score = calculate_completeness(record)
                action = _load_action_for_score(score)
                record['completeness_score'] = score
                record['_load_action'] = action
                if action == 'do_not_load':
                    plant_flags.append(_make_flag(plant_id, 'do_not_load', ['completeness_score < 60']))

                final_by_plant_id[plant_id] = record
                flags_by_plant_id[plant_id] = plant_flags

                source_hits = {
                    'taxonomy': bool(taxonomy_row),
                    'images': bool(image_row),
                    'care': bool(care_row),
                    'safety': bool(safety_row),
                    'geography': bool(geography_row),
                    'floramind': bool(floramind_row),
                    'aliases': bool(aliases_lookup.get(plant_id)),
                }
                _status(
                    '  SOURCES: '
                    + ', '.join(f'{key}={"Y" if value else "N"}' for key, value in source_hits.items())
                )
                _status(f'  SCORE: {score} ({action}), flags={len(plant_flags)}')

                processed += 1
                if not self.verify_only:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'  CHECKPOINT: marked {plant_id} as completed')
        except Exception as exc:  # pragma: no cover
            execution_error = exc
            _status('Merge run interrupted; writing partial outputs before re-raising error')

        ordered_final = _ordered_records(selected_plants, final_by_plant_id)
        flattened_aliases = _flatten_aliases(selected_plants, final_by_plant_id, aliases_lookup)

        merged_flags: list[dict[str, Any]] = []
        for plant in selected_plants:
            plant_id = plant.get('plant_id')
            if isinstance(plant_id, str):
                merged_flags.extend(flags_by_plant_id.get(plant_id, []))

        action_counts = Counter()
        for row in ordered_final:
            action = row.get('_load_action')
            if isinstance(action, str):
                action_counts[action] += 1

        flag_counts = Counter()
        for row in merged_flags:
            flag_type = row.get('flag_type')
            if isinstance(flag_type, str):
                flag_counts[flag_type] += 1

        validation_report = {
            'summary': {
                'total_plants': len(ordered_final),
                'auto_load': action_counts.get('auto_load', 0),
                'load_with_note': action_counts.get('load_with_note', 0),
                'manual_review': action_counts.get('manual_review', 0),
                'do_not_load': action_counts.get('do_not_load', 0),
                'flag_counts': dict(sorted(flag_counts.items())),
            },
            'flags': merged_flags,
        }

        _status(
            f'MERGE {mode}: processed={processed}, skipped={skipped}, '
            f'final_rows={len(ordered_final)}, alias_rows={len(flattened_aliases)}, '
            f'flags={len(merged_flags)}'
        )

        if self.verify_only:
            _status('Verify-only mode: no files were written')
            if execution_error is not None:
                raise execution_error
            return ordered_final, flattened_aliases, validation_report

        _status(f'Writing plants_final output: {self.output_final}')
        save_json(self.output_final, ordered_final)
        _status(f'Writing plants_aliases output: {self.output_aliases}')
        save_json(self.output_aliases, flattened_aliases)
        _status(f'Writing validation_report output: {self.output_validation}')
        save_json(self.output_validation, validation_report)
        _status('Merge+validate run complete')

        if execution_error is not None:
            raise execution_error
        return ordered_final, flattened_aliases, validation_report


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    images_input: str = DEFAULT_IMAGES_PATH,
    care_input: str = DEFAULT_CARE_PATH,
    safety_input: str = DEFAULT_SAFETY_PATH,
    geography_input: str = DEFAULT_GEOGRAPHY_PATH,
    floramind_input: str = DEFAULT_FLORAMIND_PATH,
    aliases_input: str = DEFAULT_ALIASES_PATH,
    output_final: str = DEFAULT_OUTPUT_FINAL_PATH,
    output_aliases: str = DEFAULT_OUTPUT_ALIASES_PATH,
    output_validation: str = DEFAULT_OUTPUT_VALIDATION_PATH,
    only_missing: bool = False,
    plant_id: str | None = None,
    verify_only: bool = False,
    strict_inputs: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Programmatic entry-point for merge+validate."""
    merger = MergeValidator(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        images_input=images_input,
        care_input=care_input,
        safety_input=safety_input,
        geography_input=geography_input,
        floramind_input=floramind_input,
        aliases_input=aliases_input,
        output_final=output_final,
        output_aliases=output_aliases,
        output_validation=output_validation,
        only_missing=only_missing,
        plant_id=plant_id,
        verify_only=verify_only,
        strict_inputs=strict_inputs,
    )
    return merger.execute()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plant-list-input', default=DEFAULT_PLANT_LIST_PATH, help='Path to plant_list JSON')
    parser.add_argument('--taxonomy-input', default=DEFAULT_TAXONOMY_PATH, help='Path to taxonomy JSON')
    parser.add_argument('--images-input', default=DEFAULT_IMAGES_PATH, help='Path to images index JSON')
    parser.add_argument('--care-input', default=DEFAULT_CARE_PATH, help='Path to care JSON')
    parser.add_argument('--safety-input', default=DEFAULT_SAFETY_PATH, help='Path to safety JSON')
    parser.add_argument('--geography-input', default=DEFAULT_GEOGRAPHY_PATH, help='Path to geography JSON')
    parser.add_argument('--floramind-input', default=DEFAULT_FLORAMIND_PATH, help='Path to floramind fields JSON')
    parser.add_argument('--aliases-input', default=DEFAULT_ALIASES_PATH, help='Path to aliases JSON')
    parser.add_argument('--output-final', default=DEFAULT_OUTPUT_FINAL_PATH, help='Path to plants_final output JSON')
    parser.add_argument('--output-aliases', default=DEFAULT_OUTPUT_ALIASES_PATH, help='Path to plants_aliases output JSON')
    parser.add_argument(
        '--output-validation',
        default=DEFAULT_OUTPUT_VALIDATION_PATH,
        help='Path to validation_report output JSON',
    )
    parser.add_argument('--only-missing', action='store_true', help='Process only plant_ids missing from checkpoint')
    parser.add_argument('--plant-id', help='Limit processing to a single plant_id')
    parser.add_argument('--verify-only', action='store_true', help='Run without writing output/checkpoint files')
    parser.add_argument('--strict-inputs', action='store_true', help='Fail when optional input files are missing/invalid')
    args = parser.parse_args()

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        images_input=args.images_input,
        care_input=args.care_input,
        safety_input=args.safety_input,
        geography_input=args.geography_input,
        floramind_input=args.floramind_input,
        aliases_input=args.aliases_input,
        output_final=args.output_final,
        output_aliases=args.output_aliases,
        output_validation=args.output_validation,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        verify_only=args.verify_only,
        strict_inputs=args.strict_inputs,
    )


if __name__ == '__main__':
    main()
