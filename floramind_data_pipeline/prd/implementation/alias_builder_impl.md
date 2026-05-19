# Plan: FloraMind Data Pipeline — PRD-08 Component 7 — Alias Builder

## Context

This plan implements `prd/alias_builder.md` in the current repository layout and keeps PRD intent intact:

- build alias coverage for search reliability
- keep aliases as a separate artifact/table shape
- combine POWO synonyms + GBIF vernacular names + Claude cultivar/trade names
- support locale-aware aliasing and robust deduplication

As requested:

- Folder references are corrected to actual repo paths (no `00_`, `01_` prefixes).
- Third-party API details are verified against official docs/endpoints during planning.
- Design includes both method/class and CLI execution.
- Logging is explicit and high-signal.

Path correction for this repo:

- PRD references `07_aliases/`, `00_plant_list/`, `01_taxonomy/`.
- Actual paths to use are:
  - `aliases/`
  - `plant_list/plant_list.json`
  - `taxonomy/taxonomy.json`

---

## Official Source Verification (Done During Planning)

## 1) GBIF Species API (official docs + live endpoint behavior)

Official docs used:

- `https://www.gbif.org/developer/summary` (redirects to tech docs)
- `https://techdocs.gbif.org/en/openapi/`
- `https://www.gbif.org/developer/species` (redirects to Species API page)
- `https://techdocs.gbif.org/en/openapi/v1/species`

Live endpoint checks:

- `GET https://api.gbif.org/v1/species?name=Monstera deliciosa&limit=5` -> `200` with `results[]` and `key`.
- `GET https://api.gbif.org/v1/species/match?name=Monstera deliciosa` -> `200` with `usageKey`, `matchType`, `confidence`.
- `GET https://api.gbif.org/v1/species/{key}/vernacularNames?limit=50` -> `200` with paging fields (`offset`, `limit`, `endOfRecords`) and `results[]`.

Important verified response fields for alias builder:

- species match:
  - `usageKey`, `scientificName`, `canonicalName`, `rank`, `status`, `matchType`, `confidence`
- vernacular names:
  - `vernacularName`, `language`, `country`, `source`, optional `preferred`

Important implementation inference from live responses:

- GBIF vernacular `language` values are commonly ISO-639-3 style (`eng`, `fra`, `deu`, `spa`, `por`) rather than only 2-letter (`en`, `fr`, `de`).
- Some records contain empty language.
- Querying `vernacularNames` with `language=...` did not reliably server-filter in observed tests; client-side filtering is required for correctness.

Error behavior checked:

- very large numeric key on vernacular endpoint can return `400` (input parsing error).
- unknown names:
  - `/species?name=...` returns empty `results`.
  - `/species/match?name=...` can return `matchType="NONE"` and no usable key.

## 2) Anthropic Messages API (official docs + live endpoint behavior)

Official docs used:

- `https://docs.anthropic.com/en/api/messages` (redirects to platform docs)
- `https://platform.claude.com/docs/en/api/messages`

Live endpoint checks:

- `POST https://api.anthropic.com/v1/messages` with valid JSON body and no API key -> `401` with `"x-api-key header is required"`.

Model verification from docs page content:

- `claude-haiku-4-5` present in current docs.
- `claude-sonnet-4-5` present in current docs.

Implementation implication:

- Use Anthropic Messages API via official Python SDK.
- Keep model configurable.
- Default model for this component: `claude-haiku-4-5` (per PRD).

---

## Files To Create

## 1) `aliases/build_aliases.py`

Main implementation for alias building from taxonomy + GBIF + Claude.

## 2) `tests/aliases/test_build_aliases.py`

Unit/integration-style tests (mocked GBIF + mocked Anthropic).

## 3) `tests/aliases/__init__.py`

Empty test package file.

Optional (recommended for prompt maintenance):

## 4) `aliases/prompts/cultivar_trade_template.txt`

Prompt text file for Claude cultivar/trade-name generation.

---

## Execution Design (Method + CLI)

## Programmatic API

- `class AliasBuilder:`
  - constructor receives all config/paths
  - `execute() -> list[dict[str, Any]]`
- `run(...) -> list[dict[str, Any]]`
  - thin wrapper for orchestration/stitching

## CLI API

- `main()` + `argparse`
- CLI only maps args to `run(...)`

Recommended CLI arguments:

- `--plant-list-input` (default `plant_list/plant_list.json`)
- `--taxonomy-input` (default `taxonomy/taxonomy.json`)
- `--output` (default `aliases/aliases.json`)
- `--only-missing`
- `--plant-id`
- `--verify-only`
- `--skip-gbif`
- `--skip-claude`
- `--haiku-model` (default `claude-haiku-4-5`)
- `--gbif-page-limit` (default `200`)
- `--request-delay-seconds` (default `1`)
- `--anthropic-api-key` (optional override; env fallback)

Notes:

- `plant_id` is optional (never mandatory).
- All input/output paths stay configurable.

---

## Data Inputs and Alias Sources

For each plant:

- from `plant_list`:
  - `plant_id`, `scientific_name`, `common_name`, `region`
- from `taxonomy`:
  - `accepted_scientific_name`, `synonyms[]`

Alias source priority:

1. POWO synonyms from taxonomy (`old_scientific`)
2. GBIF vernacular names (`regional_common`)
3. Claude cultivar/trade output (`cultivar`, `trade_name`)

---

## Alias Schema and Allowed Values

Per alias row:

```json
{
  "alias": "Money Plant",
  "locale": "en-IN",
  "alias_type": "regional_common"
}
```

Allowed `alias_type`:

- `regional_common`
- `old_scientific`
- `cultivar`
- `trade_name`

Allowed locales (base set):

- `scientific`
- `en-general`
- `en-IN`
- `en-GB`
- `en-US`
- `en-AU`
- plus supported non-English mapped locales where used:
  - `de-DE`, `fr-FR`, `es-ES`, `pt-PT`, `nl-NL`, `ar`, `zh`

---

## GBIF Strategy (Authoritative Common Names)

Scientific-name resolution:

- prefer `taxonomy.accepted_scientific_name`
- fallback `plant_list.scientific_name`

Key lookup strategy:

1. Primary:
   - `GET /v1/species/match?name=<name>`
   - use `usageKey` when `matchType != NONE`
2. Fallback:
   - `GET /v1/species?name=<name>&limit=5`
   - choose best `results[i].key` by exact canonical/scientific match heuristics

Vernacular fetch strategy:

- `GET /v1/species/{key}/vernacularNames?limit=<page_limit>&offset=<offset>`
- paginate until `endOfRecords=true`

Language normalization and filtering (important):

- normalize language codes to lowercase and map 3-letter/2-letter forms:
  - `eng|en -> en`
  - `hin|hi -> hi`
  - `deu|ger|de -> de`
  - `fra|fre|fr -> fr`
  - `spa|es -> es`
  - `por|pt -> pt`
  - `nld|dut|nl -> nl`
  - `ara|ar -> ar`
  - `zho|chi|zh -> zh`
- keep only supported normalized set: `en`, `hi`, `de`, `fr`, `es`, `pt`, `nl`, `ar`, `zh`

Locale mapping rules:

- normalized `hi` -> `en-IN`
- normalized `en`:
  - `country=IN` -> `en-IN`
  - `country=GB` -> `en-GB`
  - `country=US` -> `en-US`
  - `country=AU` -> `en-AU`
  - else `en-general`
- normalized non-English:
  - `de -> de-DE`
  - `fr -> fr-FR`
  - `es -> es-ES`
  - `pt -> pt-PT`
  - `nl -> nl-NL`
  - `ar -> ar`
  - `zh -> zh`

---

## Taxonomy Synonyms Strategy (`old_scientific`)

From taxonomy row `synonyms[]`:

- create one alias row per synonym:
  - `alias_type = "old_scientific"`
  - `locale = "scientific"`

No network dependency for this step.

---

## Claude Strategy (Cultivar + Trade Names)

Per plant (single call, not batched):

- prompt asks for cultivar/trade names only
- strict JSON array output: `[{alias, locale, alias_type}]`
- `alias_type` limited to `cultivar | trade_name`
- locale limited to `en-IN | en-GB | en-US | en-AU | en-general`
- null preference: return `[]` when unknown

Model:

- default `claude-haiku-4-5`
- configurable via CLI/programmatic args

Fallback behavior:

- if Anthropic key/client unavailable, skip Claude step and continue with POWO+GBIF data

---

## Deduplication and Exclusion Rules

Dedup key:

- `(alias.casefold(), locale, alias_type)`

Exclusions:

- alias equals plant `scientific_name` (case-insensitive)
- alias equals plant primary `common_name` (case-insensitive)
- empty/blank alias strings

Normalization:

- trim whitespace
- collapse repeated spaces
- keep display text of first-seen alias

---

## Output Contract

Write `aliases/aliases.json` as:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Epipremnum aureum",
    "aliases": [
      {"alias":"Money Plant","locale":"en-IN","alias_type":"regional_common"},
      {"alias":"Pothos aureum","locale":"scientific","alias_type":"old_scientific"}
    ]
  }
]
```

Ordering:

- outer list ordered by plant_list order
- aliases ordered by source sequence:
  - old_scientific (taxonomy)
  - regional_common (GBIF)
  - cultivar/trade_name (Claude)

---

## Checkpoint, Resume, and Write Semantics

Component name: `aliases`.

Checkpoint:

- `aliases/checkpoint.json` stores completed `plant_id`s
- skip completed unless `verify-only`

Write semantics:

- `verify-only`: no output/checkpoint writes
- non-verify:
  - write output JSON
  - checkpoint each completed plant
- on exception:
  - write partial output
  - re-raise exception (do not silently swallow)

---

## Logging Requirements

Status logs should include:

- run header (`RUN` vs `VERIFY ONLY`)
- resolved inputs/outputs/flags
- loaded counts (plants, taxonomy, existing output)
- checkpoint queued/skipped counts
- per plant:
  - synonym alias count
  - GBIF key lookup result
  - GBIF vernacular rows fetched and kept
  - Claude alias count
  - final alias count
- final summary:
  - processed
  - skipped
  - gbif_hit_count
  - claude_called_count
  - total_alias_rows

Errors:

- log recoverable issues with `log_error(COMPONENT_NAME, plant_id, message)`

---

## Testing Plan

Location: `tests/aliases/test_build_aliases.py`

Unit tests:

- synonyms -> `old_scientific` conversion
- old scientific locale always `scientific`
- GBIF language normalization (`eng` and `en` -> English branch; `hin|hi` -> `en-IN`)
- unsupported language filtered out
- dedup case-insensitive behavior
- exclude scientific/common primary names
- alias_type and locale validation
- no empty alias strings
- null preference handling (`[]` from Claude)
- checkpoint skip behavior
- verify-only no writes

Integration tests (`@pytest.mark.integration`, optional):

- real GBIF lookup for known plant returns vernacular rows
- real Anthropic call (when API key present) returns parseable alias rows

System tests:

- all plants have output entry
- global no-empty-alias scan
- all taxonomy synonyms represented as `old_scientific`

---

## Implementation Sequence

1. Create `aliases/build_aliases.py` skeleton (class + run + CLI + logging/checkpoint).
2. Implement taxonomy synonym alias extraction and dedup.
3. Implement GBIF key resolution + paginated vernacular fetch + language/locale mapping.
4. Implement Claude per-plant cultivar/trade enrichment with strict parser.
5. Add tests under `tests/aliases/`.
6. Run targeted tests, then full test suite.
7. Dry-run with `--verify-only` before normal run.

---

## Risks and Guardrails

- Locale ambiguity for English common names:
  - guard with country-aware mapping and fallback to `en-general`.
- GBIF language code variability:
  - guard with 2-letter + 3-letter normalization map.
- Hallucinated trade/cultivar names:
  - guard with strict prompt + null preference + per-plant conservative parse.
- Duplicate/noisy aliases:
  - guard with case-insensitive dedup and exclusion rules.

---

This implementation plan is ready for coding after approval.
