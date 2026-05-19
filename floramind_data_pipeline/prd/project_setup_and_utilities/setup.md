# FloraMind – Plant Data Pipeline

## PRD-00 — Project Setup + Shared Utilities

_Folder structure, requirements, .env, utils.py — build this first in Session 0_

|                   |                                                                                                                                                                                                                                            |
| ----------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Build order**   | Session 0 — must complete before any other session                                                                                                                                                                                         |
| **Output files**  | `floramind_data_pipeline/` folder + `utils.py` + `requirements.txt` + `.env.template` + `README.md`                                                                                                                                       |
| **Depends on**    | Nothing — this is the foundation everything else imports                                                                                                                                                                                   |
| **Why this exists** | All 8 pipeline components share identical patterns: checkpoint handling, field mapping, enum validation, HTTP retries, logging. Without `utils.py`, each component would duplicate this logic, diverge over time, and produce subtly inconsistent behaviour. |

---

## 1. Why This Component Exists

The FloraMind pipeline has 8 independent scripts that each do different things, but they all need to solve the same infrastructure problems: how do I save progress so I can resume if something crashes? How do I map a Trefle number to a FloraMind enum? How do I validate that Claude output the correct enum values? How do I log errors without interrupting the script?

If each script solves these problems independently, you get 8 slightly different implementations that diverge over time. One script uses `try/except` in one way, another in a different way. One saves checkpoints as a list, another as a dict. The merger then has to understand 8 different output formats.

`utils.py` solves this once. Every component imports the same functions, uses the same enum constants, and produces output in the same format. Claude Code in each subsequent session must import from `utils.py` — it must never reimplement anything that `utils.py` already provides.

---

## 2. The Checkpoint System — Why It Exists and How It Works

### 2.1 The problem without checkpoints

The pipeline makes 200+ API calls per component. At 1 second per call, that is 3+ minutes per component just in API time. Perenual allows only 100 requests per day on its free tier. ASPCA scraping takes time. Claude API calls cost money per call.

Without checkpoints: if anything goes wrong halfway — network drops, Perenual hits its rate limit, your laptop sleeps, a Python exception occurs on plant 147 — you lose all progress. You would restart from plant 1, waste every API call you already made, potentially exceed rate limits, and spend money re-generating data you already had.

### 2.2 How the checkpoint system works

Each component maintains one checkpoint file in its folder. The file records which `plant_id`s have been successfully processed. Before processing each plant, the script checks if that `plant_id` is already in the checkpoint. If yes, skip it. If no, process it, write the result, then immediately record it as done.

The critical implementation detail: `mark_completed` must write to disk immediately after each plant, not after the entire batch. If you buffer completions and write them at the end, a crash mid-batch loses the entire batch. Write after every single plant.

```python
# CORRECT — writes to disk after every plant:
for plant in plants:
    if is_completed(plant_id, 'comp_name'):
        continue
    result = fetch_data(plant)
    save_to_output(result)
    mark_completed(plant_id, 'comp_name')  # disk write here

# WRONG — loses progress on crash:
results = []
for plant in plants:
    results.append(fetch_data(plant))

save_all(results)           # single write at end
save_checkpoint(all_ids)    # if crash before this, all progress lost
```

### 2.3 The `--only-missing` flag

Every component script must support `--only-missing` as a CLI flag. When this flag is present, the script uses the checkpoint to skip already-completed plants and only processes new ones. This serves two purposes: resuming after a crash or rate limit, and adding new plants to an already-built database without re-running everything.

For example: you built the database with 200 plants. Three months later you want to add 20 more plants. You add them to `plant_list.json` and run every component with `--only-missing`. Each component processes only the 20 new entries.

---

## 3. Atomic File Writes — Why They Matter

The pipeline writes JSON files that subsequent components depend on. If a write is interrupted midway (power failure, process killed, disk full), you can end up with a half-written file that is not valid JSON. The next component then fails to load it and you have no idea why.

Atomic writes prevent this. The pattern: write to a temporary file first (`.tmp`), then rename it to the real filename. On all Unix-based systems, `rename` is an atomic operation — it either completes fully or not at all. A half-written `.tmp` file never replaces the good output file.

```python
# ATOMIC WRITE PATTERN — use this in save_json():
import os, json

def save_json(path, data, indent=2):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=indent, ensure_ascii=False)
    os.replace(tmp, path)  # atomic on Unix/Mac/Linux
```

---

## 4. The `NEVER_FROM_CLAUDE` List — Why These Specific Fields

The anti-hallucination protocol divides fields into categories. Category 4 fields are precision numerical values — pH ranges, exact temperature thresholds. These cannot come from Claude for a specific reason: Claude generates plausible-sounding numbers, not accurate ones.

When you ask Claude what the minimum temperature tolerance is for *Monstera deliciosa*, it might say 10°C. The real answer might be 12°C or 8°C depending on the specific cultivar and growing conditions. Claude has no way to know which is right — it generates a number that sounds reasonable. For a field that will be used to tell a user "this plant will die if your room goes below X degrees", a wrong value has real consequences.

The list is enforced at two levels: the prompt explicitly tells Claude not to fill these fields, and the merger script has a hardcoded block that rejects any value for these fields if the recorded source is `"claude"`. This double enforcement exists because prompt instructions can be ignored by models, especially in batch processing where the instruction gets diluted by 10 plants of context.

```python
NEVER_FROM_CLAUDE = [
    'preferred_ph_min',   # exact soil chemistry — must come from Trefle
    'preferred_ph_max',   # exact soil chemistry — must come from Trefle
    'comfort_temp_min_c', # exact degrees — wrong value -> dead plant advice
    'comfort_temp_max_c', # exact degrees
    'absolute_temp_min_c',# survival threshold — most safety-critical
    'direct_sun_hours_max', # exact hours — wrong value damages plants
]

# NOTE: min_clearance_width_cm and pot_diameter fields are NOT in this list.
# They are Category 1 — FloraMind-invented sizing judgments that Claude fills.
# They do not exist in botanical databases. Claude reasons them from plant size.
```

---

## 5. Enum Constants — Why They Must Match Exactly

FloraMind's database schema uses enums for most fields. An enum field will only accept values from its defined list — any other value causes a DB insertion error. The enum constants in `utils.py` must exactly match the values defined in the application's enum classes.

Three common mistakes to avoid:

- Case mismatch: `style_tags` uses lowercase (`'minimalist'`, not `'Minimalist'`). Color tags use snake_case (`'dark_green'`, not `'Dark Green'`). Leaf size uses Title Case (`'Giant'`, not `'giant'`). These are inconsistent by design — they match the actual DB schema, not a pattern.
- Wrong values: `price_tier` is `'Affordable'` not `'Mid'`. Climate zones are `'arid'` not `'subtropical'`. `'boho'` not `'bohemian'`. Always derive constants from the actual enum classes, not from memory.
- Stale constants: if the application's enum classes change, `utils.py` must be updated to match. The system test `test_system_style_tags_match_design_archetype` exists precisely to catch this drift.

> CRITICAL: Do not guess enum values. Copy them directly from the enum class definitions. Any value not in the allowed list will fail DB insertion silently if not validated, or crash loudly if validated. Either way, your pipeline run is wasted.

```python
STYLE_TAGS = [
    # DesignArchetypeEnum — all lowercase
    # Tier 1 Sculptural: 'minimalist', 'zen', 'industrial',
    # Tier 2 Balanced: 'modern', 'scandinavian', 'transitional', 'mid_century',
    # Tier 3 Lush: 'boho', 'rustic', 'eclectic',
    # Tier 4 Saturated: 'maximalist', 'urban_jungle',
]

SILHOUETTE_TAGS = [
    # all lowercase
    'upright','cascading','spreading','rosette','columnar',
    'weeping','bushy','architectural','trailing','mounding',
]

PLACEMENT_TAGS = [
    # all lowercase
    'floor','shelf','hanging','windowsill','desk',
    'tabletop','corner','balcony','garden','bathroom',
]

CLIMATE_ZONES = ['tropical','arid','temperate','cold']
# NOT: subtropical, mediterranean, continental — those do not exist in ClimateZoneEnum

COLOR_TAGS = [
    # snake_case
    'dark_green','light_green','variegated','yellow_green','silver',
    'purple','red','white','bronze','blue_green','lime','golden',
]

TEXTURE_TAGS = [
    # all lowercase
    'glossy','matte','fuzzy','waxy','rough',
    'smooth','leathery','papery','succulent','spiny',
]

LEAF_SIZE_ENUMS = ['Tiny','Small','Medium','Large','Giant']  # Title Case
SCORE_ENUMS = ['Low','Medium','High']
STABILITY_ENUMS = ['Static','Dynamic','Unstable']
PRICE_TIER_ENUMS = ['Budget','Affordable','Premium']  # NOT 'Mid'

PLANT_TYPE_ENUMS = ['vine','shrub','tree','herb','grass','fern','palm',
                    'succulent','cactus','aquatic','climber','bulb']

LIFE_CYCLE_ENUMS = ['annual','biennial','perennial','evergreen']
GROWTH_HABIT_ENUMS = ['trailing','upright','spreading','climbing','clumping','rosette']
SOIL_TEXTURE_ENUMS = ['sandy','silty','clay','loamy','peaty','chalky']
SOIL_DRAINAGE_ENUMS = ['poor','moderate','good','excellent']
FERT_ENUMS = ['weekly','biweekly','monthly','bimonthly','quarterly','semiannually','annually']

FLOWER_BEHAVIOR_ENUMS = ['Non-Blooming','One-Time','Repeat Bloomer','Non-Stop','Life-Cycle Finisher']

FLOWER_SEASON_ENUMS = [
    'Late Winter','Early Spring','Late Spring','Summer',
    'Late Summer/Fall','Winter','Year-Round','N/A'
]

FRAGRANCE_LEVEL_ENUMS = ['None','Low','Medium','High']
FRAGRANCE_TIME_ENUMS = ['Morning','Evening','Day','Night','Continuous','N/A']

# BOOLEAN FIELDS — stored as INTEGER 0 or 1, never Python True/False
# Fields: hanging_required, climbing_support_required, beginner_friendly,
# irritant_sap, thorns_spines, choking_hazard, is_edible, common_in_nurseries

# PRICE FIELDS — local currency, not USD
# typical_price_min/max: raw numeric, no currency label
```

---

## 6. Boolean Fields — Why Integers Not True/False

Several plant fields are boolean: `hanging_required`, `climbing_support_required`, `beginner_friendly`, `irritant_sap`, `thorns_spines`, `choking_hazard`, `is_edible`, `common_in_nurseries`. In the database these are stored as INTEGER columns with values 0 or 1, not as Python `True`/`False`.

When Claude generates output, it will naturally produce `true`/`false` JSON booleans. When you write these to the JSON output and later load them into the DB, you need to ensure they are cast to `int`. The pipeline convention is: always store and write these as 0 or 1 in the JSON output files. Never write `true` or `false`. This prevents a class of subtle bugs where boolean comparison fails because `int(True) == 1` but `True != 1` in some DB driver contexts.

```python
# When receiving Claude output:
hanging_required = int(claude_output.get('hanging_required', 0))

# When writing to JSON output:
plant['hanging_required'] = 1  # not True
plant['is_edible'] = 0         # not False
```

---

## 7. Price Fields — Local Currency Not USD

`typical_price_min` and `typical_price_max` store the plant's price in the plant's local/primary market currency. A Curry Leaf Tree commonly sold in Bengaluru will have prices in INR (hundreds to low thousands of rupees). A Monstera available globally will have a price range that reflects its primary market.

Do not convert to USD. Do not label the currency in the field. The field is a raw numeric value. The application layer handles currency display based on the user's location. If Claude generates a price like `"$15"` for a Monstera, strip the dollar sign and store `15` as a number. If you don't know the local price, leave the field `null`.

---

## 8. The HTTP Retry Helper — Why It Exists

API calls fail for reasons that have nothing to do with your code: temporary server errors (500), network timeouts, DNS blips, API gateway issues. Without retry logic, one temporary failure aborts the entire component run for that plant.

`get_with_retry` implements exponential backoff: if a call fails, wait 2 seconds before retrying, then 4 seconds, then 8 seconds. This gives the API time to recover from temporary issues without hammering it repeatedly. After `max_retries` failed attempts, it returns `None` — the component logs the error and continues to the next plant rather than crashing.

`RateLimitError` is a special case. HTTP 429 means the API is explicitly telling you to slow down. This is not a temporary error to retry immediately — it needs special handling at the component level (save checkpoint, exit cleanly, tell user to resume tomorrow).

```python
def get_with_retry(url, params=None, headers=None, max_retries=3, backoff_base=2.0):
    for attempt in range(max_retries):
        try:
            response = requests.get(url, params=params, headers=headers, timeout=30)

            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 60))
                raise RateLimitError(retry_after)

            if response.status_code >= 500:
                time.sleep(backoff_base ** attempt)
                continue

            return response

        except RateLimitError:
            raise  # propagate up — do not retry

        except requests.RequestException:
            time.sleep(backoff_base ** attempt)

    return None  # all retries exhausted
```

---

## 9. Completeness Scoring — Why It Exists and How It Works

Not every plant will have every field populated. Some regional plants will have many null fields because APIs don't cover them and Claude doesn't know them. Some plants will be near-complete. The DB loader needs to know which plants are ready to load, which need manual attention, and which are too incomplete to be useful.

The completeness score is a 0–100 number calculated from two tiers of fields. Critical fields — the 10 fields that a plant card absolutely cannot function without — are worth 7 points each (70 points total). Important fields — the 10 fields that add significant value but are not blockers — are worth 3 points each (30 points total). A plant missing only one important field scores 97.

The `load_action` derived from the score gives the merger's validation report a clear instruction: `auto_load` means proceed, `load_with_note` means load but flag it, `manual_review` means a human should look at this, `do_not_load` means this plant is missing something fundamental and should not go to production until fixed.

Both `None` values and empty lists count as missing. A field set to `[]` is not populated — it is effectively null for scoring purposes.

```python
CRITICAL_FIELDS = [
    'scientific_name','common_name','care_difficulty','water_need',
    'light_min','light_max','toxicity_to_cats','toxicity_to_dogs',
    'suitable_placements','image_url'
]

IMPORTANT_FIELDS = [
    'description','style_tags','humidity_pref','growth_rate',
    'soil_texture','color_tags','price_tier','availability_regions',
    'outdoor_suitable_climates','allergen_risk'
]

def calculate_completeness(plant: dict) -> int:
    score = 0

    def filled(v):
        if v is None:
            return False
        if isinstance(v, list) and len(v) == 0:
            return False
        return True

    for field in CRITICAL_FIELDS:
        if filled(plant.get(field)):
            score += 7

    for field in IMPORTANT_FIELDS:
        if filled(plant.get(field)):
            score += 3

    return min(score, 100)
```

---

## 10. Logging — Why Two Separate Log Files

The pipeline uses two log files with different purposes:

- `error_log.json` records failures — API calls that failed, plants that could not be processed, JSON parse errors. This is a diagnostic tool. After a pipeline run you check this file to understand what went wrong and whether you need to re-run anything.
- `conflicts.json` records data disagreements — when two sources provide different values for the same field, both values are recorded along with which source won. This is an audit trail. It lets you review cases where Trefle and Perenual disagreed on watering frequency, or where a Claude value for a Category 4 field was rejected. It is not a failure log — conflicts are expected and normal.

Both files use append semantics — each run adds to them rather than replacing them. This means if you run the pipeline in multiple batches over multiple days, the full history is preserved.

---

## 11. Folder Structure — Why This Layout

Each component gets its own numbered folder. The number prefix enforces the correct run order visually — you can see at a glance that `01_taxonomy` must run before `06_floramind`. The `tests` folder mirrors this structure so test files are clearly associated with their component.

The `prompts` subfolder inside `06_floramind` is important. Claude prompts are stored as `.txt` template files, not hardcoded strings inside the Python script. This makes them easy to review, version, and adjust without touching the code. When you need to tweak the null preference instruction or add a new example to the prompt, you edit a text file, not a Python file.

```text
floramind_data_pipeline/
  00_plant_list/      <- master plant list lives here
  01_taxonomy/        <- POWO output, name_changes.json
  02_images/
    images/           <- downloaded photos
  03_care/
  04_safety/
  05_geography/
  06_floramind/
    prompts/          <- prompt templates as .txt files
  07_aliases/
  08_merge/
  tests/              <- pytest tests
    00_plant_list/
    01_taxonomy/
    ... etc
  utils.py            <- imported by every component
  .env                <- NEVER commit this
  .env.template       <- commit this (no real keys)
  .gitignore          <- includes .env, images/, checkpoints
  requirements.txt
  README.md
```

---

## 12. Full `utils.py` Specification

Implement every function below. No function may be omitted. Each component will fail if it cannot import what it expects from `utils.py`.

### 12.1 File I/O

```python
def load_json(path: str) -> dict | list:
    """
    Loads and parses a JSON file.
    Raises FileNotFoundError with a clear human-readable message
    if the file does not exist.
    Returns the parsed object.
    """
```

```python
def save_json(path: str, data: dict | list, indent: int = 2) -> None:
    """
    Saves data to a JSON file using the atomic write pattern.
    indent=2 for human-readable output.
    ensure_ascii=False to preserve accented characters.
    """
```

### 12.2 Checkpoint System

```python
def load_checkpoint(component_name: str) -> set[str]:
    """
    Loads the checkpoint file for the given component from
    {component_name}/checkpoint.json.
    Returns a set of plant_id strings.
    Returns an empty set if the file does not exist.
    """
```

```python
def save_checkpoint(component_name: str, completed_ids: set[str]) -> None:
    """
    Overwrites the checkpoint file with the current completed set.
    Uses atomic write.
    """
```

```python
def is_completed(plant_id: str, component_name: str) -> bool:
    """
    Returns True if plant_id is in the checkpoint for this component.
    Loads the checkpoint each call — do not cache.
    """
```

```python
def mark_completed(plant_id: str, component_name: str) -> None:
    """
    Adds plant_id to the checkpoint and immediately saves to disk.
    Must be called after every successfully processed plant.
    """
```

### 12.3 Name Matching

```python
def fuzzy_match(query: str, candidates: list[str], threshold: int = 85) -> str | None:
    """
    Uses rapidfuzz.fuzz.token_sort_ratio to find best match for query.
    Returns best match if score >= threshold, else None.
    Case-insensitive. Strips whitespace.
    """
```

```python
def normalize_name(name: str) -> str:
    """
    Normalises a plant name for matching only:
    - lowercase
    - strip whitespace
    - remove trailing words: 'plant','tree','flower','bush','vine'
    """
```

### 12.4 Enum Constants

As defined in section 5. These live either directly in `utils.py` (original PRD) or are imported from `enums.py` (amended PRD).

> CRITICAL: These values are derived directly from the production database enum classes. Do not modify them in code without updating the schema or `enums.py`. Any value not in these lists will fail DB insertion.

### 12.5 Enum Validation

```python
def validate_enum(value: any, allowed: list[str]) -> bool:
    """
    Returns True if value is in allowed list.
    Returns True if value is None.
    Returns False for any non-None value not in the list.
    Case-sensitive.
    """
```

```python
def validate_plant_record(record: dict) -> list[str]:
    """
    Validates all enum fields in a plant record.
    Returns a list of error strings, empty if valid.
    Called by the merger before writing to plants_final.json.
    """
```

### 12.6 Field Mappings

```python
def map_trefle_light(value: float | None) -> tuple[str | None, str | None]:
    """
    Trefle light: 0–10 numeric -> FloraMind brightness enums.

    0–2  -> Deep Shade
    3–4  -> Low Light
    5–6  -> Medium Light
    7–8  -> High
    9–10 -> Direct Sunlight

    For a single numeric value: set light_min to one step below and
    light_max to the corresponding level, to represent a range.
    None -> (None, None).
    """
```

```python
def map_perenual_watering(watering: str | None) -> str | None:
    """
    Perenual watering strings -> 'Low'/'Medium'/'High'.

    'Minimum' -> 'Low'
    'Average' -> 'Medium'
    'Frequent' -> 'High'

    Case-insensitive. Unrecognised or None -> None.
    """
```

```python
def map_perenual_care(care_level: str | None) -> str | None:
    """
    Perenual care levels -> 'Low'/'Medium'/'High'.

    'Easy' -> 'Low'
    'Moderate' -> 'Medium'
    'Heavy' -> 'High'

    Case-insensitive. Unrecognised or None -> None.
    """
```

### 12.7 Completeness Scoring

See section 9 for `CRITICAL_FIELDS`, `IMPORTANT_FIELDS`, and `calculate_completeness`.

### 12.8 Category 4 Null Enforcement

```python
NEVER_FROM_CLAUDE = [
    'preferred_ph_min', 'preferred_ph_max',
    'comfort_temp_min_c', 'comfort_temp_max_c',
    'absolute_temp_min_c', 'direct_sun_hours_max',
]

def enforce_category4_nulls(plant: dict) -> dict:
    """
    For every field in NEVER_FROM_CLAUDE:
      - if plant['_sources'][field] == 'claude', set plant[field] = None
      - call log_conflict(...)
    Returns the updated plant dict.
    """
```

Note: `min_clearance_width_cm` and `recommended_pot_diameter_cm_min/max` are NOT in this list. They are Category 1, filled by Claude.

### 12.9 Logging

```python
def log_error(component: str, plant_id: str, error: str) -> None:
    """
    Appends an entry to error_log.json in the project root.
    Format: {component, plant_id, error, timestamp}.
    Append-only.
    """
```

```python
def log_conflict(plant_id: str, field: str, source_a: str, value_a: any,
                 source_b: str, value_b: any) -> None:
    """
    Appends a conflict entry to conflicts.json.
    Used when two sources disagree, and when Category 4 Claude values are rejected.
    Append-only.
    """
```

### 12.10 HTTP Retry Helper

See section 8 for `get_with_retry` and the `RateLimitError` class:

```python
class RateLimitError(Exception):
    def __init__(self, retry_after: int = 60):
        self.retry_after = retry_after
```

Components catch `RateLimitError` to save checkpoints and exit cleanly.

---

## 13. `requirements.txt` and `.env`

```text
# requirements.txt
requests==2.31.0        # HTTP calls to all APIs
beautifulsoup4==4.12.3  # ASPCA website scraping (Component 4 only)
anthropic==0.34.0       # Claude API (Components 5, 6, 7)
rapidfuzz==3.9.3        # Fuzzy plant name matching
python-dotenv==1.0.1    # Load .env file
pytest==8.3.2           # Test runner
pytest-mock==3.14.0     # Mock objects in tests
responses==0.25.3       # Mock HTTP responses in unit tests

# .env.template — commit this file, never the real .env
ANTHROPIC_API_KEY=your_key_here
PERENUAL_API_KEY=your_key_here   # free at perenual.com
TREFLE_API_KEY=your_key_here     # free at trefle.io

# POWO, ASPCA, GBIF, iNaturalist — no key required
```

> WARNING: Add `.env` to `.gitignore` before your first commit. Also add `images/` (binary files, not text), `*.checkpoint.json` if you do not want to commit progress files, and any large output JSON files.

---

## 14. `README.md` — What It Must Cover

The README is the first thing anyone reads. It must cover:

- What this pipeline does in 2–3 sentences.
- Prerequisites (Python version, API keys needed).
- Installation steps (`pip install -r requirements.txt`, copy `.env.template` to `.env` and fill keys).
- The run order for all 8 components with exact commands.
- How to add new plants after the initial build.
- How to run the tests.
- A brief explanation of the checkpoint system.

---

## Testing Requirements

All tests written in pytest. Place in `tests/{component_name}/`. Run:

```bash
pytest tests/{component_name}/ -v
```

> CRITICAL: Do not skip tests. Each component must pass all unit tests before moving to integration tests. Use the 10-plant test set for all automated tests, never the full 200-plant list.

### Standard 10-Plant Test Set (use for all tests)

| Scientific name           | Common name          | Category            | Test notes                                               |
| ------------------------- | -------------------- | ------------------- | -------------------------------------------------------- |
| Monstera deliciosa        | Swiss Cheese Plant   | Global core         | Toxic to cats/dogs. Very well known.                    |
| Dracaena trifasciata      | Snake Plant          | Global core         | Reclassified from Sansevieria. Good name-change test.   |
| Epipremnum aureum         | Golden Pothos        | Global core         | 12+ aliases. Good alias builder test.                   |
| Spathiphyllum wallisii    | Peace Lily           | Global core         | Toxic. ASPCA-listed.                                    |
| Chlorophytum comosum      | Spider Plant         | Global core         | Non-toxic. ASPCA-listed safe.                           |
| Murraya koenigii          | Curry Leaf Tree      | South Asia regional | Regional. Limited API coverage. Cat 3 test.             |
| Anigozanthos flavidus     | Kangaroo Paw         | Australia regional  | Very regional. Likely null from most APIs.              |
| Lavandula angustifolia    | English Lavender     | Europe regional     | Well-known. Good Trefle coverage.                       |
| Helianthus annuus         | Sunflower            | North America       | Annual. Edible seeds.                                   |
| Zantedeschia aethiopica   | Calla Lily           | Global / tricky     | Toxic. Often confused with Peace Lily.                  |

### Unit Tests (examples)

Unit tests cover:

- Enum constants (values, casing, presence/absence of specific items).
- JSON I/O and atomic writes.
- Checkpoint behaviour (new component, save/load, immediate writes).
- Fuzzy matching edge cases.
- Mapping functions (Trefle light, Perenual watering/care).
- Enum validation and completeness scoring.
- Category 4 enforcement logic.
- Boolean casting and logging behaviour.
- HTTP retry and rate-limiting logic.

(See original PRD text for full named test list.)

### Integration Tests

Integration tests (marked `@pytest.mark.integration`) use the 10-plant set and real API keys to verify:

- Unicode handling across save/load.
- Checkpoint full-cycle behaviour.

### System Tests

System tests verify:

- All scripts import `utils` without error.
- Enum lists match actual enums in the app.
- `NEVER_FROM_CLAUDE` list is complete and correct vs PRD v3.

---

_FloraMind · PRD-00 — Project Setup + Shared Utilities_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._