# FloraMind – Plant Data Pipeline

## PRD-05 — Component 4 — Safety Fetcher

_Why ASPCA is non-negotiable, what Unknown means, and why the test mode must never be skipped_

|              |                                                                                               |
| ------------ | --------------------------------------------------------------------------------------------- |
| **Script**   | `04_safety/scrape_aspca.py`                                                                   |
| **Input**    | `00_plant_list/plant_list.json` + `01_taxonomy/taxonomy.json`                                 |
| **Output**   | `04_safety/aspca_lookup.json` + `04_safety/safety.json`                                      |
| **Source**   | <https://www.aspca.org/pet-care/animal-poison-control/toxic-plants-a-z>                      |
| **Cost**     | $0.00                                                                                         |
| **MANDATORY**| Run `--test` before full run. Do not skip this. There are no exceptions.                     |

---

## 1. Why This Is the Most Safety-Critical Component

Every other component in this pipeline produces data that affects the quality of recommendations. This component produces data that affects **physical safety**. A wrong toxicity value — specifically, a plant shown as safe when it is actually toxic — could lead a user to bring home a plant that kills their cat or dog.

This is not hypothetical:

- Lilies (*Lilium* and *Hemerocallis* species) are extremely toxic to cats — even small amounts can cause acute kidney failure.
- Sago Palm is toxic to both cats and dogs and has a high fatality rate.
- Oleander is toxic to most animals.

If any of these plants appears as “not toxic” in FloraMind because of a scraping bug or an AI error, the consequences could be severe.

**Rule:** ASPCA is the **only** acceptable source for `toxicity_to_cats` and `toxicity_to_dogs`.

- No AI.
- No other database.
- No guessing.

If a plant is **not found** in ASPCA: the result is `"Unknown"`, **never** `"No"` / “safe”.

---

## 2. Why ASPCA and Not Another Source

The American Society for the Prevention of Cruelty to Animals (ASPCA):

- Maintains the most comprehensive and authoritative **pet toxicity** database for plants.
- Their Animal Poison Control Center handles 400,000+ cases per year.
- Plant toxicity lists are maintained by **veterinary toxicologists** and updated regularly.

There is no free structured API for ASPCA data — it must be **scraped** from their website. This is acceptable because:

- The data is publicly available.
- ASPCA’s mission is to inform the public about pet safety.

---

## 3. What “Unknown” Means — and Why It Is Not “Safe”

When ASPCA does not have a record for a plant, toxicity is **Unknown**.

- Unknown means exactly that: we **do not know**.
- It does **not** mean the plant is safe.
- Many toxic plants are not in the ASPCA database, especially obscure regional plants.

In the FloraMind UI, **Unknown** shows an amber warning badge:

> “Toxicity not confirmed. Check with your vet before bringing this plant home if you have pets.”

This is the correct response to uncertainty — warn the user rather than assume safety.

- `"No"` (not toxic) is recorded **only** if the plant appears on ASPCA’s **explicit non-toxic list**.
- ASPCA publishes both a **toxic list** and a **non-toxic list**.
- A plant that appears on neither list is **Unknown**.

---

## 4. Why the Test Mode Is Mandatory

ASPCA’s website structure can change without notice. If ASPCA redesigns their pages and the scraper’s CSS selectors no longer work, the scraper might:

- Return 0 plants,
- Return incorrect data,
- Or silently produce all-safe results because parsing broke.

The `--test` mode checks the scraper against 10 plants with **known toxicity** before the full scrape:

- If any known-toxic plant comes back as `"No"` or `"Unknown"`,
- Or any known-safe plant comes back as `"Yes"`,

…then the test **fails** and the script **refuses to continue**. This catches scraper breakage before it corrupts the database.

This test must be run **every time** before the full scrape, even if you ran it yesterday. ASPCA can update their site at any time.

---

## 5. Dependencies — Read Before Implementing

| File / Component                  | What to read from it                                                                       | Why it matters here                                      |
| --------------------------------- | ----------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| `utils.py`                        | `load_json`, `save_json`, `load_checkpoint`, `mark_completed`, `log_error`, `fuzzy_match`, `get_with_retry` | Core helpers — `fuzzy_match` is critical for name matching |
| `00_plant_list/plant_list.json`   | `plant_id`, `scientific_name`, `common_name`                                              | Input — all three used for ASPCA matching               |
| `01_taxonomy/taxonomy.json`       | `accepted_scientific_name`, `synonyms[]`                                                  | Synonyms tried if current name fails — key for reclassifications |

---

## 6. Two-Phase Implementation

### Phase A — Build the ASPCA lookup table

- Scrape:
  - ASPCA **toxic plants** page.
  - ASPCA **non-toxic plants** page.
- Parse every plant entry on both pages.
- Build a lookup structure indexed:
  - by **scientific name** (normalised),
  - and by **common name** (normalised).
- Store as `04_safety/aspca_lookup.json`.

Rationale:

- Matching 200 plants one-at-a-time via live scraping would be:
  - Slow,
  - Fragile,
  - Higher risk of being blocked.
- Building the lookup once and then matching in-memory is faster and more reliable.

Respectful scraping:

- Sleep **2 seconds** between page loads to avoid being blocked.
- ASPCA is a user-facing website, not an API.

### Phase B — Match each plant to the lookup

For each plant, attempt these **in order**, stopping at the first success:

1. Exact match on `accepted_scientific_name` (case-insensitive, trimmed).
2. Exact match on each `synonym` from `taxonomy.json` (handles reclassified plants where ASPCA still uses old names).
3. Fuzzy match on `scientific_name` with `threshold = 90` (handles small spelling differences).
4. Fuzzy match on `common_name` with `threshold = 85` (handles plants where ASPCA uses a common name but plant_list uses scientific).

If **no** match after all four attempts:

- Result = `"Unknown"` (for both cats and dogs).
- Never `"No"`.

---

## 7. The Test Mode — Exact Implementation

```python
KNOWN_TOXIC = [
    ("Monstera deliciosa", "cats", "Yes"),
    ("Spathiphyllum wallisii", "cats", "Yes"),
    ("Zantedeschia aethiopica", "cats", "Yes"),
    ("Nerium oleander", "cats", "Yes"),
    ("Lilium longiflorum", "cats", "Yes"),
]

KNOWN_SAFE = [
    ("Chlorophytum comosum", "cats", "No"),
    ("Chamaedorea elegans", "cats", "No"),
    ("Phalaenopsis amabilis", "cats", "No"),
    ("Nephrolepis exaltata", "cats", "No"),
    ("Calathea orbifolia", "cats", "No"),
]
```

For each in `KNOWN_TOXIC`:

- If result is `"No"` **or** `"Unknown"`:
  - Print a clear error (plant name, expected vs actual).
  - `sys.exit(1)`.

For each in `KNOWN_SAFE`:

- If result is `"Yes"`:
  - Print error and `sys.exit(1)`.

Only if **all 10** plants return the expected result:

- Test passes.
- Full scrape is allowed to proceed.

---

## 8. Result Values — Exactly Three

| Value      | Meaning / Source                                                             | UI behaviour                                                                                                     |
| ---------- | ---------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| **Yes**    | Plant appears on ASPCA’s explicit **toxic** list for that animal.           | Red warning badge. “This plant is toxic to cats/dogs. Keep out of reach.”                                       |
| **No**     | Plant appears on ASPCA’s explicit **non-toxic** list for that animal.       | Green safe badge. “Listed as non-toxic to cats/dogs by ASPCA.”                                                  |
| **Unknown**| Plant not found in ASPCA database (neither toxic nor non-toxic list).       | Amber warning badge. “Toxicity not confirmed. Check with vet before bringing home if you have pets.”           |

> CRITICAL: There is **no** fourth option. Do **not** add `"probably safe"`, `"likely toxic"`, or any other value. Three values only.

---

## 9. Output Schema

### `04_safety/aspca_lookup.json` — lookup table built from ASPCA pages

```json
{
  "by_scientific_name": {
    "monstera deliciosa": {
      "cats": "Yes",
      "dogs": "Yes",
      "aspca_common_name": "Ceriman",
      "toxic_principles": "Insoluble calcium oxalates"
    },
    "chlorophytum comosum": { "cats": "No", "dogs": "No" }
  },
  "by_common_name": {
    "ceriman": { "cats": "Yes", "dogs": "Yes" },
    "spider plant": { "cats": "No", "dogs": "No" }
  }
}
```

### `04_safety/safety.json` — one entry per plant

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Monstera deliciosa",
    "toxicity_to_cats": "Yes",
    "toxicity_to_dogs": "Yes",
    "aspca_match_type": "exact_scientific",
    "aspca_common_name": "Ceriman",
    "_aspca_found": true
  },
  {
    "plant_id": "plant_044",
    "scientific_name": "Grevillea robusta",
    "toxicity_to_cats": "Unknown",
    "toxicity_to_dogs": "Unknown",
    "aspca_match_type": null,
    "_aspca_found": false
  }
]
```

---

## 10. CLI Flags

```bash
python 04_safety/scrape_aspca.py --test
# Run test mode only. Tests 10 known plants.
# Exit 0 on pass, exit 1 on fail.
# ALWAYS run this before the full scrape.

python 04_safety/scrape_aspca.py
# Full run.
# Should either:
#  - refuse to run if --test has not been run first in this session, OR
#  - automatically run --test and abort if it fails.

python 04_safety/scrape_aspca.py --rebuild-lookup
# Re-scrape ASPCA pages and rebuild aspca_lookup.json.
# Run this if ASPCA updates their plant list.

python 04_safety/scrape_aspca.py --only-missing
# Skip plants already in checkpoint.
```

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

Mock all HTTP calls with `responses` or `unittest.mock`.

- `test_toxic_page_parsed`: mock ASPCA toxic HTML with 3 plants → all extracted correctly.
- `test_nontoxic_page_parsed`: mock non-toxic HTML → plants extracted correctly.
- `test_lookup_indexed_scientific`: scientific name present in `by_scientific_name`.
- `test_lookup_indexed_common`: common name present in `by_common_name`.
- `test_exact_scientific_match`: *Monstera deliciosa* → `"Yes"` for cats.
- `test_synonym_match_used`: *Sansevieria trifasciata* (old name) matches via synonym.
- `test_fuzzy_scientific_match`: `"Monstera delicosa"` (typo) matches above threshold 90.
- `test_fuzzy_common_match`: `"swiss cheese plant"` matches Monstera at threshold 85.
- `test_no_match_returns_unknown`: plant not in lookup → `"Unknown"`, never `"No"`.
- `test_aspca_found_false_for_unknown`: `_aspca_found = false` when not found.
- `test_match_type_exact_scientific`: `aspca_match_type` recorded as `"exact_scientific"`.
- `test_match_type_synonym`: synonym match recorded as `"synonym"`.
- `test_sleep_2_seconds`: `time.sleep(2)` called between page loads.
- `test_mode_blocks_on_wrong_toxic`: `KNOWN_TOXIC` returning `"Unknown"` → `sys.exit(1)`.
- `test_mode_blocks_on_false_safe`: `KNOWN_TOXIC` returning `"No"` → `sys.exit(1)`.
- `test_mode_blocks_on_wrong_safe`: `KNOWN_SAFE` returning `"Yes"` → `sys.exit(1)`.
- `test_mode_passes_all_correct`: all 10 correct → proceeds to full scrape.
- `test_mode_exit_code_1_on_fail`: `sys.exit(1)` on test failure.
- `test_case_insensitive_lookup`: `"MONSTERA DELICIOSA"` matches `"Monstera deliciosa"`.
- `test_whitespace_stripped`: `" Monstera deliciosa "` matches after stripping.

---

### Integration Tests

Use `@pytest.mark.integration` against live ASPCA site.

- `test_integration_monstera_toxic_live`: live lookup → `"Yes"` for Monstera/cats.
- `test_integration_spider_plant_safe_live`: live lookup → `"No"` for Spider Plant/cats.
- `test_integration_calla_lily_toxic_live`: *Zantedeschia aethiopica* → `"Yes"`.
- `test_integration_test_mode_passes_live`: `--test` passes against live ASPCA.
- `test_integration_10_plants`: all 10 test plants get valid `"Yes" / "No" / "Unknown"`.

---

### System Tests

- `test_system_no_default_no`: no plant has toxicity `"No"` where `_aspca_found = false`.
- `test_system_unknown_flagged_in_merger`: Unknown plants appear in merger’s `validation_report`.

---

### Additional / Safety Tests

- `test_aspca_html_structure_change_detected`: if parse extracts 0 plants, raise an error instead of returning empty dict.
- `test_calla_vs_peace_lily`: *Zantedeschia* (toxic) not confused with *Spathiphyllum* (different plant, also toxic).
- `test_lookup_rebuild`: `--rebuild-lookup` overwrites/rebuilds `aspca_lookup.json` even if it exists.

---

_FloraMind · PRD-05 — Component 4 — Safety Fetcher_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._