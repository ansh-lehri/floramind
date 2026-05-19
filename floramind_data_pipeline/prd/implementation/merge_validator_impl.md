# Plan: FloraMind Data Pipeline — PRD-09 Component 8 — Merger + Validator

## Context

This plan implements `prd/merge_validator.md` as the final local merge/validation stage that:

- joins all component outputs by `plant_id`
- applies source-priority conflict resolution
- validates enum safety and Category 4 policy
- computes completeness and `_load_action`
- writes DB-ready `plants_final.json` + flattened aliases + validation report

As requested:

- folder names are corrected to real repo paths (no numeric prefixes)
- method/class API + CLI execution are both included
- high-signal status logs are mandatory

---

## Path Correction (PRD -> Repo)

PRD references prefixed folders like `08_merge/`, `00_plant_list/`, etc.
Actual repo paths to use:

- `merge/` (new component output directory)
- `plant_list/plant_list.json`
- `taxonomy/taxonomy.json`
- `images/image_index.json`
- `care/care_data.json`
- `safety/safety.json`
- `geography/geography.json`
- `floramind/floramind_fields.json`
- `aliases/aliases.json`

---

## Official Docs / Endpoint Verification

Important clarification: PRD-09 is a **local merge step** (`Cost: $0.00`) and does not call third-party HTTP APIs directly.

Verification done during planning:

1. Reviewed `prd/merge_validator.md` for endpoint/URL/API requirements:
   - no external endpoint contract is defined for this component.
2. Confirmed implementation dependencies are local JSON artifacts + shared `utils` functions.

So for this component specifically:

- third-party API endpoint testing is **N/A**
- official-doc endpoint verification is **not applicable** because no HTTP integration exists here

---

## Current Repo Reality (Important for Robust Inputs)

Observed in current workspace:

- `merge/` exists but is empty (no merger script yet).
- Some upstream outputs exist at canonical defaults, while some were written to alternate paths during earlier runs.

Canonical defaults (target behavior):

- `care/care_data.json`
- `safety/safety.json`
- `geography/geography.json`
- `floramind/floramind_fields.json`
- `aliases/aliases.json`

Common alternates currently seen:

- `care_data.json`
- `plant_list/safety.json`
- `geography/geo_enrich.json`
- `floramind/enriched.json`
- `aliases/alias.json`

Implementation should accept fully configurable paths and include fallback handling for these alternates with warning logs.

---

## Files To Create

## 1) `merge/merge_validate.py`

Main merger + validator implementation.

## 2) `tests/merge/__init__.py`

Test package marker.

## 3) `tests/merge/test_merge_validate.py`

Unit/integration-style tests for merge logic, priority rules, flags, and outputs.

---

## Execution Design (Method + CLI)

## Programmatic API

- `class MergeValidator:`
  - constructor receives paths/config
  - `execute() -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]`
    - returns `(plants_final, plants_aliases, validation_report)`
- `run(...)`
  - thin programmatic wrapper for pipeline stitching

## CLI API

- `main()` with `argparse`
- CLI maps args to `run(...)`

Recommended CLI args:

- `--plant-list-input` (default `plant_list/plant_list.json`)
- `--taxonomy-input` (default `taxonomy/taxonomy.json`)
- `--images-input` (default `images/image_index.json`)
- `--care-input` (default `care/care_data.json`)
- `--safety-input` (default `safety/safety.json`)
- `--geography-input` (default `geography/geography.json`)
- `--floramind-input` (default `floramind/floramind_fields.json`)
- `--aliases-input` (default `aliases/aliases.json`)
- `--output-final` (default `merge/plants_final.json`)
- `--output-aliases` (default `merge/plants_aliases.json`)
- `--output-validation` (default `merge/validation_report.json`)
- `--only-missing`
- `--plant-id`
- `--verify-only`
- `--strict-inputs` (if set, missing optional inputs become hard failures)

Notes:

- `plant_id` is optional and not mandatory.
- all paths are configurable for orchestration/stitching.

---

## Input Loading and Fallback Strategy

Required input:

- `plant_list` must exist and be valid JSON list.

Optional component files:

- taxonomy, images, care, safety, geography, floramind, aliases

Behavior for optional files:

- if missing or invalid JSON:
  - default to empty list
  - print warning with file path + reason
  - continue merge
- if `--strict-inputs`:
  - raise instead of fallback

Compatibility fallbacks (only when canonical default path is used and missing):

- `care/care_data.json` -> fallback `care_data.json`
- `safety/safety.json` -> fallback `plant_list/safety.json`
- `geography/geography.json` -> fallback `geography/geo_enrich.json`
- `floramind/floramind_fields.json` -> fallback `floramind/enriched.json`
- `aliases/aliases.json` -> fallback `aliases/alias.json`

---

## Join and Merge Strategy

Authoritative join key:

- `plant_id`

Driver set:

- iterate every plant from `plant_list` (or single plant when `--plant-id` used)

Lookup maps:

- one dict per input keyed by `plant_id`

Per-plant output record starts from a normalized base:

- `plant_id`, `scientific_name`, `common_name`, `category`, `region`
- all expected merged fields initialized to `None` / `[]` as applicable
- `_sources` dict for chosen value provenance

---

## Field Mapping and Source Priority Rules

## 1) Scientific identity and taxonomy

- `scientific_name`: prefer `taxonomy.accepted_scientific_name`, else `plant_list.scientific_name`
- copy taxonomy support fields when available:
  - `family`, `genus`, `native_distribution`, `powo_id`, `synonyms` (if included in final schema)

## 2) Images

From image index row:

- `image_url <- image_url`
- `image_license <- license`
- `image_attribution <- attribution`
- optional pass-through: `image_source`, `image_width`, `image_height`, `local_path`

## 3) Safety (ASPCA authoritative)

Fields:

- `toxicity_to_cats`
- `toxicity_to_dogs`

Rules:

- take only from safety row
- if any competing value appears from other source context, keep ASPCA and `log_conflict(...)`

## 4) Care + FloraMind overlap (priority aware)

Care-related priority rules:

- `water_need`, `care_difficulty`, `fertilizer_frequency`, `growth_rate`:
  - Perenual > Trefle > Claude
- `light_min`, `light_max`:
  - Trefle > Perenual > Claude
- `soil_texture`, `soil_drainage`:
  - Trefle > Claude

Implementation detail:

- evaluate candidate values from care row using care `_sources`
- evaluate Claude candidate from floramind row (when present)
- resolve with explicit rank function
- on disagreement between accepted and rejected non-null values, call `log_conflict(...)`

## 5) Category 1 / FloraMind-only fields

Take from floramind row:

- style/silhouette/placement tags
- score hints
- descriptive and UX fields (`description`, etc.)
- product-style fields (`price_tier`, `common_in_nurseries`, etc.)
- `toxicity_to_kids`
- `_6c_issues`

## 6) Geography

From geography row:

- `availability_regions`
- `outdoor_suitable_climates`
- `invasive_in_regions`

## 7) Category 4 hard policy

After all merges:

- run `enforce_category4_nulls(record)`
- if a NEVER_FROM_CLAUDE field had Claude source, it is nulled and conflict logged
- additionally add validation flag `ph_from_claude` when pH values were rejected

---

## Enum Validation and Data Safety

For each merged plant:

1. run `validate_plant_record(record)` from `utils`
2. for each enum error:
   - null the offending field (or remove invalid list items, then empty -> `[]`)
   - append validation flag:
     - `flag_type="invalid_enum"`
     - include field + invalid value detail

This keeps rows loadable and avoids DB-breaking enum values.

---

## Completeness and Load Action

Use `calculate_completeness(record)`:

- score 0..100 with shared utility field lists

Map score to `_load_action`:

- `>= 90` -> `auto_load`
- `75..89` -> `load_with_note`
- `60..74` -> `manual_review`
- `< 60` -> `do_not_load`

If `< 60`, add `do_not_load` validation flag.

---

## Validation Flags and Report Contract

Per-plant flags to produce:

- `unknown_toxicity` when ASPCA cat/dog value is `"Unknown"`
- `toxicity_kids_no` when `toxicity_to_kids == "No"`
- `invalid_enum`
- `no_image` when `image_url` missing
- `no_description` when description missing
- `6c_inconsistency` when `_6c_issues` non-empty
- `ph_from_claude` when NEVER_FROM_CLAUDE rejection occurred on pH fields
- `do_not_load` when score `< 60`

Validation report JSON shape:

```json
{
  "summary": {
    "total_plants": 0,
    "auto_load": 0,
    "load_with_note": 0,
    "manual_review": 0,
    "do_not_load": 0,
    "flag_counts": {}
  },
  "flags": []
}
```

---

## Output Contracts

## 1) `merge/plants_final.json`

- one merged plant record per `plant_id`
- ordered by `plant_list` order
- includes computed:
  - `completeness_score`
  - `_load_action`

## 2) `merge/plants_aliases.json`

Flattened alias table rows from alias input:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Epipremnum aureum",
    "alias": "Money Plant",
    "locale": "en-IN",
    "alias_type": "regional_common"
  }
]
```

Validation for alias rows:

- must include non-empty `alias`
- `locale` and `alias_type` must be non-empty strings
- invalid rows skipped + `log_error(...)`

## 3) `merge/validation_report.json`

- `summary` + `flags` as above

---

## Checkpoint and Resume Behavior

Component name: `merge`

- use `merge/checkpoint.json`
- each processed `plant_id` is marked complete in non-verify mode
- `--only-missing` resumes using checkpoint set
- `--verify-only` performs full processing without writing outputs or checkpoint

On exception:

- write partial outputs (unless verify-only)
- print interruption status
- re-raise for visibility

---

## Logging Requirements (Critical)

Status logs must include:

- run header (`RUN` vs `VERIFY ONLY`)
- all resolved input/output paths (including fallback path warnings)
- flags (`only_missing`, `plant_id`, `strict_inputs`, `verify_only`)
- loaded row counts per input source
- queued/skipped counts from checkpoint
- per-plant processing line:
  - selected scientific name
  - summary of source hits (taxonomy/image/care/safety/geography/floramind/aliases)
  - completeness score + load action
  - flag count
- final run summary:
  - processed, skipped
  - action bucket counts
  - total flags

Errors and conflicts:

- use `log_error` for recoverable data issues
- use `log_conflict` for explicit source disagreements

---

## Testing Plan

Location:

- `tests/merge/test_merge_validate.py`

Core tests:

1. CLI help and argument parsing.
2. Happy path merge writes all three outputs.
3. Join coverage: every `plant_list` plant appears even when component rows missing.
4. Scientific name preference uses taxonomy accepted name.
5. Safety override: ASPCA cat/dog values win over conflicting values.
6. Care priority:
   - perenual over trefle over claude
   - trefle over perenual over claude for light fields
7. Category 4 enforcement:
   - claude-sourced pH/temp values are nulled.
8. Enum validation:
   - invalid enum is flagged and nulled.
9. Completeness score -> `_load_action` mapping thresholds.
10. Validation flags:
    - unknown_toxicity, no_image, no_description, 6c_inconsistency, do_not_load.
11. Alias flattening and bad-row rejection.
12. Verify-only writes nothing.
13. Checkpoint skip behavior.
14. Missing optional files fallback behavior (and `--strict-inputs` failure mode).
15. Invalid existing JSON fallback handling (non-strict).

Test execution:

- target: `.venv/bin/python -m pytest tests/merge/test_merge_validate.py -q`
- full suite after merge tests pass.

---

## Implementation Sequence

1. Create `merge/merge_validate.py` skeleton:
   - class + `run(...)` + `main()` + `_status(...)`.
2. Add input resolution + safe loading + fallback path helpers.
3. Build per-source lookup maps and base record builder.
4. Implement priority-aware field merge helpers and conflict logging.
5. Add enum validation, category-4 enforcement, completeness, and flag generation.
6. Implement `plants_aliases` flattening logic.
7. Implement output writers + checkpoint + verify-only behavior.
8. Add tests in `tests/merge/`.
9. Run merge tests then full pytest.

---

## Risks and Guardrails

- Risk: path mismatches from earlier manual runs.
  - Guardrail: configurable inputs + fallback warnings.
- Risk: over-trusting floramind values where care APIs are authoritative.
  - Guardrail: explicit field-level priority resolver and conflict logs.
- Risk: invalid enums slipping to DB stage.
  - Guardrail: final enum validation + null-on-fail policy.
- Risk: silent partial merges.
  - Guardrail: strong run summaries + per-plant status logging + validation report counters.

---

This implementation plan is ready for coding.
