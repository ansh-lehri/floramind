# FloraMind – Plant Data Pipeline

## PRD-08 — Component 7 — Alias Builder

_Why the alias table is separate, how locale matters, and what happens when two plants share a name_

|            |                                                                                                      |
| ---------- | ---------------------------------------------------------------------------------------------------- |
| **Script** | `07_aliases/build_aliases.py`                                                                        |
| **Input**  | `00_plant_list/plant_list.json` + `01_taxonomy/taxonomy.json`                                        |
| **Output** | `07_aliases/aliases.json` (separate DB table — not embedded in plant records)                       |
| **APIs**   | GBIF vernacular names + Claude Haiku                                                                 |
| **Cost**   | ~\$0.04                                                                                              |

---

## 1. Why Aliases Are Critical for Search

Users rarely know scientific names. They search by common names:

- “Money Plant”
- “Devil’s Ivy”
- “Snake Plant”
- “Swiss Cheese Plant”

If Flora only knows scientific names, these searches fail.

Complications:

- Same common name → different plants by country.  
  - “Money Plant”:
    - India → *Epipremnum aureum* (Golden Pothos)
    - UK → *Crassula ovata* (Jade Plant)
- Old scientific names:
  - *Sansevieria trifasciata* reclassified to *Dracaena trifasciata* (2017).
  - Labels and sites still say “Sansevieria”.
  - User typing “Sansevieria” must still find Snake Plant.

Aliases solve all of this.

---

## 2. Why the Alias Table Is a Separate DB Table

Aliases are stored in a **separate relational table**, not embedded in plant records:

1. **Cardinality**

   - A plant can have 20+ aliases (Pothos has 12+).  
   - Embedding aliases arrays makes plant records large and variable-sized.  
   - Separate `{plant_id, alias, locale, type}` rows scale cleanly.

2. **Search indexing**

   - DB can index the alias column for fast lookups.  
   - Indexing inside a JSON array is slow/complex.

3. **Locale filtering**

   - Query pattern: `WHERE alias = ? AND locale = ?`.  
   - Straightforward with separate table; awkward with embedded arrays.

---

## 3. The Four Alias Types

Each alias has a **type**, allowing search logic to treat them differently.

| Type            | What it is                                                                                                            | Source                                     |
| --------------- | ---------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| `regional_common` | Locale-specific common name. “Money Plant” in India → Pothos. “Mother-in-Law’s Tongue” in UK → Snake Plant.        | GBIF vernacular (primary), Haiku (gaps)   |
| `old_scientific`  | Previous scientific name now reclassified. “Sansevieria trifasciata” → *Dracaena trifasciata*.                      | POWO synonyms from `taxonomy.json`        |
| `cultivar`        | Named variety. “Thai Constellation”, “Marble Queen”, “Neon Pothos” → *Epipremnum aureum*.                           | Claude Haiku                              |
| `trade_name`      | Marketing/nursery name. “Swiss Cheese Plant” → Monstera. “Baby Rubber Plant” → *Peperomia obtusifolia*.            | Claude Haiku                              |

---

## 4. Locale Codes — Why They Matter

Locale binds alias meaning to **region**. Without locale, “Money Plant” is ambiguous.

Typical lookup:

> Find plants where `alias = ?` **and** `locale = user_locale`.

Locale codes:

| Locale code | Meaning / usage                                                                                                 |
| ----------- | ---------------------------------------------------------------------------------------------------------------- |
| `en-general`| English with no strong regional tie. Trade names and globally consistent English names.                         |
| `en-IN`     | Indian English. Indian nursery/common names, Hindi-origin English terms.                                        |
| `en-GB`     | UK English. British-specific common names.                                                                      |
| `en-US`     | US English. American common names.                                                                              |
| `en-AU`     | Australian English. Australian common names, esp. for native plants.                                           |
| `scientific`| For **old scientific names** from POWO. Indicates scientific alias, not geographic locale.                      |

---

## 5. GBIF Vernacular Names — How to Use Them

GBIF provides vernacular (common) names for species.

Per plant:

1. Get GBIF species key:

   ```text
   GET https://api.gbif.org/v1/species?name={accepted_scientific_name}
   # Use results.key
   ```

2. Fetch vernacular names:

   ```text
   GET https://api.gbif.org/v1/species/{gbif_key}/vernacularNames
   # Returns: [{ vernacularName, language, source, preferred }, ...]
   ```

3. Filter by `language`:

   - Keep: `en`, `hi`, `de`, `fr`, `es`, `pt`, `nl`, `ar`, `zh`.
   - Map to locales:
     - `hi` → `en-IN` (Indian context)
     - `en`:
       - Use `en-IN` if clearly Indian/in Indian source,
       - Else → `en-general`.
     - Others:
       - `de` → `de-DE`, `fr` → `fr-FR`, `es` → `es-ES`, etc., as needed.

GBIF yields primarily `regional_common` aliases.

---

## 6. POWO Synonyms Are Automatic Aliases

From `taxonomy.json` (Component 1):

- Each plant has `synonyms[]` from POWO.
- For each synonym:

  - Create alias:
    - `alias_type = "old_scientific"`
    - `locale = "scientific"`

Benefits:

- Highly reliable (authoritative taxonomy).
- Handles reclassifications like:

  - *Sansevieria trifasciata* → alias pointing at *Dracaena trifasciata* plant.

No extra API calls needed.

---

## 7. Claude Haiku for Cultivar and Trade Names

GBIF does **not** cover cultivar or marketing names. Haiku fills this gap per-plant.

Prompt (one plant per call):

```text
List any well-known cultivar names or trade names for:
{scientific_name} ({common_name}).

Cultivar examples: Thai Constellation, Marble Queen, Neon.
Trade name examples: Swiss Cheese Plant, Devil's Ivy.

Return JSON: [{alias, locale, alias_type}]
alias_type: cultivar | trade_name
locale: en-IN | en-GB | en-US | en-AU | en-general

[NULL PREFERENCE BLOCK — INCLUDE VERBATIM]
Return [] if you do not know cultivar or trade names for this plant.
```

Key behaviour:

- If Haiku doesn’t know cultivars/trade names, it must return `[]` (not invent names).

---

## 8. Dependencies — Read Before Implementing

| File / Component                  | What to read                                   | Why it matters here                                               |
| --------------------------------- | ---------------------------------------------- | ----------------------------------------------------------------- |
| `utils.py`                        | `load_json`, `save_json`, checkpoints, `log_error`, `get_with_retry`, `fuzzy_match` | Core infra + fuzzy matching for dedup/sanity                     |
| `00_plant_list/plant_list.json`   | `plant_id`, `scientific_name`, `common_name`, `region` | `region` guides which locales to emphasise (e.g. `en-IN` for `south_asia`) |
| `01_taxonomy/taxonomy.json`       | `synonyms[]`, `accepted_scientific_name`      | Synonyms auto → `old_scientific` aliases                         |

---

## 9. Implementation — Step by Step

### 9.1 Process POWO synonyms first

For each plant in `taxonomy.json`:

- If `synonyms` non-empty:
  - For each synonym:

    ```json
    {
      "alias": "<synonym>",
      "locale": "scientific",
      "alias_type": "old_scientific"
    }
    ```

High-confidence; no network calls.

### 9.2 Fetch GBIF vernacular names

1. Resolve GBIF key by `accepted_scientific_name`.  
2. Call vernacular-names endpoint.  
3. Filter by allowed languages; map to locales.  
4. Create `regional_common` aliases for each clean name.

### 9.3 Claude Haiku for cultivar & trade names

- One Haiku call **per plant** (no batching; coverage varies).  
- Use prompt above.  
- Append returned `cultivar` / `trade_name` aliases.

### 9.4 Deduplication

When merging aliases from POWO, GBIF, and Haiku:

- Consider duplicates when:
  - `alias`, `locale`, `alias_type` match, **case-insensitive** on `alias`.
- Do **not**:

  - Add `scientific_name` itself as an alias.
  - Add plant’s primary `common_name` as its own alias.

---

## 10. Output Schema

File: `07_aliases/aliases.json` — one entry per plant:

```json
[
  {
    "plant_id": "plant_001",
    "scientific_name": "Epipremnum aureum",
    "aliases": [
      {
        "alias": "Money Plant",
        "locale": "en-IN",
        "alias_type": "regional_common"
      },
      {
        "alias": "Devil's Ivy",
        "locale": "en-general",
        "alias_type": "regional_common"
      },
      {
        "alias": "Marble Queen",
        "locale": "en-general",
        "alias_type": "cultivar"
      },
      {
        "alias": "Neon Pothos",
        "locale": "en-general",
        "alias_type": "cultivar"
      },
      {
        "alias": "Pothos aureum",
        "locale": "scientific",
        "alias_type": "old_scientific"
      }
    ]
  }
]
```

In production DB, this becomes a separate `aliases` table:

- Columns: `{ id, plant_id, alias, locale, alias_type }`.
- Component 8 (merger) will later transform to `plants_aliases.json`.

---

## 11. CLI Flags

```bash
python 07_aliases/build_aliases.py
# Normal run.

python 07_aliases/build_aliases.py --only-missing
# Skip plants already in checkpoint.
```

---

## Testing Requirements

All tests in pytest under `tests/{component_name}/`:

```bash
pytest tests/{component_name}/ -v
```

> CRITICAL: Do not skip tests. Use the standard 10-plant test set, not full 200.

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

Mock GBIF and Claude.

- `test_synonyms_auto_converted`: POWO synonyms → `old_scientific` aliases.
- `test_synonym_locale_is_scientific`: `locale="scientific"` for all `old_scientific`.
- `test_gbif_language_hi_maps_to_en_in`: `language="hi"` → `locale="en-IN"`.
- `test_gbif_language_de_maps_to_de_de`: e.g. `de` → `de-DE` (if implemented).
- `test_gbif_language_en_maps_to_en_general`: default English → `en-general`.
- `test_gbif_unsupported_language_excluded`: `language="ko"` filtered out.
- `test_null_preference`: Haiku returns `[]` → stored as empty list (no fake cultivars).
- `test_alias_deduplication`: duplicate alias (same alias+locale+type) collapsed to one.
- `test_primary_name_not_aliased`: `scientific_name` not added as alias.
- `test_common_name_not_aliased`: primary `common_name` not added as its own alias.
- `test_alias_type_valid`: all `alias_type` values ∈ allowed set.
- `test_locale_valid`: all `locale` values ∈ allowed set.
- `test_no_empty_alias_strings`: no `alias == ""`.
- `test_case_insensitive_deduplication`: "Money plant" vs "Money Plant" merged.

---

### Integration Tests

(`@pytest.mark.integration`, real APIs.)

- `test_integration_pothos_money_plant`: *Epipremnum aureum* has alias `"Money Plant"` with `locale="en-IN"`.
- `test_integration_snake_plant_synonym`: *Sansevieria trifasciata* appears as `old_scientific` alias for *Dracaena trifasciata*.
- `test_integration_monstera_cultivars`: Monstera gets `Thai Constellation` / `Albo` cultivar aliases (if known).
- `test_integration_gbif_vernacular_monstera`: at least two GBIF vernacular names for Monstera.

---

### System Tests

- `test_system_all_plants_have_entry`: every `plant_id` has at least one alias.
- `test_system_no_empty_alias_strings`: global check across full library.
- `test_system_old_scientific_from_taxonomy`: every taxonomy synonym → one alias row.

---

### Additional / Safety Tests

- `test_money_plant_locale_en_in_not_en_gb`: “Money Plant” for Pothos is `en-IN`; UK equivalent maps differently.
- `test_cultivar_count`: at least 5 plants have cultivar aliases in final data.
- `test_synonym_for_reclassified_plant`: *Dracaena trifasciata* includes `Sansevieria trifasciata` alias.

---

_FloraMind · PRD-08 — Component 7 — Alias Builder_

_Share this file with Claude Code. Read all dependency files listed in the Dependencies section before writing any code._