"""Fetch plant images from iNaturalist with Wikimedia Commons fallback."""

from __future__ import annotations

import argparse
import os
import re
import sys
import time
from io import BytesIO
from typing import Any
from urllib.parse import urlencode

from PIL import Image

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

COMPONENT_NAME = 'images'
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
IMAGE_DIR = os.path.join(_PROJECT_ROOT, 'images', 'images')
IMAGE_INDEX_PATH = os.path.join(_PROJECT_ROOT, 'images', 'image_index.json')

INAT_TAXA_URL = 'https://api.inaturalist.org/v1/taxa'
INAT_TAXON_URL = 'https://api.inaturalist.org/v1/taxa/{taxon_id}'
WIKI_API_URL = 'https://commons.wikimedia.org/w/api.php'

REQUEST_DELAY_SECONDS = 1
MAX_ATTEMPTS = 3
MIN_WIDTH = 600
MIN_HEIGHT = 400

ACCEPTABLE_LICENSES = {'cc0', 'cc-by', 'cc-by-sa', 'cc-by-nc', 'cc-by-nc-sa'}
LICENSE_MATCH_ORDER = ('cc-by-nc-sa', 'cc-by-nc', 'cc-by-sa', 'cc-by', 'cc0')
REJECTED_KEYWORDS = ('dead', 'diseased', 'dried', 'herbarium', 'pressing', 'skeleton')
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


def _strip_html(value: str) -> str:
    no_tags = re.sub(r'<[^>]+>', '', value or '')
    return re.sub(r'\s+', ' ', no_tags).strip()


def _safe_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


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


def _build_inat_taxa_url(scientific_name: str) -> str:
    return f"{INAT_TAXA_URL}?{urlencode({'q': scientific_name, 'rank': 'species', 'per_page': '5'})}"


def _build_inat_taxon_url(taxon_id: int | str) -> str:
    return f"{INAT_TAXON_URL.format(taxon_id=taxon_id)}?{urlencode({'per_page': '1'})}"


def _build_wiki_pageimages_url(title: str) -> str:
    return (
        f"{WIKI_API_URL}?"
        f"{urlencode({'action': 'query', 'titles': title, 'prop': 'pageimages', 'pithumbsize': '800', 'pilicense': 'any', 'format': 'json'})}"
    )


def _build_wiki_search_url(term: str, limit: int = 5) -> str:
    return (
        f"{WIKI_API_URL}?"
        f"{urlencode({'action': 'query', 'generator': 'search', 'gsrsearch': term, 'gsrnamespace': '6', 'gsrlimit': str(limit), 'prop': 'imageinfo', 'iiprop': 'url|size|extmetadata|mime', 'iiurlwidth': '1200', 'format': 'json'})}"
    )


def normalize_license(value: Any) -> str | None:
    if value is None:
        return None
    normalized = _strip_html(str(value)).strip().lower()
    if not normalized:
        return None
    normalized = normalized.replace('_', '-')
    normalized = normalized.replace(' ', '-')
    normalized = re.sub(r'-+', '-', normalized)
    if 'all-rights-reserved' in normalized or 'all rights reserved' in normalized:
        return 'all-rights-reserved'
    if 'cc-by-nd' in normalized or 'cc-by-nc-nd' in normalized:
        return 'cc-by-nd'
    for candidate in LICENSE_MATCH_ORDER:
        if candidate in normalized:
            return candidate
    return normalized


def is_license_allowed(source: str, license_value: Any) -> bool:
    normalized = normalize_license(license_value)
    if not normalized:
        return False
    if normalized == 'all-rights-reserved':
        return False
    if normalized.startswith('cc-by-nd') or normalized.startswith('cc-by-nc-nd'):
        return False
    return any(normalized.startswith(allowed) for allowed in ACCEPTABLE_LICENSES)


def quality_failure_reason(
    width: int | None,
    height: int | None,
    candidate_text: str,
    reject_keywords: tuple[str, ...] = REJECTED_KEYWORDS,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
) -> str | None:
    normalized_text = (candidate_text or '').lower()
    for keyword in reject_keywords:
        if keyword in normalized_text:
            return f"rejected keyword '{keyword}'"
    if width is not None and height is not None:
        if width < min_width or height < min_height:
            return f'image too small ({width}x{height})'
    return None


def is_quality_ok(
    width: int | None,
    height: int | None,
    candidate_text: str,
    reject_keywords: tuple[str, ...] = REJECTED_KEYWORDS,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
) -> bool:
    return quality_failure_reason(
        width,
        height,
        candidate_text,
        reject_keywords,
        min_width=min_width,
        min_height=min_height,
    ) is None


def choose_best_candidate(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        candidates,
        key=lambda candidate: (
            1 if (candidate.get('width') or 0) > (candidate.get('height') or 0) else 0,
            (candidate.get('width') or 0) * (candidate.get('height') or 0),
        ),
        reverse=True,
    )


def build_not_found_index_record(
    plant_id: str,
    scientific_name: str,
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'image_url': None,
        'local_path': None,
        'source': None,
        'license': None,
        'attribution': None,
        'width': None,
        'height': None,
        '_evidence_urls': _dedupe_urls(evidence_urls),
        '_image_found': False,
    }


def build_found_index_record(
    plant_id: str,
    scientific_name: str,
    image_url: str,
    local_path: str,
    source: str,
    license_value: str | None,
    attribution: str | None,
    width: int,
    height: int,
    evidence_urls: list[str] | None = None,
) -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'image_url': image_url,
        'local_path': local_path,
        'source': source,
        'license': normalize_license(license_value),
        'attribution': attribution,
        'width': width,
        'height': height,
        '_evidence_urls': _dedupe_urls(evidence_urls),
        '_image_found': True,
    }


def upsert_index_record(records_by_plant_id: dict[str, dict[str, Any]], record: dict[str, Any]) -> None:
    records_by_plant_id[record['plant_id']] = record


def search_inat_taxa(scientific_name: str) -> dict[str, Any] | None:
    response = get_with_retry(
        INAT_TAXA_URL,
        params={'q': scientific_name, 'rank': 'species', 'per_page': '5'},
        headers=DEFAULT_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    payload = response.json()
    results = payload.get('results', [])
    if not isinstance(results, list) or not results:
        return None

    target = scientific_name.strip().lower()
    for result in results:
        if isinstance(result, dict) and str(result.get('name', '')).lower() == target:
            return result
    if isinstance(results[0], dict):
        return results[0]
    return None


def fetch_inat_taxon_details(taxon_id: int | str) -> dict[str, Any] | None:
    response = get_with_retry(
        INAT_TAXON_URL.format(taxon_id=taxon_id),
        params={'per_page': '1'},
        headers=DEFAULT_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    payload = response.json()
    results = payload.get('results', [])
    if isinstance(results, list) and results and isinstance(results[0], dict):
        return results[0]
    return None


def _inat_photo_url(photo: dict[str, Any]) -> str | None:
    for key in ('original_url', 'large_url', 'medium_url', 'small_url', 'square_url'):
        value = photo.get(key)
        if isinstance(value, str) and value:
            return value

    url = photo.get('url')
    if isinstance(url, str) and url:
        for size in ('square', 'small', 'medium', 'large'):
            url = url.replace(f'/{size}.', '/original.')
        return url
    return None


def extract_inat_candidates(taxon_payload: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def add_photo(photo: dict[str, Any], label: str) -> None:
        photo_id = str(photo.get('id') or photo.get('uuid') or _inat_photo_url(photo))
        if not photo_id or photo_id in seen_ids:
            return
        url = _inat_photo_url(photo)
        if not url:
            return
        seen_ids.add(photo_id)
        dimensions = photo.get('original_dimensions', {})
        width = _safe_int(dimensions.get('width')) if isinstance(dimensions, dict) else None
        height = _safe_int(dimensions.get('height')) if isinstance(dimensions, dict) else None
        width = width or _safe_int(photo.get('width'))
        height = height or _safe_int(photo.get('height'))
        attribution = photo.get('attribution')
        license_value = photo.get('license_code')
        candidates.append({
            'source': 'iNaturalist',
            'url': url,
            'license': license_value,
            'attribution': attribution if isinstance(attribution, str) else None,
            'width': width,
            'height': height,
            'candidate_text': f'{url} {attribution or ""} {label}',
        })

    default_photo = taxon_payload.get('default_photo')
    if isinstance(default_photo, dict):
        add_photo(default_photo, 'default_photo')

    taxon_photos = taxon_payload.get('taxon_photos', [])
    if isinstance(taxon_photos, list):
        for entry in taxon_photos:
            if isinstance(entry, dict):
                photo = entry.get('photo', entry)
                if isinstance(photo, dict):
                    add_photo(photo, 'taxon_photos')

    if len(candidates) <= 1:
        return candidates
    return [candidates[0]] + choose_best_candidate(candidates[1:])


def query_wiki_pageimages(title: str) -> dict[str, Any] | None:
    response = get_with_retry(
        WIKI_API_URL,
        params={
            'action': 'query',
            'titles': title,
            'prop': 'pageimages',
            'pithumbsize': '800',
            'pilicense': 'any',
            'format': 'json',
        },
        headers=DEFAULT_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    return response.json()


def search_wiki_file_candidates(term: str, limit: int = 5) -> dict[str, Any] | None:
    response = get_with_retry(
        WIKI_API_URL,
        params={
            'action': 'query',
            'generator': 'search',
            'gsrsearch': term,
            'gsrnamespace': '6',
            'gsrlimit': str(limit),
            'prop': 'imageinfo',
            'iiprop': 'url|size|extmetadata|mime',
            'iiurlwidth': '1200',
            'format': 'json',
        },
        headers=DEFAULT_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    return response.json()


def fetch_wiki_file_info(file_title: str) -> dict[str, Any] | None:
    response = get_with_retry(
        WIKI_API_URL,
        params={
            'action': 'query',
            'titles': file_title,
            'prop': 'imageinfo',
            'iiprop': 'url|size|extmetadata|mime',
            'iiurlwidth': '1200',
            'format': 'json',
        },
        headers=DEFAULT_HEADERS,
    )
    if response is None or response.status_code != 200:
        return None
    return response.json()


def _wiki_pages(payload: dict[str, Any]) -> list[dict[str, Any]]:
    query = payload.get('query', {})
    if not isinstance(query, dict):
        return []
    pages = query.get('pages', {})
    if not isinstance(pages, dict):
        return []
    return [page for page in pages.values() if isinstance(page, dict)]


def _wiki_extmetadata_value(extmetadata: dict[str, Any], key: str) -> str | None:
    value = extmetadata.get(key)
    if isinstance(value, dict):
        raw = value.get('value')
    else:
        raw = value
    if isinstance(raw, str):
        stripped = _strip_html(raw)
        if stripped:
            return stripped
    return None


def _wiki_license_and_attribution(extmetadata: dict[str, Any]) -> tuple[str | None, str | None]:
    license_value = (
        _wiki_extmetadata_value(extmetadata, 'LicenseShortName')
        or _wiki_extmetadata_value(extmetadata, 'License')
        or _wiki_extmetadata_value(extmetadata, 'UsageTerms')
    )
    attribution = (
        _wiki_extmetadata_value(extmetadata, 'Attribution')
        or _wiki_extmetadata_value(extmetadata, 'Artist')
        or _wiki_extmetadata_value(extmetadata, 'Credit')
    )
    return license_value, attribution


def extract_wiki_candidates(payload: dict[str, Any]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for page in _wiki_pages(payload):
        title = page.get('title', '')
        image_info_list = page.get('imageinfo', [])
        if not isinstance(image_info_list, list):
            continue
        for image_info in image_info_list:
            if not isinstance(image_info, dict):
                continue
            url = image_info.get('thumburl') or image_info.get('url')
            if not isinstance(url, str) or not url:
                continue
            if url.lower().endswith('.svg'):
                continue
            mime = image_info.get('mime')
            if isinstance(mime, str) and mime.lower() == 'image/svg+xml':
                continue

            width = _safe_int(image_info.get('thumbwidth')) or _safe_int(image_info.get('width'))
            height = _safe_int(image_info.get('thumbheight')) or _safe_int(image_info.get('height'))
            extmetadata = image_info.get('extmetadata', {})
            if not isinstance(extmetadata, dict):
                extmetadata = {}
            license_value, attribution = _wiki_license_and_attribution(extmetadata)

            candidates.append({
                'source': 'Wikimedia Commons',
                'url': url,
                'license': license_value,
                'attribution': attribution,
                'width': width,
                'height': height,
                'candidate_text': f'{title} {url} {license_value or ""} {attribution or ""}',
            })
    return choose_best_candidate(candidates)


def fetch_wikimedia_candidates(search_term: str) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    exact_payload = query_wiki_pageimages(search_term)
    if isinstance(exact_payload, dict):
        for page in _wiki_pages(exact_payload):
            pageimage = page.get('pageimage')
            if isinstance(pageimage, str) and pageimage:
                file_payload = fetch_wiki_file_info(f'File:{pageimage}')
                if isinstance(file_payload, dict):
                    candidates.extend(extract_wiki_candidates(file_payload))

    if candidates:
        return choose_best_candidate(candidates)

    search_payload = search_wiki_file_candidates(search_term)
    if isinstance(search_payload, dict):
        candidates.extend(extract_wiki_candidates(search_payload))
    return choose_best_candidate(candidates)


def download_binary(url: str) -> bytes | None:
    response = get_with_retry(url, headers=DEFAULT_HEADERS)
    if response is None or response.status_code != 200:
        return None
    return response.content


def get_image_dimensions(image_bytes: bytes) -> tuple[int, int]:
    with Image.open(BytesIO(image_bytes)) as image:
        return image.size


def save_image_as_jpg(path: str, image_bytes: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with Image.open(BytesIO(image_bytes)) as image:
        converted = image.convert('RGB')
        converted.save(path, format='JPEG', quality=90, optimize=True)


def _resolve_search_terms(
    plant: dict[str, Any],
    taxonomy_lookup: dict[str, dict[str, Any]],
) -> list[str]:
    plant_id = plant['plant_id']
    taxonomy_record = taxonomy_lookup.get(plant_id, {})
    terms = [
        taxonomy_record.get('accepted_scientific_name'),
        plant.get('scientific_name'),
        plant.get('common_name'),
    ]
    deduped: list[str] = []
    for term in terms:
        if isinstance(term, str):
            cleaned = term.strip()
            if cleaned and cleaned not in deduped:
                deduped.append(cleaned)
    return deduped


def _candidate_download_and_validate(
    candidate: dict[str, Any],
    min_width: int,
    min_height: int,
) -> tuple[bytes | None, int | None, int | None, str | None]:
    metadata_reason = quality_failure_reason(
        candidate.get('width'),
        candidate.get('height'),
        candidate.get('candidate_text', ''),
        min_width=min_width,
        min_height=min_height,
    )
    if metadata_reason:
        return None, None, None, metadata_reason

    image_bytes = download_binary(candidate['url'])
    if image_bytes is None:
        return None, None, None, 'download failed'

    try:
        width, height = get_image_dimensions(image_bytes)
    except Exception as exc:  # noqa: BLE001
        return None, None, None, f'could not parse image: {exc}'

    final_reason = quality_failure_reason(
        width,
        height,
        candidate.get('candidate_text', ''),
        min_width=min_width,
        min_height=min_height,
    )
    if final_reason:
        return None, width, height, final_reason
    return image_bytes, width, height, None


def _attempt_candidates(
    plant: dict[str, Any],
    scientific_name: str,
    candidates: list[dict[str, Any]],
    index_records: dict[str, dict[str, Any]],
    attempts_used: int,
    max_attempts: int,
    min_width: int,
    min_height: int,
    evidence_urls: list[str] | None = None,
) -> tuple[bool, int]:
    for candidate in candidates:
        if attempts_used >= max_attempts:
            break

        license_value = candidate.get('license')
        source = candidate['source']
        if not is_license_allowed(source, license_value):
            _status(
                f"  {source}: rejected candidate due to license={license_value!r} "
                f"for {plant['plant_id']}"
            )
            continue

        attempts_used += 1
        _status(
            f"  {source}: attempt {attempts_used}/{max_attempts} with {candidate['url']}"
        )
        image_bytes, width, height, failure_reason = _candidate_download_and_validate(
            candidate,
            min_width=min_width,
            min_height=min_height,
        )
        if failure_reason:
            _status(f"  {source}: rejected candidate ({failure_reason})")
            continue

        local_rel_path = os.path.join('images', 'images', f"{plant['plant_id']}.jpg")
        local_abs_path = os.path.join(_PROJECT_ROOT, local_rel_path)
        save_image_as_jpg(local_abs_path, image_bytes)
        _status(f"  SAVED: {local_abs_path}")

        record = build_found_index_record(
            plant_id=plant['plant_id'],
            scientific_name=scientific_name,
            image_url=candidate['url'],
            local_path=local_rel_path,
            source=source,
            license_value=license_value,
            attribution=candidate.get('attribution'),
            width=width or 0,
            height=height or 0,
            evidence_urls=(evidence_urls or []) + [candidate['url']],
        )
        upsert_index_record(index_records, record)
        _status(
            f"  FOUND: source={source}, license={record['license']}, "
            f"size={record['width']}x{record['height']}"
        )
        return True, attempts_used

    return False, attempts_used


def process_plant(
    plant: dict[str, Any],
    taxonomy_lookup: dict[str, dict[str, Any]],
    index_records: dict[str, dict[str, Any]],
    max_attempts: int = MAX_ATTEMPTS,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
) -> bool:
    search_terms = _resolve_search_terms(plant, taxonomy_lookup)
    if not search_terms:
        search_terms = [plant['scientific_name']]
    primary_name = search_terms[0]
    _status(f"  SEARCH TERMS: {', '.join(search_terms)}")

    attempts_used = 0
    evidence_urls: list[str] = []

    inat_taxon: dict[str, Any] | None = None
    for term in search_terms:
        evidence_urls.append(_build_inat_taxa_url(term))
        _status(f"  iNaturalist: searching '{term}'")
        inat_taxon = search_inat_taxa(term)
        if inat_taxon is not None:
            _status(f"  iNaturalist: matched taxon id={inat_taxon.get('id')}")
            break
    if inat_taxon is not None:
        if inat_taxon.get('id') is not None:
            evidence_urls.append(_build_inat_taxon_url(inat_taxon.get('id')))
        details = fetch_inat_taxon_details(inat_taxon.get('id')) or inat_taxon
        inat_candidates = extract_inat_candidates(details)
        _status(f"  iNaturalist: {len(inat_candidates)} candidate(s)")
        found, attempts_used = _attempt_candidates(
            plant=plant,
            scientific_name=primary_name,
            candidates=inat_candidates,
            index_records=index_records,
            attempts_used=attempts_used,
            max_attempts=max_attempts,
            min_width=min_width,
            min_height=min_height,
            evidence_urls=evidence_urls,
        )
        if found:
            return True
    else:
        _status('  iNaturalist: no usable taxa result')

    if attempts_used >= max_attempts:
        _status('  Wikimedia Commons: skipped because max attempts reached')
    else:
        _status('  Wikimedia Commons: fallback start')
        for term in search_terms:
            evidence_urls.append(_build_wiki_pageimages_url(term))
            evidence_urls.append(_build_wiki_search_url(term))
            wiki_candidates = fetch_wikimedia_candidates(term)
            _status(f"  Wikimedia Commons: {len(wiki_candidates)} candidate(s) for '{term}'")
            found, attempts_used = _attempt_candidates(
                plant=plant,
                scientific_name=primary_name,
                candidates=wiki_candidates,
                index_records=index_records,
                attempts_used=attempts_used,
                max_attempts=max_attempts,
                min_width=min_width,
                min_height=min_height,
                evidence_urls=evidence_urls,
            )
            if found:
                return True
            if attempts_used >= max_attempts:
                _status('  Wikimedia Commons: max attempts reached')
                break

    _status(f"  NOT FOUND: no acceptable image for {plant['plant_id']}")
    log_error(COMPONENT_NAME, plant['plant_id'], f'No acceptable image found for {primary_name}')
    upsert_index_record(
        index_records,
        build_not_found_index_record(
            plant['plant_id'],
            primary_name,
            evidence_urls=evidence_urls,
        ),
    )
    return False


def _taxonomy_lookup(taxonomy_records: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {
        record['plant_id']: record
        for record in taxonomy_records
        if isinstance(record, dict) and 'plant_id' in record
    }


def _print_summary(processed: int, found: int, skipped: int) -> None:
    print(f'IMAGE RUN: processed={processed}, found={found}, skipped={skipped}')


def _run_pipeline(
    taxonomy_input: str,
    plant_list_input: str,
    only_missing: bool,
    plant_id: str | None,
    max_attempts: int,
    min_width: int,
    min_height: int,
) -> list[dict[str, Any]]:
    taxonomy_records = load_json(taxonomy_input)
    if not isinstance(taxonomy_records, list):
        raise ValueError(f'Taxonomy input must be a list: {taxonomy_input}')
    plants = load_json(plant_list_input)
    if not isinstance(plants, list):
        raise ValueError(f'Plant list input must be a list: {plant_list_input}')

    os.makedirs(IMAGE_DIR, exist_ok=True)

    index_records = _records_by_plant_id(load_existing_json(IMAGE_INDEX_PATH, []))
    taxonomy_lookup = _taxonomy_lookup(taxonomy_records)
    completed = load_checkpoint(COMPONENT_NAME)

    _status('Starting image fetch RUN')
    _status(f'Taxonomy input: {taxonomy_input}')
    _status(f'Plant list input: {plant_list_input}')
    _status(f'Quality gate: min_width={min_width}, min_height={min_height}')
    _status(f'Loaded {len(plants)} plants, {len(index_records)} existing index records')
    if only_missing:
        _status('Resume mode: --only-missing enabled (checkpoint skips active)')

    selected_plants = plants
    if plant_id:
        selected_plants = [plant for plant in plants if plant.get('plant_id') == plant_id]
        _status(f'Plant filter: {plant_id}')
        if not selected_plants:
            _status(f'No plant found with plant_id={plant_id}')

    queued: list[dict[str, Any]] = []
    skipped = 0
    for plant in selected_plants:
        plant_key = plant.get('plant_id')
        existing_record = index_records.get(plant_key)
        has_existing_row = isinstance(existing_record, dict)
        should_retry_not_found = (
            isinstance(existing_record, dict)
            and existing_record.get('_image_found') is False
        )

        if plant_key in completed and not should_retry_not_found:
            if has_existing_row:
                skipped += 1
                _status(
                    f"SKIP: {plant['plant_id']} ({plant.get('scientific_name')}) already in checkpoint"
                )
                continue
            _status(
                f"REPROCESS: {plant['plant_id']} in checkpoint but missing image index row; re-queueing"
            )

        if plant_key in completed and should_retry_not_found:
            _status(
                f"RETRY: {plant['plant_id']} is checkpointed but previous "
                '_image_found=false, retrying'
            )
        queued.append(plant)

    _status(f'Queued {len(queued)} plants; skipped {skipped} from checkpoint')

    processed = 0
    found = 0
    for index, plant in enumerate(queued):
        _status(
            f"[{index + 1}/{len(queued)}] Processing {plant['plant_id']} - "
            f"{plant.get('scientific_name')}"
        )
        try:
            was_found = process_plant(
                plant=plant,
                taxonomy_lookup=taxonomy_lookup,
                index_records=index_records,
                max_attempts=max_attempts,
                min_width=min_width,
                min_height=min_height,
            )
        except RateLimitError:
            _status('RATE LIMITED: stopping run to preserve state')
            raise

        processed += 1
        if was_found:
            found += 1

        mark_completed(plant['plant_id'], COMPONENT_NAME)
        _status(f"  CHECKPOINT: marked {plant['plant_id']} as completed")

        if index < len(queued) - 1:
            _status(f'  WAIT: sleeping {REQUEST_DELAY_SECONDS}s before next plant')
            time.sleep(REQUEST_DELAY_SECONDS)

    ordered_index = _ordered_records(plants, index_records)
    _status(f'Writing image index output: {IMAGE_INDEX_PATH}')
    save_json(IMAGE_INDEX_PATH, ordered_index)
    _status('Image fetch run complete')
    _print_summary(processed, found, skipped)
    return ordered_index


class ImageFetcher:
    """Programmatic image fetcher wrapper for pipeline orchestration."""

    def __init__(
        self,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        only_missing: bool = False,
        plant_id: str | None = None,
        max_attempts: int = MAX_ATTEMPTS,
        min_width: int = MIN_WIDTH,
        min_height: int = MIN_HEIGHT,
    ) -> None:
        self.taxonomy_input = taxonomy_input
        self.plant_list_input = plant_list_input
        self.only_missing = only_missing
        self.plant_id = plant_id
        self.max_attempts = max_attempts
        self.min_width = min_width
        self.min_height = min_height

    def run(self) -> list[dict[str, Any]]:
        return _run_pipeline(
            taxonomy_input=self.taxonomy_input,
            plant_list_input=self.plant_list_input,
            only_missing=self.only_missing,
            plant_id=self.plant_id,
            max_attempts=self.max_attempts,
            min_width=self.min_width,
            min_height=self.min_height,
        )


def run(
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    only_missing: bool = False,
    plant_id: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    min_width: int = MIN_WIDTH,
    min_height: int = MIN_HEIGHT,
) -> list[dict[str, Any]]:
    fetcher = ImageFetcher(
        taxonomy_input=taxonomy_input,
        plant_list_input=plant_list_input,
        only_missing=only_missing,
        plant_id=plant_id,
        max_attempts=max_attempts,
        min_width=min_width,
        min_height=min_height,
    )
    return fetcher.run()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--taxonomy-input',
        default=DEFAULT_TAXONOMY_PATH,
        help='Path to taxonomy JSON (default: taxonomy/taxonomy.json)',
    )
    parser.add_argument(
        '--plant-list-input',
        default=DEFAULT_PLANT_LIST_PATH,
        help='Path to plant_list JSON (default: plant_list/plant_list.json)',
    )
    parser.add_argument(
        '--only-missing',
        action='store_true',
        help='Resume mode alias; process only plants missing from checkpoint',
    )
    parser.add_argument(
        '--plant-id',
        help='Limit processing to one plant_id',
    )
    parser.add_argument(
        '--max-attempts',
        type=int,
        default=MAX_ATTEMPTS,
        help='Max candidate image attempts per plant (default: 3)',
    )
    parser.add_argument(
        '--min-width',
        type=int,
        default=MIN_WIDTH,
        help='Minimum accepted image width in pixels (default: 600)',
    )
    parser.add_argument(
        '--min-height',
        type=int,
        default=MIN_HEIGHT,
        help='Minimum accepted image height in pixels (default: 400)',
    )
    args = parser.parse_args()

    run(
        taxonomy_input=args.taxonomy_input,
        plant_list_input=args.plant_list_input,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        max_attempts=args.max_attempts,
        min_width=args.min_width,
        min_height=args.min_height,
    )


if __name__ == '__main__':
    main()
