# Plan: FloraMind Data Pipeline — PRD-04 Component 3 — Care Data Fetcher

## Context

This plan implements `prd/care_data_fetcher.md` for the real repository layout and current pipeline conventions.

Path correction applied for this repo:

- PRD references like `00_plant_list/`, `01_taxonomy/`, `03_care/` are outdated.
- Actual folders are `plant_list/`, `taxonomy/`, and `care/`.
- Tests should be created under `tests/care/`.

Critical planning rule (applied here):

- Use PRD for business logic, sequencing, and field-priority intent.
- Use official third-party docs and live endpoint checks for URLs, params, auth, and error behavior.

Important note:

- `prd/care_data_fetcher.md` is truncated at the end (last table row is incomplete). This implementation PRD keeps all explicit logic from the available content and calls out assumptions where needed.

---

## Official API Verification (Done During Planning)

### Trefle (official)

- Official docs reachable:
  - `https://docs.trefle.io/`
  - `https://docs.trefle.io/reference/`
- API base returns auth error without token (`401`), confirming token-gated access:
  - `https://trefle.io/api/v1/plants`
- Search/detail endpoint patterns validated against official docs + live invalid-token behavior:
  - `GET /api/v1/plants/search?token=...&q=...`
  - `GET /api/v1/species/search?token=...&q=...`
  - `GET /api/v1/plants/{slug_or_id}?token=...` (and species detail variants)
- Invalid token behavior is explicit JSON auth failure (`"Invalid access token"`), so implementation should treat 401 as configuration/auth issue, not plant-not-found.
- Official docs note a rate limit (120 requests/min), so we keep per-plant pacing and clear logs.

### Perenual (official)

- Official docs reachable:
  - `https://perenual.com/docs/api`
- Official endpoint patterns verified:
  - `GET https://perenual.com/api/v2/species-list?key=...&q=...`
  - `GET https://perenual.com/api/v2/species/details/{id}?key=...`
- Invalid/missing key behavior verified:
  - returns JSON error and non-success status indicating key issue.
- Official pricing page confirms free-tier request cap (100/day), so planned flow must checkpoint + cleanly stop on 429 and support resume next day.

---

## Files to Create / Update

### 1. `care/fetch_care.py` (~320-420 lines)

Primary care fetch component with:

- importable method/class execution (for orchestration/stitching)
- CLI wrapper (for direct/manual run)

### 2. `tests/care/test_fetch_care.py` (~450-650 lines)

Unit + integration-style tests (mocked HTTP, deterministic).

### 3. `tests/care/__init__.py`

Empty file for pytest discovery.

### 4. `requirements.txt` (only if needed)

No new dependency expected for this component (current utilities and `requests` are sufficient).

---

## Execution Design (Method + CLI)

### Programmatic interface (for stitching components)

- `CareFetcher` class for reusable flow/state:
  - loading inputs
  - per-plant provider fetches
  - merge policy + `_sources`
  - checkpointing and output writes
- `run(...)` function as simple public entry-point for orchestrators.

Example method invocation:

```python
from care.fetch_care import run

run(
    plant_list_input="plant_list/plant_list.json",
    taxonomy_input="taxonomy/taxonomy.json",
    only_missing=True,
    skip_perenual=False,
    plant_id=None,
)
```

### CLI interface

- `main()` uses `argparse` and forwards to `run(...)` (no duplicate logic).

Proposed args:

- `--plant-list-input` (default: `plant_list/plant_list.json`)
- `--taxonomy-input` (default: `taxonomy/taxonomy.json`)
- `--output` (default: `care/care_data.json`)
- `--only-missing` (resume mode)
- `--skip-perenual` (Trefle-only mode)
- `--plant-id` (optional single-plant target)
- `--trefle-token` (optional override; else `TREFLE_TOKEN` env)
- `--perenual-key` (optional override; else `PERENUAL_API_KEY` env)
- `--verify-only` (optional dry-run mode; fetch and log, no writes)

`--plant-id` remains optional and is never mandatory.

---

## Data Contracts

### Inputs

- `plant_list/plant_list.json`:
  - `plant_id`, `scientific_name`, `common_name`
- `taxonomy/taxonomy.json`:
  - `plant_id`, `accepted_scientific_name`, `_powo_found`

Search-name selection rule:

- Prefer `accepted_scientific_name` when present.
- Fallback to plant-list `scientific_name`.

### Output

- `care/care_data.json`
- one record per processed plant
- idempotent upsert by `plant_id` (resume-safe)

Core output fields (from PRD):

- `water_need`, `care_difficulty`, `light_min`, `light_max`, `growth_rate`
- `absolute_temp_min_c`, `preferred_ph_min`, `preferred_ph_max`
- `soil_texture`, `soil_drainage`, `humidity_pref`, `drought_tolerance`
- `_sources` (field -> provider), `_trefle_found`, `_perenual_found`
- optional context fields like `_perenual_cycle`

---

## Mapping and Merge Rules

### Reuse existing utilities

- `utils.map_trefle_light`
- `utils.map_perenual_watering`
- `utils.map_perenual_care`
- `utils.NEVER_FROM_CLAUDE` (category-4 guardrails live downstream, but this component must preserve source provenance correctly)
- `utils.get_with_retry`, `RateLimitError`
- `utils.load_checkpoint`, `utils.mark_completed`
- `utils.log_error`, `utils.load_json`, `utils.save_json`

### Trefle mapping

- `main_species.growth.light` -> `map_trefle_light` -> `light_min`, `light_max`
- `main_species.growth.minimum_temperature.deg_c` -> `absolute_temp_min_c`
- `main_species.growth.ph_minimum` -> `preferred_ph_min`
- `main_species.growth.ph_maximum` -> `preferred_ph_max`
- `main_species.growth.soil_texture` -> normalized enum in `['sandy','silty','clay','loamy','peaty','chalky']` else `null`
- `main_species.growth.soil_humidity` (0-10) -> `humidity_pref` Low/Medium/High
- `main_species.growth.drought_tolerant == true` -> `drought_tolerance = "High"`; false leaves null
- `main_species.growth.growth_rate` -> normalized score enum

### Perenual mapping (fill only when target field still null)

- `watering` -> `map_perenual_watering` -> `water_need`
- `care_level` -> `map_perenual_care` -> `care_difficulty`
- `sunlight[]` -> derived `light_min`, `light_max` only when Trefle light is missing
- `growth_rate` -> normalized score enum -> `growth_rate`
- `cycle` -> `_perenual_cycle` (context field, not a core enum field)

### Perenual-call threshold

After Trefle pass, count nulls in:

- `water_need`
- `care_difficulty`
- `light_min`
- `light_max`
- `growth_rate`

If null count >= 2: call Perenual.  
If null count < 2: skip Perenual.

### `_sources` behavior

- Every non-null field must get source marker:
  - `"trefle"` or `"perenual"`
- Null fields must not be present in `_sources`.
- Perenual must not overwrite an already-filled Trefle field.

---

## Endpoint Usage Plan

### Trefle request flow

1. Search by accepted scientific name:
   - `GET /api/v1/plants/search?token=...&q=<name>`
2. Pick best match (exact scientific name first; else first result).
3. Fetch details for selected entity:
   - `GET /api/v1/plants/{id_or_slug}?token=...`
4. Extract growth/care fields from response (primarily under `main_species.growth`).

If docs/real payload for a tokenized run indicates a better canonical detail endpoint for growth payloads, switch to that official endpoint while keeping the same mapping contract.

### Perenual request flow

1. Search:
   - `GET /api/v2/species-list?key=...&q=<name>`
2. Select best candidate (exact scientific match preferred).
3. Fetch details:
   - `GET /api/v2/species/details/{id}?key=...`
4. Map fallback fields only for still-null targets.

---

## Rate Limit and Error Handling

### Perenual 429 (expected with free tier)

When Perenual returns 429:

1. Save current `care_data.json` progress.
2. Save/retain checkpoint immediately.
3. Print explicit resume command:
   - `python care/fetch_care.py --only-missing`
4. Exit cleanly with `sys.exit(0)`.

No long-sleep retry for daily cap.

### Trefle / other failures

- 401/403: treat as auth/config error and fail fast with actionable message (token issue).
- 404/no-result for plant: non-fatal for the run; produce record with null mapped fields and `_trefle_found=false`.
- transient 5xx/network: rely on `get_with_retry`; if exhausted, log error and continue to next plant where safe.
- `RateLimitError` from shared HTTP helper:
  - if from Perenual path, apply daily-limit flow above;
  - otherwise propagate or fail with clear operator guidance.

---

## Logging Plan (Critical)

Use consistent stdout status logger (`flush=True`) plus `utils.log_error` for structured failures.

Required runtime logs:

- run start banner + resolved paths
- selected mode flags (`only_missing`, `skip_perenual`, `verify_only`, `plant_id`)
- loaded counts (plants, taxonomy entries, existing care records, checkpoint skip count)
- per-plant progress:
  - `[i/n] plant_id scientific_name (search_name=...)`
- provider steps:
  - `Trefle search start`, `matched/no-match`, `detail fetch`, mapped fields summary
  - `Perenual skipped (threshold)`, or `search/detail` + mapped fields summary
- field-source summary per plant (`_sources` keys added)
- checkpoint update confirmation per completed plant
- output write paths
- final summary:
  - processed
  - skipped
  - trefle_found
  - perenual_called
  - perenual_found

---

## Function Plan (`care/fetch_care.py`)

### Constants

```python
COMPONENT_NAME = "care"
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, "plant_list", "plant_list.json")
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, "taxonomy", "taxonomy.json")
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, "care", "care_data.json")

TREFLE_BASE_URL = "https://trefle.io/api/v1"
PERENUAL_BASE_URL = "https://perenual.com/api/v2"
REQUEST_DELAY_SECONDS = 1
```

### Core helpers

- `status(msg)` -> stdout logger
- `load_existing_json(path, default)`
- `build_taxonomy_lookup(taxonomy_records)` -> by `plant_id`
- `select_search_name(plant, taxonomy_lookup)`
- `safe_float`, `safe_str`, enum normalization helpers
- `upsert_by_plant_id(records_by_id, record)`
- `null_key_field_count(record)`

### Provider helpers

- `trefle_search(name, token)`
- `trefle_fetch_detail(identifier, token)`
- `map_trefle_fields(detail_payload)` -> `(field_values, source_marks, trefle_found)`
- `should_call_perenual(record)` (threshold rule)
- `perenual_search(name, key)`
- `perenual_fetch_detail(species_id, key)`
- `map_perenual_fields(detail_payload, current_record)` -> fills only null targets

### Orchestration

- `process_plant(...)`:
  - build base record
  - run Trefle
  - evaluate threshold
  - optionally run Perenual
  - persist in-memory record + checkpoint
- `run(...)`:
  - load inputs + existing output
  - filter by `plant_id` and checkpoint
  - iterate plants with pacing
  - write output (unless verify-only)
  - print summary
- `main()`:
  - parse CLI args
  - resolve token/key from CLI override or env
  - call `run(...)`

---

## Tests Plan (`tests/care/test_fetch_care.py`)

### Unit tests

- mapping correctness:
  - Trefle light mapping pass-through via `map_trefle_light`
  - Perenual watering/care mapping via utils helpers
  - null/invalid enum normalization behavior
- `_sources` behavior:
  - set on non-null fields only
  - no overwrite when Trefle already filled a field
- threshold logic:
  - Perenual called when null key count >= 2
  - Perenual skipped when null key count < 2
- checkpoint behavior:
  - only-missing skips completed IDs
  - mark-completed after successful per-plant processing
- CLI arg parsing defaults and overrides (including configurable input paths)

### Integration-style tests (mocked HTTP)

- Trefle full success, Perenual skipped
- Trefle partial + Perenual fill
- Trefle no result + Perenual success
- Perenual 429 path:
  - writes current output
  - preserves checkpoint
  - exits cleanly with code 0
- auth failure path:
  - invalid token/key yields explicit error logs

### System contract tests

- one output record per processed plant ID
- output schema fields present
- enum-valued fields remain within allowed enums
- category-4 numeric fields remain null unless API supplied

---

## Implementation Order

1. Create `tests/care/__init__.py`.
2. Implement `care/fetch_care.py` with `run(...)` + class-based flow + CLI wrapper.
3. Implement `tests/care/test_fetch_care.py` with mocked provider responses.
4. Run `pytest tests/care -v`.
5. Run full suite `pytest -v` and fix regressions.

---

## Assumptions / Open Items from Truncated Source PRD

1. `care_data_fetcher.md` ends mid-table, so any missing test-set rows are not recoverable from that file version.
2. `soil_drainage` mapping is not clearly specified by Trefle in the visible PRD section; keep null unless a stable provider field is explicitly available in real payloads.
3. Final endpoint selector between Trefle `plants/{id_or_slug}` vs species-detail path should be confirmed during tokenized development against official docs + actual response shape; mapping contract above remains unchanged.
