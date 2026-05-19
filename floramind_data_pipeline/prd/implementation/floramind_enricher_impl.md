# Plan: FloraMind Data Pipeline — PRD-07 Component 6 — FloraMind Enricher

## Context

This plan implements `prd/floramind_enricher.md` in the current repository layout and keeps PRD logic intact (3 passes, null preference, regional Sonnet routing, self-validation).

As requested:

- Folder names in implementation use real repo paths, not numeric prefixes.
- Third-party API behavior is verified from official docs/endpoints during planning.
- Design supports both:
  - CLI execution
  - method/class execution for orchestration/stitching
- Runtime logging is explicit and high-signal.

Path correction for this repo:

- PRD references `06_floramind/`, `00_plant_list/`, `01_taxonomy/`, `03_care/`.
- Actual paths are:
  - `floramind/`
  - `plant_list/plant_list.json`
  - `taxonomy/taxonomy.json`
  - `care/care_data.json` (default; configurable)

---

## Official Source Verification (Done During Planning)

## 1) Anthropic API docs + endpoint checks

Official docs used:

- `https://docs.anthropic.com/en/api/messages` (redirects)
- `https://platform.claude.com/docs/en/api/messages`
- `https://platform.claude.com/docs/en/api/models`

Live endpoint checks:

- `HEAD https://docs.anthropic.com/en/api/messages` -> `301` redirect to `platform.claude.com/docs/en/api/messages`.
- `HEAD https://api.anthropic.com/v1/messages` -> `405` (resource exists, method not allowed for HEAD/GET path use).
- `POST https://api.anthropic.com/v1/messages` with required JSON shape but no key -> `401` with `"x-api-key header is required"`.
- `GET https://api.anthropic.com/v1/models` with no key -> `401` with `"x-api-key header is required"`.

Model ID verification from official docs page content:

- `claude-haiku-4-5` appears in docs.
- `claude-sonnet-4-5` appears in docs.

Implementation implication:

- Use Messages API (`/v1/messages`) via official Python SDK.
- Keep model IDs configurable; defaults:
  - Pass 6a: `claude-haiku-4-5`
  - Pass 6b regional: `claude-sonnet-4-5`

## 2) SDK/runtime compatibility note (important for this component)

Current project uses `anthropic==0.34.0`; this must be paired with compatible `httpx`.

- `requirements.txt` now pins `httpx==0.27.2` to avoid known init break (`unexpected keyword argument 'proxies'` with `httpx 0.28+`).

Implementation implication:

- `enrich_floramind.py` should still include graceful Anthropic-init fallback handling in `verify-only` and clear startup error messaging in normal runs.

---

## Existing Repo Readiness Notes

- `floramind/prompts/` exists but is currently empty.
- Shared enums and constraints are already centralized in:
  - `enums.py`
  - `utils/validation.py`
- `NEVER_FROM_CLAUDE` already defines Category 4 hard-block fields.
- Other components already follow the preferred pattern:
  - class + `run(...)` wrapper + `main()` CLI
  - checkpoint resume
  - structured `_status` logs
  - `verify-only` mode

This component should follow the same pattern exactly for consistency.

---

## Files To Create

## 1) `floramind/enrich_floramind.py`

Main component implementation for pass 6a + 6b + 6c, checkpointed and resumable.

## 2) Prompt templates in `floramind/prompts/`

- `pass_6a_template.txt`
- `pass_6b_common_template.txt`
- `pass_6b_regional_template.txt`
- `pass_6c_template.txt`

Prompts remain external text files (not hardcoded in Python).

## 3) `tests/floramind/test_enrich_floramind.py`

Unit/integration-style tests with mocked Anthropic client + prompt loading + schema checks.

## 4) `tests/floramind/__init__.py`

Empty test package file.

---

## Execution Design (Method + CLI)

## Programmatic API

- `class FloraMindEnricher:`
  - constructor accepts all paths and controls
  - `execute() -> list[dict[str, Any]]`
- `run(...) -> list[dict[str, Any]]`
  - thin wrapper for orchestrators/pipeline stitching

## CLI API

- `main()` + `argparse`
- CLI only maps args to `run(...)` (no duplicated logic)

Required CLI args (all optional with defaults):

- `--plant-list-input` (default `plant_list/plant_list.json`)
- `--taxonomy-input` (default `taxonomy/taxonomy.json`)
- `--care-input` (default `care/care_data.json`)
- `--output` (default `floramind/floramind_fields.json`)
- `--validation-output` (default `floramind/validation_report.json`)
- `--prompts-dir` (default `floramind/prompts`)
- `--only-missing`
- `--plant-id`
- `--verify-only`
- `--skip-6c`
- `--haiku-model` (default `claude-haiku-4-5`)
- `--sonnet-model` (default `claude-sonnet-4-5`)
- `--batch-size-6a` (default `10`)
- `--batch-size-6b-global` (default `10`)
- `--request-delay-seconds` (default `1`)
- `--anthropic-api-key` (optional override; env remains primary fallback)

Notes:

- `plant_id` is optional, never mandatory.
- Input paths stay configurable; defaults are only conveniences.

---

## Data Inputs and Join Strategy

Per `plant_id`, build context from:

- `plant_list/plant_list.json`
  - `plant_id`, `scientific_name`, `common_name`, `region`
- `taxonomy/taxonomy.json`
  - `accepted_scientific_name`, `native_distribution`
- `care/care_data.json`
  - API-filled fields + `_sources`

Record base strategy:

- Start from a normalized working record containing:
  - plant identity fields
  - all Category 1 fields (null/default placeholders)
  - all Pass 6b target fields (null/default placeholders)
  - metadata fields (`_pass_6a_model`, `_pass_6b_model`, `_6c_issues`, `_sources`)
- Overlay existing care values first.
- Pass 6b only fills target fields that are still null.

---

## Pass Architecture

## Pass 6a (Category 1 invented fields)

Model: Haiku (`claude-haiku-4-5`, configurable).

Batching:

- batch size 10 (configurable)
- prompt template: `pass_6a_template.txt`

Behavior contract:

- Category 1 fields should be populated (null unusual).
- Allowed enums enforced strictly from `enums.py`.
- Bool-like fields must be coerced to integer `0/1`.
- `description` must be exactly 2 sentences.
- `typical_price_min <= typical_price_max` sanity check.

Metadata:

- set `_pass_6a_model`.

## Pass 6b (Category 2/3 factual gaps only)

Target fields come from PRD section 10.1.

Hard rules:

- Only fill fields that are currently null.
- Never overwrite API-provided values.
- Never attempt `NEVER_FROM_CLAUDE` fields (`preferred_ph_*`, `comfort_temp_*`, `absolute_temp_min_c`, `direct_sun_hours_max`).

Routing:

- Global plants (`region == "global"`): Haiku batched (default size 10).
- Regional plants (`region != "global"`): Sonnet individual calls.

Special safety rule:

- `toxicity_to_kids`:
  - if uncertain/missing from model output -> default `"Yes"`
  - if `"No"` -> add manual review flag in validation report.

Metadata:

- set `_pass_6b_model` per plant.
- set `_sources[field] = "claude"` only for fields actually filled by pass 6b.

## Pass 6c (self-validation only, no mutation)

Model: Haiku by default (configurable via same model arg or dedicated optional arg).

Behavior:

- prompt template: `pass_6c_template.txt`
- send final records for issue detection
- parse issues in form `{plant_id, issues:[...]}`.
- do not modify plant field values in this pass
- write:
  - per-record `_6c_issues`
  - `validation_report.json` entries with `flag_type="6c_inconsistency"`

---

## Prompt Management

Prompt files are first-class artifacts and must include null-preference wording.

Implementation rules:

- load prompt templates from disk every run.
- fail fast with clear error if a prompt file is missing.
- template placeholders are explicit (for example `{plants_json}`).
- enforce null-preference instruction presence for 6a/6b templates via startup assertion.

---

## Validation and Normalization Layer

Post-parse normalizer required for every Claude response:

- enum validation via `validate_enum` and `validate_plant_record`.
- list fields:
  - dedupe while preserving order
  - enforce min/max sizes per PRD (for example style_tags 1..3, silhouette_tags 1..2, placements 1..4)
- bool-like fields:
  - normalize `true/false/"true"/"false"/1/0` to integer `1/0`
- numeric fields:
  - parse to float when expected
  - keep null on unparseable values
- enforce `NEVER_FROM_CLAUDE` hard block via `enforce_category4_nulls`.
- reject and log unknown fields from Claude outputs.

If a response row is malformed:

- log error
- preserve prior record values
- continue run (no hard crash unless prompt file/schema is fundamentally broken)

---

## Checkpoint, Resume, and Write Semantics

Component name: `floramind`.

Checkpoint strategy:

- mark plant complete only after pass 6a + pass 6b + pass 6c processing completes for that plant.
- `--only-missing` uses checkpoint skip behavior.
- `--verify-only` performs full logic without writing:
  - no output files
  - no checkpoint mutation

Write strategy:

- always produce output ordered by `plant_list` order.
- write final:
  - `floramind/floramind_fields.json`
  - `floramind/validation_report.json`
- on runtime exception in non-verify run:
  - write partial output
  - re-raise (do not silently swallow errors)

---

## Logging Requirements

Use high-signal status logs similar to other components:

- run header and all resolved inputs/flags
- prompt file load confirmations
- queued/skipped counts from checkpoint
- pass-level progress:
  - `[n/total] plant_id scientific_name`
  - pass name + model + batch index/size
- per-plant summary:
  - fields filled in 6a
  - fields filled/skipped in 6b
  - issue count in 6c
- final summary totals:
  - processed
  - skipped
  - 6c flagged count
  - null-heavy records count

Errors:

- all recoverable errors go to `log_error(COMPONENT_NAME, plant_id, message)`

---

## Output Contract

Primary output: `floramind/floramind_fields.json`

Per record includes:

- identity: `plant_id`, `scientific_name`
- Category 1 fields from pass 6a
- eligible Category 2/3 fields from pass 6b
- `_pass_6a_model`
- `_pass_6b_model`
- `_6c_issues`
- `_sources` (only where component actually set values)

Secondary output: `floramind/validation_report.json`

- includes 6c inconsistencies and `toxicity_to_kids == "No"` manual-review flags.

---

## Test Plan

Location: `tests/floramind/test_enrich_floramind.py`

Core unit tests:

- prompt files exist and load.
- null preference text appears in required templates.
- pass 6a batches at configured size.
- pass 6a category-1 required fields present.
- bool fields written as ints (`0/1`), not booleans.
- `description` has exactly 2 sentences.
- pass 6b does not include `NEVER_FROM_CLAUDE` fields in prompts.
- pass 6b does not overwrite non-null API fields.
- regional route uses Sonnet per-plant.
- global route uses Haiku batched.
- `toxicity_to_kids` uncertain defaults to `"Yes"`.
- pass 6c reports issues without mutating data.
- checkpoint skip and `plant_id` filter behavior.
- verify-only writes nothing.
- output ordering follows plant list order.

Integration tests (opt-in marker):

- gated by `ANTHROPIC_API_KEY`.
- run with standard 10-plant set only.
- verify schema validity and no Category 4 fields sourced from Claude.

---

## Implementation Sequence

1. Create 4 prompt templates in `floramind/prompts/` with verbatim null-preference block and exact enum/value contracts.
2. Implement `floramind/enrich_floramind.py`:
   - load/merge inputs
   - pass 6a
   - pass 6b routing
   - pass 6c validation
   - checkpoint/write/log behavior
3. Add tests under `tests/floramind/`.
4. Run targeted tests, then broader suite.
5. Dry-run with `--verify-only` on 10-plant set, then normal run.

---

## Risks and Guardrails

- Prompt drift risk:
  - Guard: startup assertion for required null-preference and banned Category 4 mentions in 6b templates.
- Model hallucination on regional plants:
  - Guard: Sonnet-only per regional plant + strict null preference.
- Type drift (`true/false` vs `1/0`):
  - Guard: hard coercion + tests.
- Silent partial failure risk:
  - Guard: partial output write + error re-raise + structured logs.

---

This implementation plan is ready for coding after approval.
