# FloraMind – Plant Data Pipeline

## PRD-01 — Component 0 — Plant List Curator

_The master 200-plant list — what to build, why it must be verified before anything else_

|              |                                                                                                  |
| ------------ | ------------------------------------------------------------------------------------------------ |
| **Output**   | `00_plant_list/plant_list.json`                                                                  |
| **Script**   | `00_plant_list/curate_plant_list.py` (validator only — content generated separately)             |
| **Depends on** | `utils.py` (PRD-00 must be complete first)                                                    |
| **Cost**     | $0.00                                                                                            |
| **Session**  | Session 1 — after PRD-00 is complete                                                             |

---

## 1. Why This Component Exists

Every other component in the pipeline starts from `plant_list.json`. It is the authoritative list of which 200 plants exist in the FloraMind database. Component 1 (Taxonomy) verifies their scientific names. Component 2 (Images) fetches photos for them. Components 3–7 enrich them. Component 8 (Merger) joins all results together using `plant_id` as the key.

If `plant_list.json` has a wrong scientific name, that plant gets incorrect taxonomy data, fails ASPCA lookup, and may get merged data from a completely different plant. A wrong `plant_id` would cause data from two different plants to collide in the merger. Getting this file right before anything else runs is the single most cost-effective quality check in the entire pipeline.

This is why the validator script exists — not just to check formatting, but to enforce the constraints that protect downstream components.

---

## 2. Why Content Is Generated in Regular Chat, Not Claude Code

The plant list content — deciding which 200 plants to include, which region each belongs to, what category they are — is a curatorial decision, not a coding task. Claude Code is a tool for writing and running Python scripts. It is not the right tool for debating whether Curry Leaf Tree should be in the South Asia batch or whether Frangipani belongs in Southeast Asia or globally.

The right workflow is: generate a draft plant list in regular chat using Claude, review it yourself (does this look like a real nursery selection?), make adjustments, then run the validator script that Claude Code built to ensure it is correctly structured before it enters the pipeline.

---

## 3. Two-Step Process

### Step 1 — Generate content (do this in regular chat, not Claude Code)

Ask Claude in a regular chat to generate the 200-plant JSON. Use this prompt:

> Generate a JSON array of 200 plants for FloraMind.  
> Distribution: 120 with region=global, then exactly 16 each for  
> south_asia, southeast_asia, europe, north_america, australia.  
> Global plants: popular indoor houseplants, succulents, balcony plants.  
> Regional plants: only include plants commonly available in nurseries  
> in that specific region — not plants that technically grow there wild.  
> Each entry: {scientific_name, common_name, category, region}  
> category must be one of: indoor, succulent, balcony, garden, tropical  
> Return only the JSON array, no explanation.

After generating: review the list critically. Ask yourself for each regional batch: if someone in that region walked into a local plant shop, would they actually find this plant? A plant being botanically native to a region does not mean it is sold in nurseries there. Remove anything that seems obscure or hard to find. Add gaps. This manual review is what makes the regional batches useful.

### Step 2 — Validate structure (Claude Code builds this script)

Claude Code builds `curate_plant_list.py`. This script takes the JSON content and validates it rigorously before it enters the pipeline. Claude Code is writing a Python script that enforces rules — that is exactly what it is good at.

---

## 4. Why POWO Verification Is Done Before Everything Else

Scientific names are unstable. Botanical authorities reclassify plants when new genetic evidence emerges. The plant the world calls *Sansevieria trifasciata* was reclassified to *Dracaena trifasciata* in 2017. Many databases and APIs still use the old name. If your `plant_list.json` has the old name and Trefle uses the new name, the care data fetch will fail silently for that plant — you will think it got no care data from Trefle when actually Trefle had it all along, just under a different name.

Component 1 (Taxonomy Backbone, PRD-02) verifies every scientific name against POWO/Kew, the global botanical authority, and updates `plant_list.json` with the POWO-accepted name before any other component runs. This is why `plant_list.json` has a `powo_verified` field — it tracks whether Component 1 has run for each plant.

---

## 5. `plant_list.json` Schema

Each entry must have exactly these fields and no others. Do not add extra fields — they will cause the validator to fail.

Example structure:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Monstera deliciosa",
    "common_name": "Swiss Cheese Plant",
    "category": "indoor",
    "region": "global",
    "powo_verified": false
  }
  // ...199 more entries
]
```

- `plant_id`: zero-padded sequential identifier from `plant_001` to `plant_200`. These IDs are permanent — once assigned they never change, because they become the join key across all 8 component output files.
- `scientific_name`: the scientific name as you currently believe it to be. Component 1 will verify and correct this against POWO.
- `common_name`: the primary English common name used in the plant's main market region.
- `category`: what kind of plant this is primarily used as.  
  - `indoor` = houseplant  
  - `succulent` = drought-tolerant pot plant  
  - `balcony` = suitable for outdoor pots/planters  
  - `garden` = primarily an outdoor ground plant  
  - `tropical` = large-leaved tropical houseplant
- `region`: which regional batch this plant belongs to. `global` means it is available everywhere and should be recommended to all users. A regional value means it is specifically for that region's library.
- `powo_verified`: always `false` when creating the initial list. Component 1 sets this to `true`.

---

## 6. `curate_plant_list.py` — What to Build

This script does not generate plant content. It takes a JSON file as input and validates it, assigns IDs, and writes the final `plant_list.json`. Think of it as a strict linter for the plant list.

### 6.1 What the script must do

1. Load raw plant JSON from the file specified by `--input` argument.
2. Assign sequential `plant_id`s starting from `plant_001` if `plant_id` fields are missing.
3. Validate that every entry has all required fields: `scientific_name`, `common_name`, `category`, `region`.
4. Validate that `category` is one of the 5 allowed values.
5. Validate that `region` is one of the 6 allowed values.
6. Check for duplicate `scientific_name`s — if two entries have the same `scientific_name`, reject the file and print which plants conflict.
7. Count entries per region and warn if the distribution does not match targets (120 global, 16 per regional batch). In `--strict` mode, this warning becomes a fatal error.
8. Add `powo_verified: false` to every entry that does not already have it.
9. Write the validated, ID-assigned output to `00_plant_list/plant_list.json`.
10. Print a summary: total plants, distribution by region, any errors found.

### 6.2 Allowed values

```python
ALLOWED_CATEGORIES = ['indoor', 'succulent', 'balcony', 'garden', 'tropical']

ALLOWED_REGIONS = ['global', 'south_asia', 'southeast_asia',
                   'europe', 'north_america', 'australia']

DISTRIBUTION_TARGETS = {
    'global': 120,
    'south_asia': 16, 'southeast_asia': 16,
    'europe': 16, 'north_america': 16, 'australia': 16,
}
```

### 6.3 CLI usage

```bash
python 00_plant_list/curate_plant_list.py --input raw_plants.json
# Validates, assigns IDs, writes to 00_plant_list/plant_list.json

python 00_plant_list/curate_plant_list.py --input raw_plants.json --strict
# Same, but distribution warnings become fatal errors
```

### 6.4 Example output

```text
Validating 200 plants...
Distribution: global=120, south_asia=16, southeast_asia=16,
europe=16, north_america=16, australia=16
Validation: PASSED
Written: 00_plant_list/plant_list.json

# On failure:
ERROR: Duplicate scientific name found:
plant_042 and plant_107 both have: Ficus lyrata
Fix the input file and re-run.
```

---

## 7. After the Validator — Before Running Component 1

After `curate_plant_list.py` produces `plant_list.json`, do a final manual spot-check: open the file, scan through the regional batches, and verify that the plants in each batch feel right for that region. If you are uncertain about a regional plant, look it up on a local nursery website for that region. It takes 10 minutes and prevents you from building an entire database around plants that nobody in that region can actually buy.

---

## Testing Requirements

All tests written in pytest. Place in `tests/{component_name}/`. Run:

```bash
pytest tests/{component_name}/ -v
```

> CRITICAL: Do not skip tests. Each component must pass all unit tests before moving to integration tests. Use the 10-plant test set for all automated tests, never the full 200-plant list.

### Standard 10-Plant Test Set (use for all tests)

| Scientific name         | Common name        | Category            | Test notes                                             |
| ----------------------- | ------------------ | ------------------- | ------------------------------------------------------ |
| Monstera deliciosa      | Swiss Cheese Plant | Global core         | Toxic to cats/dogs. Very well known.                  |
| Dracaena trifasciata    | Snake Plant        | Global core         | Reclassified from Sansevieria. Good name-change test. |
| Epipremnum aureum       | Golden Pothos      | Global core         | 12+ aliases. Good alias builder test.                 |
| Spathiphyllum wallisii  | Peace Lily         | Global core         | Toxic. ASPCA-listed.                                  |
| Chlorophytum comosum    | Spider Plant       | Global core         | Non-toxic. ASPCA-listed safe.                         |
| Murraya koenigii        | Curry Leaf Tree    | South Asia regional | Regional. Limited API coverage. Cat 3 test.           |
| Anigozanthos flavidus   | Kangaroo Paw       | Australia regional  | Very regional. Likely null from most APIs.            |
| Lavandula angustifolia  | English Lavender   | Europe regional     | Well-known. Good Trefle coverage.                     |
| Helianthus annuus       | Sunflower          | North America       | Annual. Edible seeds.                                 |
| Zantedeschia aethiopica | Calla Lily         | Global / tricky     | Toxic. Often confused with Peace Lily.                |

---

### Unit Tests

Test individual functions in isolation. Mock all external HTTP calls with `responses` or `unittest.mock`.

- `test_required_fields_missing_scientific`: entry without `scientific_name` raises `ValidationError`
- `test_required_fields_missing_common`: entry without `common_name` raises `ValidationError`
- `test_required_fields_missing_category`: entry without `category` raises `ValidationError`
- `test_required_fields_missing_region`: entry without `region` raises `ValidationError`
- `test_invalid_category`: `category='tree'` raises `ValidationError` with message listing allowed values
- `test_invalid_region`: `region='middle_east'` raises `ValidationError`
- `test_duplicate_scientific_names`: two entries with same `scientific_name` raises error naming both
- `test_assign_ids_none_present`: 200 entries get ids `plant_001` through `plant_200`
- `test_assign_ids_some_present`: entries with ids keep theirs, gaps are filled
- `test_ids_zero_padded`: id is `plant_001` not `plant_1`
- `test_powo_verified_set_false`: `powo_verified=false` added to all entries
- `test_distribution_correct_no_warning`: correct distribution produces no warnings
- `test_distribution_wrong_warns`: 121 global entries triggers warning
- `test_strict_mode_distribution_fatal`: wrong distribution in `--strict` mode raises `SystemExit`
- `test_200_total_enforced`: 201 entries raises error
- `test_output_written`: `plant_list.json` created in `00_plant_list/`
- `test_summary_printed`: stdout contains total count and distribution

### Integration Tests

Integration tests (marked `@pytest.mark.integration`) run end-to-end:

- `test_integration_roundtrip`: load raw JSON, validate, save, reload, compare all fields
- `test_integration_strict_fails_on_warning`: strict mode fails on 119 global plants

### System Tests

System tests ensure downstream compatibility:

- `test_system_downstream_compatible`: output `plant_list.json` readable by `fetch_powo.py`
- `test_system_ids_unique`: no two entries share a `plant_id`

### Additional / Safety Tests

- `test_no_regional_as_global`: none of the 16-per-region plants have `region=global`
- `test_ids_sequential`: ids are exactly `plant_001` through `plant_200` with no gaps
- `test_extra_fields_preserved`: unknown extra fields in input are passed through

---

_FloraMind · PRD-01 — Component 0 — Plant List Curator_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._