# FloraMind – Plant Data Pipeline

## PRD-04 — Component 3 — Care Data Fetcher

_Why two APIs, how the fallback chain works, what the 100/day rate limit means in practice_

|                |                                                                                      |
| -------------- | ------------------------------------------------------------------------------------ |
| **Script**     | `03_care/fetch_care.py`                                                              |
| **Input**      | `00_plant_list/plant_list.json` + `01_taxonomy/taxonomy.json`                        |
| **Output**     | `03_care/care_data.json`                                                             |
| **Primary API** | <https://trefle.io/api/v1/> (free key at trefle.io)                                |
| **Secondary API** | <https://perenual.com/api/v2/> (100 requests/day on free tier)                   |
| **Cost**       | $0.00                                                                                |

---

## 1. Why Two APIs Are Used

No single free API covers all the care data fields FloraMind needs for 200 globally diverse plants. Trefle and Perenual each have strengths and weaknesses that complement each other.

- **Trefle** aggregates data from USDA, GBIF, and other global sources. It has broad species coverage (400,000+ species), including tropical and regional plants that USDA-only sources miss. It has the best numerical data: pH min/max, exact minimum temperature, light scale (0–10). Its weakness: more agricultural in focus, so care and watering data are less tuned for indoor potted plants.
- **Perenual** focuses on houseplants and garden plants. Its watering and care level data are directly relevant for FloraMind’s use case — how to care for a plant in a pot in your home. Its weakness: 100 requests/day free tier, so it cannot be used for all 200 plants in one run.

**Strategy:** use Trefle first for **every** plant. Then use Perenual **only** for plants that still have **2 or more null key fields** after Trefle. This minimises Perenual calls while still getting houseplant-specific data where it adds most value.

---

## 2. The 100/Day Rate Limit — Why It Matters

Perenual’s free tier allows 100 requests per day. With 200 plants that sometimes need both a search request and a detail request, you could easily need 300+ Perenual requests to cover the full library. The script will hit the rate limit before finishing.

This is expected behaviour. When Perenual returns HTTP 429:

- The script **saves the checkpoint immediately**.
- It exits cleanly with a helpful message telling you to run again tomorrow with `--only-missing`.

Because of the checkpoint system, the second run picks up exactly where it left off.

In practice, the care data fetch takes **2–3 days** to complete:

- Day 1: first ~80–100 plants.
- Day 2: next batch.
- Day 3 (if needed): remaining plants.

The pipeline is designed for this.

---

## 3. Why Category 4 Fields Are Never from Claude

pH and temperature fields are precision numerical values:

- `preferred_ph_min` / `preferred_ph_max`: soil chemistry range where a plant thrives.
- `comfort_temp_min_c` and `absolute_temp_min_c`: exact temperature thresholds.

If Claude is asked for *Monstera deliciosa*’s preferred pH min, it will produce a plausible number (e.g. 5.5), but the true value might be 5.0, 5.5, or 6.0. Claude synthesises from training data; it does not look up a specific measured value.

- A wrong pH value → incorrect fertiliser/soil advice.
- A wrong minimum temperature → user might think a plant will survive a cold room when it will not.

**Rule:**

- If Trefle has these values, use them.
- If Trefle does **not** have them, the fields stay **null permanently**.

The merger enforces this via `NEVER_FROM_CLAUDE` and rejects any Claude-sourced value for Category 4 fields. Component 6 (FloraMind Enricher) is explicitly told **not** to fill them.

---

## 4. Dependencies — Read Before Implementing

| File / Component                  | What to read from it                                                                                      | Why it matters here                                                  |
| --------------------------------- | -------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `utils.py`                        | `map_trefle_light`, `map_perenual_watering`, `map_perenual_care`, `get_with_retry`, load/save checkpoint, `NEVER_FROM_CLAUDE` | Field mappings and all HTTP / checkpoint infrastructure             |
| `00_plant_list/plant_list.json`   | `plant_id`, `scientific_name`, `common_name`                                                             | Input list — use `plant_id` for checkpoint tracking                 |
| `01_taxonomy/taxonomy.json`       | `accepted_scientific_name`                                                                               | Always use POWO-verified name for API searches, not original name   |

---

## 5. Fetch Strategy — Detailed

### 5.1 Trefle fetch

For each plant:

1. Search Trefle by `accepted_scientific_name` from `taxonomy.json`.
2. If search returns results:
   - Take the first result’s ID.
   - Fetch full plant details.
   - Extract mapped fields (see mapping table below).
   - Record which fields Trefle provided in the `_sources` dict.
3. If Trefle finds no result:
   - Set `_trefle_found = false`.
   - All Trefle fields remain `null`.  
   - This is common for obscure regional plants. Do **not** treat as a failure.

### 5.2 When to call Perenual

After Trefle fetch, count how many of the key care fields are still null:

- `water_need`
- `care_difficulty`
- `light_min`
- `light_max`
- `growth_rate`

If **2 or more** of these are null → **call Perenual**.  
If fewer than 2 are null → **skip Perenual** for this plant.

This threshold balances data completeness vs. rate limit usage:

- Plants where Trefle provided most data: low marginal benefit from Perenual.
- Plants where Trefle returned nothing: high benefit from Perenual.

### 5.3 The `_sources` dict

Every non-null field in the output must have a corresponding `_sources[field]` entry with the API name:

- `_sources[field] = "trefle"` or `"perenual"` (or later `"claude"`).
- Null fields have **no** `_sources` entry.

The merger uses `_sources` to:

- Apply priority rules (`trefle` beats `perenual` beats `claude`).
- Enforce Category 4 nulling when `_sources[field] == "claude"` for those fields.

---

## 6. Field Mapping

### 6.1 Trefle field mapping

| Trefle field path                                | FloraMind field        | Conversion                                                                                   |
| ------------------------------------------------ | ---------------------- | ------------------------------------------------------------------------------------------- |
| `main_species.growth.light`                      | `light_min`, `light_max` | 0–10 numeric. Call `map_trefle_light()`. Returns enum pair. If null → both null.          |
| `main_species.growth.minimum_temperature.deg_c`  | `absolute_temp_min_c`  | Category 4. Store raw float in °C. Source = `"trefle"`. Do not convert units.              |
| `main_species.growth.ph_minimum`                 | `preferred_ph_min`     | Category 4. Store raw float. Source = `"trefle"`. If null → field remains null.            |
| `main_species.growth.ph_maximum`                 | `preferred_ph_max`     | Category 4. Same as `ph_minimum`.                                                           |
| `main_species.growth.soil_texture`               | `soil_texture`         | String. Map to one of: `sandy`,`silty`,`clay`,`loamy`,`peaty`,`chalky`. Else → null.       |
| `main_species.growth.soil_humidity`              | `humidity_pref`        | 0–10 numeric. 0–3 = Low, 4–6 = Medium, 7–10 = High.                                        |
| `main_species.growth.drought_tolerant`           | `drought_tolerance`    | Boolean. `true` → High. `false` → **leave null** (Component 6 may infer).                  |
| `main_species.growth.growth_rate`                | `growth_rate`          | String. `Slow` → Low, `Moderate` → Medium, `Fast` → High.                                  |

### 6.2 Perenual field mapping

| Perenual field | FloraMind field   | Conversion / rules                                                                                                 |
| -------------- | ----------------- | ------------------------------------------------------------------------------------------------------------------ |
| `watering`     | `water_need`      | `"Minimum"` → Low, `"Average"` → Medium, `"Frequent"` → High. Only fill if Trefle’s `water_need` is null.        |
| `care_level`   | `care_difficulty` | `"Easy"` → Low, `"Moderate"` → Medium, `"Heavy"` → High. Only fill if Trefle’s value is null.                    |
| `sunlight` (list) | `light_min`, `light_max` | Only if Trefle light is null. Map strings: `"Full Sun"` → High, `"Part Shade"` → Medium, `"Full Shade"` → Low. |
| `growth_rate`  | `growth_rate`     | `"Low"` / `"High"` strings. Only fill if Trefle’s `growth_rate` is null.                                         |
| `cycle`        | (context only)    | Store as `_perenual_cycle` for context; not a direct FloraMind field. Used later by Component 6.                 |

---

## 7. Rate Limit Handling — Exact Behaviour

When Perenual returns HTTP 429:

1. Save the checkpoint **immediately** (including all plants processed so far).
2. Print a clear message, e.g.:  
   `"Perenual rate limit reached. Processed X of 200 plants. Resume tomorrow with: python 03_care/fetch_care.py --only-missing"`
3. Call `sys.exit(0)` — a **clean** exit (not an exception). Exit code 0 signals success to orchestrators; the script did its job and stopped at an expected limit.

Do **not**:

- Retry on 429.
- Sleep for hours and retry. The free tier resets at midnight UTC; waiting in-process is pointless.

---

## 8. Output Schema

`03_care/care_data.json` — one entry per plant:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Epipremnum aureum",
    "water_need": "Low",
    "light_min": "Medium Light",
    "light_max": "Medium Light",
    "care_difficulty": "High",
    "growth_rate": "Low",
    "absolute_temp_min_c": 12.0,
    "preferred_ph_min": 5.4,
    "preferred_ph_max": 6.7,
    "soil_texture": "silty",
    "soil_drainage": "moderate",
    "humidity_pref": "High",
    "drought_tolerance": "High",
    "_sources": {
      "water_need": "perenual",
      "light_min": "trefle",
      "preferred_ph_min": "trefle"
    },
    "_trefle_found": true,
    "_perenual_found": true
  }
]
```

---

## 9. CLI Flags

```bash
python 03_care/fetch_care.py
# Normal run. Fetches care data for all plants not in checkpoint.

python 03_care/fetch_care.py --only-missing
# Resume after Perenual rate limit or any interruption.

python 03_care/fetch_care.py --skip-perenual
# Use Trefle only. Useful if you already hit the Perenual limit
# and want a Trefle-only pass for new plants.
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
| Chlorophytum comosum      | Spider Plant       | Global 