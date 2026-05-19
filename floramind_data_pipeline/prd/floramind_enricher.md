# FloraMind – Plant Data Pipeline

## PRD-07 — Component 6 — FloraMind Enricher

_3 passes, 2 models, why invented fields are not hallucination, and how downstream agent uses this data_

|              |                                                                                                  |
| ------------ | ------------------------------------------------------------------------------------------------ |
| **Script**   | `06_floramind/enrich_floramind.py`                                                               |
| **Prompts**  | `06_floramind/prompts/` (4 `.txt` files — stored separately from code)                           |
| **Input**    | `plant_list.json` + `taxonomy.json` + `care_data.json`                                          |
| **Output**   | `06_floramind/floramind_fields.json`                                                            |
| **Pass 6a**  | Category 1 invented fields — Haiku, batches of 10, ~\$0.10                                      |
| **Pass 6b**  | Category 2/3 factual gaps — Haiku for common / Sonnet for regional, ~\$0.30                     |
| **Pass 6c**  | Self-validation — Haiku reviews its own output, ~\$0.08                                         |

---

## 1. Two Fundamentally Different Tasks in One Component

This component does two very different things that both use Claude.

**Task A: Fill FloraMind-invented fields**

These fields do **not** exist in botanical databases, scientific papers, or standard plant sites. They were invented for FloraMind’s product:

- `style_tags`
- `mess_score_hint`
- `fragility_score_hint`
- `suitable_placements`
- `silhouette_tags`
- `air_purifying_score`
- …and others.

When Claude fills these, it is **not** looking up facts — it is making **judgments**.  
Example: “What interior design style does a trailing Pothos suit?” has no single correct answer. Claude classifying Pothos as `["boho","minimalist"]` is not hallucination; it is a reasonable classification from plant characteristics. This is **Task A**.

**Task B: Fill factual care gaps left by APIs**

After Trefle and Perenual, some fields remain null:

- `water_need`
- `humidity_pref`
- `care_difficulty`
- etc.

These **do** have factual answers, but APIs did not provide them.

- For well-known plants (Monstera, Pothos), Claude’s training data likely has reliable information.
- For obscure regional plants, training data may be sparse → hallucination risk.

Task B’s risk is managed via:

- Strong **null preference** instructions,
- Using **Sonnet** (better calibrated) for regional plants.

Task A never creates hallucination (it’s subjective classification). Task B can, for obscure plants, so it is guarded.

---

## 2. Why Three Passes

Each pass has a different **null-handling contract**:

- **Pass 6a (Task A)**  
  - Fills Category 1 invented fields.  
  - Claude is **expected** to fill every field; null is unusual.  
  - If a Category 1 field is null, the prompt or model behaviour is wrong.

- **Pass 6b (Task B)**  
  - Fills factual gaps left by APIs.  
  - Claude should fill only when **confident**.  
  - Null is **expected and correct** when uncertain, especially for regional plants.  
  - Null preference instruction is critical.

- **Pass 6c (Validation)**  
  - Claude reviews its own 6a + 6b output for **inconsistencies**.  
  - It does **not** change values — only **flags** issues.  
  - Examples:
    - Cactus with `humidity_pref = "High"`.
    - 3 m tree with `suitable_placements = ["desk"]`.
    - Tropical plant with `outdoor_suitable_climates = ["cold"]`.

---

## 3. Why Prompts Are Stored as Text Files

Prompts live in `06_floramind/prompts/` as `.txt` templates, not hardcoded Python strings, because:

1. **Reviewability**  
   - Prompts are long and nuanced (especially null preference text).  
   - Reviewers should open a text file, not search inside Python.

2. **Versioning**  
   - Prompt phrasing changes can be versioned separately from code.  
   - You can tweak prompt wording, re-run, and compare results without code changes.

3. **Readability**  
   - A 50-line prompt inside a Python string is hard to read.  
   - A `.txt` template with `{plants_json}` placeholder is clear and maintainable.

---

## 4. Why Booleans Are Stored as Integers

Several schema fields are boolean-like but stored as INTEGER (0/1):

- `hanging_required`
- `climbing_support_required`
- `beginner_friendly`
- `irritant_sap`
- `thorns_spines`
- `choking_hazard`
- `is_edible`
- `common_in_nurseries`

Claude naturally outputs JSON booleans (`true`/`false`). If these go directly into JSON and then DB, you risk:

- Type mismatch,
- Or `True`/`False` being stored as strings `"True"`/`"False"` instead of integers.

**Pipeline convention:**

- Always cast boolean-like values to **int** **before storing**:
  - `int(True) == 1`, `int(False) == 0`.
- Prompts must instruct Claude to output **`1` or `0`**, not `true`/`false`.

---

## 5. Why Haiku for Pass 6a and Sonnet for Regional Plants in 6b

- **Pass 6a (Category 1)**  
  - Pure classification: style, placement, mess, fragility, etc.  
  - Does not require deep, rare factual knowledge.  
  - Haiku is:
    - Cheaper,
    - Fast,
    - Reliable for these tasks.  
  - All 200 plants in 20 batches of 10 → ~\$0.10.

- **Pass 6b — global plants (`region = "global"`)**  
  - Well-known houseplants (Monstera, Pothos, Snake Plant, Peace Lily).  
  - Haiku’s training data covers them well.  
  - Haiku can fill factual gaps with good null calibration.

- **Pass 6b — regional plants (`region != "global"`)**  
  - Examples: Curry Leaf Tree, Kangaroo Paw, Rangoon Creeper.  
  - Coverage in Haiku may be limited.  
  - Risk: Haiku might **confidently guess** wrong values instead of returning null.  
  - Sonnet:
    - Better uncertainty calibration,
    - More likely to return null when not sure, especially for obscure species.  
  - Regional plants get **individual Sonnet calls** (not batched) to maximise context.

---

## 6. The Null Preference Instruction — Why It Must Be Verbatim

Claude’s default form-filling bias:

- Tries to fill every field,
- Prefers a plausible answer over null.

The **null preference instruction** must:

- Explicitly state that null is **success**,
- Treat wrong values as **critical errors**.

Key idea:

> “A null value is correct and expected. A guessed value that turns out to be wrong is a critical error.”

Paraphrasing (e.g. “if unsure, leave blank”) weakens this framing. The full wording must appear **verbatim** in all 6a/6b (and relevant) prompts.

---

## 7. Downstream Usage — How the Agent Uses These Fields

The FloraMind AI agent takes:

- Zone schema (room/space description),
- Plant records, including fields from this component,

and then filters + ranks plants.

Some key fields and their impact:

| Plant field              | Zone enum / usage                      | If wrong                                                                                 |
| ------------------------ | -------------------------------------- | ---------------------------------------------------------------------------------------- |
| `style_tags`             | `DesignArchetypeEnum`                  | Recommends plants that clash with room’s aesthetic → user feels app “doesn’t get” style |
| `suitable_placements`    | `SurfaceArchetypeEnum`                 | Recommends floor plant for shelf, or hanging plant for desk → plant physically doesn’t fit |
| `mess_score_hint`        | with `ZonePurposeEnum` (cooking, etc.) | High-mess plant recommended for kitchen counter → leaves in food area                   |
| `fragility_score_hint`   | with `ZonePurposeEnum` (playroom)      | Fragile plant recommended for kids’ playroom → gets destroyed quickly                   |
| `outdoor_suitable_climates` | `ClimateZoneEnum`                   | Outdoor plant can’t survive user’s climate → plant dies                                 |

Because these fields drive **agent behaviour**, accurate classification and conservative nulls matter a lot.

---

## 8. Dependencies — Read Before Implementing

| File / Component                                      | What to read                                            | Why it matters here                                                                                           |
| ----------------------------------------------------- | ------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- |
| `utils.py`                                            | `validate_enum`, **all** enum constants, `NEVER_FROM_CLAUDE`, checkpoint fns, `log_error` | All enum validation & null enforcement. This component generates the most Claude output, so validation is critical. |
| `06_floramind/prompts/pass_6a_template.txt`           | Full Pass 6a prompt                                     | Defines Category 1 behaviour & null handling                                                                  |
| `06_floramind/prompts/pass_6b_common_template.txt`    | Pass 6b prompt — global/common plants                   |                                                                                                               |
| `06_floramind/prompts/pass_6b_regional_template.txt`  | Pass 6b prompt — regional plants (stronger null wording)|                                                                                                               |
| `06_floramind/prompts/pass_6c_template.txt`           | Self-validation prompt                                  |                                                                                                               |
| `00_plant_list/plant_list.json`                       | `plant_id`, `scientific_name`, `common_name`, `region` | `region` controls Haiku vs Sonnet in Pass 6b                                                                  |
| `01_taxonomy/taxonomy.json`                           | `native_distribution`                                  | Context for outdoor suitability and style inference                                                           |
| `03_care/care_data.json`                              | `care_difficulty`, `water_need`, `light_min/max`, `humidity_pref` | Context for placement suitability, fragility, and care hints                                          |

---

## 9. Pass 6a — Category 1 Fields

Pass 6a fills **all** FloraMind-invented fields (Category 1). These are pure **classification/reasoning** tasks. Claude is the only source; null is unusual.

### 9.1 Field definitions and allowed values

All enum values must match the DB schema **exactly**.

| Field (arrays have list size)         | Allowed values / rules                                                                                                                                    |
| ------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `style_tags` (1–3)                    | `minimalist`, `zen`, `industrial`, `modern`, `scandinavian`, `transitional`, `mid_century`, `boho`, `rustic`, `eclectic`, `maximalist`, `urban_jungle`   |
| `silhouette_tags` (1–2)               | `upright`, `cascading`, `spreading`, `rosette`, `columnar`, `weeping`, `bushy`, `architectural`, `trailing`, `mounding`                                  |
| `suitable_placements` (1–4)           | `floor`, `shelf`, `hanging`, `windowsill`, `desk`, `tabletop`, `corner`, `balcony`, `garden`, `bathroom`                                                 |
| `mess_score_hint`                     | `Low`, `Medium`, `High` (consider: leaf drop, sap, petals, soil mess)                                                                                    |
| `fragility_score_hint`                | `Low`, `Medium`, `High` (stem strength, leaf toughness, handling tolerance)                                                                              |
| `stability_score_hint`                | `Static`, `Dynamic`, `Unstable`                                                                                    |
| `air_purifying_score`                | `Low`, `Medium`, `High` (based loosely on NASA Clean Air Study etc.)                                              |
| `color_tags` (1–3)                    | `dark_green`, `light_green`, `variegated`, `yellow_green`, `silver`, `purple`, `red`, `white`, `bronze`, `blue_green`, `lime`, `golden`                 |
| `texture_tags` (1–2)                  | `glossy`, `matte`, `fuzzy`, `waxy`, `rough`, `smooth`, `leathery`, `papery`, `succulent`, `spiny`                                                       |
| `leaf_size`                           | `Tiny`, `Small`, `Medium`, `Large`, `Giant`                                                                         |
| `flowering_behavior`                  | `Non-Blooming`, `One-Time`, `Repeat Bloomer`, `Non-Stop`, `Life-Cycle Finisher`                                   |
| `flowering_season`                    | `Late Winter`, `Early Spring`, `Late Spring`, `Summer`, `Late Summer/Fall`, `Winter`, `Year-Round`, `N/A`          |
| `fragrance_level`                     | `None`, `Low`, `Medium`, `High`                                                                                    |
| `fragrance_time`                      | `Morning`, `Evening`, `Day`, `Night`, `Continuous`, `N/A`                                                          |
| `description`                         | Exactly **2 sentences**: (1) what makes it special as a houseplant, (2) where/how it thrives. Plain English; no Latin names.                             |
| `price_tier`                          | `Budget`, `Affordable`, `Premium` (NOT `"Mid"`; use `"Affordable"` for mid-range)                                  |
| `typical_price_min/max`               | Numeric, local currency (INR, GBP, USD, etc.). No currency label in field.                                         |
| `common_in_nurseries`                 | `1` or `0` (int). `1` = easy to find, `0` = rare/specialty.                                                        |
| `plant_type`                          | `vine`, `shrub`, `tree`, `herb`, `grass`, `fern`, `palm`, `succulent`, `cactus`, `aquatic`, `climber`, `bulb`      |
| `life_cycle`                          | `annual`, `biennial`, `perennial`, `evergreen`                                                                     |
| `growth_habit`                        | `trailing`, `upright`, `spreading`, `climbing`, `clumping`, `rosette`                                              |
| `hanging_required`                    | `1` or `0` (int). `1` = needs hanging/cascading display.                                                           |
| `climbing_support_required`           | `1` or `0` (int). `1` = needs trellis/moss pole/support.                                                           |
| `min_clearance_width_cm`              | Numeric (e.g. `45.0`). Estimated min width needed to display plant without crowding.                               |
| `recommended_pot_diameter_cm_min/max` | Numeric. Reasonable pot size range for a typical specimen.                                                         |
| `wind_tolerance`                      | `Low`, `Medium`, `High`                                                                                            |
| `rain_tolerance`                      | `Low`, `Medium`, `High`                                                                                            |
| `foot_traffic_tolerance`              | `Low`, `Medium`, `High`                                                                                            |
| `potting_mix_notes`                   | 1 sentence, practical soil advice. Example: “Use a well-draining mix with added perlite.”                           |
| `light_notes`                         | 1 sentence, practical light advice. Example: “Avoid harsh direct afternoon sun in summer.”                         |

### 9.2 Pass 6a prompt template

File: `06_floramind/prompts/pass_6a_template.txt`  
Placeholder `{plants_json}` is replaced with a batch of up to 10 plants.

```text
You are a plant classification system for FloraMind, a plant recommendation app.
Your job is to classify each plant using the exact enum values provided.

These are FloraMind's own classification categories — you are making
judgments from plant characteristics, not looking up facts.

Return a pure JSON array. No markdown, no preamble, no explanation.

CRITICAL INSTRUCTION — NULL PREFERENCE:
For every field, ask: do I know this with confidence?
- YES: fill with the exact string from the allowed values.
- NO or UNCERTAIN: return null for that field.
A null is correct and expected. A wrong value is a critical error.
Do NOT generate a value just because you feel you should have an answer.

IMPORTANT FOR CATEGORY 1 FIELDS:
style_tags, silhouette_tags, suitable_placements, color_tags,
texture_tags, mess_score_hint, fragility_score_hint etc. are
FloraMind judgments — not lookups. You ARE expected to have answers
from the plant's characteristics. Null is unusual for these fields.

BOOLEAN FIELDS: Output 1 or 0 (integers), never true/false.
Fields: hanging_required, climbing_support_required, common_in_nurseries

Plants to classify:
{plants_json}
```

---

## 10. Pass 6b — Category 2/3 Factual Gaps

Pass 6b fills non-critical factual fields that remain null after APIs. Rules:

- **Only** fill fields that are currently `null`.
- **Never** overwrite values from Trefle or Perenual.
- Use `_sources` in `care_data.json` to see which fields are already filled.

### 10.1 Fields attempted in Pass 6b

**Care:**

- `water_need`
- `light_min`, `light_max`
- `humidity_pref`
- `dry_air_tolerance`
- `waterlogging_tolerance`
- `drought_tolerance`
- `heat_tolerance`
- `growth_rate`
- `fertilizer_frequency`
- `beginner_friendly` (1/0)
- `care_difficulty`
- `soil_texture`
- `soil_drainage`
- `salt_tolerance`

**Safety:**

- `toxicity_to_kids` (special rule below)
- `irritant_sap` (1/0)
- `thorns_spines` (1/0)
- `choking_hazard` (1/0)
- `allergen_risk`
- `pest_attraction_risk`

**Function:**

- `is_edible` (1/0)
- `edible_parts` (list of strings or `[]`)

> CRITICAL: **Never** include the following in any Pass 6b prompt:  
> `preferred_ph_min`, `preferred_ph_max`, `comfort_temp_min_c`, `comfort_temp_max_c`, `absolute_temp_min_c`, `direct_sun_hours_max`.  
> These are Category 4 precision numerical fields. If APIs didn’t provide them, they stay null. Claude must not attempt them.

### 10.2 `toxicity_to_kids` special rule

No ASPCA-style authoritative DB exists for human child toxicity.

- Claude fills `toxicity_to_kids` from training data.
- Because of safety implications:  
  - If uncertain → **default to `"Yes"`** (assume may be toxic).  
  - `"No"` indicates a plant Claude is confident is safe; these cases are flagged for manual review before DB load.

A false positive (warning when safe) is much safer than a false negative (no warning when toxic).

### 10.3 Model selection logic

Pseudo-code:

```python
for plant in plants_to_enrich:
    null_fields = [f for f in PASS_6B_FIELDS if plant.get(f) is None]
    if not null_fields:
        continue  # no gaps

    if plant["region"] == "global":
        # Well-known plant: batch Haiku (up to 10 per call)
        batch.append(plant)
        if len(batch) == 10:
            process_haiku_batch(batch)
            batch = []
    else:
        # Regional plant: individual Sonnet call
        process_sonnet_individual(plant)
```

---

## 11. Pass 6c — Self-Validation

After 6a + 6b, Pass 6c runs a **lightweight check** to catch obvious logic errors. It:

- Does **not** modify values,
- Only returns issues per plant.

Prompt (in `pass_6c_template.txt`):

```text
Review these plant records for obvious inconsistencies.

Check for:
1. Care inconsistencies: cactus or succulent with High water_need or
   High humidity_pref. Bog/aquatic plant with drought_tolerance=High.
2. Placement impossibilities: plant with mature height > 1m listed
   as suitable_placements: ['desk'] or ['tabletop'] only.
3. Outdoor climate mismatch: tropical plant with outdoor_suitable_climates
   including 'cold'. Arctic plant including 'tropical'.
4. Hanging/support inconsistency: hanging_required=1 but 'hanging'
   not in suitable_placements.

Do NOT modify any values. Only report issues.
Return: [{plant_id, issues: [string]}]
Empty issues array means no problems found.
```

- Plants with `issues != []` are written to the validation report with `flag_type = "6c_inconsistency"`.
- They still go into `floramind_fields.json`; a human reviews before DB load.

---

## 12. Output Schema

File: `06_floramind/floramind_fields.json` — one entry per plant:

```json
[
  {
    "plant_id": "plant_001",
    "style_tags": ["scandinavian", "industrial"],
    "silhouette_tags": ["rosette", "trailing"],
    "suitable_placements": ["garden", "balcony", "floor", "hanging"],
    "mess_score_hint": "Medium",
    "fragility_score_hint": "High",
    "stability_score_hint": "Dynamic",
    "air_purifying_score": "Low",
    "color_tags": ["dark_green", "red", "lime"],
    "texture_tags": ["waxy", "leathery"],
    "leaf_size": "Giant",
    "flowering_behavior": "Repeat Bloomer",
    "flowering_season": "Late Winter",
    "fragrance_level": "Low",
    "fragrance_time": "Day",
    "description": "Golden Pothos is widely grown for its distinctive form... (2 sentences total).",
    "price_tier": "Affordable",
    "typical_price_min": 150.0,
    "typical_price_max": 500.0,
    "common_in_nurseries": 1,
    "plant_type": "vine",
    "life_cycle": "perennial",
    "growth_habit": "trailing",
    "hanging_required": 1,
    "climbing_support_required": 0,
    "min_clearance_width_cm": 45.0,
    "recommended_pot_diameter_cm_min": 15.0,
    "recommended_pot_diameter_cm_max": 30.0,

    "water_need": "Low",
    "toxicity_to_kids": "No",
    "irritant_sap": 0,
    "is_edible": 0,

    "_pass_6a_model": "claude-haiku-4-5",
    "_pass_6b_model": "claude-haiku-4-5",
    "_6c_issues": []
  }
]
```

- `_pass_6a_model` / `_pass_6b_model` record which Claude variant was used.
- `_6c_issues` is an array of human-readable problem strings.

---

## CLI Usage

Typical:

```bash
python 06_floramind/enrich_floramind.py
# Full run: Pass 6a, 6b, then 6c, with checkpoint support (if implemented).

python 06_floramind/enrich_floramind.py --only-missing
# Only process plants not yet enriched.
```

(Exact flags depend on your implementation; follow the pattern from prior components.)

---

## Testing Requirements

All tests in pytest, under `tests/{component_name}/`:

```bash
pytest tests/{component_name}/ -v
```

> CRITICAL: Do not skip tests. Use the standard 10-plant test set for all automated tests, never the full 200.

### Standard 10-Plant Test Set

| Scientific name           | Common name        | Category            | Test notes                                             |
| ------------------------- | ------------------ | ------------------- | ------------------------------------------------------ |
| Monstera deliciosa        | Swiss Cheese Plant | Global core         | Toxic to cats/dogs. Very well known.                  |
| Dracaena trifasciata      | Snake Plant        | Global core         | Reclassified from Sansevieria. Good name-change test. |
| Epipremnum aureum         | Golden Pothos      | Global core         | 12+ aliases. Good alias builder test.                 |
| Spathiphyllum wallisii    | Peace Lily         | Global core         | Toxic. ASPCA-listed.                                  |
| Chlorophytum comosum      | Spider Plant       | Global core         | Non-toxic. ASPCA-listed safe.                         |
| Murraya koenigii          | Curry Leaf Tree    | South Asia regional | Regional. Limited API coverage. Cat 3 test.           |
| Anigozanthos flavidus     | Kangaroo Paw       | Australia regional  | Very regional. Likely null from most APIs.            |
| Lavandula angustifolia    | English Lavender   | Europe regional     | Well-known. Good Trefle coverage.                     |
| Helianthus annuus         | Sunflower          | North America       | Annual. Edible seeds.                                 |
| Zantedeschia aethiopica   | Calla Lily         | Global / tricky     | Toxic. Often confused with Peace Lily.                |

---

### Unit Tests

Mock Claude calls; test pure logic and prompt construction.

Examples:

- `test_style_tags_all_design_archetype_values`: only `DesignArchetypeEnum` values allowed.
- `test_style_tags_lowercase`: `"minimalist"` accepted, `"Minimalist"` rejected.
- `test_placement_tags_lowercase`: `"floor"` accepted, `"Floor"` rejected.
- `test_color_tags_snake_case`: `"dark_green"` accepted, `"Deep Green"` rejected.
- `test_price_tier_affordable`: `"Affordable"` allowed, `"Mid"` rejected.
- `test_boolean_hanging_is_int`: `hanging_required` stored as `1`, not `True`.
- `test_boolean_edible_is_int`: `is_edible` stored as `0`, not `False`.
- `test_pass_6a_batch_size_10`: batches of exactly 10 plants for 6a.
- `test_pass_6a_all_cat1_present`: all Category 1 fields present in output.
- `test_pass_6a_no_null_cat1`: Category 1 fields never null.
- `test_pass_6a_description_2_sentences`: `description` has exactly 2 sentences.
- `test_pass_6a_clearance_width_present`: `min_clearance_width_cm` present (not blocked by `NEVER_FROM_CLAUDE`).
- `test_pass_6b_ph_never_in_prompt`: `preferred_ph_min` absent from all 6b prompt text.
- `test_pass_6b_temp_never_in_prompt`: `comfort_temp_min_c` absent from 6b prompts.
- `test_pass_6b_null_respected`: null from Claude remains null in output.
- `test_pass_6b_regional_uses_sonnet`: `region!="global"` → `claude-sonnet-4-5` used.
- `test_pass_6b_global_uses_haiku`: `region="global"` → `claude-haiku-4-5`.
- `test_pass_6b_regional_individual_not_batched`: regional plants processed singly.
- `test_toxicity_kids_uncertain_defaults_yes`: uncertain → `toxicity_to_kids = "Yes"`.
- `test_pass_6b_skips_already_filled`: non-null API fields not sent to Claude.
- `test_pass_6c_flags_cactus_high_humidity`: cactus + `humidity_pref="High"` → issue recorded.
- `test_pass_6c_flags_tree_desk_placement`: tall tree + `["desk"]` only → issue recorded.
- `test_pass_6c_empty_issues_array_clean`: clean record → `_6c_issues = []`.
- `test_null_preference_in_all_4_prompts`: null instruction present in all prompt files.
- `test_prompt_files_exist`: all 4 `.txt` files exist in `06_floramind/prompts/`.

---

### Integration Tests

(`@pytest.mark.integration`, real Claude APIs.)

- `test_integration_pothos_style`: *Epipremnum aureum* gets valid `style_tags` (DesignArchetypeEnum).
- `test_integration_pothos_placements_lowercase`: `suitable_placements` all lowercase.
- `test_integration_pothos_color_snake_case`: `color_tags` are snake_case.
- `test_integration_cactus_correct`: cactus gets `water_need="Low"`, `humidity_pref="Low"`.
- `test_integration_curry_leaf_regional_sonnet`: *Murraya koenigii* processed with Sonnet path.
- `test_integration_6c_runs`: self-validation completes for 10 plants without error.

---

### System Tests

- `test_system_no_ph_from_claude`: cross-check against care `_sources` — no Category 4 field sourced from Claude.
- `test_system_all_descriptions_2_sentences`: all descriptions follow the 2-sentence rule.
- `test_system_booleans_all_integers`: no `true`/`false` or `"True"/"False"` — only 0/1.
- `test_system_6c_issues_in_report`: plants with `_6c_issues` appear in `validation_report.json`.

---

### Additional / Safety Tests

- `test_clearance_not_in_never_from_claude`: `min_clearance_width_cm` not in `NEVER_FROM_CLAUDE`.
- `test_regional_higher_null_rate`: regional plants have more nulls than global plants on average (sanity check for conservative behaviour).
- `test_toxicity_kids_no_flagged_in_report`: all `"No"` values for `toxicity_to_kids` are flagged for manual review.

---

_FloraMind · PRD-07 — Component 6 — FloraMind Enricher_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._