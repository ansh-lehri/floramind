# Plan: FloraMind Data Pipeline — PRD-01 Component 0 — Plant List Curator

## Context

PRD-00 (project setup + shared utilities) is complete. The `utils/` package, `enums.py`, and all 63 utility tests pass. Now implementing PRD-01: the **Plant List Curator** — a validator script that takes raw plant JSON (generated externally in regular chat) and validates, assigns IDs, and writes `plant_list/plant_list.json`.

**Step 1 (content generation) is already done** — the user has the raw JSON. We only need Step 2: the validator script and its tests.

---

## Files to Create

### 1. `plant_list/curate_plant_list.py` (~150 lines)

CLI validator script. Not a library — a standalone script run from the command line.

**Custom exception:**
- `ValidationError(Exception)` — raised for fatal validation failures (missing fields, invalid values, duplicates, wrong total count)

**Constants (local to this script, not in enums.py):**
```python
ALLOWED_CATEGORIES = ['indoor', 'succulent', 'balcony', 'garden', 'tropical']
ALLOWED_REGIONS = ['global', 'south_asia', 'southeast_asia', 'europe', 'north_america', 'australia']
DISTRIBUTION_TARGETS = {'global': 120, 'south_asia': 16, 'southeast_asia': 16, 'europe': 16, 'north_america': 16, 'australia': 16}
REQUIRED_FIELDS = ['scientific_name', 'common_name', 'category', 'region']
```

**Functions:**

| Function | Behavior |
|----------|----------|
| `validate_entry(entry, index)` | Check required fields exist, category in ALLOWED_CATEGORIES, region in ALLOWED_REGIONS. Raise `ValidationError` with descriptive message on failure |
| `check_duplicates(plants)` | Find duplicate `scientific_name`s. Raise `ValidationError` naming conflicting entries |
| `assign_ids(plants)` | If `plant_id` missing, assign `plant_001`..`plant_200` sequentially. Entries with existing IDs keep them, gaps filled |
| `check_distribution(plants, strict)` | Count per region, compare to DISTRIBUTION_TARGETS. Print warning if mismatch. If `strict=True`, raise `SystemExit(1)` on mismatch |
| `curate(input_path, strict)` | Main orchestrator: load → validate total (must be exactly 200) → validate each entry → check duplicates → assign IDs → set `powo_verified=false` → check distribution → save to `plant_list/plant_list.json` → print summary |
| `main()` | `argparse` CLI: `--input` (required), `--strict` (flag). Calls `curate()` |

**Key behaviors:**
- Total must be exactly 200 entries — reject otherwise
- Extra fields in input are preserved (passed through)
- `powo_verified: false` added to any entry missing it
- Output path: `plant_list/plant_list.json` (relative to `_PROJECT_ROOT`)
- Uses `utils.io.load_json` and `utils.io.save_json` for file I/O
- Print summary to stdout: total count, distribution by region, PASSED/FAILED

**Reuse from existing codebase:**
- `utils.io.load_json()` / `utils.io.save_json()` — [utils/io.py](utils/io.py)
- `utils.io._PROJECT_ROOT` — for resolving output path

### 2. `tests/plant_list/test_curate_plant_list.py` (~350 lines)

**Test helpers:**
- `make_plant(**overrides)` — returns a valid plant dict with defaults
- `make_plant_list(n=200)` — returns list of n valid plants with correct distribution (120 global + 16 each regional)

**Unit tests (17 tests):**

| Test | What it checks |
|------|---------------|
| `test_required_fields_missing_scientific` | Entry without `scientific_name` raises `ValidationError` |
| `test_required_fields_missing_common` | Entry without `common_name` raises `ValidationError` |
| `test_required_fields_missing_category` | Entry without `category` raises `ValidationError` |
| `test_required_fields_missing_region` | Entry without `region` raises `ValidationError` |
| `test_invalid_category` | `category='tree'` raises `ValidationError` listing allowed values |
| `test_invalid_region` | `region='middle_east'` raises `ValidationError` |
| `test_duplicate_scientific_names` | Two entries with same `scientific_name` raises error naming both |
| `test_assign_ids_none_present` | 200 entries get IDs `plant_001` through `plant_200` |
| `test_assign_ids_some_present` | Entries with IDs keep them, gaps filled |
| `test_ids_zero_padded` | ID is `plant_001` not `plant_1` |
| `test_powo_verified_set_false` | `powo_verified=false` added to all entries |
| `test_distribution_correct_no_warning` | Correct distribution produces no warnings (check capsys) |
| `test_distribution_wrong_warns` | 121 global triggers warning |
| `test_strict_mode_distribution_fatal` | Wrong distribution in `--strict` raises `SystemExit` |
| `test_200_total_enforced` | 201 entries raises `ValidationError` |
| `test_output_written` | `plant_list.json` created in `plant_list/` |
| `test_summary_printed` | stdout contains total count and distribution |

**Integration tests (2 tests, marked `@pytest.mark.integration`):**

| Test | What it checks |
|------|---------------|
| `test_integration_roundtrip` | Load raw JSON → validate → save → reload → compare all fields |
| `test_integration_strict_fails_on_warning` | Strict mode fails on 119 global plants |

**System tests (2 tests, marked `@pytest.mark.system`):**

| Test | What it checks |
|------|---------------|
| `test_system_ids_unique` | No two entries share a `plant_id` |
| `test_system_downstream_compatible` | Output has all required fields for downstream components |

**Additional tests (3 tests):**

| Test | What it checks |
|------|---------------|
| `test_no_regional_as_global` | None of the 16-per-region plants have `region=global` (logic: helper builds list correctly) |
| `test_ids_sequential` | IDs are exactly `plant_001` through `plant_200` with no gaps |
| `test_extra_fields_preserved` | Unknown extra fields in input passed through to output |

**Test patterns:**
- Use `tmp_path` + `monkeypatch.setattr(utils.io, '_PROJECT_ROOT', ...)` for filesystem isolation
- Use `capsys` for checking stdout output
- `make_plant_list()` helper generates valid 200-plant lists with correct distribution

### 3. `tests/plant_list/__init__.py`
Empty file for pytest discovery.

---

## Implementation Order

1. Create `tests/plant_list/__init__.py` (empty)
2. Create `plant_list/curate_plant_list.py` — the validator script
3. Create `tests/plant_list/test_curate_plant_list.py` — all tests
4. Run tests, fix any failures

---

## Key Design Decisions

1. **ValidationError is local** — defined in `curate_plant_list.py`, not in `utils/`. This is a script-specific exception, not a shared utility.
2. **Constants are local** — `ALLOWED_CATEGORIES`, `ALLOWED_REGIONS`, `DISTRIBUTION_TARGETS` are specific to this script, not shared enums.
3. **ID assignment with existing IDs** — entries that already have `plant_id` keep theirs; unassigned entries fill remaining slots sequentially.
4. **Extra fields preserved** — the validator does not strip unknown fields from input entries.
5. **Output path uses `_PROJECT_ROOT`** — `os.path.join(_PROJECT_ROOT, 'plant_list', 'plant_list.json')` so it works regardless of cwd.

---

## Source PRD
- [curate_plant_list.md](prd/curate_plant_list.md) — Full spec

## Verification

```bash
cd /Users/anshlehri/Desktop/personal/floramind_data_pipeline
.venv/bin/pytest tests/plant_list/ -v
```

All tests must pass.
