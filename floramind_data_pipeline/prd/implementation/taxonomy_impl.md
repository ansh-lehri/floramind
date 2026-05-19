# Plan: FloraMind Data Pipeline — PRD-02 Component 1 — Taxonomy Backbone

## Context

PRD-01 is now in place under the real repo paths: the curated master list lives at `plant_list/plant_list.json`, and the validator script lives at `plant_list/curate_plant_list.py`.

This implementation plan covers PRD-02: the **Taxonomy Backbone** component that verifies scientific names against POWO, writes taxonomy metadata, records accepted-name changes, and updates `plant_list/plant_list.json` only after processing is complete.

Third-party endpoint details must not be implemented from PRD prose alone. Use the PRD for logic, workflow, and business rules, but use official provider docs, official maintained SDKs, or official provider-owned examples for endpoint URLs, parameters, response shapes, pagination, and error behavior.

For this component specifically, POWO request/response behavior should be verified against official Kew-owned sources before coding or changing the integration.

Important repo-path correction for this implementation:

- Any PRD references like `00_plant_list/` or `01_taxonomy/` are outdated.
- The actual folders in this repo are `plant_list/` and `taxonomy/`.
- Tests must therefore live under `tests/plant_list/` and `tests/taxonomy/`.
- The checkpoint component name should be `taxonomy`, not `01_taxonomy`.

---

## Files to Create

### 1. `taxonomy/fetch_powo.py` (~250 lines)

Standalone CLI script for fetching POWO taxonomy data and reconciling accepted scientific names.

**Local constants:**

```python
COMPONENT_NAME = 'taxonomy'
DEFAULT_INPUT_PATH = os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')
TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'taxonomy.json')
NAME_CHANGES_PATH = os.path.join(_PROJECT_ROOT, 'taxonomy', 'name_changes.json')
POWO_SEARCH_URL = 'https://powo.science.kew.org/api/2/search'
POWO_TAXON_URL = 'https://powo.science.kew.org/api/2/taxon'
REQUEST_DELAY_SECONDS = 1
```

**Functions:**

| Function | Behavior |
|----------|----------|
| `load_existing_json(path, default)` | Helper: load an existing JSON file if present, otherwise return a default value |
| `build_search_params(scientific_name)` | Return the POWO search query params using the official POWO filter format: `q=<name>`, `f='accepted,species'`, plus pagination params |
| `resolve_search_match(results)` | Pick the first accepted result when available; otherwise use the first synonym result and return the accepted/synonym follow-up information |
| `search_powo(scientific_name)` | Call the search endpoint with `get_with_retry`, parse JSON, and return the best-match search record or `None` |
| `fetch_taxon(fq_id)` | Call the taxon endpoint with `get_with_retry`, parse JSON, and return the full taxon payload |
| `extract_native_distribution(taxon_payload)` | Normalize `distribution.natives` into a flat list of TDWG codes |
| `extract_synonyms(taxon_payload)` | Normalize the synonym payload into a list of synonym name strings |
| `build_taxonomy_record(plant, taxon_payload, accepted_name)` | Return one output entry for `taxonomy.json` with all required fields and flags |
| `build_not_found_record(plant)` | Return a fallback taxonomy entry with `_powo_found = false` and nullable taxonomic fields |
| `build_name_change_record(plant_id, our_name, powo_accepted)` | Return one `name_changes.json` entry including an ISO timestamp |
| `upsert_record(records_by_plant_id, record)` | Insert/replace one taxonomy or name-change record by `plant_id` so resume runs stay idempotent |
| `process_plant(plant, taxonomy_records, name_change_records)` | Full per-plant flow: search POWO, follow accepted name if needed, build output record, log errors if not found, return whether the plant was successfully resolved |
| `apply_name_updates(plants, taxonomy_records)` | Build a fully updated in-memory `plant_list` where successful POWO matches set `powo_verified = true` and accepted names replace outdated scientific names |
| `run(input_path, verify_only=False, only_missing=False, plant_id=None)` | Main orchestrator: load inputs, filter plants, skip checkpointed records when applicable, process plants, write outputs, then atomically update `plant_list.json` |
| `main()` | `argparse` CLI for `--input`, `--verify-only`, `--only-missing`, and `--plant-id` |

**Key behaviors:**

- Input defaults to `plant_list/plant_list.json` but is configurable via `--input`.
- Output files are `taxonomy/taxonomy.json` and `taxonomy/name_changes.json`.
- The script must create `taxonomy/` if it does not yet exist.
- POWO search must use the official filter parameter format, not an inferred PRD-only variant.
- POWO taxon fetch should request distribution data explicitly when needed by the live API shape.
- Each processed plant must produce a taxonomy record, even when not found in POWO.
- `_powo_found` is `true` only when a usable accepted taxon record is resolved.
- `_name_changed` is `true` only when the accepted name differs from the current `scientific_name`.
- `powo_id` stores the stable POWO `fqId`.
- `native_distribution` is a list of TDWG codes.
- `synonyms` is a list of synonym names, defaulting to `[]`.
- Non-fatal misses are logged with `utils.log_error`.
- `RateLimitError` from `utils.get_with_retry` must propagate up so the operator can resume later.
- `time.sleep(1)` is called between processed plants in non-verify runs and verify-only runs alike.

**Checkpoint behavior:**

- Use `utils.load_checkpoint('taxonomy')` and `utils.mark_completed(plant_id, 'taxonomy')`.
- Normal runs are resume-safe and skip plants already in the checkpoint.
- `--only-missing` is retained as an explicit CLI alias for that same resume behavior.
- `--input` allows overriding the source plant list while keeping the default pointed at `plant_list/plant_list.json`.
- `--plant-id plant_042` restricts the target set to one plant before checkpoint filtering.
- `--verify-only` must not write `taxonomy.json`, `name_changes.json`, `checkpoint.json`, or `plant_list.json`.

**POWO match resolution rules:**

- Prefer the first search result where `accepted == true`.
- If no accepted result exists but a synonym result is returned:
  - Use that synonym result’s referenced accepted taxon if the payload exposes one, including official fields like `synonymOf`.
  - Otherwise fetch the synonym’s taxon and use its accepted name / accepted ID metadata if present.
- If no usable result can be resolved, treat the plant as not found.

**Output schema for successful records:**

```json
{
  "plant_id": "plant_001",
  "scientific_name": "Sansevieria trifasciata",
  "accepted_scientific_name": "Dracaena trifasciata",
  "family": "Asparagaceae",
  "genus": "Dracaena",
  "powo_id": "urn:lsid:ipni.org:names:77198744-1",
  "native_distribution": ["KEN", "TZA"],
  "synonyms": ["Sansevieria trifasciata"],
  "_powo_found": true,
  "_name_changed": true
}
```

**Output schema for not-found records:**

```json
{
  "plant_id": "plant_999",
  "scientific_name": "Some unresolved species",
  "accepted_scientific_name": null,
  "family": null,
  "genus": null,
  "powo_id": null,
  "native_distribution": [],
  "synonyms": [],
  "_powo_found": false,
  "_name_changed": false
}
```

**Reuse from existing codebase:**

- `utils.load_json()` / `utils.save_json()` / `utils._PROJECT_ROOT` — file I/O and project-root resolution
- `utils.load_checkpoint()` / `utils.mark_completed()` — resume-safe tracking
- `utils.log_error()` — append to `error_log.json`
- `utils.get_with_retry()` / `utils.RateLimitError` — HTTP calls and 429 handling

### 2. `tests/taxonomy/test_fetch_powo.py` (~450 lines)

Comprehensive test suite for the taxonomy component.

**Test helpers / fixtures:**

- `make_plant(plant_id, scientific_name, **overrides)` — build a valid plant-list entry
- `make_plant_list()` — return the standard 10-plant test set from the PRD
- `mock_search_response(...)` — build POWO search payloads
- `mock_taxon_response(...)` — build POWO taxon payloads
- `isolated_project_root(tmp_path, monkeypatch)` — point `_PROJECT_ROOT` at temp storage and create `plant_list/` + `taxonomy/`

**Unit tests (16 tests):**

| Test | What it checks |
|------|---------------|
| `test_powo_search_accepted_result` | Accepted result is selected directly from search response |
| `test_powo_search_synonym_followed` | Synonym search result is resolved to the accepted taxon |
| `test_powo_search_no_results` | Empty result set returns a not-found record, no crash |
| `test_powo_full_taxon_fields` | Family, genus, `powo_id`, native distribution, and synonyms are extracted correctly |
| `test_name_change_detected` | Different accepted name creates `_name_changed = true` and a name-change record |
| `test_name_change_logged_correctly` | Name-change record contains `plant_id`, `our_name`, `powo_accepted`, and timestamp |
| `test_no_name_change_when_same` | Same accepted name yields `_name_changed = false` and no name-change append |
| `test_not_found_logged` | Not-found lookup appends to `error_log.json` and continues |
| `test_checkpoint_skip` | Checkpointed plants are skipped on normal runs |
| `test_mark_completed_after_each` | `mark_completed` is called after each processed plant |
| `test_1sec_sleep` | `time.sleep(1)` is called once per processed plant transition |
| `test_verify_only_no_writes` | Verify-only performs lookups but does not write output files or checkpoint |
| `test_plant_list_update_atomic` | `save_json` for `plant_list.json` happens once after the loop |
| `test_plant_list_not_updated_mid_loop` | No incremental writes to `plant_list.json` occur while iterating plants |
| `test_powo_verified_set_true` | Successfully resolved plants become `powo_verified = true` in the updated plant list |
| `test_rate_limit_propagated` | `RateLimitError` bubbles out unchanged so the operator can retry later |

**Integration tests (6 tests, marked `@pytest.mark.integration`):**

These should be written as end-to-end component tests with mocked POWO HTTP responses using `responses`, not live network calls. That keeps the suite deterministic and compatible with local/offline runs.

| Test | What it checks |
|------|---------------|
| `test_integration_monstera` | *Monstera deliciosa* resolves to family `Araceae` and genus `Monstera` |
| `test_integration_snake_plant_reclassified` | *Sansevieria trifasciata* resolves to accepted name *Dracaena trifasciata* |
| `test_integration_snake_plant_name_change` | Snake plant output marks `_name_changed = true` and stores the accepted name |
| `test_integration_pothos` | *Epipremnum aureum* resolves with non-empty native distribution |
| `test_integration_10_plants` | The standard 10-plant set all produce taxonomy entries |
| `test_integration_synonyms_nonempty` | At least one resolved plant includes synonym values |

**System tests (4 tests, marked `@pytest.mark.system`):**

| Test | What it checks |
|------|---------------|
| `test_system_all_plants_have_entry` | `taxonomy.json` has one entry per plant in `plant_list.json` |
| `test_system_no_null_accepted_names_for_found` | Found entries never have `accepted_scientific_name = null` |
| `test_system_name_changes_reflected` | Accepted-name changes are applied back to `plant_list.json` |
| `test_system_output_loadable_by_downstream` | Output shape is parseable for downstream taxonomy/geography consumers |

**Test patterns:**

- Use `responses` for all HTTP mocking.
- Use `pytest-mock` or `unittest.mock` for `time.sleep`, `mark_completed`, and `log_error`.
- Use `tmp_path` + `monkeypatch.setattr(utils.io, '_PROJECT_ROOT', ...)` for filesystem isolation.
- Store records in-memory by `plant_id` before writing so repeat runs are easy to assert.

### 3. `tests/taxonomy/__init__.py`

Empty file for pytest discovery.

---

## Implementation Order

1. Create `tests/taxonomy/__init__.py` (empty)
2. Confirm POWO endpoint behavior against official docs/resources when coding any unclear request/response details
3. Create `taxonomy/fetch_powo.py`
4. Create `tests/taxonomy/test_fetch_powo.py`
5. Run taxonomy tests only and fix failures
6. Run the full pytest suite to confirm the new component did not break earlier work

---

## Key Design Decisions

1. **Use real repo paths, not numeric-prefixed PRD paths**  
   All implementation and tests must use `plant_list/` and `taxonomy/`.

2. **Checkpoint component name is `taxonomy`**  
   This keeps `utils.checkpoint` aligned with the actual folder layout, producing `taxonomy/checkpoint.json`.

3. **Input path is configurable**  
   The CLI should accept `--input`, with `plant_list/plant_list.json` as the default.

4. **Every processed plant gets a taxonomy record**  
   Even not-found plants should be represented in `taxonomy.json` with `_powo_found = false`.

5. **`plant_list.json` is updated once, at the end**  
   Scientific-name reconciliation and `powo_verified` updates happen through one final atomic write.

6. **`--verify-only` is a true dry run**  
   It performs POWO lookups and prints findings, but writes nothing to disk at all.

7. **Resume runs must be idempotent**  
   Existing `taxonomy.json` and `name_changes.json` should be loaded and upserted by `plant_id`, not blindly appended with duplicates.

8. **Mocked integration tests are preferred over live API tests**  
   The component should still match real POWO payload shapes, but the automated suite must remain deterministic and offline-safe.

9. **Official docs override PRD details for third-party APIs**  
   If the PRD wording and the official provider behavior differ, implementation must follow the official provider behavior and document the discrepancy.

---

## Open Implementation Notes

- POWO synonym payloads can vary in shape, so implementation should code defensively when locating the accepted taxon reference.
- The live POWO API uses filter parameter `f`, not the inferred `filters` parameter from earlier draft assumptions.
- Because `utils.get_with_retry()` can return `None` after repeated failures, the script should treat a `None` response as a recoverable lookup failure for that plant unless it came from a propagated `RateLimitError`.
- `name_changes.json` should only contain plants whose accepted names differ from the current `scientific_name`.
- `powo_verified` should be set to `true` only for plants with `_powo_found = true`.
- `--plant-id` should still respect `--verify-only` and checkpoint behavior.

---

## Source PRD

- [taxonomy.md](prd/taxonomy.md) — full taxonomy component spec

## Verification

```bash
cd /Users/anshlehri/Desktop/personal/floramind_data_pipeline
.venv/bin/pytest tests/taxonomy/ -v
.venv/bin/pytest -q
```

Both commands must pass before implementation is considered complete.
