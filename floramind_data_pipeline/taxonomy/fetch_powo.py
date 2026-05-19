"""Fetch and reconcile FloraMind taxonomy data from POWO."""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import time
from typing import Any
from urllib.parse import quote, urlencode

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from utils import (
    RateLimitError,
    _PROJECT_ROOT,
    get_with_retry,
    load_checkpoint,
    load_json,
    log_error,
    mark_completed,
    save_json,
)

COMPONENT_NAME = 'taxonomy'
DEFAULT_INPUT_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
NAME_CHANGES_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'name_changes.json')
POWO_SEARCH_URL = 'https://powo.science.kew.org/api/2/search'
POWO_TAXON_URL = 'https://powo.science.kew.org/api/2/taxon'
REQUEST_DELAY_SECONDS = 1
POWO_HEADERS = {
    'User-Agent': 'FloraMindDataPipeline/1.0',
    'Accept': 'application/json',
}


def load_existing_json(path: str, default: list[dict] | dict) -> list[dict] | dict:
    """Load JSON if present, otherwise return the provided default."""
    if os.path.exists(path):
        return load_json(path)
    return default


def build_search_params(scientific_name: str) -> dict[str, str]:
    """Build POWO search parameters for one scientific name."""
    return {
        'q': scientific_name,
        'f': 'accepted,species',
        'perPage': '25',
        'cursor': '*',
    }


def build_search_url(scientific_name: str) -> str:
    return f"{POWO_SEARCH_URL}?{urlencode(build_search_params(scientific_name))}"


def build_taxon_url(fq_id: str) -> str:
    encoded_fq_id = quote(fq_id, safe='')
    return f"{POWO_TAXON_URL}/{encoded_fq_id}?{urlencode({'fields': 'distribution'})}"


def _dedupe_urls(values: list[str] | None) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        if not isinstance(value, str):
            continue
        cleaned = value.strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        output.append(cleaned)
    return output


def _status(message: str) -> None:
    """Print a progress/status line immediately."""
    print(message, flush=True)


def _normalize_name_field(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        name = value.get('name')
        if isinstance(name, str):
            return name
    return None


def _extract_accepted_fq_id(result: dict[str, Any]) -> str | None:
    """Pull an accepted fqId from varying POWO-like payload shapes."""
    direct_keys = ('acceptedFqId', 'accepted_fq_id', 'acceptedNameUsageID')
    for key in direct_keys:
        value = result.get(key)
        if isinstance(value, str) and value:
            return value

    accepted = result.get('accepted')
    if isinstance(accepted, dict):
        for key in ('fqId', 'id'):
            value = accepted.get(key)
            if isinstance(value, str) and value:
                return value

    accepted_name = result.get('accepted_name')
    if isinstance(accepted_name, dict):
        for key in ('fqId', 'id'):
            value = accepted_name.get(key)
            if isinstance(value, str) and value:
                return value

    synonym_of = result.get('synonymOf')
    if isinstance(synonym_of, dict):
        for key in ('fqId', 'id'):
            value = synonym_of.get(key)
            if isinstance(value, str) and value:
                return value

    return None


def resolve_search_match(results: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Resolve the best POWO search match for a plant."""
    for result in results:
        if result.get('accepted') is True:
            fq_id = result.get('fqId') or result.get('id')
            if fq_id:
                return {
                    'search_result': result,
                    'accepted_fq_id': fq_id,
                    'matched_via_synonym': False,
                }

    for result in results:
        accepted_fq_id = _extract_accepted_fq_id(result)
        fallback_fq_id = result.get('fqId') or result.get('id')
        if accepted_fq_id or fallback_fq_id:
            return {
                'search_result': result,
                'accepted_fq_id': accepted_fq_id or fallback_fq_id,
                'matched_via_synonym': True,
            }

    return None


def search_powo(scientific_name: str) -> dict[str, Any] | None:
    """Search POWO and return the resolved best-match search payload."""
    response = get_with_retry(
        POWO_SEARCH_URL,
        params=build_search_params(scientific_name),
        headers=POWO_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None

    payload = response.json()
    results = payload.get('results', [])
    if not isinstance(results, list):
        return None
    return resolve_search_match(results)


def fetch_taxon(fq_id: str) -> dict[str, Any] | None:
    """Fetch a single POWO taxon payload by fqId."""
    encoded_fq_id = quote(fq_id, safe='')
    response = get_with_retry(
        f'{POWO_TAXON_URL}/{encoded_fq_id}',
        params={'fields': 'distribution'},
        headers=POWO_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    return response.json()


def extract_native_distribution(taxon_payload: dict[str, Any]) -> list[str]:
    """Flatten native TDWG codes from a POWO taxon payload."""
    distribution = taxon_payload.get('distribution')
    if not isinstance(distribution, dict):
        return []

    native_entries = distribution.get('natives', [])
    if not isinstance(native_entries, list):
        return []

    codes: list[str] = []
    for entry in native_entries:
        if not isinstance(entry, dict):
            continue
        code = entry.get('tdwgCode') or entry.get('code')
        if isinstance(code, str) and code and code not in codes:
            codes.append(code)
    return codes


def extract_synonyms(taxon_payload: dict[str, Any]) -> list[str]:
    """Flatten synonym names from a POWO taxon payload."""
    synonym_entries = taxon_payload.get('synonyms', [])
    if not isinstance(synonym_entries, list):
        return []

    synonyms: list[str] = []
    for entry in synonym_entries:
        name = _normalize_name_field(entry)
        if name and name not in synonyms:
            synonyms.append(name)
    return synonyms


def build_taxonomy_record(
    plant: dict[str, Any],
    taxon_payload: dict[str, Any],
    accepted_name: str,
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    """Build one taxonomy output record."""
    family = _normalize_name_field(taxon_payload.get('family'))
    genus = _normalize_name_field(taxon_payload.get('genus'))
    powo_id = taxon_payload.get('fqId') or taxon_payload.get('id')

    return {
        'plant_id': plant['plant_id'],
        'scientific_name': plant['scientific_name'],
        'accepted_scientific_name': accepted_name,
        'family': family,
        'genus': genus,
        'powo_id': powo_id,
        'native_distribution': extract_native_distribution(taxon_payload),
        'synonyms': extract_synonyms(taxon_payload),
        '_powo_found': True,
        '_name_changed': accepted_name != plant['scientific_name'],
        '_evidence_urls': _dedupe_urls(evidence_urls),
    }


def build_not_found_record(
    plant: dict[str, Any],
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    """Build a fallback taxonomy record for unresolved plants."""
    return {
        'plant_id': plant['plant_id'],
        'scientific_name': plant['scientific_name'],
        'accepted_scientific_name': None,
        'family': None,
        'genus': None,
        'powo_id': None,
        'native_distribution': [],
        'synonyms': [],
        '_powo_found': False,
        '_name_changed': False,
        '_evidence_urls': _dedupe_urls(evidence_urls),
    }


def build_name_change_record(
    plant_id: str,
    our_name: str,
    powo_accepted: str,
) -> dict[str, str]:
    """Build one name-change record."""
    timestamp = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    return {
        'plant_id': plant_id,
        'our_name': our_name,
        'powo_accepted': powo_accepted,
        'timestamp': timestamp.replace('+00:00', 'Z'),
    }


def upsert_record(records_by_plant_id: dict[str, dict[str, Any]], record: dict[str, Any]) -> None:
    """Insert or replace a record keyed by plant_id."""
    records_by_plant_id[record['plant_id']] = record


def process_plant(
    plant: dict[str, Any],
    taxonomy_records: dict[str, dict[str, Any]],
    name_change_records: dict[str, dict[str, Any]],
) -> bool:
    """Process one plant against POWO and update in-memory outputs."""
    search_url = build_search_url(plant['scientific_name'])
    search_match = search_powo(plant['scientific_name'])
    if search_match is None:
        _status(
            f"  NOT FOUND: no usable POWO match for {plant['plant_id']} "
            f"({plant['scientific_name']})"
        )
        log_error(
            COMPONENT_NAME,
            plant['plant_id'],
            f"POWO search returned no usable match for {plant['scientific_name']}",
        )
        upsert_record(taxonomy_records, build_not_found_record(plant, [search_url]))
        return False

    taxon_url = build_taxon_url(search_match['accepted_fq_id'])
    taxon_payload = fetch_taxon(search_match['accepted_fq_id'])
    if taxon_payload is None:
        _status(
            f"  ERROR: taxon lookup failed for {plant['plant_id']} "
            f"({plant['scientific_name']})"
        )
        log_error(
            COMPONENT_NAME,
            plant['plant_id'],
            f"POWO taxon lookup failed for {plant['scientific_name']}",
        )
        upsert_record(taxonomy_records, build_not_found_record(plant, [search_url, taxon_url]))
        return False

    accepted_name = _normalize_name_field(taxon_payload.get('name'))
    if not accepted_name:
        accepted_name = _normalize_name_field(search_match['search_result'].get('name'))
    if not accepted_name:
        _status(
            f"  ERROR: accepted name missing in taxon payload for {plant['plant_id']} "
            f"({plant['scientific_name']})"
        )
        log_error(
            COMPONENT_NAME,
            plant['plant_id'],
            f"POWO taxon lookup returned no accepted name for {plant['scientific_name']}",
        )
        upsert_record(taxonomy_records, build_not_found_record(plant, [search_url, taxon_url]))
        return False

    record = build_taxonomy_record(
        plant,
        taxon_payload,
        accepted_name,
        evidence_urls=[search_url, taxon_url],
    )
    upsert_record(taxonomy_records, record)

    if record['_name_changed']:
        _status(
            f"  FOUND: accepted name changed from '{plant['scientific_name']}' "
            f"to '{accepted_name}'"
        )
        change_record = build_name_change_record(
            plant['plant_id'],
            plant['scientific_name'],
            accepted_name,
        )
        upsert_record(name_change_records, change_record)
    else:
        _status(f"  FOUND: accepted name '{accepted_name}'")
        name_change_records.pop(plant['plant_id'], None)

    return True


def apply_name_updates(
    plants: list[dict[str, Any]],
    taxonomy_records: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Apply accepted-name updates and powo_verified flags to the plant list."""
    updated_plants: list[dict[str, Any]] = []
    for plant in plants:
        updated = dict(plant)
        taxonomy_record = taxonomy_records.get(plant['plant_id'])
        if taxonomy_record and taxonomy_record['_powo_found']:
            updated['scientific_name'] = taxonomy_record['accepted_scientific_name']
            updated['powo_verified'] = True
        else:
            updated.setdefault('powo_verified', False)
        updated_plants.append(updated)
    return updated_plants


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
        plant_id = plant['plant_id']
        record = records_by_plant_id.get(plant_id)
        if record is not None:
            ordered.append(record)
            seen.add(plant_id)

    for plant_id in sorted(records_by_plant_id):
        if plant_id not in seen:
            ordered.append(records_by_plant_id[plant_id])

    return ordered


def _print_summary(
    processed: int,
    found: int,
    changed: int,
    skipped: int,
    verify_only: bool,
) -> None:
    mode = 'VERIFY ONLY' if verify_only else 'RUN'
    print(
        f"POWO {mode}: processed={processed}, found={found}, "
        f"name_changes={changed}, skipped={skipped}"
    )


def run(
    input_path: str = DEFAULT_INPUT_PATH,
    verify_only: bool = False,
    only_missing: bool = False,
    plant_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Process plants against POWO and persist taxonomy outputs when enabled."""
    plants = load_json(input_path)
    if not isinstance(plants, list):
        raise ValueError(f'Plant list input must be a list: {input_path}')

    mode = 'VERIFY ONLY' if verify_only else 'RUN'
    _status(f"Starting POWO {mode}")
    _status(f"Input: {input_path}")
    _status(f"Loaded {len(plants)} plants from input")

    if not verify_only:
        os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

    taxonomy_records = _records_by_plant_id(
        load_existing_json(TAXONOMY_PATH, [])
    )
    name_change_records = _records_by_plant_id(
        load_existing_json(NAME_CHANGES_PATH, [])
    )

    completed = load_checkpoint(COMPONENT_NAME) if not verify_only else set()

    selected_plants = plants
    if plant_id is not None:
        selected_plants = [plant for plant in plants if plant['plant_id'] == plant_id]
        _status(f"Plant filter: {plant_id}")
        if not selected_plants:
            _status(f"No plant found with plant_id={plant_id}")

    skipped = 0
    to_process: list[dict[str, Any]] = []
    for plant in selected_plants:
        plant_identifier = plant['plant_id']
        has_existing_row = plant_identifier in taxonomy_records
        if not verify_only and plant_identifier in completed:
            if has_existing_row:
                skipped += 1
                _status(
                    f"SKIP: {plant_identifier} ({plant['scientific_name']}) "
                    "already present in checkpoint"
                )
                continue
            _status(
                f"REPROCESS: {plant_identifier} in checkpoint but missing taxonomy row; "
                're-queueing'
            )
        to_process.append(plant)

    _status(
        f"Queued {len(to_process)} plants for processing; "
        f"skipped {skipped} from checkpoint"
    )

    processed = 0
    found = 0
    for index, plant in enumerate(to_process):
        _status(
            f"[{index + 1}/{len(to_process)}] Processing {plant['plant_id']} "
            f"- {plant['scientific_name']}"
        )
        resolved = process_plant(plant, taxonomy_records, name_change_records)
        processed += 1
        if resolved:
            found += 1

        if not verify_only:
            mark_completed(plant['plant_id'], COMPONENT_NAME)
            _status(f"  CHECKPOINT: marked {plant['plant_id']} as completed")

        if index < len(to_process) - 1:
            _status(f"  WAIT: sleeping {REQUEST_DELAY_SECONDS}s before next plant")
            time.sleep(REQUEST_DELAY_SECONDS)

    ordered_taxonomy_records = _ordered_records(plants, taxonomy_records)
    ordered_name_change_records = _ordered_records(plants, name_change_records)
    changed = sum(1 for record in ordered_taxonomy_records if record['_name_changed'])

    _print_summary(processed, found, changed, skipped, verify_only)

    if verify_only:
        _status("Verify-only mode: no files were written")
        return ordered_taxonomy_records, ordered_name_change_records

    _status(f"Writing taxonomy output: {TAXONOMY_PATH}")
    save_json(TAXONOMY_PATH, ordered_taxonomy_records)
    _status(f"Writing name changes output: {NAME_CHANGES_PATH}")
    save_json(NAME_CHANGES_PATH, ordered_name_change_records)

    updated_plants = apply_name_updates(plants, taxonomy_records)
    _status(f"Updating plant list with accepted names: {input_path}")
    save_json(input_path, updated_plants)
    _status("POWO run complete")
    return ordered_taxonomy_records, ordered_name_change_records


def main() -> None:
    """Run the POWO taxonomy fetch CLI."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--input',
        default=DEFAULT_INPUT_PATH,
        help='Path to the source plant_list JSON',
    )
    parser.add_argument(
        '--verify-only',
        action='store_true',
        help='Query POWO and report findings without writing files',
    )
    parser.add_argument(
        '--only-missing',
        action='store_true',
        help='Resume mode alias; process only plants missing from the checkpoint',
    )
    parser.add_argument(
        '--plant-id',
        help='Limit processing to a single plant_id',
    )
    args = parser.parse_args()

    run(
        input_path=args.input,
        verify_only=args.verify_only,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
    )


if __name__ == '__main__':
    main()
