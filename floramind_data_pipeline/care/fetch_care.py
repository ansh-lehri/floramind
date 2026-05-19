"""Fetch plant care data using Trefle primary and Perenual fallback."""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Any
from urllib.parse import quote, urlencode

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (  # noqa: E402
    LIGHT_ENUMS,
    RateLimitError,
    _PROJECT_ROOT,
    get_with_retry,
    load_checkpoint,
    load_json,
    log_error,
    map_perenual_care,
    map_perenual_watering,
    map_trefle_light,
    mark_completed,
    save_json,
)

COMPONENT_NAME = 'care'
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'care', 'care_data.json')

TREFLE_SEARCH_URL = 'https://trefle.io/api/v1/plants/search'
TREFLE_DETAIL_URL = 'https://trefle.io/api/v1/plants/{plant_id}'
TREFLE_SPECIES_DETAIL_URL = 'https://trefle.io/api/v1/species/{species_id}'
PERENUAL_SEARCH_URL = 'https://perenual.com/api/v2/species-list'
PERENUAL_DETAIL_URL = 'https://perenual.com/api/v2/species/details/{species_id}'

REQUEST_DELAY_SECONDS = 1
KEY_FIELDS = (
    'water_need',
    'care_difficulty',
    'light_min',
    'light_max',
    'growth_rate',
)
DEFAULT_HEADERS = {
    'User-Agent': 'FloraMindDataPipeline/1.0 (contact@floramind.app)',
    'Accept': 'application/json',
}


def _status(message: str) -> None:
    print(message, flush=True)


def load_existing_json(path: str, default: list[dict] | dict) -> list[dict] | dict:
    if os.path.exists(path):
        return load_json(path)
    return default


def _records_by_plant_id(records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        record['plant_id']: record
        for record in records
        if isinstance(record, dict) and 'plant_id' in record
    }


def _ordered_records(
    plants: list[dict[str, Any]],
    records_by_plant_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for plant in plants:
        plant_id = plant.get('plant_id')
        if plant_id and plant_id in records_by_plant_id:
            ordered.append(records_by_plant_id[plant_id])
            seen.add(plant_id)
    for plant_id in sorted(records_by_plant_id):
        if plant_id not in seen:
            ordered.append(records_by_plant_id[plant_id])
    return ordered


def build_taxonomy_lookup(taxonomy_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        row['plant_id']: row
        for row in taxonomy_records
        if isinstance(row, dict) and row.get('plant_id')
    }


def select_search_name(plant: dict[str, Any], taxonomy_lookup: dict[str, dict[str, Any]]) -> str:
    taxonomy_row = taxonomy_lookup.get(plant['plant_id']) or {}
    accepted = taxonomy_row.get('accepted_scientific_name')
    if isinstance(accepted, str) and accepted.strip():
        return accepted.strip()
    return str(plant.get('scientific_name') or '').strip()


def _build_trefle_search_url(scientific_name: str) -> str:
    return f"{TREFLE_SEARCH_URL}?{urlencode({'q': scientific_name})}"


def _build_trefle_detail_url(plant_id: int | str) -> str:
    return TREFLE_DETAIL_URL.format(plant_id=quote(str(plant_id), safe=''))


def _build_trefle_species_detail_url(species_id: int | str) -> str:
    return TREFLE_SPECIES_DETAIL_URL.format(species_id=quote(str(species_id), safe=''))


def _build_perenual_search_url(scientific_name: str) -> str:
    return f"{PERENUAL_SEARCH_URL}?{urlencode({'q': scientific_name})}"


def _build_perenual_detail_url(species_id: int | str) -> str:
    return PERENUAL_DETAIL_URL.format(species_id=quote(str(species_id), safe=''))


def _add_evidence_url(record: dict[str, Any], url: str | None) -> None:
    if not isinstance(url, str):
        return
    cleaned = url.strip()
    if not cleaned:
        return
    urls = record.get('_evidence_urls')
    if not isinstance(urls, list):
        urls = []
        record['_evidence_urls'] = urls
    if cleaned not in urls:
        urls.append(cleaned)


def _safe_float(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _normalize_score(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if normalized in {'low', 'slow', 'minimum', 'easy'}:
        return 'Low'
    if normalized in {'medium', 'moderate', 'average'}:
        return 'Medium'
    if normalized in {'high', 'fast', 'frequent', 'heavy'}:
        return 'High'
    return None


def _normalize_soil_texture(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    if not normalized:
        return None
    if 'peat' in normalized:
        return 'peaty'
    if 'chalk' in normalized:
        return 'chalky'
    if 'sand' in normalized:
        return 'sandy'
    if 'silt' in normalized:
        return 'silty'
    if 'clay' in normalized:
        return 'clay'
    if 'loam' in normalized:
        return 'loamy'
    return None


def _map_humidity(value: Any) -> str | None:
    numeric = _safe_float(value)
    if numeric is None:
        return None
    if numeric <= 3:
        return 'Low'
    if numeric <= 6:
        return 'Medium'
    return 'High'


def _extract_scientific_name(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item
    return None


def _resolve_perenual_sunlight(value: Any) -> tuple[str | None, str | None]:
    items: list[str] = []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = [item for item in value if isinstance(item, str)]

    indexes: list[int] = []
    for item in items:
        normalized = item.strip().lower()
        if not normalized:
            continue
        if any(token in normalized for token in ('deep shade',)):
            indexes.append(0)
            continue
        if any(token in normalized for token in ('part shade', 'part sun', 'filtered', 'indirect')):
            indexes.append(2)
            continue
        if any(token in normalized for token in ('full shade', 'shade', 'low light')):
            indexes.append(1)
            continue
        if any(token in normalized for token in ('bright',)):
            indexes.append(3)
            continue
        if any(token in normalized for token in ('full sun', 'direct sun')):
            indexes.append(4)
            continue

    if not indexes:
        return (None, None)

    return (LIGHT_ENUMS[min(indexes)], LIGHT_ENUMS[max(indexes)])


def _null_key_field_count(record: dict[str, Any]) -> int:
    return sum(1 for field in KEY_FIELDS if record.get(field) is None)


def should_call_perenual(record: dict[str, Any]) -> bool:
    return _null_key_field_count(record) >= 2


def build_base_record(plant: dict[str, Any], scientific_name: str) -> dict[str, Any]:
    return {
        'plant_id': plant['plant_id'],
        'scientific_name': scientific_name,
        'water_need': None,
        'light_min': None,
        'light_max': None,
        'care_difficulty': None,
        'growth_rate': None,
        'absolute_temp_min_c': None,
        'preferred_ph_min': None,
        'preferred_ph_max': None,
        'soil_texture': None,
        'soil_drainage': None,
        'humidity_pref': None,
        'drought_tolerance': None,
        'is_edible': None,
        'edible_parts': None,
        '_sources': {},
        '_evidence_urls': [],
        '_trefle_found': False,
        '_perenual_found': False,
    }


def _set_field_if_empty(
    record: dict[str, Any],
    field: str,
    value: Any,
    source: str,
) -> bool:
    if value is None:
        return False
    if record.get(field) is not None:
        return False
    record[field] = value
    record['_sources'][field] = source
    return True


def _extract_trefle_growth(detail_payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(detail_payload, dict):
        return {}
    main_species = detail_payload.get('main_species')
    if isinstance(main_species, dict):
        growth = main_species.get('growth')
        if isinstance(growth, dict):
            return growth
    growth = detail_payload.get('growth')
    if isinstance(growth, dict):
        return growth
    return {}


def _normalize_edible_parts(value: Any) -> list[str] | None:
    parts: list[str] = []
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned:
            parts = [cleaned]
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                cleaned = item.strip()
                if cleaned:
                    parts.append(cleaned)

    if not parts:
        return None

    deduped: list[str] = []
    seen: set[str] = set()
    for part in parts:
        key = part.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(part)
    return deduped


def _extract_trefle_edible_info(detail_payload: dict[str, Any]) -> tuple[int | None, list[str] | None]:
    main_species = detail_payload.get('main_species')
    main_species_data = main_species if isinstance(main_species, dict) else {}

    edible_value = detail_payload.get('edible')
    if not isinstance(edible_value, bool):
        edible_value = main_species_data.get('edible')

    vegetable_value = detail_payload.get('vegetable')
    if not isinstance(vegetable_value, bool):
        vegetable_value = main_species_data.get('vegetable')

    edible_parts_raw = (
        detail_payload.get('edible_part')
        if detail_payload.get('edible_part') is not None
        else detail_payload.get('edible_parts')
    )
    if edible_parts_raw is None:
        edible_parts_raw = (
            main_species_data.get('edible_part')
            if main_species_data.get('edible_part') is not None
            else main_species_data.get('edible_parts')
        )
    edible_parts = _normalize_edible_parts(edible_parts_raw)

    if isinstance(edible_value, bool):
        is_edible = 1 if edible_value else 0
    elif isinstance(vegetable_value, bool):
        is_edible = 1 if vegetable_value else 0
    else:
        is_edible = None

    if edible_parts and is_edible is None:
        is_edible = 1

    return (is_edible, edible_parts)


def _extract_data_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    data = payload.get('data')
    if isinstance(data, dict):
        return data
    return payload if isinstance(payload, dict) else None


def trefle_search(scientific_name: str, token: str) -> dict[str, Any] | None:
    response = get_with_retry(
        TREFLE_SEARCH_URL,
        params={'token': token, 'q': scientific_name},
        headers=DEFAULT_HEADERS,
    )
    if response is None:
        return None
    if response.status_code in (401, 403):
        raise RuntimeError('Trefle auth failed. Check TREFLE_API_KEY/TREFLE_TOKEN.')
    if response.status_code != 200:
        return None

    payload = response.json()
    results = payload.get('data', [])
    if not isinstance(results, list) or not results:
        return None

    target = scientific_name.strip().lower()
    for row in results:
        if not isinstance(row, dict):
            continue
        candidate_name = _extract_scientific_name(row.get('scientific_name'))
        if isinstance(candidate_name, str) and candidate_name.strip().lower() == target:
            return row
    for row in results:
        if isinstance(row, dict):
            return row
    return None


def trefle_fetch_detail(plant_id: int | str, token: str) -> dict[str, Any] | None:
    response = get_with_retry(
        TREFLE_DETAIL_URL.format(plant_id=plant_id),
        params={'token': token},
        headers=DEFAULT_HEADERS,
    )
    if response is None:
        return None
    if response.status_code in (401, 403):
        raise RuntimeError('Trefle auth failed. Check TREFLE_API_KEY/TREFLE_TOKEN.')
    if response.status_code != 200:
        return None
    payload = response.json()
    return _extract_data_payload(payload)


def trefle_fetch_species_detail(species_id: int | str, token: str) -> dict[str, Any] | None:
    response = get_with_retry(
        TREFLE_SPECIES_DETAIL_URL.format(species_id=species_id),
        params={'token': token},
        headers=DEFAULT_HEADERS,
    )
    if response is None:
        return None
    if response.status_code in (401, 403):
        raise RuntimeError('Trefle auth failed. Check TREFLE_API_KEY/TREFLE_TOKEN.')
    if response.status_code != 200:
        return None
    payload = response.json()
    return _extract_data_payload(payload)


def map_trefle_fields(detail_payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str], bool]:
    mapped: dict[str, Any] = {}
    sources: dict[str, str] = {}

    is_edible, edible_parts = _extract_trefle_edible_info(detail_payload)
    if is_edible is not None:
        mapped['is_edible'] = is_edible
        sources['is_edible'] = 'trefle'
    if edible_parts is not None:
        mapped['edible_parts'] = edible_parts
        sources['edible_parts'] = 'trefle'

    growth = _extract_trefle_growth(detail_payload)
    if not growth:
        return (mapped, sources, True)

    light_min, light_max = map_trefle_light(_safe_float(growth.get('light')))
    if light_min:
        mapped['light_min'] = light_min
        sources['light_min'] = 'trefle'
    if light_max:
        mapped['light_max'] = light_max
        sources['light_max'] = 'trefle'

    minimum_temperature = growth.get('minimum_temperature')
    temp_c = None
    if isinstance(minimum_temperature, dict):
        temp_c = _safe_float(minimum_temperature.get('deg_c'))
    else:
        temp_c = _safe_float(growth.get('minimum_temperature'))
    if temp_c is not None:
        mapped['absolute_temp_min_c'] = temp_c
        sources['absolute_temp_min_c'] = 'trefle'

    ph_min = _safe_float(growth.get('ph_minimum'))
    if ph_min is not None:
        mapped['preferred_ph_min'] = ph_min
        sources['preferred_ph_min'] = 'trefle'

    ph_max = _safe_float(growth.get('ph_maximum'))
    if ph_max is not None:
        mapped['preferred_ph_max'] = ph_max
        sources['preferred_ph_max'] = 'trefle'

    soil_texture = _normalize_soil_texture(growth.get('soil_texture'))
    if soil_texture is not None:
        mapped['soil_texture'] = soil_texture
        sources['soil_texture'] = 'trefle'

    humidity_pref = _map_humidity(growth.get('soil_humidity'))
    if humidity_pref is not None:
        mapped['humidity_pref'] = humidity_pref
        sources['humidity_pref'] = 'trefle'

    if growth.get('drought_tolerant') is True:
        mapped['drought_tolerance'] = 'High'
        sources['drought_tolerance'] = 'trefle'

    growth_rate = _normalize_score(growth.get('growth_rate'))
    if growth_rate is not None:
        mapped['growth_rate'] = growth_rate
        sources['growth_rate'] = 'trefle'

    return (mapped, sources, True)


def perenual_search(scientific_name: str, api_key: str) -> dict[str, Any] | None:
    response = get_with_retry(
        PERENUAL_SEARCH_URL,
        params={'key': api_key, 'q': scientific_name},
        headers=DEFAULT_HEADERS,
    )
    if response is None:
        return None
    if response.status_code in (401, 403, 404):
        raise RuntimeError('Perenual auth failed. Check PERENUAL_API_KEY.')
    if response.status_code != 200:
        return None

    payload = response.json()
    results = payload.get('data', [])
    if not isinstance(results, list) or not results:
        return None

    target = scientific_name.strip().lower()
    for row in results:
        if not isinstance(row, dict):
            continue
        candidate_name = _extract_scientific_name(row.get('scientific_name'))
        if isinstance(candidate_name, str) and candidate_name.strip().lower() == target:
            return row
    for row in results:
        if isinstance(row, dict):
            return row
    return None


def perenual_fetch_detail(species_id: int | str, api_key: str) -> dict[str, Any] | None:
    response = get_with_retry(
        PERENUAL_DETAIL_URL.format(species_id=species_id),
        params={'key': api_key},
        headers=DEFAULT_HEADERS,
    )
    if response is None:
        return None
    if response.status_code in (401, 403, 404):
        raise RuntimeError('Perenual auth failed. Check PERENUAL_API_KEY.')
    if response.status_code != 200:
        return None
    payload = response.json()
    return payload if isinstance(payload, dict) else None


def map_perenual_fields(detail_payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    mapped: dict[str, Any] = {}
    sources: dict[str, str] = {}
    context: dict[str, Any] = {}

    water_need = map_perenual_watering(detail_payload.get('watering'))
    if water_need is not None:
        mapped['water_need'] = water_need
        sources['water_need'] = 'perenual'

    care_difficulty = map_perenual_care(detail_payload.get('care_level'))
    if care_difficulty is not None:
        mapped['care_difficulty'] = care_difficulty
        sources['care_difficulty'] = 'perenual'

    light_min, light_max = _resolve_perenual_sunlight(detail_payload.get('sunlight'))
    if light_min is not None:
        mapped['light_min'] = light_min
        sources['light_min'] = 'perenual'
    if light_max is not None:
        mapped['light_max'] = light_max
        sources['light_max'] = 'perenual'

    growth_rate = _normalize_score(detail_payload.get('growth_rate'))
    if growth_rate is not None:
        mapped['growth_rate'] = growth_rate
        sources['growth_rate'] = 'perenual'

    cycle = detail_payload.get('cycle')
    if isinstance(cycle, str) and cycle.strip():
        context['_perenual_cycle'] = cycle.strip()

    return (mapped, sources, context)


def process_plant(
    plant: dict[str, Any],
    taxonomy_lookup: dict[str, dict[str, Any]],
    records_by_plant_id: dict[str, dict[str, Any]],
    trefle_token: str | None,
    perenual_key: str | None,
    skip_perenual: bool = False,
) -> tuple[bool, bool]:
    perenual_attempted = False
    search_name = select_search_name(plant, taxonomy_lookup)
    record = build_base_record(plant, search_name)

    _status(f"  SEARCH NAME: {search_name}")

    if trefle_token:
        _add_evidence_url(record, _build_trefle_search_url(search_name))
        _status(f"  Trefle: searching '{search_name}'")
        trefle_match = trefle_search(search_name, trefle_token)
        if trefle_match:
            trefle_id = trefle_match.get('id') or trefle_match.get('slug')
            _status(f'  Trefle: matched id/slug={trefle_id}')
            if trefle_id is not None:
                _add_evidence_url(record, _build_trefle_detail_url(trefle_id))
                detail = trefle_fetch_detail(trefle_id, trefle_token)
                if detail is not None:
                    mapped, sources, trefle_found = map_trefle_fields(detail)
                    record['_trefle_found'] = trefle_found
                    if len(mapped) == 0:
                        species_id = (
                            detail.get('main_species_id')
                            or (detail.get('main_species') or {}).get('id')
                            or trefle_match.get('main_species_id')
                            or (trefle_match.get('main_species') or {}).get('id')
                        )
                        if species_id is not None:
                            _status(f'  Trefle: retrying species detail with id={species_id}')
                            _add_evidence_url(record, _build_trefle_species_detail_url(species_id))
                            species_detail = trefle_fetch_species_detail(species_id, trefle_token)
                            if species_detail is not None:
                                mapped, sources, trefle_found = map_trefle_fields(species_detail)
                                record['_trefle_found'] = trefle_found
                    for field, value in mapped.items():
                        _set_field_if_empty(record, field, value, sources[field])
                    _status(f"  Trefle: mapped {len(mapped)} field(s)")
                else:
                    _status('  Trefle: detail fetch failed')
                    log_error(
                        COMPONENT_NAME,
                        plant['plant_id'],
                        f'Trefle detail fetch failed for {search_name}',
                    )
            else:
                _status('  Trefle: match had no id/slug')
        else:
            _status('  Trefle: no match found')
    else:
        _status('  Trefle: skipped (no API token configured)')

    if skip_perenual:
        _status('  Perenual: skipped by --skip-perenual')
    elif perenual_key is None:
        _status('  Perenual: skipped (no API key configured)')
    elif should_call_perenual(record):
        perenual_attempted = True
        _add_evidence_url(record, _build_perenual_search_url(search_name))
        _status('  Perenual: threshold met (>=2 key fields null), searching')
        try:
            perenual_match = perenual_search(search_name, perenual_key)
            if perenual_match:
                perenual_id = perenual_match.get('id')
                _status(f'  Perenual: matched id={perenual_id}')
                if perenual_id is not None:
                    _add_evidence_url(record, _build_perenual_detail_url(perenual_id))
                    detail = perenual_fetch_detail(perenual_id, perenual_key)
                    if detail is not None:
                        mapped, sources, context = map_perenual_fields(detail)
                        for field, value in mapped.items():
                            _set_field_if_empty(record, field, value, sources[field])
                        for field, value in context.items():
                            record[field] = value
                        record['_perenual_found'] = True
                        _status(f"  Perenual: mapped {len(mapped)} field(s)")
                    else:
                        _status('  Perenual: detail fetch failed')
                        log_error(
                            COMPONENT_NAME,
                            plant['plant_id'],
                            f'Perenual detail fetch failed for {search_name}',
                        )
                else:
                    _status('  Perenual: match had no id')
            else:
                _status('  Perenual: no match found')
        except RateLimitError:
            records_by_plant_id[plant['plant_id']] = record
            raise
    else:
        _status('  Perenual: skipped (threshold not met)')

    if not record['_trefle_found'] and not record['_perenual_found']:
        log_error(
            COMPONENT_NAME,
            plant['plant_id'],
            f'No care providers returned a usable record for {search_name}',
        )

    records_by_plant_id[plant['plant_id']] = record
    return (bool(record['_trefle_found'] or record['_perenual_found']), perenual_attempted)


def _print_summary(
    mode: str,
    processed: int,
    skipped: int,
    trefle_found: int,
    perenual_called: int,
    perenual_found: int,
) -> None:
    _status(
        f'CARE {mode}: processed={processed}, skipped={skipped}, '
        f'trefle_found={trefle_found}, perenual_called={perenual_called}, '
        f'perenual_found={perenual_found}'
    )


class CareFetcher:
    """Programmatic care fetcher used by CLI and orchestrators."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        output_path: str = DEFAULT_OUTPUT_PATH,
        only_missing: bool = False,
        skip_perenual: bool = False,
        plant_id: str | None = None,
        trefle_token: str | None = None,
        perenual_key: str | None = None,
        verify_only: bool = False,
        exit_on_rate_limit: bool = False,
    ) -> None:
        self.plant_list_input = plant_list_input
        self.taxonomy_input = taxonomy_input
        self.output_path = output_path
        self.only_missing = only_missing
        self.skip_perenual = skip_perenual
        self.plant_id = plant_id
        self.trefle_token = trefle_token
        self.perenual_key = perenual_key
        self.verify_only = verify_only
        self.exit_on_rate_limit = exit_on_rate_limit

    def execute(self) -> list[dict[str, Any]]:
        plants = load_json(self.plant_list_input)
        if not isinstance(plants, list):
            raise ValueError(f'Plant list input must be a list: {self.plant_list_input}')

        taxonomy_records = load_json(self.taxonomy_input)
        if not isinstance(taxonomy_records, list):
            raise ValueError(f'Taxonomy input must be a list: {self.taxonomy_input}')

        mode = 'VERIFY ONLY' if self.verify_only else 'RUN'
        _status(f'Starting care fetch {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Output path: {self.output_path}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'skip_perenual={self.skip_perenual}, '
            f'verify_only={self.verify_only}, '
            f'plant_id={self.plant_id}'
        )

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        taxonomy_lookup = build_taxonomy_lookup(taxonomy_records)
        existing_records = load_existing_json(self.output_path, [])
        records_by_plant_id = _records_by_plant_id(existing_records if isinstance(existing_records, list) else [])
        _status(
            f'Loaded {len(plants)} plants, {len(taxonomy_lookup)} taxonomy entries, '
            f'{len(records_by_plant_id)} existing care records'
        )

        completed = load_checkpoint(COMPONENT_NAME) if not self.verify_only else set()
        selected_plants = plants
        if self.plant_id is not None:
            selected_plants = [plant for plant in plants if plant.get('plant_id') == self.plant_id]
            _status(f'Plant filter: {self.plant_id}')
            if not selected_plants:
                _status(f'No plant found with plant_id={self.plant_id}')

        to_process: list[dict[str, Any]] = []
        skipped = 0
        for plant in selected_plants:
            plant_identifier = plant.get('plant_id')
            if not self.verify_only and plant_identifier in completed:
                has_existing_row = (
                    isinstance(plant_identifier, str) and plant_identifier in records_by_plant_id
                )
                if has_existing_row:
                    skipped += 1
                    _status(f"SKIP: {plant_identifier} already in checkpoint")
                    continue
                _status(
                    f"REPROCESS: {plant_identifier} in checkpoint but missing care row; re-queueing"
                )
            to_process.append(plant)

        _status(f'Queued {len(to_process)} plants; skipped {skipped} from checkpoint')

        processed = 0
        trefle_found = 0
        perenual_called = 0
        perenual_found = 0
        perenual_rate_limited = False

        for index, plant in enumerate(to_process):
            plant_id = plant['plant_id']
            scientific_name = plant.get('scientific_name')
            _status(f'[{index + 1}/{len(to_process)}] Processing {plant_id} - {scientific_name}')

            try:
                found, perenual_attempted = process_plant(
                    plant=plant,
                    taxonomy_lookup=taxonomy_lookup,
                    records_by_plant_id=records_by_plant_id,
                    trefle_token=self.trefle_token,
                    perenual_key=self.perenual_key,
                    skip_perenual=(self.skip_perenual or perenual_rate_limited),
                )

                processed += 1
                if perenual_attempted:
                    perenual_called += 1
                current_record = records_by_plant_id.get(plant_id, {})
                if found and current_record.get('_trefle_found'):
                    trefle_found += 1
                if current_record.get('_perenual_found'):
                    perenual_found += 1

                if not self.verify_only:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'  CHECKPOINT: marked {plant_id} as completed')

            except RateLimitError:
                perenual_called += 1
                perenual_rate_limited = True
                _status(
                    'PERENUAL RATE LIMIT: disabling Perenual for remaining plants; '
                    'continuing with Trefle-only mode'
                )

                current_record = records_by_plant_id.get(plant_id, {})
                processed += 1
                if current_record.get('_trefle_found'):
                    trefle_found += 1
                if current_record.get('_perenual_found'):
                    perenual_found += 1

                if not self.verify_only:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'  CHECKPOINT: marked {plant_id} as completed')

                if self.exit_on_rate_limit:
                    ordered_partial = _ordered_records(plants, records_by_plant_id)
                    if not self.verify_only:
                        _status(f'Writing partial care output: {self.output_path}')
                        save_json(self.output_path, ordered_partial)

                    _print_summary(
                        mode,
                        processed,
                        skipped,
                        trefle_found,
                        perenual_called,
                        perenual_found,
                    )
                    _status(
                        'Perenual rate limit reached; exiting as requested by '
                        '--exit-on-rate-limit'
                    )
                    raise SystemExit(0)

            if index < len(to_process) - 1:
                _status(f'  WAIT: sleeping {REQUEST_DELAY_SECONDS}s before next plant')
                time.sleep(REQUEST_DELAY_SECONDS)

        ordered_records = _ordered_records(plants, records_by_plant_id)

        if self.verify_only:
            _print_summary(
                mode,
                processed,
                skipped,
                trefle_found,
                perenual_called,
                perenual_found,
            )
            _status('Verify-only mode: no files were written')
            return ordered_records

        _status(f'Writing care output: {self.output_path}')
        save_json(self.output_path, ordered_records)
        _status('Care fetch run complete')
        _print_summary(
            mode,
            processed,
            skipped,
            trefle_found,
            perenual_called,
            perenual_found,
        )
        return ordered_records


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    output_path: str = DEFAULT_OUTPUT_PATH,
    only_missing: bool = False,
    skip_perenual: bool = False,
    plant_id: str | None = None,
    trefle_token: str | None = None,
    perenual_key: str | None = None,
    verify_only: bool = False,
    exit_on_rate_limit: bool = False,
) -> list[dict[str, Any]]:
    """Programmatic entry-point for care data fetch."""
    fetcher = CareFetcher(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        output_path=output_path,
        only_missing=only_missing,
        skip_perenual=skip_perenual,
        plant_id=plant_id,
        trefle_token=trefle_token,
        perenual_key=perenual_key,
        verify_only=verify_only,
        exit_on_rate_limit=exit_on_rate_limit,
    )
    return fetcher.execute()


def _resolve_credential(cli_value: str | None, env_names: tuple[str, ...]) -> str | None:
    if cli_value:
        return cli_value
    for env_name in env_names:
        value = os.getenv(env_name)
        if value and value.strip():
            return value.strip()
    return None


def main() -> None:
    """CLI wrapper for care data fetching."""
    load_dotenv(os.path.join(_PROJECT_ROOT, '.env'))
    load_dotenv()

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--plant-list-input',
        default=DEFAULT_PLANT_LIST_PATH,
        help='Path to plant_list JSON (default: plant_list/plant_list.json)',
    )
    parser.add_argument(
        '--taxonomy-input',
        default=DEFAULT_TAXONOMY_PATH,
        help='Path to taxonomy JSON (default: taxonomy/taxonomy.json)',
    )
    parser.add_argument(
        '--output',
        default=DEFAULT_OUTPUT_PATH,
        help='Path for care output JSON (default: care/care_data.json)',
    )
    parser.add_argument(
        '--only-missing',
        action='store_true',
        help='Resume mode alias; currently all runs skip completed checkpoint IDs',
    )
    parser.add_argument(
        '--skip-perenual',
        action='store_true',
        help='Skip Perenual fallback and use Trefle only',
    )
    parser.add_argument(
        '--plant-id',
        help='Limit processing to a single plant_id',
    )
    parser.add_argument(
        '--trefle-token',
        help='Optional Trefle API token override; defaults to env TREFLE_API_KEY/TREFLE_TOKEN',
    )
    parser.add_argument(
        '--perenual-key',
        help='Optional Perenual API key override; defaults to env PERENUAL_API_KEY',
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='Query providers and report findings without writing output/checkpoint files',
    )
    args = parser.parse_args()

    trefle_token = _resolve_credential(args.trefle_token, ('TREFLE_API_KEY', 'TREFLE_TOKEN'))
    perenual_key = _resolve_credential(args.perenual_key, ('PERENUAL_API_KEY',))

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        output_path=args.output,
        only_missing=args.only_missing,
        skip_perenual=args.skip_perenual,
        plant_id=args.plant_id,
        trefle_token=trefle_token,
        perenual_key=perenual_key,
        verify_only=args.verify_only,
        exit_on_rate_limit=True,
    )


if __name__ == '__main__':
    main()
