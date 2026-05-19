# FloraMind – Plant Data Pipeline

## PRD-09 — Component 8 — Merger + Validator

_Why it runs last, how source priority works, what completeness scoring decides, and how to read the validation report_

|             |                                                                                                                        |
| ----------- | ---------------------------------------------------------------------------------------------------------------------- |
| **Script**  | `08_merge/merge_validate.py`                                                                                           |
| **Input**   | All 7 component output files                                                                                          |
| **Output**  | `08_merge/plants_final.json` + `08_merge/plants_aliases.json` + `08_merge/validation_report.json`                     |
| **Run order** | LAST — every other component must complete first                                                                    |
| **Cost**    | $0.00                                                                                                                  |

---

## 1. Why This Component Exists and Why It Runs Last

Components 1–7 each produce **partial** data:

- POWO → taxonomy
- iNaturalist → images
- Trefle/Perenual → care
- ASPCA → pet toxicity
- Geography + FloraMind Enricher → geography, invented fields, gaps

No single component outputs a complete plant record.

The merger:

- Assembles all partial records into **one** record per plant.
- Resolves conflicts between sources.
- Enforces hard safety rules.
- Scores how complete each record is.
- Outputs final DB-ready JSON.

It runs **last** because it depends on **all** upstream outputs.  
If care data exists for only 150/200 plants, running the merger prematurely would:

- Produce 150 complete-ish records,
- 50 records missing all care fields.

---

## 2. Join Strategy

Join key: `plant_id`.

- `plant_id` is assigned in Component 0 and never changes.
- For each `plant_id` in `plant_list.json`:

  - Load that plant’s entry (if present) from each component:

    - `taxonomy.json`
    - `image_index.json`
    - `care_data.json`
    - `safety.json`
    - `geography.json`
    - `floramind_fields.json`
    - `aliases.json`

- If a component has **no entry** for that `plant_id`:

  - Skip that component for this plant.
  - Fields from that component remain `null`.
  - Do **not** raise an error.

---

## 3. Source Priority — Why These Rules Exist

When multiple sources provide the **same field**, rules decide the winner.

### 3.1 Pet toxicity — ASPCA always wins

Fields:

- `toxicity_to_cats`
- `toxicity_to_dogs`

Rules:

- Only from ASPCA (Component 4 / `safety.json`).
- If Claude or any other source also produced values:

  - Ignore them.
  - Log a conflict (e.g. to `conflicts.json`).

Rationale: ASPCA is maintained by veterinary toxicologists; it is the only authoritative pet-toxicity source.

### 3.2 pH and temperature — Trefle only

Fields (Category 4 numeric):

- `preferred_ph_min`, `preferred_ph_max`
- `comfort_temp_min_c`, `comfort_temp_max_c`
- `absolute_temp_min_c`
- `direct_sun_hours_max`

Rules:

- If `_sources[field] == "trefle"` → accept.
- If `_sources[field] == "claude"` (should not happen):

  - Set field to `null`.
  - Log conflict.
  - Enforced via `enforce_category4_nulls` and `NEVER_FROM_CLAUDE`.

### 3.3 Care fields — Perenual > Trefle > Claude

Fields like:

- `water_need`
- `care_difficulty`
- `growth_rate`
- `fertilizer_frequency`
- similar care-related enums.

Priority:

1. Perenual (houseplant-focused, indoor-care accurate)
2. Trefle (agri-focused but numeric)
3. Claude (only if both APIs null)

When Perenual and Trefle disagree:

- Use Perenual.
- Log conflict.

### 3.4 Light data — Trefle > Perenual > Claude

Fields:

- `light_min`
- `light_max`

Priority:

1. Trefle’s numeric `growth.light` (0–10 → mapped via `map_trefle_light`)
2. Perenual’s `sunlight` strings
3. Claude (fallback only)

### 3.5 Category 1 fields — Claude only

FloraMind-invented fields:

- `style_tags`, `silhouette_tags`, `suitable_placements`
- `mess_score_hint`, `fragility_score_hint`, etc.

Only come from `floramind_fields.json`:

- No conflicts; no other component defines them.

---

## 4. Enum Validation — Why It Runs Here

Even though enums were already validated upstream (especially in Component 6), the merger validates again:

1. **Defence in depth**

   - Model output formats can change.
   - Upstream validation may miss edge cases.

2. **Cross-source consistency**

   - Merger can check global properties, e.g.:

     - All `outdoor_suitable_climates` ∈ `ClimateZoneEnum` (`tropical/arid/temperate/cold`).
     - All `style_tags` ∈ `DesignArchetypeEnum`.

If an enum value is invalid:

- Set the field to `null`.
- Log an `invalid_enum` flag.

The plant record is retained; null is better than a DB-breaking invalid value.

---

## 5. Completeness Scoring — What It Decides

Each plant gets `completeness_score` ∈ [0, 100].  
This determines `_load_action` (DB loader behaviour).

| Score   | `_load_action`    | Meaning / next step                                                                                 |
| ------- | ----------------- | --------------------------------------------------------------------------------------------------- |
| 90–100  | `auto_load`       | All 10 critical fields + most important fields present. Safe to load directly, no review.         |
| 75–89   | `load_with_note`  | Critical fields OK, some important fields missing. Load, but flagged in report.                   |
| 60–74   | `manual_review`   | One or more critical fields missing, or many important fields missing. Needs human review.        |
| < 60    | `do_not_load`     | Too incomplete. Practitioner should fix upstream and re-run before loading.                       |

Scoring formula:

- 10 **critical** fields: 7 points each → 70 max.
- 10 **important** fields: 3 points each → 30 max.
- Nulls and empty lists `[]` both count as **missing**.

`CRITICAL_FIELDS` and `IMPORTANT_FIELDS` are defined in `utils.py` and used by `calculate_completeness`.

---

## 6. Validation Flags — What Gets Flagged

`validation_report.json` contains:

- `summary`: global counts,
- `flags`: list of specific issues per plant.

Key `flag_type` values:

| flag_type          | Meaning / action                                                                                                  |
| ------------------ | ------------------------------------------------------------------------------------------------------------------ |
| `unknown_toxicity` | `toxicity_to_cats`/`dogs = "Unknown"` (not in ASPCA). Plant can be loaded but must show amber warning in UI.      |
| `toxicity_kids_no` | `toxicity_to_kids = "No"` (Claude thinks safe for kids). Needs manual spot-check against external sources.       |
| `invalid_enum`     | Enum value not in allowed set → field nulled. Check Component 6 and upstream logic.                              |
| `no_image`         | `image_url = null`. Needs manual image before launch.                                                            |
| `no_description`   | `description = null`. Should not happen if Component 6 worked; re-run 6 for this plant.                         |
| `6c_inconsistency` | Self-validation (Pass 6c) found issues. Review `_6c_issues` list for that plant.                                 |
| `ph_from_claude`   | pH value from Claude detected, nulled here. Signals upstream prompt/validation bug.                              |
| `do_not_load`      | `completeness_score < 60`. Too incomplete; determine which upstream component failed and re-run.                |

Flags do not auto-block load; `_load_action` controls that. Flags highlight what a human should inspect.

---

## 7. How to Read the Validation Report Before DB Load

Typical review workflow:

1. **Check summary**

   - `auto_load` vs `load_with_note` vs `manual_review` vs `do_not_load`.
   - Expect ≥ 70% `auto_load`.  
     - If < 60%, investigate pipeline quality (missing images, missing care, etc.).

2. **Handle `do_not_load`**

   - For each such plant:

     - Inspect which upstream component lacks data (`care_data.json`, `image_index.json`, etc.).
     - Re-run that component with `--plant-id {id}`.

3. **Handle `manual_review`**

   - Inspect each plant’s flags.
   - Examples:

     - Missing care → re-run Component 3.
     - No image → manual sourcing.
     - Invalid enum → fix in Component 6 and re-run 6 then 8.

4. **Handle `unknown_toxicity`**

   - Expected for many plants.
   - Do **not** block launch; UI already shows amber warning.

5. **Handle `toxicity_kids_no`**

   - Manually spot-check ~30% against external reliable sources (university extension, poison control pages).

6. **Re-merge and load**

   - After addressing issues, rerun merger.
   - Load only plants with `_load_action ∈ {"auto_load","load_with_note"}`.

---

## 8. Dependencies — Read Before Implementing

| File / Component                         | What to read / use                                                                                          | Why it matters here                                              |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| `utils.py`                               | `enforce_category4_nulls`, `calculate_completeness`, `validate_enum`, `validate_plant_record`, `log_conflict`, `NEVER_FROM_CLAUDE`, `CRITICAL_FIELDS`, `IMPORTANT_FIELDS` | Core logic: safety, scoring, validation, conflict logging.      |
| `00_plant_list/plant_list.json`          | Full plant list (authoritative `plant_id`s)                                                                 | Defines which plants must appear in final output.               |
| `01_taxonomy/taxonomy.json`              | `accepted_scientific_name`, `family`, `native_distribution`                                                 | Canonical taxonomy values merged in.                            |
| `02_images/image_index.json`             | `image_url`, `license`, `attribution`                                                                      | Image data merged in; used by `no_image` flags.                 |
| `03_care/care_data.json`                 | All care fields + `_sources` dict                                                                          | Factual care, plus source-priority decisions.                   |
| `04_safety/safety.json`                  | `toxicity_to_cats`, `toxicity_to_dogs`, `aspca_match_type`                                                 | Safety fields; ASPCA overrides others.                          |
| `05_geography/geography.json`            | `availability_regions`, `outdoor_suitable_climates`, `invasive_in_regions`                                 | Geography + outdoor suitability.                                |
| `06_floramind/floramind_fields.json`     | Category 1 fields, gap-filled care, `toxicity_to_kids`, `_6c_issues`, `_sources`                           | Invented fields + Claude-sourced gaps + self-validation info.   |
| `07_aliases/aliases.json`                | `aliases[]` per plant                                                                                      | Source for `plants_aliases.json`.                               |

---

## 9. Source Priority Rules — Complete Reference

| Field group                                                                 | Priority order                 | Conflict handling                                                                                  |
| ----------------------------------------------------------------------------| ----------------------------- | -------------------------------------------------------------------------------------------------- |
| `toxicity_to_cats`, `toxicity_to_dogs`                                     | ASPCA only                   | Ignore all others. Log conflict if Claude or others set value.                                   |
| `preferred_ph_min`, `preferred_ph_max`                                     | Trefle only                  | If `_sources="claude"` → set null, `log_conflict`. Enforced by `enforce_category4_nulls`.        |
| `comfort_temp_min_c`, `comfort_temp_max_c`, `absolute_temp_min_c`, `direct_sun_hours_max` | Trefle only | Same as pH.                                                                                       |
| `min_clearance_width_cm`, `pot_diameter_min/max`                           | Claude (Category 1)          | Accept Claude; **not** in `NEVER_FROM_CLAUDE`.                                                    |
| `water_need`, `care_difficulty`, `fertilizer_frequency`                    | Perenual > Trefle > Claude   | Prefer Perenual; then Trefle; else Claude. Log disagreement.                                     |
| `light_min`, `light_max`                                                   | Trefle > Perenual > Claude   | Prefer Trefle; log if Perenual/Claude disagree.                                                  |
| `soil_texture`, `soil_drainage`                                            | Trefle > Claude              | Prefer Trefle; fallback to Claude if Trefle null.                                                |
| All Category 1 fields (`style_tags`, etc.)                                 | Claude only                  | No conflict; only source.                                                                         |
| Scientific name                                                             | POWO accepted name           | Use `accepted_scientific_name` from taxonomy, never original name if different.                  |

---

## 10. Output Schemas

### 10.1 `plants_final.json`

One DB-ready plant record per `plant_id`:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Epipremnum aureum",
    "common_name": "Golden Pothos",
    "plant_type": "vine",
    "life_cycle": "perennial",
    "growth_habit": "trailing",

    "description": "Golden Pothos is widely grown for its distinctive form... (2 sentences).",

    "image_url": "https://...",
    "image_license": "cc-by-nc",
    "image_attribution": "(c) photographer, CC BY-NC",

    "water_need": "Low",
    "light_min": "Medium Light",
    "light_max": "Medium Light",
    "preferred_ph_min": 5.4,
    "preferred_ph_max": 6.7,
    "absolute_temp_min_c": 12.0,

    "toxicity_to_cats": "No",
    "toxicity_to_dogs": "Yes",
    "toxicity_to_kids": "No",

    "hanging_required": 1,
    "climbing_support_required": 0,
    "is_edible": 0,
    