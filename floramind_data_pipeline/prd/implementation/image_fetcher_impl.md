# Plan: FloraMind Data Pipeline — PRD-03 Component 2 — Image Fetcher

## Context

PRD-03 defines Component 2: fetch plant images with iNaturalist as primary source and Wikimedia Commons fallback.

Path correction applied for this repo:

- PRD references like `00_plant_list/`, `01_taxonomy/`, `02_images/` are outdated.
- Actual repo folders are `plant_list/`, `taxonomy/`, and `images/`.
- Tests should be created under `tests/images/`.

Critical planning rule (applied here):

- Use PRD for logic/workflow/business intent.
- Use official third-party docs (and live endpoint validation) for API params/response behavior.

---

## Official API Verification (Done During Planning)

### iNaturalist (official)

- Official docs UI: `https://api.inaturalist.org/v1/docs/` (reachable, serves Swagger UI).
- Official OpenAPI: `https://api.inaturalist.org/v1/swagger.json`.
- Verified live endpoint:
  - `GET https://api.inaturalist.org/v1/taxa?q=Monstera deliciosa&rank=species&per_page=3`
  - returns `results[].default_photo` with fields like `license_code`, `attribution`, `medium_url`, `original_dimensions`.
- Verified details endpoint:
  - `GET https://api.inaturalist.org/v1/taxa/{id}`
  - returns `taxon_photos[]` with richer candidate photos and license fields.

### Wikimedia Commons (official)

- Official Action API docs: `https://www.mediawiki.org/wiki/Special:MyLanguage/API:Main_page`.
- Official module help (live):
  - `action=help&modules=query+pageimages`
  - `action=help&modules=query+imageinfo`
  - `action=help&modules=query+search`
- Verified live endpoint patterns:
  - PRD-style exact-title pageimages query works for exact page matches.
  - robust fallback query using `generator=search` + file namespace + `prop=imageinfo` + `iiprop=url|size|extmetadata` returns URL, dimensions, and license metadata.

### User-Agent policy

- Wikimedia API etiquette explicitly requires meaningful User-Agent.
- iNaturalist PRD guidance recommends identifying client; implementation should also send explicit User-Agent there.

---

## Files to Create / Update

### 1. `images/fetch_images.py` (~320 lines)

Standalone component script with both:

- method-based execution for pipeline stitching
- CLI wrapper for manual and debug runs

### 2. `tests/images/test_fetch_images.py` (~500 lines)

Comprehensive unit/integration/system tests using mocked HTTP responses (`responses`).

### 3. `tests/images/__init__.py`

Empty file for pytest discovery.

### 4. `requirements.txt` (update)

Add `Pillow` for image dimension checks and format conversion when needed.

---

## Execution Design (Method + CLI)

### Programmatic interface (for stitching components)

- `run(...)` function with explicit args.
- `ImageFetcher` class encapsulating flow and reusable state.
- Both can be imported and called from orchestrator code directly.

### CLI interface

- `main()` parses args and forwards into `run(...)`.
- No duplicated logic between CLI and method flow.

Proposed CLI args:

- `--taxonomy-input` (default: `taxonomy/taxonomy.json`)
- `--plant-list-input` (default: `plant_list/plant_list.json`)
- `--only-missing`
- `--plant-id`
- `--max-attempts` (default `3`)

---

## `images/fetch_images.py` Function Plan

## Constants

```python
COMPONENT_NAME = "images"
DEFAULT_TAXONOMY_PATH = os.path.join(_PROJECT_ROOT, "taxonomy", "taxonomy.json")
DEFAULT_PLANT_LIST_PATH = os.path.join(_PROJECT_ROOT, "plant_list", "plant_list.json")
IMAGE_DIR = os.path.join(_PROJECT_ROOT, "images", "images")
IMAGE_INDEX_PATH = os.path.join(_PROJECT_ROOT, "images", "image_index.json")

INAT_TAXA_URL = "https://api.inaturalist.org/v1/taxa"
WIKI_API_URL = "https://commons.wikimedia.org/w/api.php"
REQUEST_DELAY_SECONDS = 1
MAX_ATTEMPTS = 3
MIN_WIDTH = 600
MIN_HEIGHT = 400
```

License policy:

- acceptable iNat: `cc0`, `cc-by`, `cc-by-sa`, `cc-by-nc`, `cc-by-nc-sa`
- reject iNat: `all-rights-reserved`, `None`, and any `cc-by-nd*`

Rejected content keywords:

- `dead`, `diseased`, `dried`, `herbarium`, `pressing`, `skeleton`

Headers:

```python
DEFAULT_HEADERS = {
    "User-Agent": "FloraMindDataPipeline/1.0 (contact@floramind.app)",
    "Accept": "application/json",
}
```

## Core helpers

- `load_existing_json(path, default)`
- `normalize_license(value)`
- `is_license_allowed(source, license_code_or_metadata)`
- `is_quality_ok(width, height, candidate_text, reject_keywords)`
- `choose_best_candidate(candidates)` (prefer landscape then larger area)
- `build_not_found_index_record(plant_id, scientific_name)`
- `build_found_index_record(...)`
- `upsert_index_record(records_by_plant_id, record)`

## iNaturalist helpers

- `search_inat_taxa(scientific_name)` -> best taxon or `None`
- `fetch_inat_taxon_details(taxon_id)` -> detailed payload with `taxon_photos`
- `extract_inat_candidates(taxon_payload)` -> list of candidate photos
  - include default photo first, then taxon photos
  - dedupe by photo ID
  - include url, license, attribution, width, height, source metadata

## Wikimedia helpers

- `query_wiki_pageimages(title)` (PRD-style exact title path)
- `search_wiki_file_candidates(term)` using:
  - `action=query`
  - `generator=search`
  - `gsrnamespace=6` (File namespace)
  - `prop=imageinfo`
  - `iiprop=url|size|extmetadata`
  - `iiurlwidth=800`
- `extract_wiki_candidates(payload)`:
  - parse file URL, width, height
  - parse license/attribution fields from `extmetadata` (`License`, `LicenseShortName`, `Artist`, `Attribution`)
  - reject `.svg`

## Download and save

- `download_binary(url)` via `get_with_retry(..., headers=DEFAULT_HEADERS)`
- `save_image_as_jpg(path, image_bytes)` using Pillow
- `get_image_dimensions(image_bytes)` using Pillow

## Main per-plant flow

- `process_plant(plant, taxonomy_lookup, index_records, max_attempts=3)`:
  1. determine search name from taxonomy `accepted_scientific_name`, fallback to plant scientific/common.
  2. collect iNat candidates.
  3. validate license + quality; try candidates (max attempts).
  4. if all fail, collect Wikimedia candidates and retry.
  5. if success:
     - write image file `images/images/{plant_id}.jpg`
     - upsert `image_index.json` record with attribution/license/size/source
     - mark checkpoint immediately.
  6. if fail:
     - upsert `_image_found = false` record
     - `log_error(...)`
     - mark checkpoint immediately.

## Orchestration

- `run(taxonomy_input=..., plant_list_input=..., only_missing=False, plant_id=None, max_attempts=3)`
  - load taxonomy + plant list
  - load existing image index (idempotent upsert by `plant_id`)
  - checkpoint skip support
  - process selected plants
  - save `images/image_index.json` at end
  - summary print

- `main()` CLI wrapper forwarding to `run(...)`

---

## Logging Requirements (Critical)

Minimum runtime logs to stdout (flush=True):

- start banner with resolved input paths and mode
- selected/queued/skipped counts
- per-plant progress: `[n/total] plant_id scientific_name`
- source-level decisions:
  - iNat found / rejected license / rejected quality
  - fallback to Wikimedia
  - final found or not found
- checkpoint writes
- output write paths
- final summary counts:
  - processed
  - found
  - not found
  - skipped
  - source mix (iNaturalist vs Wikimedia)

---

## Test Plan (`tests/images/test_fetch_images.py`)

Use `responses` and temp filesystem isolation with `_PROJECT_ROOT` monkeypatch.

### Unit tests

- PRD-listed unit coverage plus:
  - `test_wikimedia_generator_search_extracts_license_and_attribution`
  - `test_wikimedia_extmetadata_missing_graceful_fallback`
  - `test_cli_and_run_function_parity_smoke`
  - `test_logging_progress_lines` (capsys)
  - `test_headers_sent_in_all_requests`
  - `test_checkpoint_marked_for_success_and_failure`

### Integration tests

Keep integration tests deterministic with mocked API payloads modeled after live responses.

- include one scenario where iNat default photo is `all-rights-reserved` and script correctly falls through to CC-licensed taxon photo.
- include one scenario where Wikimedia fallback resolves after iNat failure.

### System tests

- `image_index.json` one entry per plant
- `_image_found=true` records have real local files
- no disallowed licenses in final index
- attribution present for every found record

---

## Key Design Decisions

1. **Real folder names only**
   Use `images/`, `taxonomy/`, `plant_list/`, `tests/images/`.

2. **Method + CLI dual interface**
   Pipeline orchestrators call `run(...)`/`ImageFetcher`; CLI calls same path.

3. **Official API params over PRD shorthand**
   Wikimedia fallback uses official `generator=search` + `imageinfo` docs-backed pattern.

4. **License-first safety**
   Reject restricted licenses before download/write.

5. **Immediate checkpoint writes**
   Preserve resumability and avoid repeated expensive lookups.

6. **Idempotent index updates**
   Upsert by `plant_id`; reruns should not duplicate records.

7. **Always visible progress logs**
   Script should not be silent during long runs.

---

## Source PRD

- `prd/image_fetcher.md`

## Official Docs Used During Planning

- iNaturalist docs UI: `https://api.inaturalist.org/v1/docs/`
- iNaturalist OpenAPI: `https://api.inaturalist.org/v1/swagger.json`
- MediaWiki Action API main: `https://www.mediawiki.org/wiki/Special:MyLanguage/API:Main_page`
- Commons module help:
  - `https://commons.wikimedia.org/w/api.php?action=help&modules=query%2Bpageimages&format=json`
  - `https://commons.wikimedia.org/w/api.php?action=help&modules=query%2Bimageinfo&format=json`
  - `https://commons.wikimedia.org/w/api.php?action=help&modules=query%2Bsearch&format=json`
- MediaWiki API etiquette (User-Agent policy): `https://www.mediawiki.org/wiki/API:Etiquette`

## Verification Commands (after implementation)

```bash
cd /Users/anshlehri/Desktop/personal/floramind_data_pipeline
.venv/bin/pytest tests/images/ -v
.venv/bin/pytest -q
```

All tests must pass.
