# Plan: FloraMind Data Pipeline — PRD-06 Component 5 — Geography Enricher

## Context

This plan implements `prd/geography_enricher.md` in the current repository layout and validates third-party API behavior from official provider docs/endpoints before coding.

The PRD logic (availability vs native range, 4 climate zones, null-preference) is correct and should drive implementation behavior.  
Third-party request/response details (URLs, query params, auth headers, model IDs) must follow official docs + tested endpoint behavior.

Path correction for this repo:

- PRD references like `05_geography/`, `00_plant_list/`, `01_taxonomy/`, `03_care/` are outdated.
- Actual paths to use are:
  - `geography/`
  - `plant_list/plant_list.json`
  - `taxonomy/taxonomy.json`
  - `care/care_data.json` (default; configurable)

---

## Official Source Verification (Done During Planning)

## 1) GBIF Occurrence API (official docs + live endpoint)

Official docs used:

- `https://techdocs.gbif.org/en/openapi/`
- `https://techdocs.gbif.org/en/openapi/v1/occurrence`
- OpenAPI spec: `https://techdocs.gbif.org/openapi/occurrence.json`

Live endpoint tested:

- `GET https://api.gbif.org/v1/occurrence/search` -> `200`
- Example facet query tested:
  - `scientificName=Monstera deliciosa`
  - `facet=country`
  - `facetLimit=5`
  - `limit=0`
  - Returned `facets[0].field = COUNTRY` and country counts.

Verified `/occurrence/search` query parameters from official OpenAPI:

- `scientificName`
- `country`
- `facet`
- `facetLimit`
- `facetMincount`
- `limit`
- `offset`

Verified behavior relevant to this component:

- `scientificName` and `country` are repeatable search parameters.
- Faceting by `country` is supported.
- `limit=0` is valid for facet/count-oriented queries.
- GBIF advises that rapid/numerous search requests can be rate-limited (`429`).

## 2) Anthropic Claude API (official docs + live endpoint)

Official docs used:

- `https://docs.anthropic.com/en/api/messages` (redirects to Claude platform docs)
- `https://platform.claude.com/docs/en/api/messages`

Live endpoint tested:

- `POST https://api.anthropic.com/v1/messages` with missing key -> `401` and message `"x-api-key header is required"`.
- `POST https://api.anthropic.com/v1/messages` with dummy key -> `401` invalid key (confirms endpoint + auth path).
- `GET https://api.anthropic.com/v1/messages` -> `405 Method Not Allowed` (confirms resource expects POST).
- `GET https://api.anthropic.com/v1/models` -> `401` missing key (models endpoint exists for model discovery).

Model naming check:

- Current official docs page content contains `claude-sonnet-4-5` and dated variants (for example `claude-sonnet-4-5-20250929`).
- Keep model configurable by CLI/function arg.
- Default to PRD-required `claude-sonnet-4-5`.

---

## Files to Create

### 1) `geography/enrich_geography.py` (~420-620 lines)

Implements GBIF signal extraction + Claude geography reasoning with checkpointed, resumable processing.

### 2) `tests/geography/test_enrich_geography.py` (~520-780 lines)

Unit/integration-style tests (mocked HTTP + mocked Anthropic client) covering mapping, batching, validation, resume behavior, and output contracts.

### 3) `tests/geography/__init__.py`

Empty file for pytest discovery.

---

## Execution Design (Method + CLI)

To support stitching this component into a larger orchestrator, implement both:

- method/class execution
- CLI execution

### Programmatic interface

- `class GeographyEnricher:`
  - constructor with all configurable inputs/options
  - `execute() -> list[dict[str, Any]]`
- `run(...) -> list[dict[str, Any]]` thin wrapper around class execution

### CLI interface

- `main()` + `argparse`
- No logic duplication; CLI forwards to `run(...)`

Required CLI args (all optional except key-dependent runtime):

- `--plant-list-input` (default: `plant_list/plant_list.json`)
- `--taxonomy-input` (default: `taxonomy/taxonomy.json`)
- `--care-input` (default: `care/care_data.json`)
- `--output` (default: `geography/geography.json`)
- `--only-missing`
- `--plant-id`
- `--verify-only`
- `--model` (default: `claude-sonnet-4-5`)
- `--batch-size` (default: `5`)
- `--gbif-threshold` (default: `50`)
- `--gbif-facet-limit` (default: `250`)
- `--request-delay-seconds` (default: `1`)

Notes:

- `--plant-id` remains optional and never mandatory.
- Input paths must stay configurable; do not hardcode only one path.

---

## Constants / Paths / Component Identity

Recommended constants:

```python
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
```

---

## Data Inputs and Derived Context

For each plant, build context from:

- `plant_list.json`
  - `plant_id`, `scientific_name`, `common_name`, `region`
- `taxonomy.json`
  - `accepted_scientific_name`, `native_distribution`
- `care_data.json`
  - `absolute_temp_min_c`

Rule for search name:

- prefer `taxonomy.accepted_scientific_name` when present
- fallback to `plant_list.scientific_name`

---

## GBIF Signal Strategy

Use a single faceted GBIF query per plant:

- `/v1/occurrence/search`
- params:
  - `scientificName=<accepted or fallback>`
  - `facet=country`
  - `facetLimit=<configured>`
  - `limit=0`

From response:

- read `facets` where `field == "COUNTRY"`
- map country code -> FloraMind region bucket
- aggregate counts per bucket
- keep counts as `gbif_occurrence_signal`

Region mapping from PRD (keep exactly this dictionary in code/config):

```python
REGION_COUNTRIES = {
    'south_asia': ['IN', 'LK', 'BD', 'PK', 'NP'],
    'southeast_asia': ['TH', 'SG', 'ID', 'MY', 'PH', 'VN', 'MM'],
    'europe': ['GB', 'DE', 'FR', 'NL', 'ES', 'IT', 'SE', 'PL', 'BE'],
    'north_america': ['US', 'CA', 'MX'],
    'australia': ['AU', 'NZ'],
}
```

Threshold logic:

- if aggregated region count `> gbif_threshold` then region is a positive signal.
- still pass raw counts to Claude (do not discard non-thresholded counts).

Important:

- GBIF signal is context, not direct truth for nursery availability.
- Never set `availability_regions` directly from GBIF alone.

---

## Claude Reasoning Strategy

Use Anthropic Messages API via official Python SDK (`anthropic` package already in requirements).

Batch plants in groups of 5 (configurable):

- 1 Claude call per batch
- each batch prompt includes plant contexts and strict output schema contract

Prompt requirements to enforce:

- `outdoor_suitable_climates` may only include:
  - `tropical`, `arid`, `temperate`, `cold`
- explicitly forbid:
  - `subtropical`, `mediterranean`, `continental`
- null-preference rule:
  - when uncertain, return `null` / `[]` instead of guessing.

Model handling:

- default `claude-sonnet-4-5`
- allow override via `--model` and function parameter

API key handling:

- load `.env` and require `ANTHROPIC_API_KEY` for non-verify runs using Claude.
- if key missing:
  - raise clear actionable error.

---

## Output Contract

Write `geography/geography.json` as ordered per plant list:

```json
{
  "plant_id": "plant_001",
  "scientific_name": "Monstera deliciosa",
  "availability_regions": ["Global"],
  "outdoor_suitable_climates": ["tropical", "arid"],
  "invasive_in_regions": [],
  "gbif_occurrence_signal": {"south_asia": 142, "europe": 89},
  "_source": "claude_sonnet"
}
```

Validation before writing record:

- `outdoor_suitable_climates` must pass `validate_enum` against `CLIMATE_ZONES`.
- remove/ignore invalid climate values and log error.
- normalize list fields:
  - `availability_regions`: list or `[]`
  - `invasive_in_regions`: list or `[]`
  - `gbif_occurrence_signal`: dict or `{}`

If Claude output for a plant is missing/unparseable:

- emit safe fallback record with null-like defaults.
- log via `log_error`.

---

## Checkpoint and Resume Behavior

Use:

- `load_checkpoint('geography')`
- `mark_completed(plant_id, 'geography')`

Rules:

- normal runs skip checkpointed plants.
- `--only-missing` retained as explicit resume alias.
- `--verify-only`:
  - runs logic
  - writes no output file
  - writes no checkpoint.

Resume safety:

- load existing `geography.json` if valid
- upsert by `plant_id`
- preserve ordering aligned to `plant_list.json`.

---

## Logging Plan (Critical)

Status logs must be explicit and flush immediately.

Required logs:

- run start + resolved paths
- flags and model/batch config
- loaded counts (plant/taxonomy/care/existing output)
- queued vs skipped from checkpoint
- per-plant:
  - plant id + scientific name
  - search scientific name used
  - GBIF request start/result summary (top countries + mapped signals)
- per-batch:
  - Claude request start/end
  - success/failure and parsed response count
- per-plant result:
  - climates chosen
  - availability size
  - invasive size
- checkpoint marks
- output write path
- final summary:
  - processed, skipped, unknown/null-heavy count, errors

---

## Error Handling

GBIF:

- use `get_with_retry` and handle `None` responses safely.
- if request fails, set `gbif_occurrence_signal={}` and continue.

Anthropic:

- catch SDK/API exceptions per batch.
- on batch failure:
  - log error for each plant in that batch
  - create fallback records
  - continue run.

JSON robustness:

- for existing output files, tolerate empty/invalid JSON by falling back to default list and logging warning.

---

## Test Plan

### Unit tests

- country-code -> region mapping
- GBIF facet parsing with sample payload
- threshold `<= 50` excluded, `> 50` included
- accepted name selection from taxonomy
- prompt includes null-preference block
- prompt climate zone whitelist and forbidden terms
- batch size enforcement (max 5 by default)
- climate enum validator rejects invalid values
- fallback record behavior on Claude parse failure
- checkpoint skip behavior
- verify-only writes nothing

### Integration-style tests (mocked external calls)

- mocked GBIF + mocked Anthropic for:
  - Monstera -> expected non-empty availability/climate result
  - Curry Leaf -> region-limited availability outcome
  - Kangaroo Paw -> regional/null-prone behavior
- ensure each input plant gets one output record.

### System-level component tests

- all output records parseable JSON
- all `outdoor_suitable_climates` values are in `CLIMATE_ZONES`
- all input `plant_id`s represented in output
- output order follows `plant_list.json`

---

## Implementation Order

1. Create `tests/geography/__init__.py`
2. Create `geography/enrich_geography.py` with programmatic + CLI entrypoints
3. Create `tests/geography/test_enrich_geography.py`
4. Run:
   - `pytest tests/geography -v`
5. Run:
   - `pytest tests -q`
6. Adjust based on failures until stable.

---

## Key Design Decisions

1. **Use official GBIF occurrence search + country facets**  
   One faceted call per plant is efficient and aligned to official OpenAPI.

2. **Use Claude as reasoner, not GBIF as direct truth**  
   GBIF is signal context only; final availability/climate comes from reasoning with null preference.

3. **Keep both execution modes**  
   Method/class mode for pipeline stitching and CLI mode for operator runs.

4. **Configurable inputs with sane defaults**  
   Avoid hardcoded one-off paths; default to canonical repo locations.

5. **Strict climate enum enforcement**  
   Prevent downstream DB failures by rejecting non-enum climate labels.

6. **Resumable and idempotent writes**  
   Upsert by `plant_id`, checkpoint per plant, preserve ordering.

7. **Provider docs override PRD for endpoint mechanics**  
   If PRD endpoint detail differs from official docs, implementation follows official docs.

---

## Source PRD

- [geography_enricher.md](prd/geography_enricher.md)

