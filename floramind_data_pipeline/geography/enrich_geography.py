"""Enrich plant geography using GBIF occurrence signal + Claude reasoning."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from typing import Any
from urllib.parse import urlencode

from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (  # noqa: E402
    CLIMATE_ZONES,
    RateLimitError,
    _PROJECT_ROOT,
    get_with_retry,
    load_checkpoint,
    load_json,
    log_error,
    mark_completed,
    save_json,
    validate_enum,
)

COMPONENT_NAME = 'geography'
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_CARE_PATH = os.path.join(_PROJECT_ROOT, 'care', 'care_data.json')
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'geography', 'geography.json')

GBIF_OCCURRENCE_SEARCH_URL = 'https://api.gbif.org/v1/occurrence/search'
DEFAULT_GBIF_THRESHOLD = 50
DEFAULT_BATCH_SIZE = 5
DEFAULT_MODEL = 'claude-sonnet-4-5'
DEFAULT_REQUEST_DELAY_SECONDS = 1
DEFAULT_MAX_TOKENS = 1400
DEFAULT_GBIF_FACET_LIMIT = 250
SOURCE_CLAUDE = 'claude_sonnet'
SOURCE_GBIF_ONLY = 'gbif_only'

DEFAULT_HEADERS = {
    'User-Agent': 'FloraMindDataPipeline/1.0 (contact@floramind.app)',
    'Accept': 'application/json',
}

REGION_COUNTRIES = {
    'south_asia': ['IN', 'LK', 'BD', 'PK', 'NP'],
    'southeast_asia': ['TH', 'SG', 'ID', 'MY', 'PH', 'VN', 'MM'],
    'europe': ['GB', 'DE', 'FR', 'NL', 'ES', 'IT', 'SE', 'PL', 'BE'],
    'north_america': ['US', 'CA', 'MX'],
    'australia': ['AU', 'NZ'],
}

FORBIDDEN_CLIMATE_VALUES = ('subtropical', 'mediterranean', 'continental')
_JSON_BLOCK_PATTERN = re.compile(r'```(?:json)?\s*(.*?)\s*```', flags=re.IGNORECASE | re.DOTALL)


def _status(message: str) -> None:
    print(message, flush=True)


def load_existing_json(path: str, default: list[dict] | dict) -> list[dict] | dict:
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
        record['plant_id']: record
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
        if plant_id and plant_id in records_by_plant_id:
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
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def _safe_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
    return None


def _normalize_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    output: list[str] = []
    for item in value:
        if isinstance(item, str):
            cleaned = item.strip()
            if cleaned and cleaned not in output:
                output.append(cleaned)
    return output


def normalize_climates(value: Any, plant_id: str | None = None) -> list[str]:
    climates = _normalize_string_list(value)
    valid: list[str] = []
    for climate in climates:
        if validate_enum(climate, CLIMATE_ZONES):
            if climate not in valid:
                valid.append(climate)
            continue
        if plant_id:
            log_error(
                COMPONENT_NAME,
                plant_id,
                f"Invalid climate '{climate}' rejected (allowed={CLIMATE_ZONES})",
            )
    return valid


def select_scientific_name(plant: dict[str, Any], taxonomy_row: dict[str, Any]) -> str:
    accepted = taxonomy_row.get('accepted_scientific_name')
    if isinstance(accepted, str) and accepted.strip():
        return accepted.strip()
    raw_name = plant.get('scientific_name')
    return raw_name.strip() if isinstance(raw_name, str) else ''


def _country_to_region_map(
    region_countries: dict[str, list[str]] = REGION_COUNTRIES,
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for region, countries in region_countries.items():
        for country in countries:
            mapping[country.upper()] = region
    return mapping


def build_gbif_params(scientific_name: str, facet_limit: int) -> dict[str, Any]:
    return {
        'scientificName': scientific_name,
        'facet': 'country',
        'facetLimit': max(1, facet_limit),
        'limit': 0,
    }


def build_gbif_query_url(scientific_name: str, facet_limit: int) -> str:
    params = build_gbif_params(scientific_name, facet_limit)
    return f'{GBIF_OCCURRENCE_SEARCH_URL}?{urlencode(params)}'


def fetch_gbif_country_counts(
    scientific_name: str,
    facet_limit: int = DEFAULT_GBIF_FACET_LIMIT,
    headers: dict[str, str] | None = None,
) -> dict[str, int]:
    if not scientific_name:
        return {}

    response = get_with_retry(
        GBIF_OCCURRENCE_SEARCH_URL,
        params=build_gbif_params(scientific_name, facet_limit),
        headers=headers or DEFAULT_HEADERS,
    )
    if response is None:
        return {}
    if response.status_code != 200:
        return {}

    try:
        payload = response.json()
    except ValueError:
        return {}

    facets = payload.get('facets')
    if not isinstance(facets, list):
        return {}

    target_facet: dict[str, Any] | None = None
    for facet in facets:
        if not isinstance(facet, dict):
            continue
        field = str(facet.get('field') or '').upper()
        if field == 'COUNTRY':
            target_facet = facet
            break
    if target_facet is None:
        return {}

    counts = target_facet.get('counts')
    if not isinstance(counts, list):
        return {}

    output: dict[str, int] = {}
    for row in counts:
        if not isinstance(row, dict):
            continue
        code = row.get('name')
        count = _safe_int(row.get('count'))
        if not isinstance(code, str) or len(code.strip()) != 2 or count is None:
            continue
        normalized = code.strip().upper()
        if count <= 0:
            continue
        output[normalized] = output.get(normalized, 0) + count
    return output


def map_country_counts_to_regions(
    country_counts: dict[str, int],
    region_countries: dict[str, list[str]] = REGION_COUNTRIES,
) -> dict[str, int]:
    country_to_region = _country_to_region_map(region_countries)
    region_counts: dict[str, int] = {}
    for country, count in country_counts.items():
        region = country_to_region.get(country.upper())
        if region is None:
            continue
        region_counts[region] = region_counts.get(region, 0) + max(0, int(count))
    return region_counts


def threshold_region_signal(region_counts: dict[str, int], threshold: int) -> list[str]:
    return sorted(
        [
            region
            for region, count in region_counts.items()
            if isinstance(count, int) and count > threshold
        ]
    )


def build_context_record(
    plant: dict[str, Any],
    scientific_name: str,
    taxonomy_row: dict[str, Any],
    care_row: dict[str, Any],
    gbif_signal: dict[str, int],
    gbif_positive_regions: list[str],
    gbif_facet_limit: int = DEFAULT_GBIF_FACET_LIMIT,
) -> dict[str, Any]:
    return {
        'plant_id': plant['plant_id'],
        'scientific_name': scientific_name,
        'common_name': plant.get('common_name'),
        'region': plant.get('region'),
        'native_distribution': (
            taxonomy_row.get('native_distribution')
            if isinstance(taxonomy_row.get('native_distribution'), list)
            else []
        ),
        'gbif_signal': gbif_signal,
        'gbif_positive_regions': gbif_positive_regions,
        'gbif_query_url': build_gbif_query_url(scientific_name, gbif_facet_limit),
        'absolute_temp_min_c': _safe_float(care_row.get('absolute_temp_min_c')),
    }


def build_batch_prompt(batch_contexts: list[dict[str, Any]]) -> str:
    payload = json.dumps(batch_contexts, ensure_ascii=False, indent=2)
    return (
        'You are determining geographic data for plants in FloraMind.\n\n'
        'For each plant, return exactly one object with these fields:\n'
        '- plant_id\n'
        '- scientific_name\n'
        '- availability_regions (array of strings)\n'
        '- outdoor_suitable_climates (array of strings)\n'
        '- invasive_in_regions (array of strings)\n\n'
        'Rules:\n'
        '1) availability_regions should represent real nursery availability, not native range.\n'
        '2) outdoor_suitable_climates must use ONLY: ["tropical","arid","temperate","cold"].\n'
        '3) Do NOT use these climate terms: subtropical, mediterranean, continental.\n'
        '4) If uncertain, prefer null/empty arrays over guesses.\n'
        '5) Use gbif_signal as supporting signal only, not direct truth.\n\n'
        'Return JSON array only. No markdown, no explanation.\n\n'
        f'Plants:\n{payload}'
    )


def _extract_text_from_claude_response(response: Any) -> str:
    content = getattr(response, 'content', None)
    if not isinstance(content, list):
        return ''

    fragments: list[str] = []
    for block in content:
        text = getattr(block, 'text', None)
        if isinstance(text, str):
            fragments.append(text)
            continue
        if isinstance(block, dict) and isinstance(block.get('text'), str):
            fragments.append(block['text'])
    return '\n'.join(fragments).strip()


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
        substring = cleaned[start:end + 1]
        extracted = _parse(substring)
        if extracted is not None:
            return extracted

    raise ValueError('Unable to parse JSON array from Claude response')


def call_claude_batch(
    client: Any,
    model: str,
    batch_contexts: list[dict[str, Any]],
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> list[dict[str, Any]]:
    prompt = build_batch_prompt(batch_contexts)
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=0,
        messages=[{'role': 'user', 'content': prompt}],
    )
    text = _extract_text_from_claude_response(response)
    return parse_json_list_from_text(text)


def build_default_record(
    plant_id: str,
    scientific_name: str,
    gbif_signal: dict[str, int],
    source: str = SOURCE_CLAUDE,
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'availability_regions': [],
        'outdoor_suitable_climates': [],
        'invasive_in_regions': [],
        'gbif_occurrence_signal': gbif_signal,
        '_evidence_urls': [url for url in (evidence_urls or []) if isinstance(url, str) and url.strip()],
        '_source': source,
    }


def _index_rows_by_key(rows: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    by_plant_id: dict[str, dict[str, Any]] = {}
    by_scientific_name: dict[str, dict[str, Any]] = {}
    for row in rows:
        plant_id = row.get('plant_id')
        scientific_name = row.get('scientific_name')
        if isinstance(plant_id, str) and plant_id.strip():
            by_plant_id[plant_id.strip()] = row
        if isinstance(scientific_name, str) and scientific_name.strip():
            by_scientific_name[scientific_name.strip().lower()] = row
    return by_plant_id, by_scientific_name


def merge_batch_results(
    rows: list[dict[str, Any]],
    batch_contexts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_plant_id, by_scientific_name = _index_rows_by_key(rows)
    records: list[dict[str, Any]] = []

    for context in batch_contexts:
        plant_id = context['plant_id']
        scientific_name = context['scientific_name']
        gbif_signal = context.get('gbif_signal') or {}

        row = by_plant_id.get(plant_id)
        if row is None:
            row = by_scientific_name.get(str(scientific_name).strip().lower())

        if row is None:
            records.append(
                build_default_record(
                    plant_id,
                    scientific_name,
                    gbif_signal,
                    evidence_urls=[context.get('gbif_query_url')],
                )
            )
            continue

        availability = _normalize_string_list(row.get('availability_regions'))
        climates = normalize_climates(row.get('outdoor_suitable_climates'), plant_id=plant_id)
        invasive = _normalize_string_list(row.get('invasive_in_regions'))

        records.append(
            {
                'plant_id': plant_id,
                'scientific_name': scientific_name,
                'availability_regions': availability,
                'outdoor_suitable_climates': climates,
                'invasive_in_regions': invasive,
                'gbif_occurrence_signal': gbif_signal,
                '_evidence_urls': [context.get('gbif_query_url')] if context.get('gbif_query_url') else [],
                '_source': SOURCE_CLAUDE,
            }
        )

    return records


class GeographyEnricher:
    """Programmatic geography enricher for pipeline stitching and CLI execution."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        care_input: str = DEFAULT_CARE_PATH,
        output_path: str = DEFAULT_OUTPUT_PATH,
        only_missing: bool = False,
        plant_id: str | None = None,
        verify_only: bool = False,
        model: str = DEFAULT_MODEL,
        batch_size: int = DEFAULT_BATCH_SIZE,
        gbif_threshold: int = DEFAULT_GBIF_THRESHOLD,
        gbif_facet_limit: int = DEFAULT_GBIF_FACET_LIMIT,
        request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
        anthropic_api_key: str | None = None,
    ) -> None:
        self.plant_list_input = plant_list_input
        self.taxonomy_input = taxonomy_input
        self.care_input = care_input
        self.output_path = output_path
        self.only_missing = only_missing
        self.plant_id = plant_id
        self.verify_only = verify_only
        self.model = model
        self.batch_size = max(1, batch_size)
        self.gbif_threshold = max(0, gbif_threshold)
        self.gbif_facet_limit = max(1, gbif_facet_limit)
        self.request_delay_seconds = max(0, request_delay_seconds)
        self.anthropic_api_key = anthropic_api_key

    def _build_anthropic_client(self) -> Any | None:
        load_dotenv()
        api_key = self.anthropic_api_key or os.getenv('ANTHROPIC_API_KEY')
        if not api_key:
            _status(
                'WARNING: ANTHROPIC_API_KEY not found. '
                'Running GBIF-only fallback (availability/climate/invasive will be empty).'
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
        except Exception as exc:  # pragma: no cover - defensive runtime compatibility fallback
            _status(
                'WARNING: Anthropic client initialization failed. '
                'Running GBIF-only fallback '
                f'({exc.__class__.__name__}: {exc})'
            )
            log_error(
                COMPONENT_NAME,
                'system',
                f'Anthropic client init failed: {exc.__class__.__name__}: {exc}',
            )
            return None

    def _flush_batch(
        self,
        client: Any,
        batch_contexts: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if not batch_contexts:
            return []
        _status(
            f"Claude batch: model={self.model}, size={len(batch_contexts)}"
        )
        rows = call_claude_batch(client, self.model, batch_contexts)
        _status(f'Claude batch: parsed {len(rows)} row(s)')
        return merge_batch_results(rows, batch_contexts)

    def execute(self) -> list[dict[str, Any]]:
        plants = load_json(self.plant_list_input)
        if not isinstance(plants, list):
            raise ValueError(f'Plant list input must be a list: {self.plant_list_input}')

        taxonomy_records = load_json(self.taxonomy_input)
        if not isinstance(taxonomy_records, list):
            raise ValueError(f'Taxonomy input must be a list: {self.taxonomy_input}')

        care_records = load_json(self.care_input)
        if not isinstance(care_records, list):
            raise ValueError(f'Care input must be a list: {self.care_input}')

        mode = 'VERIFY ONLY' if self.verify_only else 'RUN'
        _status(f'Starting geography enrichment {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Care input: {self.care_input}')
        _status(f'Output path: {self.output_path}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'plant_id={self.plant_id}, '
            f'verify_only={self.verify_only}, '
            f'model={self.model}, '
            f'batch_size={self.batch_size}, '
            f'gbif_threshold={self.gbif_threshold}, '
            f'gbif_facet_limit={self.gbif_facet_limit}, '
            f'request_delay_seconds={self.request_delay_seconds}'
        )

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        existing_records = load_existing_json(self.output_path, [])
        records_by_plant_id = _records_by_plant_id(
            existing_records if isinstance(existing_records, list) else []
        )
        taxonomy_lookup = _build_lookup(taxonomy_records)
        care_lookup = _build_lookup(care_records)
        _status(
            f"Loaded {len(plants)} plants, {len(taxonomy_lookup)} taxonomy rows, "
            f"{len(care_lookup)} care rows, {len(records_by_plant_id)} existing geography rows"
        )

        completed = load_checkpoint(COMPONENT_NAME) if not self.verify_only else set()
        selected_plants = plants
        if self.plant_id is not None:
            selected_plants = [plant for plant in plants if plant.get('plant_id') == self.plant_id]
            _status(f'Plant filter: {self.plant_id}')
            if not selected_plants:
                _status(f'No plant found with plant_id={self.plant_id}')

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
                    f'REPROCESS: {plant_identifier} in checkpoint but missing geography row; re-queueing'
                )
            queued.append(plant)
        _status(f'Queued {len(queued)} plants; skipped {skipped} from checkpoint')

        if not queued:
            ordered_records = _ordered_records(plants, records_by_plant_id)
            if self.verify_only:
                _status('Verify-only mode: no files were written')
                return ordered_records
            _status(f'Writing geography output: {self.output_path}')
            save_json(self.output_path, ordered_records)
            _status('Geography enrichment complete')
            return ordered_records

        client = self._build_anthropic_client()
        claude_enabled = client is not None
        batch_contexts: list[dict[str, Any]] = []
        processed = 0
        fallback_count = 0

        def _commit_records(records: list[dict[str, Any]]) -> None:
            nonlocal processed, fallback_count
            for record in records:
                plant_id = record['plant_id']
                records_by_plant_id[plant_id] = record
                processed += 1
                if not record['availability_regions'] and not record['outdoor_suitable_climates']:
                    fallback_count += 1
                _status(
                    f"  RESULT: {plant_id} availability={len(record['availability_regions'])} "
                    f"climates={record['outdoor_suitable_climates']} "
                    f"invasive={len(record['invasive_in_regions'])}"
                )
                if not self.verify_only:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'  CHECKPOINT: marked {plant_id} as completed')

        execution_error: Exception | None = None
        try:
            for idx, plant in enumerate(queued, start=1):
                plant_id = plant['plant_id']
                taxonomy_row = taxonomy_lookup.get(plant_id, {})
                care_row = care_lookup.get(plant_id, {})
                scientific_name = select_scientific_name(plant, taxonomy_row)
                _status(f'[{idx}/{len(queued)}] Processing {plant_id} - {scientific_name}')

                gbif_signal: dict[str, int] = {}
                try:
                    country_counts = fetch_gbif_country_counts(
                        scientific_name,
                        facet_limit=self.gbif_facet_limit,
                    )
                    gbif_signal = map_country_counts_to_regions(country_counts)
                    positive = threshold_region_signal(gbif_signal, self.gbif_threshold)
                    _status(
                        f"  GBIF: countries={len(country_counts)} "
                        f"region_signal={gbif_signal} positive={positive}"
                    )
                except RateLimitError as exc:
                    log_error(
                        COMPONENT_NAME,
                        plant_id,
                        f'GBIF rate limited: retry_after={exc.retry_after}',
                    )
                    _status(
                        f'  GBIF: rate limited for {plant_id}; using empty signal (retry_after={exc.retry_after})'
                    )
                    positive = []
                except Exception as exc:  # pragma: no cover - defensive catch
                    log_error(COMPONENT_NAME, plant_id, f'GBIF request failed: {exc}')
                    _status(f'  GBIF: failed for {plant_id}; using empty signal')
                    positive = []

                batch_contexts.append(
                    build_context_record(
                        plant=plant,
                        scientific_name=scientific_name,
                        taxonomy_row=taxonomy_row,
                        care_row=care_row,
                        gbif_signal=gbif_signal,
                        gbif_positive_regions=positive,
                        gbif_facet_limit=self.gbif_facet_limit,
                    )
                )

                should_flush = (
                    len(batch_contexts) >= self.batch_size
                    or idx == len(queued)
                )
                if should_flush:
                    batch_copy = list(batch_contexts)
                    batch_contexts = []
                    if not claude_enabled:
                        records = [
                            build_default_record(
                                context['plant_id'],
                                context['scientific_name'],
                                context.get('gbif_signal') or {},
                                source=SOURCE_GBIF_ONLY,
                                evidence_urls=[context.get('gbif_query_url')],
                            )
                            for context in batch_copy
                        ]
                    else:
                        try:
                            records = self._flush_batch(client, batch_copy)
                        except Exception as exc:
                            _status('Claude batch failed; writing fallback records for this batch')
                            for context in batch_copy:
                                log_error(
                                    COMPONENT_NAME,
                                    context['plant_id'],
                                    f'Claude batch failed: {exc}',
                                )
                            records = [
                                build_default_record(
                                    context['plant_id'],
                                    context['scientific_name'],
                                    context.get('gbif_signal') or {},
                                    source=SOURCE_GBIF_ONLY,
                                    evidence_urls=[context.get('gbif_query_url')],
                                )
                                for context in batch_copy
                            ]
                    _commit_records(records)

                if self.request_delay_seconds > 0 and idx < len(queued):
                    time.sleep(self.request_delay_seconds)
        except Exception as exc:
            execution_error = exc
            _status('Geography run interrupted; writing partial output before re-raising error')

        ordered_records = _ordered_records(plants, records_by_plant_id)
        _status(
            f'GEOGRAPHY {mode}: processed={processed}, '
            f'fallback_like={fallback_count}, skipped={skipped}'
        )
        if self.verify_only:
            _status('Verify-only mode: no files were written')
            if execution_error is not None:
                raise execution_error
            return ordered_records

        _status(f'Writing geography output: {self.output_path}')
        save_json(self.output_path, ordered_records)
        _status('Geography enrichment complete')
        if execution_error is not None:
            raise execution_error
        return ordered_records


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    care_input: str = DEFAULT_CARE_PATH,
    output_path: str = DEFAULT_OUTPUT_PATH,
    only_missing: bool = False,
    plant_id: str | None = None,
    verify_only: bool = False,
    model: str = DEFAULT_MODEL,
    batch_size: int = DEFAULT_BATCH_SIZE,
    gbif_threshold: int = DEFAULT_GBIF_THRESHOLD,
    gbif_facet_limit: int = DEFAULT_GBIF_FACET_LIMIT,
    request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
    anthropic_api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Programmatic entry-point for geography enrichment."""
    enricher = GeographyEnricher(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        care_input=care_input,
        output_path=output_path,
        only_missing=only_missing,
        plant_id=plant_id,
        verify_only=verify_only,
        model=model,
        batch_size=batch_size,
        gbif_threshold=gbif_threshold,
        gbif_facet_limit=gbif_facet_limit,
        request_delay_seconds=request_delay_seconds,
        anthropic_api_key=anthropic_api_key,
    )
    return enricher.execute()


def main() -> None:
    """CLI wrapper for geography enrichment."""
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
        help='Path for geography output JSON',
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
        '--model',
        default=DEFAULT_MODEL,
        help='Anthropic model id for geography reasoning',
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=DEFAULT_BATCH_SIZE,
        help='Plants per Claude request (default 5)',
    )
    parser.add_argument(
        '--gbif-threshold',
        type=int,
        default=DEFAULT_GBIF_THRESHOLD,
        help='Region positive-signal threshold (count must be > threshold)',
    )
    parser.add_argument(
        '--gbif-facet-limit',
        type=int,
        default=DEFAULT_GBIF_FACET_LIMIT,
        help='GBIF country facet limit per query',
    )
    parser.add_argument(
        '--request-delay-seconds',
        type=int,
        default=DEFAULT_REQUEST_DELAY_SECONDS,
        help='Delay between per-plant GBIF requests',
    )
    args = parser.parse_args()

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        care_input=args.care_input,
        output_path=args.output,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        verify_only=args.verify_only,
        model=args.model,
        batch_size=max(1, args.batch_size),
        gbif_threshold=max(0, args.gbif_threshold),
        gbif_facet_limit=max(1, args.gbif_facet_limit),
        request_delay_seconds=max(0, args.request_delay_seconds),
    )


if __name__ == '__main__':
    main()
