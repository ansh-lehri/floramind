# Plan: FloraMind Data Pipeline — PRD-05 Component 4 — Safety Fetcher

## Context

This plan implements `prd/safety_fetcher.md` using the real repository layout and current ASPCA site behavior.

Path correction applied for this repo:

- PRD references like `00_plant_list/`, `01_taxonomy/`, `04_safety/` are outdated.
- Actual folders are `plant_list/`, `taxonomy/`, and `safety/`.
- Tests should be created under `tests/safety/`.

Critical planning rule (applied here):

- Use PRD for safety logic, fallback rules, and data-contract intent.
- Use official third-party source behavior (live ASPCA pages) for endpoint paths, request params, and HTML structure assumptions.

---

## Official Source Verification (Done During Planning)

ASPCA does not provide a free public toxicity API; source is website content.

## Verified URL changes from PRD

- PRD source URL now returns 404:
  - `https://www.aspca.org/pet-care/animal-poison-control/toxic-plants-a-z` -> 404
- Current official poison control section:
  - `https://www.aspca.org/pet-care/aspca-poison-control` (200)
- Current plants index page:
  - `https://www.aspca.org/pet-care/aspca-poison-control/toxic-and-non-toxic-plants` (200)
- Legacy `animal-poison-control/...` plant URLs redirect (301) to `aspca-poison-control/...`.

## Verified plants index/filter behavior

- Plants index page exposes GET filter params:
  - `field_toxicity_value[]` (`01` dogs, `02` cats, `03` horses)
  - `field_non_toxicity_value[]` (`01` dogs, `02` cats, `03` horses)
- Pagination is active via `page=<n>`.
- Example verified:
  - `...?field_toxicity_value%5B%5D=02` returns cats-toxic filtered set.
  - `...?field_non_toxicity_value%5B%5D=02` returns cats-non-toxic filtered set.

## Verified printable list pages (official links from ASPCA plants index)

- `https://www.aspca.org/pet-care/animal-poison-control/cats-plant-list`
- `https://www.aspca.org/pet-care/animal-poison-control/dogs-plant-list`

Both include explicit sections:

- `Plants Toxic to Cats/Dogs`
- `Plants Non-Toxic to Cats/Dogs`

Each list row includes:

- plant detail URL slug
- primary/common name
- additional common names in parentheses
- scientific names

## Verified plant detail fields

Example detail pages (e.g., lily, spider-plant) include structured labels:

- `Scientific Name:`
- `Toxicity:` (e.g., `Toxic to Cats`)
- `Non-Toxicity:` (e.g., `Non-Toxic to Dogs, Non-Toxic to Horses`)
- `Toxic Principles:`
- `Clinical Signs:`

## Robots/etiquette check

- `https://www.aspca.org/robots.txt` includes `Crawl-delay: 10`.
- PRD suggests 2s delay, but official robots currently indicates 10s; implementation should default to 10s with configurable override.

---

## Files to Create / Update

### 1. `safety/scrape_aspca.py` (~380-520 lines)

Safety component with:

- programmatic class/method execution
- CLI wrapper
- mandatory test-gate logic

### 2. `tests/safety/test_scrape_aspca.py` (~500-750 lines)

Unit + integration-style tests with mocked HTTP payloads.

### 3. `tests/safety/__init__.py`

Empty file for pytest discovery.

---

## Execution Design (Method + CLI)

### Programmatic interface (for pipeline stitching)

- `SafetyFetcher` class with `execute(...)`.
- `run(...)` function that forwards into class execution.

### CLI interface

- `main()` parses args and calls `run(...)`.
- Logic remains single-sourced in class/method flow.

Proposed CLI args:

- `--plant-list-input` (default: `plant_list/plant_list.json`)
- `--taxonomy-input` (default: `taxonomy/taxonomy.json`)
- `--lookup-output` (default: `safety/aspca_lookup.json`)
- `--output` (default: `safety/safety.json`)
- `--only-missing`
- `--plant-id`
- `--rebuild-lookup`
- `--test`
- `--skip-test-gate` (internal/debug only; default false)
- `--request-delay-seconds` (default: `10`)
- `--verify-only` (optional dry-run; no writes/checkpoint)

`--plant-id` is optional and never mandatory.

---

## Endpoint Strategy

## Primary data sources for lookup build

Use official printable pages linked by ASPCA plants index:

- cats list: `.../cats-plant-list`
- dogs list: `.../dogs-plant-list`

These pages provide direct toxic + non-toxic sections and avoid high-volume paginated crawling.

## Optional enrichment source

Plant detail pages under:

- `.../toxic-and-non-toxic-plants/<slug>`

Used to enrich matched records with optional context fields (e.g., `aspca_common_name`, `toxic_principles`) when available.

---

## Data Build Strategy (Phase A)

Build `safety/aspca_lookup.json` with indexes:

- `by_scientific_name` (normalized key)
- `by_common_name` (normalized key)

For each parsed list row:

1. Parse row fields:
   - detail URL slug
   - display/common name
   - additional aliases/common names
   - scientific name string(s)
2. Determine status by section:
   - in toxic section -> corresponding animal = `"Yes"`
   - in non-toxic section -> corresponding animal = `"No"`
3. Merge cat and dog passes into one record per normalized key.
4. Keep unknown statuses implicit (field absent until matching stage).

Lookup record shape (planned):

```json
{
  "cats": "Yes|No|null",
  "dogs": "Yes|No|null",
  "aspca_common_name": "Ceriman",
  "scientific_names": ["Monstera deliciosa"],
  "aliases": ["Swiss Cheese Plant", "Cutleaf Philodendron"],
  "detail_url": "https://www.aspca.org/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/ceriman",
  "toxic_principles": null
}
```

`toxic_principles` can remain null when not enriched.

---

## Matching Strategy (Phase B)

For each plant record, resolve in this order:

1. Exact match on taxonomy `accepted_scientific_name`.
2. Exact match on each taxonomy `synonyms[]`.
3. Fuzzy match on scientific name (threshold 90).
4. Fuzzy match on common name (threshold 85).

If no match:

- `toxicity_to_cats = "Unknown"`
- `toxicity_to_dogs = "Unknown"`
- `_aspca_found = false`
- `aspca_match_type = null`

Never set `"No"` when not found.

Result enum values are strict:

- `"Yes"`, `"No"`, `"Unknown"` only.

---

## Test-Gate Behavior (Critical)

Implement mandatory known-plant gate before full run:

- Known toxic cases must never resolve to `"No"` or `"Unknown"`.
- Known safe cases must never resolve to `"Yes"`.
- On any mismatch: print failure details and exit `1`.

Execution policy:

- `--test` runs test suite only and exits.
- Normal full run auto-runs test gate unless `--skip-test-gate` is explicitly set (debug only; not for production runs).

---

## Checkpoint and Write Behavior

Use component name `safety` with existing checkpoint helpers:

- `load_checkpoint('safety')`
- `mark_completed(plant_id, 'safety')`

Rules:

- Skip checkpointed plants on normal runs.
- Write checkpoint per plant after processing.
- `--verify-only` performs parsing/matching but writes nothing (`safety.json`, `aspca_lookup.json`, checkpoint).
- `--rebuild-lookup` forces lookup refresh before matching.

---

## Logging Plan (Critical)

Provide stdout status logs (`flush=True`) and structured errors via `log_error`.

Required logs:

- run start banner + resolved input/output paths
- mode flags (`test`, `only_missing`, `plant_id`, `rebuild_lookup`, `verify_only`)
- source URL selection and lookup-build status
- parsed counts:
  - toxic/non-toxic rows per animal
  - unique scientific/common keys
- per-plant progress:
  - `[i/n] plant_id scientific_name`
  - match stage used (`exact_scientific`, `synonym`, `fuzzy_scientific`, `fuzzy_common`, `not_found`)
  - resulting cat/dog values
- checkpoint updates
- output write paths
- final summary:
  - processed
  - found
  - unknown
  - skipped

---

## Function Plan (`safety/scrape_aspca.py`)

### Constants

```python
COMPONENT_NAME = "safety"
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, "plant_list", "plant_list.json")
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, "taxonomy", "taxonomy.json")
DEFAULT_LOOKUP_PATH = os.path.join(_PROJECT_ROOT, "safety", "aspca_lookup.json")
DEFAULT_OUTPUT_PATH = os.path.join(_PROJECT_ROOT, "safety", "safety.json")

ASPCA_CATS_LIST_URL = "https://www.aspca.org/pet-care/animal-poison-control/cats-plant-list"
ASPCA_DOGS_LIST_URL = "https://www.aspca.org/pet-care/animal-poison-control/dogs-plant-list"
ASPCA_BASE_URL = "https://www.aspca.org"
DEFAULT_REQUEST_DELAY_SECONDS = 10
```

### Core helpers

- `status(msg)`
- `load_existing_json(path, default)`
- `normalize_key(name)` (via `utils.normalize_name` plus punctuation cleanup)
- `records_by_plant_id(...)`, `ordered_records(...)`
- `build_taxonomy_lookup(...)`

### Scrape/parse helpers

- `fetch_html(url, headers)`
- `parse_animal_list_page(html, animal)`:
  - extract toxic section rows
  - extract non-toxic section rows
  - parse common/scientific names + detail URLs
- `merge_lookup_entries(...)`
- `build_lookup(...)`
- `enrich_lookup_from_detail(entry)` (optional lazy enrichment for matched plants)

### Matching helpers

- `resolve_lookup_match(plant, taxonomy_row, lookup)`
- `lookup_exact_scientific(...)`
- `lookup_exact_synonyms(...)`
- `lookup_fuzzy_scientific(...)`
- `lookup_fuzzy_common(...)`
- `build_safety_record(...)`

### Test-gate helpers

- `run_known_set_validation(lookup, taxonomy_lookup=None)`
- `assert_known_toxic(...)`
- `assert_known_safe(...)`

### Orchestration

- `run(...)`
- `SafetyFetcher.execute(...)`
- `main()`

---

## Tests Plan (`tests/safety/test_scrape_aspca.py`)

### Unit tests

- parse toxic/non-toxic sections from mocked cats/dogs list HTML
- lookup index by scientific/common keys
- exact/synonym/fuzzy matching behavior
- unknown behavior (`Unknown` + `_aspca_found=false`)
- match-type tags correctness
- crawl-delay call assertions
- test-gate pass/fail behavior and exit codes
- case/whitespace normalization

### Integration-style tests (mocked HTTP)

- full run on 10-plant set with mocked ASPCA pages
- rebuild lookup flow
- checkpoint skip flow
- verify-only no-write behavior

### Optional live tests

- keep live ASPCA checks behind explicit marker + opt-in env flag to avoid flaky CI.

---

## Implementation Order

1. Create `tests/safety/__init__.py`.
2. Implement `safety/scrape_aspca.py` (class + run + CLI).
3. Implement `tests/safety/test_scrape_aspca.py`.
4. Run `pytest tests/safety -v`.
5. Run full suite `pytest -v`.

---

## Key Decisions / Deviations from Source PRD

1. PRD source URL is outdated (404). Implementation uses current official ASPCA poison-control routes.
2. Source now exposes unified plants index + printable cat/dog list pages; these are used instead of the old two-page assumption.
3. PRD asks 2s delay, but `robots.txt` currently specifies `Crawl-delay: 10`; default set to 10 with configurable override.
4. Toxicity remains ASPCA-only and tri-state enum stays strict (`Yes/No/Unknown`).

