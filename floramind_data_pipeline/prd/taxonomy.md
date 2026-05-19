# FloraMind – Plant Data Pipeline

## PRD-02 — Component 1 — Taxonomy Backbone

_Why scientific names must be verified first, how POWO works, and what to do when names change_

|              |                                                                                          |
| ------------ | ---------------------------------------------------------------------------------------- |
| **Script**   | `01_taxonomy/fetch_powo.py`                                                              |
| **Input**    | `00_plant_list/plant_list.json`                                                          |
| **Output**   | `01_taxonomy/taxonomy.json` + `01_taxonomy/name_changes.json`                           |
| **API**      | <https://powo.science.kew.org/api/2/> (free, no API key required)                       |
| **Rate limit** | No hard limit — use 1 request/second out of courtesy                                  |
| **Run order** | Must run before **all** other components. Sets the canonical join key.                 |

---

## 1. Why This Component Must Run First

Every component in this pipeline looks up plants by scientific name. Trefle, Perenual, iNaturalist, and GBIF all use scientific names. If two components use different versions of a plant's name — one using the old name, one using the new name — their results cannot be joined together.

Scientific names are not stable. Botanical authorities reclassify plants when new genetic evidence emerges. The most notable recent example: *Sansevieria trifasciata* (Snake Plant) was reclassified to *Dracaena trifasciata* in 2017. Databases that were not updated still use the old name. If your `plant_list.json` has `"Sansevieria trifasciata"` and Trefle returns data under `"Dracaena trifasciata"`, the care data fetch appears to fail even though Trefle had the data.

This component verifies every scientific name against POWO (Plants of the World Online), published by the Royal Botanic Gardens, Kew. POWO is the global authority on plant taxonomy — its accepted names are used by GBIF, iNaturalist, and scientific literature worldwide. After this component runs, `plant_list.json` is updated so every entry uses the POWO-accepted name. All subsequent components use this corrected name. Joins always succeed.

---

## 2. What POWO Is and Why It Is the Right Source

POWO is published by the Royal Botanic Gardens, Kew, one of the world’s leading botanical research institutions. It maintains a database of ~1.4 million plant species with authoritative information on accepted names, synonyms, and native geographic distribution. Unlike commercial APIs, POWO represents the scientific consensus on what a plant’s correct name is.

POWO’s API is free, requires no API key, and has no hard rate limit. Out of courtesy and to avoid getting blocked, the script sleeps 1 second between requests.

For the FloraMind use case, POWO provides three things:

- The **accepted scientific name** (which may differ from what’s in `plant_list.json`)
- The plant’s **family** and **genus**
- Its **native distribution** by TDWG region codes

The native distribution becomes context for the Geography Enricher in Component 5.

---

## 3. Dependencies — Read Before Implementing

| File / Component                  | What to read from it                                                             | Why it matters here                                                |
| --------------------------------- | ------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `utils.py`                        | `load_json`, `save_json`, `load_checkpoint`, `mark_completed`, `log_error`, `get_with_retry` | Core I/O, checkpoint system, HTTP retry with exponential backoff |
| `00_plant_list/plant_list.json`   | `scientific_name` for each plant                                                | Primary input — every plant must be looked up against POWO        |

---

## 4. How the Script Works — Step by Step

### 4.1 Setup

- Load `plant_list.json`.
- Load the checkpoint for `"01_taxonomy"`.
- Load `taxonomy.json` if it already exists (for `--only-missing` runs).  
  The taxonomy output file is loaded and **appended to**, not replaced, so partial runs accumulate results correctly.

### 4.2 The fetch loop

For each plant **not** in the checkpoint:

1. Search POWO using the search endpoint with the plant’s `scientific_name` and `filter=species`.  
   The search endpoint returns a list of matches — take the first result that has `accepted == true`.
2. If no accepted result is found:
   - Record `_powo_found = false` for that plant.
   - Log the failure to `error_log.json`.
   - Mark the plant as completed in the checkpoint (it was processed — it just failed).
   - Continue. Do **not** crash the script.
3. If a match is found:
   - Fetch the full taxon details using the POWO ID (`fqId`) from the search result.
   - Full details include family, genus, native distribution regions, and synonyms.
4. Check if the POWO-returned accepted name differs from the `scientific_name` in `plant_list.json`.  
   If they differ:
   - Record both in `name_changes.json`.
   - Do **not** update `plant_list.json` yet.
5. Write the result to `taxonomy.json`.  
   Mark the plant as completed in the checkpoint **immediately**.
6. Sleep 1 second before the next plant.

### 4.3 After the loop — updating `plant_list.json`

After **all** plants are processed:

- Apply all name changes from `name_changes.json` to `plant_list.json` in a single atomic write.  
  The update happens once at the end, not incrementally during the loop. This avoids an inconsistent state where some plants use old names and some use new names.
- After updating `plant_list.json`, set `powo_verified = true` for every plant that was successfully found in POWO.

### 4.4 The `--verify-only` flag

When `--verify-only` is passed:

- The script fetches POWO data and reports:
  - Any name changes
  - Any plants not found
- It **does not** write any output files.
- It **does not** change `plant_list.json`.

Use this as a pre-flight check before committing to a full run.

---

## 5. API Details

### Step 1: Search for the plant

```text
GET https://powo.science.kew.org/api/2/search

params:
  q       = "Monstera deliciosa"   # the scientific name
  filters = "species"              # return species-level results only

# Response structure (simplified):
# {
#   results: [
#     {
#       fqId: "urn:lsid:ipni.org:names:77166819-1",
#       name: "Monstera deliciosa",
#       accepted: true,
#       synonym: false,
#       ...
#     }
#   ]
# }
```

### Step 2: Get full taxon details

```text
GET https://powo.science.kew.org/api/2/taxon/{fqId}

# Response includes (simplified):
# name: "Monstera deliciosa"      # accepted name
# family: "Araceae"
# genus: "Monstera"
# distribution.natives: [ { tdwgCode: "MEX" }, { tdwgCode: "COS" }, ... ]
# synonyms: [ { name: "Philodendron pertusum" }, ... ]
```

The `fqId` from the search result is the POWO identifier — a URN like `"urn:lsid:ipni.org:names:77166819-1"`. Store this as `powo_id` in the output. It is a stable identifier for future lookups.

---

## 6. Output Schema

### `01_taxonomy/taxonomy.json` — one entry per plant

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Monstera deliciosa",
    "accepted_scientific_name": "Monstera deliciosa",
    "family": "Araceae",
    "genus": "Monstera",
    "powo_id": "urn:lsid:ipni.org:names:77166819-1",
    "native_distribution": ["MEX", "BLZ", "GTM", "HND", "NIC", "CRI", "PAN", "COL"],
    "synonyms": ["Philodendron pertusum"],
    "_powo_found": true,
    "_name_changed": false
  }
]
```

### `01_taxonomy/name_changes.json` — one entry per name change

```json
[
  {
    "plant_id": "plant_XXX",
    "our_name": "Sansevieria trifasciata",
    "powo_accepted": "Dracaena trifasciata",
    "timestamp": "2024-01-01T00:00:00Z"
  }
]
```

---

## 7. CLI Flags

```bash
python 01_taxonomy/fetch_powo.py
# Normal run. Fetches POWO data for all plants not in checkpoint.
# Writes taxonomy.json and name_changes.json.
# At end: updates plant_list.json with corrected names.

python 01_taxonomy/fetch_powo.py --verify-only
# Fetch and report only. No file writes. No plant_list.json changes.
# Run this first to see what will change.

python 01_taxonomy/fetch_powo.py --only-missing
# Process only plants not yet in checkpoint.
# Use this to resume after a failure or to add new plants.

python 01_taxonomy/fetch_powo.py --plant-id plant_042
# Process only the specified plant. Useful for debugging a single entry.
```

---

## 8. Error Handling and Edge Cases

### 8.1 Plant not found in POWO

Some plants — particularly regional cultivars or very recently described species — may not be in POWO. This is not a pipeline failure.

- Set `_powo_found = false`
- Log the error
- Continue

The merger will handle this by:

- Using the original name from `plant_list.json`
- Flagging the plant in the validation report

### 8.2 Multiple results from POWO search

When a search returns multiple results:

- Always take the first result with `accepted == true`.
- If no accepted result exists (all results are synonyms):
  - Take the first synonym
  - Follow its accepted name by fetching that accepted species
- Do **not** silently pick a wrong plant.

### 8.3 API returns a synonym instead of an accepted name

If the POWO search returns a result where `accepted == false` (it is a synonym), the response will include a reference to the accepted taxon.

- Fetch the accepted taxon by its `fqId`
- Use that record for output
- Log this as a name change

### 8.4 Updating `plant_list.json` after name changes

The update must be **atomic**:

- Build the complete updated list in memory first
- Then write it in a single `save_json` call

Never write partially-updated data to disk.

---

## Testing Requirements

All tests written in pytest. Place in `tests/{component_name}/`. Run:

```bash
pytest tests/{component_name}/ -v
```

> CRITICAL: Do not skip tests. Each component must pass all unit tests before moving to integration tests. Use the 10-plant test set for all automated tests, never the full 200-plant list.

### Standard 10-Plant Test Set (use for all tests)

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

Test individual functions in isolation. Mock all external HTTP calls with `responses` or `unittest.mock`.

- `test_powo_search_accepted_result`: mock response returns accepted plant, name extracted correctly
- `test_powo_search_synonym_followed`: synonym result followed to accepted taxon
- `test_powo_search_no_results`: empty results array → `_powo_found = false`, no crash
- `test_powo_full_taxon_fields`: family, genus, `powo_id`, `native_distribution`, `synonyms` all extracted
- `test_name_change_detected`: different accepted name → `name_changes.json` entry created
- `test_name_change_logged_correctly`: name_changes entry has `our_name`, `powo_accepted`, `timestamp`
- `test_no_name_change_when_same`: identical name → `_name_changed = false`, no name_changes entry
- `test_not_found_logged`: `_powo_found = false` written, `error_log.json` updated, script continues
- `test_checkpoint_skip`: plant in checkpoint not re-fetched
- `test_mark_completed_after_each`: checkpoint written after every plant, not only at end
- `test_1sec_sleep`: `time.sleep(1)` called between requests
- `test_verify_only_no_writes`: `--verify-only` does not create or modify any files
- `test_plant_list_update_atomic`: name changes applied in one atomic write at end
- `test_plant_list_not_updated_mid_loop`: `plant_list.json` unchanged until all plants processed
- `test_powo_verified_set_true`: `powo_verified = true` in `plant_list.json` after successful lookup
- `test_rate_limit_propagated`: `RateLimitError` from `get_with_retry` propagated up correctly

---

### Integration Tests

End-to-end tests with real POWO calls against the 10-plant test set (mark with `@pytest.mark.integration`):

- `test_integration_monstera`: *Monstera deliciosa* → `family = "Araceae"`, `genus = "Monstera"`
- `test_integration_snake_plant_reclassified`: `"Sansevieria trifasciata"` query returns *Dracaena trifasciata*
- `test_integration_snake_plant_name_change`: *Dracaena trifasciata* has *Sansevieria* in synonyms
- `test_integration_pothos`: *Epipremnum aureum* found, native distribution includes SE Asia codes
- `test_integration_10_plants`: all 10 test plants return `_powo_found = true`
- `test_integration_synonyms_nonempty`: at least one synonym returned for *Dracaena trifasciata*

---

### System Tests

Run after upstream components completed on the test set.

- `test_system_all_plants_have_entry`: `taxonomy.json` has entry for every `plant_id` in `plant_list.json`
- `test_system_no_null_accepted_names`: no entry has `accepted_scientific_name == null`
- `test_system_name_changes_reflected`: `plant_list.json` updated for any name changes detected
- `test_system_output_loadable_by_downstream`: `taxonomy.json` parseable by Component 3 and Component 5

---

### Additional / Safety Tests

- `test_atomic_plant_list_update`: simulated write failure during name update does not corrupt `plant_list.json`
- `test_multiple_name_changes_all_applied`: 3 name changes in one run all reflected in `plant_list.json`
- `test_partial_run_resume`: run for 5 plants, interrupt, resume with `--only-missing`, remaining 5 processed

---

_FloraMind · PRD-02 — Component 1 — Taxonomy Backbone_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._