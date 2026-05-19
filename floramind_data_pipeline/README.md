# FloraMind Data Pipeline

ETL pipeline that builds the FloraMind plant knowledge base. Aggregates data from six external sources, applies a strict field-ownership policy (no AI-inferred numerical botanical data or toxicity), then enriches the merged dataset with Claude Haiku for FloraMind-specific metadata fields.

Output: `outputs/merged_plants.json` — ready for import via `backend/scripts/seed_plants.py`.

| Source | Data | AI-generated? |
|---|---|---|
| POWO / Kew Gardens | Taxonomy, species classification | No |
| Trefle + Perenual | Care requirements, growth habits, light/water needs | No |
| ASPCA | Pet and child toxicity | No — authoritative only |
| GBIF + iNaturalist | Geographic distribution | No |
| Claude Haiku | Style tags, placement suitability, aesthetic metadata | Yes — non-botanical fields only |

---

## PYTHONPATH

This folder is the root of the Python import tree. All imports are relative to `floramind_data_pipeline/` — not to the monorepo root.

```bash
PYTHONPATH=/path/to/FloraMind/floramind_data_pipeline python 00_plant_list/main.py
```

---

## Prerequisites

- Python 3.10+
- API keys for: Anthropic (Claude), Perenual, Trefle
- No API key needed for: POWO, ASPCA, GBIF, iNaturalist

## Installation

```bash
pip install -r requirements.txt
cp .env.template .env
# Edit .env and fill in your API keys
```

## Pipeline Components (run in order)

| #  | Component        | What it does                                      |
|----|------------------|---------------------------------------------------|
| 00 | `00_plant_list/` | Master plant list — scientific + common names     |
| 01 | `01_taxonomy/`   | POWO taxonomy lookup, name changes                |
| 02 | `02_images/`     | Image download and storage                        |
| 03 | `03_care/`       | Trefle + Perenual care data                       |
| 04 | `04_safety/`     | ASPCA toxicity scraping                           |
| 05 | `05_geography/`  | GBIF + iNaturalist geographic data                |
| 06 | `06_floramind/`  | Claude AI enrichment (style, placement, sizing)   |
| 07 | `07_aliases/`    | Common name aliases                               |
| 08 | `08_merge/`      | Merge all sources, validate, score completeness   |

```bash
# Run each component in order:
python 00_plant_list/main.py
python 01_taxonomy/main.py
python 02_images/main.py
# ... etc
python 08_merge/main.py
```

## Adding New Plants

1. Add entries to `00_plant_list/plant_list.json`
2. Run every component with `--only-missing`:
   ```bash
   python 00_plant_list/main.py --only-missing
   python 01_taxonomy/main.py --only-missing
   # ... etc
   ```
3. Each component processes only the new plants (skips already-completed ones)

## Running Tests

```bash
# All tests
pytest tests/ -v

# Specific component tests
pytest tests/test_utils.py -v
```

## Checkpoint System

Each component saves progress after every plant. If a run is interrupted (crash, rate limit, network error), restart the same command — it resumes from where it left off.

- Checkpoint files: `{component}/checkpoint.json`
- Use `--only-missing` to skip already-processed plants
- Checkpoints are excluded from git via `.gitignore`

## Shared Utilities

All components import from `utils.py`. Do not reimplement functions that `utils.py` provides. Enum constants live in `enums.py` and are re-exported through `utils.py`.
