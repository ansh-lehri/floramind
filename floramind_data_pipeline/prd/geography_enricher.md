# FloraMind – Plant Data Pipeline

## PRD-06 — Component 5 — Geography Enricher

_Why availability ≠ native range, why Sonnet not Haiku, and exactly 4 climate zones_

|               |                                                                                                                                                              |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Script**    | `05_geography/enrich_geography.py`                                                                                                                           |
| **Input**     | `plant_list.json` + `taxonomy.json` + `care_data.json`                                                                                                       |
| **Output**    | `05_geography/geography.json`                                                                                                                                |
| **APIs**      | GBIF occurrence data + Claude Sonnet (`claude-sonnet-4-5`)                                                                                                   |
| **Cost**      | ~\$0.15 Claude                                                                                                                                              |
| **Why Sonnet**| Geography requires nuanced judgment. Sonnet is better calibrated — more likely to return null when uncertain than to generate plausible but wrong region lists. |

---

## 1. Why Geography Matters for FloraMind

A plant recommendation is useless if the user cannot buy the recommended plant. FloraMind must know which plants are actually available in nurseries in each major region. This is **not** the same as where the plant grows wild — it is a commercial availability question.

Geography also affects outdoor recommendations. Bougainvillea is:

- A perennial outdoors in Mumbai (tropical),
- An annual in London (temperate),
- Unable to survive outdoors in Helsinki (cold).

Without climate zone data, FloraMind would give the same outdoor advice to all users regardless of where they live.

The **invasiveness** field prevents FloraMind from recommending plants for outdoor use that would be environmentally harmful in a user’s region:

- Mint: useful herb but invasive in-ground in temperate climates.
- Running bamboo: can damage structures.

These may be fine in pots but should not be recommended for in-ground planting without a warning.

---

## 2. Availability vs Native Range — A Critical Distinction

These two concepts are often confused and produce **different** data:

| Field                               | What it means                                  | Bougainvillea example                                  |
| ----------------------------------- | ---------------------------------------------- | ------------------------------------------------------ |
| `native_distribution` (from POWO)   | Where the plant evolved and grows wild         | South America (Brazil, Peru, Bolivia)                  |
| `availability_regions` (this comp.) | Where you can actually buy it in a nursery     | Global — sold everywhere                               |
| `outdoor_suitable_climates`         | Where it survives outdoors long-term           | `tropical`, `arid` — not `temperate` or `cold`         |

Examples:

- Native to South America but sold globally: Monstera, Pothos.
- Native to India but not commonly cultivated → may not appear in Indian nurseries.

POWO’s `native_distribution` tells **botanical origin**. This component infers **commercial availability** using GBIF signal + Claude reasoning.

---

## 3. Why GBIF Signal + Claude Sonnet (Not Just One or the Other)

**GBIF alone** is insufficient:

- Occurrence records include:
  - Wild sightings
  - Garden observations
  - Invasive populations
  - Accidental introductions
- High GBIF occurrence in a country ≠ sold in nurseries there.

**Claude Sonnet alone** is also insufficient:

- Cannot directly query current nursery stock.
- Has general knowledge of popular houseplants, but:
  - May be outdated or incomplete, especially for newly popular or regional plants.

**Together**:

- GBIF gives **objective occurrence signal** per region, indicating where plants are commonly grown or observed.
- Sonnet reasons from:
  - GBIF signal
  - Plant’s origin (`native_distribution`)
  - Popularity and use case
to estimate **commercial availability** and outdoor suitability.

The combination yields better data than either source alone.

---

## 4. Why Sonnet Not Haiku for This Component

Geography reasoning has:

- High uncertainty for many plants,
- Large impact on whether a recommendation is even actionable.

For very common plants (e.g. Golden Pothos), both Haiku and Sonnet would likely say `"Global"` correctly. But for Curry Leaf Tree:

- Common in South Asian cooking,
- Less available elsewhere,

Haiku might overconfidently assign availability in Europe and North America, while reality is more limited.

Sonnet is:

- Better calibrated for uncertainty,
- More willing to return **null** or narrow lists when unsure,
- Less likely to hallucinate broad but wrong availability.

Since availability directly controls what Flora recommends, a **wrong** availability claim is worse than a null. Sonnet’s extra cost (~\$0.15) is acceptable within the \$1.00 total budget.

---

## 5. The Four Climate Zones

> **CRITICAL: There are exactly four climate zones in `ClimateZoneEnum`. Do not use `subtropical`, `mediterranean`, or `continental` — these values do not exist in the schema and will cause DB insertion failures.**

| Zone       | Characteristics                                              | Example cities                                      | Key plants for outdoors                                    |
|----------- | ------------------------------------------------------------ | --------------------------------------------------- | ---------------------------------------------------------- |
| tropical   | Hot year-round, high humidity, no frost ever                | Mumbai, Singapore, Bangkok, Jakarta, Miami          | Bougainvillea, Frangipani, Heliconia, Hibiscus            |
| arid       | Hot days, cool nights, very low rainfall, some frost poss.  | Dubai, Phoenix, Riyadh, Jaipur, Lima                | Succulents, Cacti, Aloe, Agave, Bougainvillea             |
| temperate  | 4 seasons, moderate rain, winter frost but not extreme      | London, Paris, Berlin, Toronto, Melbourne, Sydney   | Lavender, Roses, Wisteria, hardy Geraniums                |
| cold       | Long harsh winters, hard freeze, short growing season       | Moscow, Chicago, Calgary, Helsinki, Oslo            | Very few outdoors; many plants indoor-only in these zones |

Most tropical houseplants (Monstera, Pothos, Snake Plant):

- Outdoor-suitable only in **tropical** and sometimes **arid** zones.
- Not suitable outdoors in **temperate** or **cold** zones.

European garden plants usually → **temperate**. Many Australian natives → **arid** + **temperate**.

---

## 6. Dependencies — Read Before Implementing

| File / Component                  | What to read from it                                                | Why it matters here                                                                 |
| --------------------------------- | ------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `utils.py`                        | `validate_enum`, `CLIMATE_ZONES`, load/save checkpoint, `log_error`, `get_with_retry` | Enum validation is critical — any climate zone not in `CLIMATE_ZONES` must be rejected |
| `00_plant_list/plant_list.json`   | `plant_id`, `scientific_name`, `region`                            | `region` = intended library category; informs Claude’s reasoning                   |
| `01_taxonomy/taxonomy.json`       | `accepted_scientific_name`, `native_distribution`                  | Origin codes give Claude context for climate reasoning                             |
| `03_care/care_data.json`          | `absolute_temp_min_c`                                              | Survival temperature threshold informs which climates the plant can handle         |

---

## 7. GBIF Occurrence Signal — How to Use It

GBIF provides occurrence counts per **country code**.

Steps:

1. Query GBIF for each plant using `accepted_scientific_name`.
2. Use faceted results to count occurrences per country (e.g. `IN`, `US`).
3. Map country codes → FloraMind availability regions:

```python
REGION_COUNTRIES = {
    "south_asia":      ["IN", "LK", "BD", "PK", "NP"],
    "southeast_asia":  ["TH", "SG", "ID", "MY", "PH", "VN", "MM"],
    "europe":          ["GB", "DE", "FR", "NL", "ES", "IT", "SE", "PL", "BE"],
    "north_america":   ["US", "CA", "MX"],
    "australia":       ["AU", "NZ"],
}
```

**Threshold:** if total occurrences across a region’s countries **> 50**:

- Record a **positive signal** for that region.
- This filters out accidental sightings / noise.

Pass the **GBIF signal** to Claude Sonnet as part of the prompt, along with `native_distribution` and `absolute_temp_min_c`.

> WARNING: GBIF occurrences include wild sightings, garden plants, herbarium specimens, escaped/naturalised populations, and accidental introductions.  
> High GBIF count ≠ “sold in nurseries here”. Always combine GBIF with Claude reasoning. Never use GBIF alone to decide availability.

---

## 8. Claude Sonnet Prompt

Batch **5 plants per call** for better context per plant.

Prompt (conceptual structure):

```text
You are determining geographic data for plants in FloraMind.

For each plant, determine three fields:

1. availability_regions:
   Where this plant can realistically be purchased in plant nurseries.
   Use ISO country codes (IN, US, AU, GB, DE, JP) OR broad region names
   (Europe, East Asia, Southeast Asia, South Asia, North America,
   Australia, Africa, Latin America).
   Use "Global" if truly available across all major markets.

2. outdoor_suitable_climates:
   Where this plant survives outdoors long-term without protection.
   Choose ONLY from: [tropical, arid, temperate, cold]
   These are the exact values accepted by the database.
   Do NOT use: subtropical, mediterranean, continental.

3. invasive_in_regions:
   Regions where planting outdoors is ecologically harmful or restricted.
   Return [] for most plants (most are not invasive).

CRITICAL INSTRUCTION — NULL PREFERENCE:
For every field, ask: do I know this with confidence?
YES: fill with correct values.
NO or UNCERTAIN: return null (or [] for lists) for that field.
Null is correct and expected; a plausible but wrong value is still wrong.

Context per plant:
- scientific_name
- common_name
- region (intended library category)
- native_distribution (from POWO)
- gbif_signal (GBIF occurrence count per region)
- absolute_temp_min_c (if available)

Return JSON array only. No markdown, no explanation.
```

Key checks:

- Prompt must:
  - List exactly `[tropical, arid, temperate, cold]`.
  - Explicitly forbid `subtropical`, `mediterranean`, `continental`.
  - Include the **null preference** block.

---

## 9. Output Schema

`05_geography/geography.json` — one entry per plant:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Monstera deliciosa",
    "availability_regions": ["Global"],
    "outdoor_suitable_climates": ["tropical", "arid"],
    "invasive_in_regions": [],
    "gbif_occurrence_signal": { "south_asia": 142, "europe": 89 },
    "_source": "claude_sonnet"
  },
  {
    "plant_id": "plant_052",
    "scientific_name": "Murraya koenigii",
    "availability_regions": ["IN", "South Asia", "Southeast Asia"],
    "outdoor_suitable_climates": ["tropical"],
    "invasive_in_regions": [],
    "_source": "claude_sonnet"
  }
]
```

Notes:

- `availability_regions` may mix:
  - ISO country codes (`"IN"`, `"US"`, `"AU"`)
  - Broad region names (`"Europe"`, `"South Asia"`, `"Global"`)
- `outdoor_suitable_climates` must be subset of:
  - `["tropical","arid","temperate","cold"]`
- `invasive_in_regions`:
  - `[]` for most plants
  - Non-empty only for known invasive cases.

---

## 10. CLI Flags

```bash
python 05_geography/enrich_geography.py
# Normal run.

python 05_geography/enrich_geography.py --only-missing
# Process only plants not in checkpoint.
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

Mock GBIF and Claude calls with `responses` / `unittest.mock`.

- `test_gbif_country_to_region_IN`: `"IN"` → `south_asia`.
- `test_gbif_country_to_region_GB`: `"GB"` → `europe`.
- `test_gbif_threshold_below_50`: 30 occurrences → no signal for that region.
- `test_gbif_threshold_above_50`: 60 occurrences → positive signal.
- `test_gbif_multi_region_signal`: occurrences in `IN` and `GB` → both regions signalled.
- `test_climate_zone_tropical_valid`: `"tropical"` accepted by `validate_enum`.
- `test_climate_zone_subtropical_rejected`: `"subtropical"` rejected.
- `test_climate_zone_mediterranean_rejected`: `"mediterranean"` rejected.
- `test_climate_zone_continental_rejected`: `"continental"` rejected.
- `test_availability_iso_codes_valid`: `"IN"`, `"US"`, `"AU"` accepted (by geography validator).
- `test_availability_region_names_valid`: `"Europe"`, `"East Asia"` accepted.
- `test_availability_global_valid`: `"Global"` accepted.
- `test_prompt_includes_null_preference`: prompt string contains null preference block.
- `test_prompt_lists_correct_climate_zones`: prompt lists only `tropical/arid/temperate/cold`.
- `test_prompt_excludes_subtropical`: `"subtropical"` absent from prompt.
- `test_batch_size_5`: max 5 plants per Claude call.
- `test_sonnet_model_used`: API call uses `claude-sonnet-4-5`, not Haiku.
- `test_invasive_defaults_empty_list`: plants with no invasiveness info get `[]`.
- `test_null_preferred_over_wrong`: implementation favours null over forced guessed values.

---

### Integration Tests

(`@pytest.mark.integration`, real APIs.)

- `test_integration_monstera_global`: Monstera → `["Global"]` in `availability_regions`.
- `test_integration_curry_leaf_south_asia`: *Murraya koenigii* includes `"IN"` / `"South Asia"`.
- `test_integration_lavender_temperate`: Lavender `outdoor_suitable_climates` includes `"temperate"`.
- `test_integration_monstera_climate`: Monstera `outdoor_suitable_climates` includes `"tropical"`.
- `test_integration_kangaroo_paw`: *Anigozanthos flavidus* includes `"AU"` / `"Australia"`.

---

### System Tests

- `test_system_all_climate_zones_valid`: all `outdoor_suitable_climates` ∈ `["tropical","arid","temperate","cold"]`.
- `test_system_all_plants_have_entry`: every `plant_id` has a geography entry.
- `test_system_global_core_marked_global`: most `region="global"` plants get `"Global"` in `availability_regions`.

---

### Additional / Safety Tests

- `test_gbif_query_uses_accepted_name`: GBIF queries use `accepted_scientific_name` from `taxonomy.json`.
- `test_temp_context_passed_to_claude`: `absolute_temp_min_c` from `care_data.json` is present in prompt context.
- `test_native_distribution_context_passed`: `native_distribution` from `taxonomy.json` included in prompt.

---

_FloraMind · PRD-06 — Component 5 — Geography Enricher_

_Share this file with Claude Sonnet / Claude Code. Read all dependency files listed in the Dependencies section before writing any code._