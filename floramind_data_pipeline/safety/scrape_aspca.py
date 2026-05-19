"""Fetch plant pet-toxicity data from ASPCA pages."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from copy import deepcopy
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (  # noqa: E402
    _PROJECT_ROOT,
    fuzzy_match,
    get_with_retry,
    load_checkpoint,
    load_json,
    log_error,
    mark_completed,
    normalize_name,
    save_json,
)

COMPONENT_NAME = 'safety'
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_LOOKUP_PATH = os.path.join(_PROJECT_ROOT, 'safety', 'aspca_lookup.json')
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'safety', 'safety.json')

ASPCA_CATS_LIST_URL = 'https://www.aspca.org/pet-care/animal-poison-control/cats-plant-list'
ASPCA_DOGS_LIST_URL = 'https://www.aspca.org/pet-care/animal-poison-control/dogs-plant-list'
ASPCA_BASE_URL = 'https://www.aspca.org'
ASPCA_LIST_SOURCE_URLS = [ASPCA_CATS_LIST_URL, ASPCA_DOGS_LIST_URL]
DEFAULT_REQUEST_DELAY_SECONDS = 10
FUZZY_SCI_THRESHOLD = 90
FUZZY_COMMON_THRESHOLD = 85
TOXICITY_VALUES = {'Yes', 'No', 'Unknown'}

DEFAULT_HEADERS = {
    'User-Agent': 'FloraMindDataPipeline/1.0 (contact@floramind.app)',
    'Accept': 'text/html,application/xhtml+xml',
}

KNOWN_TOXIC = [
    ('Monstera deliciosa', 'cats', 'Yes'),
    ('Spathiphyllum wallisii', 'cats', 'Yes'),
    ('Zantedeschia aethiopica', 'cats', 'Yes'),
    ('Nerium oleander', 'cats', 'Yes'),
    ('Lilium longiflorum', 'cats', 'Yes'),
]

KNOWN_SAFE = [
    ('Chlorophytum comosum', 'cats', 'No'),
    ('Chamaedorea elegans', 'cats', 'No'),
    ('Phalaenopsis amabilis', 'cats', 'No'),
    ('Nephrolepis exaltata', 'cats', 'No'),
    ('Calathea orbifolia', 'cats', 'No'),
]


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


def normalize_key(name: str | None) -> str:
    if not isinstance(name, str):
        return ''
    cleaned = name.strip().lower()
    cleaned = cleaned.replace('&', ' and ')
    cleaned = re.sub(r'[-_/]+', ' ', cleaned)
    cleaned = re.sub(r'[^a-z0-9\s\.]', ' ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    if not cleaned:
        return ''
    return normalize_name(cleaned)


def _split_csv_names(value: str) -> list[str]:
    if not isinstance(value, str):
        return []
    parts = re.split(r'[;,]', value)
    names: list[str] = []
    for part in parts:
        candidate = part.strip()
        if candidate and candidate not in names:
            names.append(candidate)
    return names


def _dedupe(values: list[str]) -> list[str]:
    deduped: list[str] = []
    for value in values:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned and cleaned not in deduped:
                deduped.append(cleaned)
    return deduped


def _dedupe_urls(values: list[str] | None) -> list[str]:
    deduped: list[str] = []
    for value in values or []:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned and cleaned not in deduped:
                deduped.append(cleaned)
    return deduped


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


def _base_lookup_entry() -> dict[str, Any]:
    return {
        'cats': None,
        'dogs': None,
        'aspca_common_name': None,
        'scientific_names': [],
        'aliases': [],
        'detail_url': None,
        'toxic_principles': None,
    }


def _merge_toxicity_status(existing: str | None, incoming: str | None) -> str | None:
    if incoming is None:
        return existing
    if existing is None:
        return incoming
    if existing == incoming:
        return existing
    # Conservative safety merge: conflict resolves to toxic.
    return 'Yes'


def _merge_lookup_entry(target: dict[str, Any], incoming: dict[str, Any]) -> None:
    target['cats'] = _merge_toxicity_status(target.get('cats'), incoming.get('cats'))
    target['dogs'] = _merge_toxicity_status(target.get('dogs'), incoming.get('dogs'))

    if not target.get('aspca_common_name') and incoming.get('aspca_common_name'):
        target['aspca_common_name'] = incoming['aspca_common_name']
    if not target.get('detail_url') and incoming.get('detail_url'):
        target['detail_url'] = incoming['detail_url']
    if not target.get('toxic_principles') and incoming.get('toxic_principles'):
        target['toxic_principles'] = incoming['toxic_principles']

    target['scientific_names'] = _dedupe(
        list(target.get('scientific_names') or []) + list(incoming.get('scientific_names') or [])
    )
    target['aliases'] = _dedupe(
        list(target.get('aliases') or []) + list(incoming.get('aliases') or [])
    )


def _build_identity_key(item: dict[str, Any]) -> str:
    detail_url = item.get('detail_url')
    if isinstance(detail_url, str) and detail_url:
        return f'url:{detail_url}'
    scientific_names = item.get('scientific_names') or []
    if scientific_names:
        return f"sci:{normalize_key(scientific_names[0])}"
    aliases = item.get('aliases') or []
    if aliases:
        return f"common:{normalize_key(aliases[0])}"
    return f"fallback:{normalize_key(item.get('aspca_common_name') or '')}"


def fetch_html(url: str, headers: dict[str, str] | None = None) -> str:
    response = get_with_retry(url, headers=headers or DEFAULT_HEADERS)
    if response is None:
        raise RuntimeError(f'ASPCA request failed without response: {url}')
    if response.status_code != 200:
        raise RuntimeError(f'ASPCA request failed with status {response.status_code}: {url}')
    return response.text


def parse_list_row(
    row: Any,
    animal: str,
    status_value: str,
) -> dict[str, Any] | None:
    field = row.select_one('.views-field-path .field-content')
    if field is None:
        return None

    link = field.select_one('a')
    if link is None:
        return None

    common_name = link.get_text(' ', strip=True)
    if not common_name:
        return None

    href = link.get('href')
    detail_url = urljoin(ASPCA_BASE_URL, href) if isinstance(href, str) and href else None
    text = field.get_text(' ', strip=True)

    alias_match = re.search(r'\((.*?)\)\s*\|\s*Scientific Names:', text, flags=re.IGNORECASE)
    aliases = _split_csv_names(alias_match.group(1)) if alias_match else []

    scientific_match = re.search(
        r'Scientific Names:\s*(.*?)\s*\|\s*Family:',
        text,
        flags=re.IGNORECASE,
    )
    if not scientific_match:
        scientific_match = re.search(r'Scientific Names:\s*(.*)$', text, flags=re.IGNORECASE)
    scientific_names = _split_csv_names(scientific_match.group(1)) if scientific_match else []

    record = _base_lookup_entry()
    record['aspca_common_name'] = common_name
    record['aliases'] = _dedupe([common_name] + aliases)
    record['scientific_names'] = _dedupe(scientific_names)
    record['detail_url'] = detail_url
    record[animal] = status_value
    return record


def parse_animal_list_page(html: str, animal: str) -> dict[str, list[dict[str, Any]]]:
    soup = BeautifulSoup(html, 'html.parser')
    parsed: dict[str, list[dict[str, Any]]] = {'toxic': [], 'non_toxic': []}

    for view in soup.select('.view'):
        header = view.select_one('.view-header h2')
        if header is None:
            continue

        heading = header.get_text(' ', strip=True).lower()
        status_value = None
        bucket = None

        if f'plants toxic to {animal}' in heading:
            status_value = 'Yes'
            bucket = 'toxic'
        elif f'plants non-toxic to {animal}' in heading:
            status_value = 'No'
            bucket = 'non_toxic'
        else:
            continue

        # ASPCA pages can contain nested ".view" fragments; recursive CSS selectors
        # can leak rows across toxic/non-toxic buckets. Restrict to direct rows.
        view_content = view.select_one('.view-content')
        if view_content is None:
            continue

        for row in view_content.find_all('div', recursive=False):
            row_classes = row.get('class') or []
            if 'views-row' not in row_classes:
                continue
            parsed_row = parse_list_row(row, animal, status_value)
            if parsed_row is not None:
                parsed[bucket].append(parsed_row)

    return parsed


def _index_lookup_entry(
    index: dict[str, dict[str, Any]],
    key: str,
    entry: dict[str, Any],
) -> None:
    if not key:
        return
    if key not in index:
        index[key] = deepcopy(entry)
        return
    _merge_lookup_entry(index[key], entry)


def build_lookup(
    request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
    headers: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    headers = headers or DEFAULT_HEADERS
    combined_by_identity: dict[str, dict[str, Any]] = {}

    sources = (
        ('cats', ASPCA_CATS_LIST_URL),
        ('dogs', ASPCA_DOGS_LIST_URL),
    )

    for index, (animal, url) in enumerate(sources):
        _status(f'Lookup build: fetching {animal} list from {url}')
        html = fetch_html(url, headers=headers)
        parsed = parse_animal_list_page(html, animal)

        toxic_items = parsed['toxic']
        non_toxic_items = parsed['non_toxic']
        _status(
            f'Lookup build: parsed {len(toxic_items)} toxic and '
            f'{len(non_toxic_items)} non-toxic {animal} records'
        )

        for item in toxic_items + non_toxic_items:
            identity = _build_identity_key(item)
            target = combined_by_identity.get(identity)
            if target is None:
                combined_by_identity[identity] = deepcopy(item)
            else:
                _merge_lookup_entry(target, item)

        if index < len(sources) - 1 and request_delay_seconds > 0:
            _status(f'Lookup build: waiting {request_delay_seconds}s before next ASPCA request')
            time.sleep(request_delay_seconds)

    if not combined_by_identity:
        raise RuntimeError('ASPCA parsing returned zero records; page structure may have changed.')

    by_scientific_name: dict[str, dict[str, Any]] = {}
    by_common_name: dict[str, dict[str, Any]] = {}

    for entry in combined_by_identity.values():
        for scientific_name in entry.get('scientific_names', []):
            _index_lookup_entry(by_scientific_name, normalize_key(scientific_name), entry)
        for common_name in entry.get('aliases', []):
            _index_lookup_entry(by_common_name, normalize_key(common_name), entry)
        _index_lookup_entry(by_common_name, normalize_key(entry.get('aspca_common_name')), entry)

    _status(
        f"Lookup build: indexed {len(by_scientific_name)} scientific and "
        f"{len(by_common_name)} common-name keys"
    )
    return {
        'by_scientific_name': by_scientific_name,
        'by_common_name': by_common_name,
    }


def _resolve_entry_toxicity(entry: dict[str, Any] | None, animal: str) -> str:
    if entry is None:
        return 'Unknown'
    value = entry.get(animal)
    if value in {'Yes', 'No'}:
        return value
    return 'Unknown'


def _select_primary_scientific(plant: dict[str, Any], taxonomy_row: dict[str, Any]) -> str:
    accepted = taxonomy_row.get('accepted_scientific_name')
    if isinstance(accepted, str) and accepted.strip():
        return accepted.strip()
    raw = plant.get('scientific_name')
    return raw.strip() if isinstance(raw, str) else ''


def resolve_lookup_match(
    plant: dict[str, Any],
    taxonomy_row: dict[str, Any],
    lookup: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    by_scientific = lookup.get('by_scientific_name', {})
    by_common = lookup.get('by_common_name', {})
    if not isinstance(by_scientific, dict) or not isinstance(by_common, dict):
        return (None, None, None)

    primary_scientific = _select_primary_scientific(plant, taxonomy_row)
    primary_scientific_key = normalize_key(primary_scientific)

    if primary_scientific_key and primary_scientific_key in by_scientific:
        return (by_scientific[primary_scientific_key], 'exact_scientific', primary_scientific_key)

    synonyms = taxonomy_row.get('synonyms')
    if isinstance(synonyms, list):
        for synonym in synonyms:
            key = normalize_key(synonym if isinstance(synonym, str) else '')
            if key and key in by_scientific:
                return (by_scientific[key], 'synonym', key)

    if primary_scientific_key:
        matched_sci = fuzzy_match(
            primary_scientific_key,
            list(by_scientific.keys()),
            threshold=FUZZY_SCI_THRESHOLD,
        )
        if matched_sci:
            return (by_scientific[matched_sci], 'fuzzy_scientific', matched_sci)

    common_name = plant.get('common_name')
    common_key = normalize_key(common_name if isinstance(common_name, str) else '')
    if common_key:
        matched_common = fuzzy_match(
            common_key,
            list(by_common.keys()),
            threshold=FUZZY_COMMON_THRESHOLD,
        )
        if matched_common:
            return (by_common[matched_common], 'fuzzy_common', matched_common)

    return (None, None, None)


def build_safety_record(
    plant: dict[str, Any],
    matched_entry: dict[str, Any] | None,
    match_type: str | None,
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    cats = _resolve_entry_toxicity(matched_entry, 'cats')
    dogs = _resolve_entry_toxicity(matched_entry, 'dogs')
    detail_url = matched_entry.get('detail_url') if isinstance(matched_entry, dict) else None
    urls = _dedupe_urls((evidence_urls or []) + ([detail_url] if isinstance(detail_url, str) else []))

    record = {
        'plant_id': plant['plant_id'],
        'scientific_name': plant.get('scientific_name'),
        'toxicity_to_cats': cats,
        'toxicity_to_dogs': dogs,
        'aspca_match_type': match_type,
        'aspca_common_name': matched_entry.get('aspca_common_name') if matched_entry else None,
        '_evidence_urls': urls,
        '_aspca_found': matched_entry is not None,
    }
    return record


def _validate_toxicity_enum(record: dict[str, Any]) -> None:
    for field in ('toxicity_to_cats', 'toxicity_to_dogs'):
        value = record.get(field)
        if value not in TOXICITY_VALUES:
            raise ValueError(f'Invalid toxicity value in {field}: {value}')


def _resolve_scientific_for_known(
    scientific_name: str,
    lookup: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    key = normalize_key(scientific_name)
    by_scientific = lookup.get('by_scientific_name', {})
    if key in by_scientific:
        return by_scientific[key]

    genus = key.split(' ')[0] if key else ''
    if genus:
        for variant in (genus, f'{genus} sp.', f'{genus} spp.', f'{genus} spp'):
            variant_key = normalize_key(variant)
            if variant_key and variant_key in by_scientific:
                return by_scientific[variant_key]

    matched = fuzzy_match(key, list(by_scientific.keys()), threshold=FUZZY_SCI_THRESHOLD)
    if matched:
        return by_scientific.get(matched)

    if genus:
        for variant in (genus, f'{genus} sp.', f'{genus} spp.', f'{genus} spp'):
            variant_key = normalize_key(variant)
            matched_variant = fuzzy_match(
                variant_key,
                list(by_scientific.keys()),
                threshold=FUZZY_SCI_THRESHOLD,
            )
            if matched_variant:
                return by_scientific.get(matched_variant)

    return None


def run_known_set_validation(lookup: dict[str, dict[str, Any]]) -> None:
    _status('TEST MODE: validating known toxic plants')
    for scientific_name, animal, expected in KNOWN_TOXIC:
        entry = _resolve_scientific_for_known(scientific_name, lookup)
        actual = _resolve_entry_toxicity(entry, animal)
        if actual != expected:
            _status(
                f"TEST FAIL: {scientific_name} expected {animal}={expected} but got {actual}"
            )
            raise SystemExit(1)

    _status('TEST MODE: validating known safe plants')
    for scientific_name, animal, expected in KNOWN_SAFE:
        entry = _resolve_scientific_for_known(scientific_name, lookup)
        actual = _resolve_entry_toxicity(entry, animal)
        if actual != expected:
            _status(
                f"TEST FAIL: {scientific_name} expected {animal}={expected} but got {actual}"
            )
            raise SystemExit(1)

    _status('TEST MODE: all known safety checks passed')


def _print_summary(
    mode: str,
    processed: int,
    found: int,
    unknown: int,
    skipped: int,
) -> None:
    _status(
        f'SAFETY {mode}: processed={processed}, found={found}, '
        f'unknown={unknown}, skipped={skipped}'
    )


class SafetyFetcher:
    """Programmatic ASPCA safety fetcher for stitching or CLI use."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        lookup_output: str = DEFAULT_LOOKUP_PATH,
        output_path: str = DEFAULT_OUTPUT_PATH,
        only_missing: bool = False,
        plant_id: str | None = None,
        rebuild_lookup: bool = False,
        test_mode: bool = False,
        skip_test_gate: bool = False,
        request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
        verify_only: bool = False,
    ) -> None:
        self.plant_list_input = plant_list_input
        self.taxonomy_input = taxonomy_input
        self.lookup_output = lookup_output
        self.output_path = output_path
        self.only_missing = only_missing
        self.plant_id = plant_id
        self.rebuild_lookup = rebuild_lookup
        self.test_mode = test_mode
        self.skip_test_gate = skip_test_gate
        self.request_delay_seconds = request_delay_seconds
        self.verify_only = verify_only

    def _load_or_build_lookup(self) -> dict[str, dict[str, Any]]:
        should_build = self.rebuild_lookup or self.test_mode or not os.path.exists(self.lookup_output)
        if should_build:
            lookup = build_lookup(request_delay_seconds=self.request_delay_seconds)
            if not self.verify_only:
                _status(f'Writing ASPCA lookup output: {self.lookup_output}')
                save_json(self.lookup_output, lookup)
            else:
                _status('Verify-only mode: lookup build not written to disk')
            return lookup

        _status(f'Loading existing ASPCA lookup: {self.lookup_output}')
        lookup = load_json(self.lookup_output)
        if not isinstance(lookup, dict):
            raise ValueError(f'Lookup JSON must be an object: {self.lookup_output}')
        return lookup

    def execute(self) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        plants = load_json(self.plant_list_input)
        if not isinstance(plants, list):
            raise ValueError(f'Plant list input must be a list: {self.plant_list_input}')

        taxonomy_records = load_json(self.taxonomy_input)
        if not isinstance(taxonomy_records, list):
            raise ValueError(f'Taxonomy input must be a list: {self.taxonomy_input}')

        mode = 'TEST' if self.test_mode else ('VERIFY ONLY' if self.verify_only else 'RUN')
        _status(f'Starting ASPCA safety fetch {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Lookup output: {self.lookup_output}')
        _status(f'Output path: {self.output_path}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'plant_id={self.plant_id}, '
            f'rebuild_lookup={self.rebuild_lookup}, '
            f'test={self.test_mode}, '
            f'skip_test_gate={self.skip_test_gate}, '
            f'verify_only={self.verify_only}, '
            f'request_delay_seconds={self.request_delay_seconds}'
        )

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        lookup = self._load_or_build_lookup()
        taxonomy_lookup = build_taxonomy_lookup(taxonomy_records)
        _status(
            f"Loaded {len(plants)} plants and {len(taxonomy_lookup)} taxonomy rows"
        )

        if self.skip_test_gate and not self.test_mode:
            _status('WARNING: --skip-test-gate enabled; this should only be used for debugging')
        else:
            run_known_set_validation(lookup)
            if self.test_mode:
                _status('Test mode complete')
                return lookup, []

        if self.test_mode:
            _status('Test mode complete')
            return lookup, []

        existing_records = load_existing_json(self.output_path, [])
        records_by_plant_id = _records_by_plant_id(
            existing_records if isinstance(existing_records, list) else []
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
                    _status(f'SKIP: {plant_identifier} already in checkpoint')
                    continue
                _status(
                    f'REPROCESS: {plant_identifier} in checkpoint but missing safety row; re-queueing'
                )
            to_process.append(plant)

        _status(f'Queued {len(to_process)} plants; skipped {skipped} from checkpoint')

        processed = 0
        found = 0
        unknown = 0

        for index, plant in enumerate(to_process):
            plant_id = plant['plant_id']
            scientific_name = plant.get('scientific_name')
            _status(f'[{index + 1}/{len(to_process)}] Processing {plant_id} - {scientific_name}')

            taxonomy_row = taxonomy_lookup.get(plant_id, {})
            matched_entry, match_type, match_key = resolve_lookup_match(plant, taxonomy_row, lookup)

            if matched_entry is None:
                _status('  MATCH: not found in ASPCA lookup')
                log_error(
                    COMPONENT_NAME,
                    plant_id,
                    f'No ASPCA match for {scientific_name}',
                )
            else:
                _status(f'  MATCH: {match_type} (key={match_key})')

            record = build_safety_record(
                plant,
                matched_entry,
                match_type,
                evidence_urls=ASPCA_LIST_SOURCE_URLS,
            )
            _validate_toxicity_enum(record)
            records_by_plant_id[plant_id] = record
            _status(
                f"  RESULT: cats={record['toxicity_to_cats']}, "
                f"dogs={record['toxicity_to_dogs']}, "
                f"_aspca_found={record['_aspca_found']}"
            )

            processed += 1
            if record['_aspca_found']:
                found += 1
            if record['toxicity_to_cats'] == 'Unknown' or record['toxicity_to_dogs'] == 'Unknown':
                unknown += 1

            if not self.verify_only:
                mark_completed(plant_id, COMPONENT_NAME)
                _status(f'  CHECKPOINT: marked {plant_id} as completed')

        ordered_records = _ordered_records(plants, records_by_plant_id)
        _print_summary(mode, processed, found, unknown, skipped)

        if self.verify_only:
            _status('Verify-only mode: no files were written')
            return lookup, ordered_records

        _status(f'Writing safety output: {self.output_path}')
        save_json(self.output_path, ordered_records)
        _status('Safety fetch run complete')
        return lookup, ordered_records


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    lookup_output: str = DEFAULT_LOOKUP_PATH,
    output_path: str = DEFAULT_OUTPUT_PATH,
    only_missing: bool = False,
    plant_id: str | None = None,
    rebuild_lookup: bool = False,
    test_mode: bool = False,
    skip_test_gate: bool = False,
    request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
    verify_only: bool = False,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Programmatic entry-point for ASPCA safety fetch."""
    fetcher = SafetyFetcher(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        lookup_output=lookup_output,
        output_path=output_path,
        only_missing=only_missing,
        plant_id=plant_id,
        rebuild_lookup=rebuild_lookup,
        test_mode=test_mode,
        skip_test_gate=skip_test_gate,
        request_delay_seconds=request_delay_seconds,
        verify_only=verify_only,
    )
    return fetcher.execute()


def main() -> None:
    """CLI wrapper for ASPCA safety fetch."""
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
        '--lookup-output',
        default=DEFAULT_LOOKUP_PATH,
        help='Path for ASPCA lookup JSON',
    )
    parser.add_argument(
        '--output',
        default=DEFAULT_OUTPUT_PATH,
        help='Path for safety output JSON',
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
        '--rebuild-lookup',
        action='store_true',
        help='Rebuild ASPCA lookup from source pages before matching',
    )
    parser.add_argument(
        '--test',
        action='store_true',
        help='Run mandatory known-plant validation gate and exit',
    )
    parser.add_argument(
        '--skip-test-gate',
        action='store_true',
        help='Skip known-plant validation (debug only; not recommended)',
    )
    parser.add_argument(
        '--request-delay-seconds',
        type=int,
        default=DEFAULT_REQUEST_DELAY_SECONDS,
        help='Delay between ASPCA source page requests',
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='Fetch and match without writing output/checkpoint files',
    )
    args = parser.parse_args()

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        lookup_output=args.lookup_output,
        output_path=args.output,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        rebuild_lookup=args.rebuild_lookup,
        test_mode=args.test,
        skip_test_gate=args.skip_test_gate,
        request_delay_seconds=max(0, args.request_delay_seconds),
        verify_only=args.verify_only,
    )


if __name__ == '__main__':
    main()
