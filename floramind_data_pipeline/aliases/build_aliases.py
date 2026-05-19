"""Build plant aliases from taxonomy synonyms, GBIF vernacular names, and Claude."""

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
    RateLimitError,
    _PROJECT_ROOT,
    fuzzy_match,
    get_with_retry,
    load_checkpoint,
    load_json,
    log_error,
    mark_completed,
    save_json,
)

COMPONENT_NAME = 'aliases'
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, 'aliases', 'aliases.json')
DEFAULT_PROMPTS_DIR = os.path.join(_PROJECT_ROOT, 'aliases', 'prompts')
DEFAULT_PROMPT_TEMPLATE = os.path.join(DEFAULT_PROMPTS_DIR, 'cultivar_trade_template.txt')

DEFAULT_HAIKU_MODEL = 'claude-haiku-4-5'
DEFAULT_PAGE_LIMIT = 200
DEFAULT_REQUEST_DELAY_SECONDS = 1
DEFAULT_MAX_TOKENS = 700

GBIF_SPECIES_MATCH_URL = 'https://api.gbif.org/v1/species/match'
GBIF_SPECIES_SEARCH_URL = 'https://api.gbif.org/v1/species'
GBIF_VERNACULAR_NAMES_URL_TMPL = 'https://api.gbif.org/v1/species/{usage_key}/vernacularNames'
GBIF_HEADERS = {
    'User-Agent': 'FloraMindDataPipeline/1.0 (contact@floramind.app)',
    'Accept': 'application/json',
}

ALIAS_TYPES = {
    'regional_common',
    'old_scientific',
    'cultivar',
    'trade_name',
}
CLAUDE_ALIAS_TYPES = {'cultivar', 'trade_name'}
LOCALES_ALLOWED = {
    'scientific',
    'en-general',
    'en-IN',
    'en-GB',
    'en-US',
    'en-AU',
    'de-DE',
    'fr-FR',
    'es-ES',
    'pt-PT',
    'nl-NL',
    'ar',
    'zh',
}
CLAUDE_LOCALES_ALLOWED = {'en-general', 'en-IN', 'en-GB', 'en-US', 'en-AU'}

LANGUAGE_NORMALIZATION = {
    'en': 'en',
    'eng': 'en',
    'hi': 'hi',
    'hin': 'hi',
    'de': 'de',
    'deu': 'de',
    'ger': 'de',
    'fr': 'fr',
    'fra': 'fr',
    'fre': 'fr',
    'es': 'es',
    'spa': 'es',
    'pt': 'pt',
    'por': 'pt',
    'nl': 'nl',
    'nld': 'nl',
    'dut': 'nl',
    'ar': 'ar',
    'ara': 'ar',
    'zh': 'zh',
    'zho': 'zh',
    'chi': 'zh',
}
LANGUAGE_LOCALE_MAP = {
    'de': 'de-DE',
    'fr': 'fr-FR',
    'es': 'es-ES',
    'pt': 'pt-PT',
    'nl': 'nl-NL',
    'ar': 'ar',
    'zh': 'zh',
}
SUPPORTED_LANGUAGES = {'en', 'hi', 'de', 'fr', 'es', 'pt', 'nl', 'ar', 'zh'}
EN_COUNTRY_LOCALE_MAP = {
    'IN': 'en-IN',
    'GB': 'en-GB',
    'US': 'en-US',
    'AU': 'en-AU',
}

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


def _clean_string(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = re.sub(r'\s+', ' ', value).strip()
    return cleaned or None


def _append_evidence_url(target: list[str], url: str | None) -> None:
    if not isinstance(url, str):
        return
    cleaned = url.strip()
    if cleaned and cleaned not in target:
        target.append(cleaned)


def _build_gbif_match_url(scientific_name: str) -> str:
    return f"{GBIF_SPECIES_MATCH_URL}?{urlencode({'name': scientific_name})}"


def _build_gbif_species_search_url(scientific_name: str) -> str:
    return f"{GBIF_SPECIES_SEARCH_URL}?{urlencode({'name': scientific_name, 'limit': 5})}"


def _build_gbif_vernacular_url(usage_key: int, page_limit: int) -> str:
    return (
        f"{GBIF_VERNACULAR_NAMES_URL_TMPL.format(usage_key=usage_key)}?"
        f"{urlencode({'limit': max(1, min(page_limit, 1000)), 'offset': 0})}"
    )


def _normalize_language(value: Any) -> str | None:
    code = _clean_string(value)
    if code is None:
        return None
    return LANGUAGE_NORMALIZATION.get(code.lower())


def _map_locale(language: str | None, country: Any) -> str | None:
    if language is None:
        return None
    if language not in SUPPORTED_LANGUAGES:
        return None
    if language == 'hi':
        return 'en-IN'
    if language == 'en':
        country_code = _clean_string(country)
        if country_code is not None:
            locale = EN_COUNTRY_LOCALE_MAP.get(country_code.upper())
            if locale is not None:
                return locale
        return 'en-general'
    return LANGUAGE_LOCALE_MAP.get(language)


def _resolve_scientific_name(
    plant: dict[str, Any],
    taxonomy_row: dict[str, Any],
) -> str:
    accepted = taxonomy_row.get('accepted_scientific_name')
    if isinstance(accepted, str) and accepted.strip():
        return accepted.strip()
    name = plant.get('scientific_name')
    return name.strip() if isinstance(name, str) else ''


def _choose_best_species_key(
    results: list[dict[str, Any]],
    target_name: str,
) -> int | None:
    if not results:
        return None
    target = target_name.strip().lower()
    if not target:
        return None

    for row in results:
        if not isinstance(row, dict):
            continue
        key = row.get('key')
        canonical = row.get('canonicalName')
        if isinstance(key, int) and isinstance(canonical, str) and canonical.strip().lower() == target:
            return key

    for row in results:
        if not isinstance(row, dict):
            continue
        key = row.get('key')
        scientific = row.get('scientificName')
        if isinstance(key, int) and isinstance(scientific, str) and scientific.strip().lower().startswith(target):
            return key

    candidates: list[str] = []
    canonical_to_key: dict[str, int] = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        key = row.get('key')
        canonical = row.get('canonicalName')
        if isinstance(key, int) and isinstance(canonical, str) and canonical.strip():
            cand = canonical.strip()
            candidates.append(cand)
            canonical_to_key[cand] = key
    matched = fuzzy_match(target_name, candidates, threshold=88)
    if matched is not None:
        return canonical_to_key.get(matched)

    for row in results:
        if isinstance(row, dict) and isinstance(row.get('key'), int):
            return row['key']
    return None


def resolve_gbif_usage_key(scientific_name: str) -> int | None:
    if not scientific_name:
        return None

    response = get_with_retry(
        GBIF_SPECIES_MATCH_URL,
        params={'name': scientific_name},
        headers=GBIF_HEADERS,
    )
    if response is not None and response.status_code == 200:
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        match_type = str(payload.get('matchType') or '').upper()
        usage_key = payload.get('usageKey')
        if match_type != 'NONE' and isinstance(usage_key, int):
            return usage_key

    fallback = get_with_retry(
        GBIF_SPECIES_SEARCH_URL,
        params={'name': scientific_name, 'limit': 5},
        headers=GBIF_HEADERS,
    )
    if fallback is None or fallback.status_code != 200:
        return None
    try:
        payload = fallback.json()
    except ValueError:
        return None
    results = payload.get('results')
    if not isinstance(results, list):
        return None
    return _choose_best_species_key(results, scientific_name)


def fetch_gbif_vernacular_names(
    usage_key: int,
    page_limit: int = DEFAULT_PAGE_LIMIT,
) -> list[dict[str, Any]]:
    if not isinstance(usage_key, int):
        return []

    output: list[dict[str, Any]] = []
    offset = 0
    limit = max(1, min(page_limit, 1000))

    # Safety upper bound for paging loops.
    for _ in range(100):
        response = get_with_retry(
            GBIF_VERNACULAR_NAMES_URL_TMPL.format(usage_key=usage_key),
            params={'limit': limit, 'offset': offset},
            headers=GBIF_HEADERS,
        )
        if response is None or response.status_code != 200:
            return output
        try:
            payload = response.json()
        except ValueError:
            return output

        rows = payload.get('results')
        if not isinstance(rows, list):
            return output
        output.extend([row for row in rows if isinstance(row, dict)])

        end = bool(payload.get('endOfRecords'))
        if end or not rows:
            return output
        next_offset = payload.get('offset')
        next_limit = payload.get('limit')
        if isinstance(next_offset, int) and isinstance(next_limit, int) and next_limit > 0:
            offset = next_offset + next_limit
        else:
            offset += limit
    return output


def _split_vernacular_name(raw_name: str) -> list[str]:
    cleaned = _clean_string(raw_name)
    if cleaned is None:
        return []
    parts = [part.strip() for part in re.split(r'[,;/]+', cleaned) if part.strip()]
    if not parts:
        return []
    deduped: list[str] = []
    seen: set[str] = set()
    for part in parts:
        key = part.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(part)
    return deduped


def build_alias_prompt(
    template: str,
    scientific_name: str,
    common_name: str | None,
    region: str | None,
) -> str:
    return (
        template
        .replace('{scientific_name}', scientific_name)
        .replace('{common_name}', common_name or '')
        .replace('{region}', region or '')
    )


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
        return []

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
        arr = _parse(cleaned[start:end + 1])
        if arr is not None:
            return arr

    start_obj = cleaned.find('{')
    end_obj = cleaned.rfind('}')
    if start_obj != -1 and end_obj != -1 and end_obj > start_obj:
        obj = _parse(cleaned[start_obj:end_obj + 1])
        if obj is not None:
            return obj
    return []


def call_claude_aliases(
    client: Any,
    model: str,
    prompt: str,
    max_tokens: int = DEFAULT_MAX_TOKENS,
) -> list[dict[str, Any]]:
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        temperature=0,
        messages=[{'role': 'user', 'content': prompt}],
    )
    text = _extract_text_from_claude_response(response)
    return parse_json_list_from_text(text)


def _load_prompt_template(prompt_template_path: str) -> str:
    if not os.path.exists(prompt_template_path):
        raise FileNotFoundError(f'Prompt template missing: {prompt_template_path}')
    with open(prompt_template_path, 'r', encoding='utf-8') as file:
        content = file.read()
    required = 'A null is correct and expected. A guessed value is a critical error.'
    if required not in content:
        raise ValueError(
            f'Prompt template missing required null-preference sentence: "{required}"'
        )
    return content


class AliasBuilder:
    """Programmatic alias builder for pipeline stitching and CLI execution."""

    def __init__(
        self,
        plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
        taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
        output_path: str = DEFAULT_OUTPUT_PATH,
        prompts_dir: str = DEFAULT_PROMPTS_DIR,
        prompt_template_path: str | None = None,
        only_missing: bool = False,
        plant_id: str | None = None,
        verify_only: bool = False,
        skip_gbif: bool = False,
        skip_claude: bool = False,
        haiku_model: str = DEFAULT_HAIKU_MODEL,
        gbif_page_limit: int = DEFAULT_PAGE_LIMIT,
        request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
        anthropic_api_key: str | None = None,
    ) -> None:
        self.plant_list_input = plant_list_input
        self.taxonomy_input = taxonomy_input
        self.output_path = output_path
        self.prompts_dir = prompts_dir
        self.prompt_template_path = (
            prompt_template_path
            if isinstance(prompt_template_path, str) and prompt_template_path
            else os.path.join(prompts_dir, 'cultivar_trade_template.txt')
        )
        self.only_missing = only_missing
        self.plant_id = plant_id
        self.verify_only = verify_only
        self.skip_gbif = skip_gbif
        self.skip_claude = skip_claude
        self.haiku_model = haiku_model
        self.gbif_page_limit = max(1, gbif_page_limit)
        self.request_delay_seconds = max(0, request_delay_seconds)
        self.anthropic_api_key = anthropic_api_key

    def _build_anthropic_client(self) -> Any | None:
        if self.skip_claude:
            return None
        load_dotenv()
        api_key = self.anthropic_api_key or os.getenv('ANTHROPIC_API_KEY')
        if not api_key:
            _status(
                'WARNING: ANTHROPIC_API_KEY not found. '
                'Claude cultivar/trade enrichment will be skipped.'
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
                f'Claude enrichment will be skipped ({exc.__class__.__name__}: {exc})'
            )
            log_error(
                COMPONENT_NAME,
                'system',
                f'Anthropic client init failed: {exc.__class__.__name__}: {exc}',
            )
            return None

    def _build_aliases_for_plant(
        self,
        plant: dict[str, Any],
        taxonomy_row: dict[str, Any],
        prompt_template: str,
        claude_client: Any | None,
    ) -> tuple[list[dict[str, str]], bool, bool, list[str]]:
        plant_id = str(plant.get('plant_id') or '')
        scientific_name = _resolve_scientific_name(plant, taxonomy_row)
        common_name = _clean_string(plant.get('common_name') or '')

        aliases: list[dict[str, str]] = []
        evidence_urls: list[str] = []
        seen_keys: set[tuple[str, str, str]] = set()
        gbif_hit = False
        claude_called = False

        scientific_fold = scientific_name.casefold()
        common_fold = common_name.casefold() if isinstance(common_name, str) and common_name else None

        def add_alias(raw_alias: Any, locale: str, alias_type: str) -> bool:
            alias = _clean_string(raw_alias)
            if alias is None:
                return False
            if locale not in LOCALES_ALLOWED:
                return False
            if alias_type not in ALIAS_TYPES:
                return False
            alias_fold = alias.casefold()
            if alias_fold == scientific_fold:
                return False
            if common_fold is not None and alias_fold == common_fold:
                return False
            key = (alias_fold, locale, alias_type)
            if key in seen_keys:
                return False
            seen_keys.add(key)
            aliases.append(
                {
                    'alias': alias,
                    'locale': locale,
                    'alias_type': alias_type,
                }
            )
            return True

        # 1) Taxonomy synonyms -> old_scientific aliases.
        synonyms = taxonomy_row.get('synonyms')
        synonym_count = 0
        if isinstance(synonyms, list):
            for synonym in synonyms:
                if add_alias(synonym, 'scientific', 'old_scientific'):
                    synonym_count += 1
        _status(f'  SYNONYMS: added={synonym_count}')

        # 2) GBIF vernacular names -> regional_common aliases.
        gbif_added = 0
        if not self.skip_gbif:
            try:
                _append_evidence_url(evidence_urls, _build_gbif_match_url(scientific_name))
                _append_evidence_url(evidence_urls, _build_gbif_species_search_url(scientific_name))
                usage_key = resolve_gbif_usage_key(scientific_name)
                if usage_key is not None:
                    gbif_hit = True
                    _append_evidence_url(
                        evidence_urls,
                        _build_gbif_vernacular_url(usage_key, self.gbif_page_limit),
                    )
                    _status(f'  GBIF: usage_key={usage_key}')
                    vernacular_rows = fetch_gbif_vernacular_names(
                        usage_key,
                        page_limit=self.gbif_page_limit,
                    )
                    _status(f'  GBIF: fetched {len(vernacular_rows)} vernacular row(s)')
                    for row in vernacular_rows:
                        language = _normalize_language(row.get('language'))
                        locale = _map_locale(language, row.get('country'))
                        if locale is None:
                            continue
                        raw_name = row.get('vernacularName')
                        if not isinstance(raw_name, str):
                            continue
                        for name_part in _split_vernacular_name(raw_name):
                            if add_alias(name_part, locale, 'regional_common'):
                                gbif_added += 1
                else:
                    _status('  GBIF: no usage_key match')
            except RateLimitError as exc:
                log_error(
                    COMPONENT_NAME,
                    plant_id,
                    f'GBIF rate limited: retry_after={exc.retry_after}',
                )
                _status(f'  GBIF: rate limited (retry_after={exc.retry_after})')
            except Exception as exc:  # pragma: no cover
                log_error(COMPONENT_NAME, plant_id, f'GBIF fetch failed: {exc}')
                _status('  GBIF: failed, continuing')
        _status(f'  GBIF: aliases_added={gbif_added}')

        # 3) Claude cultivar/trade aliases.
        claude_added = 0
        if claude_client is not None and not self.skip_claude:
            prompt = build_alias_prompt(
                template=prompt_template,
                scientific_name=scientific_name,
                common_name=common_name or '',
                region=_clean_string(plant.get('region')) or '',
            )
            try:
                claude_called = True
                rows = call_claude_aliases(
                    claude_client,
                    self.haiku_model,
                    prompt,
                    max_tokens=DEFAULT_MAX_TOKENS,
                )
                _status(f'  CLAUDE: returned {len(rows)} row(s)')
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    alias_type = _clean_string(row.get('alias_type') or '')
                    locale = _clean_string(row.get('locale') or '')
                    if alias_type not in CLAUDE_ALIAS_TYPES:
                        if alias_type:
                            log_error(COMPONENT_NAME, plant_id, f'Invalid claude alias_type={alias_type!r}')
                        continue
                    if locale not in CLAUDE_LOCALES_ALLOWED:
                        if locale:
                            log_error(COMPONENT_NAME, plant_id, f'Invalid claude locale={locale!r}')
                        continue
                    if add_alias(row.get('alias'), locale, alias_type):
                        claude_added += 1
            except Exception as exc:
                log_error(COMPONENT_NAME, plant_id, f'Claude alias generation failed: {exc}')
                _status('  CLAUDE: failed, continuing')
        _status(f'  CLAUDE: aliases_added={claude_added}')
        _status(f'  TOTAL ALIASES: {len(aliases)}')
        return aliases, gbif_hit, claude_called, evidence_urls

    def execute(self) -> list[dict[str, Any]]:
        plants = load_json(self.plant_list_input)
        if not isinstance(plants, list):
            raise ValueError(f'Plant list input must be a list: {self.plant_list_input}')

        taxonomy_records = load_json(self.taxonomy_input)
        if not isinstance(taxonomy_records, list):
            raise ValueError(f'Taxonomy input must be a list: {self.taxonomy_input}')

        mode = 'VERIFY ONLY' if self.verify_only else 'RUN'
        _status(f'Starting alias build {mode}')
        _status(f'Plant list input: {self.plant_list_input}')
        _status(f'Taxonomy input: {self.taxonomy_input}')
        _status(f'Output path: {self.output_path}')
        _status(f'Prompt template: {self.prompt_template_path}')
        _status(
            'Flags: '
            f'only_missing={self.only_missing}, '
            f'plant_id={self.plant_id}, '
            f'verify_only={self.verify_only}, '
            f'skip_gbif={self.skip_gbif}, '
            f'skip_claude={self.skip_claude}, '
            f'haiku_model={self.haiku_model}, '
            f'gbif_page_limit={self.gbif_page_limit}, '
            f'request_delay_seconds={self.request_delay_seconds}'
        )

        if not self.verify_only:
            os.makedirs(os.path.join(_PROJECT_ROOT, COMPONENT_NAME), exist_ok=True)

        existing_records = load_existing_json(self.output_path, [])
        records_by_plant_id = _records_by_plant_id(
            existing_records if isinstance(existing_records, list) else []
        )
        taxonomy_lookup = _build_lookup(taxonomy_records)
        _status(
            f'Loaded {len(plants)} plants, {len(taxonomy_lookup)} taxonomy rows, '
            f'{len(records_by_plant_id)} existing alias rows'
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
                    f'REPROCESS: {plant_identifier} in checkpoint but missing aliases row; re-queueing'
                )
            queued.append(plant)
        _status(f'Queued {len(queued)} plants; skipped {skipped} from checkpoint')

        if not queued:
            ordered = _ordered_records(plants, records_by_plant_id)
            if self.verify_only:
                _status('Verify-only mode: no files were written')
                return ordered
            _status(f'Writing aliases output: {self.output_path}')
            save_json(self.output_path, ordered)
            _status('Alias build complete')
            return ordered

        claude_client = self._build_anthropic_client()
        prompt_template = ''
        if claude_client is None and not self.skip_claude:
            _status('Claude step disabled for this run (no client)')
        elif claude_client is not None and not self.skip_claude:
            prompt_template = _load_prompt_template(self.prompt_template_path)

        processed = 0
        gbif_hit_count = 0
        claude_called_count = 0
        total_alias_rows = 0
        execution_error: Exception | None = None

        try:
            for idx, plant in enumerate(queued, start=1):
                plant_id = str(plant.get('plant_id') or '')
                taxonomy_row = taxonomy_lookup.get(plant_id, {})
                scientific_name = _resolve_scientific_name(plant, taxonomy_row)
                _status(f'[{idx}/{len(queued)}] Processing {plant_id} - {scientific_name}')

                aliases, gbif_hit, claude_called, evidence_urls = self._build_aliases_for_plant(
                    plant=plant,
                    taxonomy_row=taxonomy_row,
                    prompt_template=prompt_template,
                    claude_client=claude_client,
                )
                if gbif_hit:
                    gbif_hit_count += 1
                if claude_called:
                    claude_called_count += 1
                total_alias_rows += len(aliases)

                records_by_plant_id[plant_id] = {
                    'plant_id': plant_id,
                    'scientific_name': scientific_name,
                    'aliases': aliases,
                    '_evidence_urls': evidence_urls,
                }
                processed += 1

                if not self.verify_only:
                    mark_completed(plant_id, COMPONENT_NAME)
                    _status(f'  CHECKPOINT: marked {plant_id} as completed')

                if self.request_delay_seconds > 0 and idx < len(queued):
                    time.sleep(self.request_delay_seconds)
        except Exception as exc:
            execution_error = exc
            _status('Alias run interrupted; writing partial output before re-raising error')

        ordered_records = _ordered_records(plants, records_by_plant_id)
        _status(
            f'ALIASES {mode}: processed={processed}, skipped={skipped}, '
            f'gbif_hit={gbif_hit_count}, claude_called={claude_called_count}, '
            f'total_alias_rows={total_alias_rows}'
        )
        if self.verify_only:
            _status('Verify-only mode: no files were written')
            if execution_error is not None:
                raise execution_error
            return ordered_records

        _status(f'Writing aliases output: {self.output_path}')
        save_json(self.output_path, ordered_records)
        _status('Alias build complete')
        if execution_error is not None:
            raise execution_error
        return ordered_records


def run(
    plant_list_input: str = DEFAULT_PLANT_LIST_PATH,
    taxonomy_input: str = DEFAULT_TAXONOMY_PATH,
    output_path: str = DEFAULT_OUTPUT_PATH,
    prompts_dir: str = DEFAULT_PROMPTS_DIR,
    prompt_template_path: str | None = None,
    only_missing: bool = False,
    plant_id: str | None = None,
    verify_only: bool = False,
    skip_gbif: bool = False,
    skip_claude: bool = False,
    haiku_model: str = DEFAULT_HAIKU_MODEL,
    gbif_page_limit: int = DEFAULT_PAGE_LIMIT,
    request_delay_seconds: int = DEFAULT_REQUEST_DELAY_SECONDS,
    anthropic_api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Programmatic entry-point for alias building."""
    builder = AliasBuilder(
        plant_list_input=plant_list_input,
        taxonomy_input=taxonomy_input,
        output_path=output_path,
        prompts_dir=prompts_dir,
        prompt_template_path=prompt_template_path,
        only_missing=only_missing,
        plant_id=plant_id,
        verify_only=verify_only,
        skip_gbif=skip_gbif,
        skip_claude=skip_claude,
        haiku_model=haiku_model,
        gbif_page_limit=gbif_page_limit,
        request_delay_seconds=request_delay_seconds,
        anthropic_api_key=anthropic_api_key,
    )
    return builder.execute()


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
        '--output',
        default=DEFAULT_OUTPUT_PATH,
        help='Path for aliases output JSON',
    )
    parser.add_argument(
        '--prompts-dir',
        default=DEFAULT_PROMPTS_DIR,
        help='Directory containing alias prompt templates',
    )
    parser.add_argument(
        '--prompt-template',
        default=None,
        help='Override path to cultivar/trade prompt template',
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
        help='Run full alias flow without writing output/checkpoint files',
    )
    parser.add_argument(
        '--skip-gbif',
        action='store_true',
        help='Skip GBIF vernacular names',
    )
    parser.add_argument(
        '--skip-claude',
        action='store_true',
        help='Skip Claude cultivar/trade alias generation',
    )
    parser.add_argument(
        '--haiku-model',
        default=DEFAULT_HAIKU_MODEL,
        help='Anthropic model id for cultivar/trade alias generation',
    )
    parser.add_argument(
        '--gbif-page-limit',
        type=int,
        default=DEFAULT_PAGE_LIMIT,
        help='GBIF page limit for vernacularNames pagination',
    )
    parser.add_argument(
        '--request-delay-seconds',
        type=int,
        default=DEFAULT_REQUEST_DELAY_SECONDS,
        help='Delay between plant processing requests',
    )
    parser.add_argument(
        '--anthropic-api-key',
        default=None,
        help='Optional Anthropic API key override (env ANTHROPIC_API_KEY is fallback)',
    )
    args = parser.parse_args()

    run(
        plant_list_input=args.plant_list_input,
        taxonomy_input=args.taxonomy_input,
        output_path=args.output,
        prompts_dir=args.prompts_dir,
        prompt_template_path=args.prompt_template,
        only_missing=args.only_missing,
        plant_id=args.plant_id,
        verify_only=args.verify_only,
        skip_gbif=args.skip_gbif,
        skip_claude=args.skip_claude,
        haiku_model=args.haiku_model,
        gbif_page_limit=max(1, args.gbif_page_limit),
        request_delay_seconds=max(0, args.request_delay_seconds),
        anthropic_api_key=args.anthropic_api_key,
    )


if __name__ == '__main__':
    main()
