"""Tests for safety/scrape_aspca.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'safety'))

import utils.io as io_utils
from scrape_aspca import (  # noqa: E402
    COMPONENT_NAME,
    ASPCA_CATS_LIST_URL,
    ASPCA_DOGS_LIST_URL,
    build_lookup,
    build_safety_record,
    normalize_key,
    parse_animal_list_page,
    resolve_lookup_match,
    run,
    run_known_set_validation,
)

CATS_HTML = """
<html>
  <body>
    <div class="view">
      <div class="view-header"><h2>Plants Toxic to Cats</h2></div>
      <div class="view-content">
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/ceriman">Ceriman</a>
              (Swiss Cheese Plant, Cutleaf Philodendron) |
              <b>Scientific Names:</b> <i>Monstera deliciosa</i> |
              <b>Family:</b> Araceae
            </span>
          </div>
        </div>
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/snake-plant">Snake Plant</a>
              (Mother-in-law's Tongue) |
              <b>Scientific Names:</b> <i>Dracaena trifasciata</i> |
              <b>Family:</b> Asparagaceae
            </span>
          </div>
        </div>
      </div>
    </div>
    <div class="view">
      <div class="view-header"><h2>Plants Non-Toxic to Cats</h2></div>
      <div class="view-content">
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/spider-plant">Spider Plant</a>
              (Ribbon Plant, Spider Ivy) |
              <b>Scientific Names:</b> <i>Chlorophytum comosum</i> |
              <b>Family:</b> Asparagaceae
            </span>
          </div>
        </div>
      </div>
    </div>
  </body>
</html>
"""


DOGS_HTML = """
<html>
  <body>
    <div class="view">
      <div class="view-header"><h2>Plants Toxic to Dogs</h2></div>
      <div class="view-content">
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/ceriman">Ceriman</a>
              (Swiss Cheese Plant, Cutleaf Philodendron) |
              <b>Scientific Names:</b> <i>Monstera deliciosa</i> |
              <b>Family:</b> Araceae
            </span>
          </div>
        </div>
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/snake-plant">Snake Plant</a>
              (Mother-in-law's Tongue) |
              <b>Scientific Names:</b> <i>Dracaena trifasciata</i> |
              <b>Family:</b> Asparagaceae
            </span>
          </div>
        </div>
      </div>
    </div>
    <div class="view">
      <div class="view-header"><h2>Plants Non-Toxic to Dogs</h2></div>
      <div class="view-content">
        <div class="views-row">
          <div class="views-field views-field-path">
            <span class="field-content">
              <a href="/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/spider-plant">Spider Plant</a>
              (Ribbon Plant, Spider Ivy) |
              <b>Scientific Names:</b> <i>Chlorophytum comosum</i> |
              <b>Family:</b> Asparagaceae
            </span>
          </div>
        </div>
      </div>
    </div>
  </body>
</html>
"""


def _lookup_fixture() -> dict:
    return build_lookup(
        request_delay_seconds=0,
        headers={},
    )


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('scrape_aspca._PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(
        'scrape_aspca.DEFAULT_PLANT_LIST_PATH',
        os.path.join(str(tmp_path), 'plant_list', 'plant_list.json'),
    )
    monkeypatch.setattr(
        'scrape_aspca.DEFAULT_TAXONOMY_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'taxonomy.json'),
    )
    monkeypatch.setattr(
        'scrape_aspca.DEFAULT_LOOKUP_PATH',
        os.path.join(str(tmp_path), 'safety', 'aspca_lookup.json'),
    )
    monkeypatch.setattr(
        'scrape_aspca.DEFAULT_OUTPUT_PATH',
        os.path.join(str(tmp_path), 'safety', 'safety.json'),
    )

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'safety', exist_ok=True)
    return tmp_path


@pytest.fixture
def mocked_lookup(monkeypatch):
    def fake_fetch_html(url, headers=None):
        if url == ASPCA_CATS_LIST_URL:
            return CATS_HTML
        if url == ASPCA_DOGS_LIST_URL:
            return DOGS_HTML
        raise AssertionError(f'unexpected URL: {url}')

    monkeypatch.setattr('scrape_aspca.fetch_html', fake_fetch_html)
    monkeypatch.setattr('scrape_aspca.time.sleep', lambda seconds: None)
    return _lookup_fixture()


class TestHelpers:
    def test_parse_animal_list_page_ignores_nested_view_rows(self):
        html = """
        <html>
          <body>
            <div class="view">
              <div class="view-header"><h2>Plants Toxic to Cats</h2></div>
              <div class="view-content">
                <div class="views-row">
                  <div class="views-field views-field-path">
                    <span class="field-content">
                      <a href="/plant/toxic-a">Toxic A</a> |
                      <b>Scientific Names:</b> <i>Toxicus alpha</i> |
                      <b>Family:</b> Alpha
                    </span>
                  </div>
                </div>
                <div class="view">
                  <div class="view-header"><h2>Plants Non-Toxic to Cats</h2></div>
                  <div class="view-content">
                    <div class="views-row">
                      <div class="views-field views-field-path">
                        <span class="field-content">
                          <a href="/plant/safe-b">Safe B</a> |
                          <b>Scientific Names:</b> <i>Safeus beta</i> |
                          <b>Family:</b> Beta
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </body>
        </html>
        """
        parsed = parse_animal_list_page(html, 'cats')
        assert len(parsed['toxic']) == 1
        assert len(parsed['non_toxic']) == 1
        assert parsed['toxic'][0]['cats'] == 'Yes'
        assert parsed['non_toxic'][0]['cats'] == 'No'

    def test_parse_animal_list_page(self):
        parsed = parse_animal_list_page(CATS_HTML, 'cats')
        assert len(parsed['toxic']) == 2
        assert len(parsed['non_toxic']) == 1

    def test_build_lookup_indexes_scientific_and_common(self, mocked_lookup):
        by_scientific = mocked_lookup['by_scientific_name']
        by_common = mocked_lookup['by_common_name']

        assert normalize_key('Monstera deliciosa') in by_scientific
        assert normalize_key('Swiss Cheese Plant') in by_common
        assert by_scientific[normalize_key('Chlorophytum comosum')]['cats'] == 'No'
        assert by_scientific[normalize_key('Chlorophytum comosum')]['dogs'] == 'No'

    def test_resolve_exact_scientific(self, mocked_lookup):
        plant = {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'}
        taxonomy_row = {'accepted_scientific_name': 'Monstera deliciosa'}
        entry, match_type, _ = resolve_lookup_match(plant, taxonomy_row, mocked_lookup)
        assert entry is not None
        assert match_type == 'exact_scientific'

    def test_resolve_synonym(self, mocked_lookup):
        plant = {'plant_id': 'plant_002', 'scientific_name': 'Sansevieria trifasciata', 'common_name': 'Snake Plant'}
        taxonomy_row = {
            'accepted_scientific_name': 'Unknown Name',
            'synonyms': ['Sansevieria trifasciata', 'Dracaena trifasciata'],
        }
        entry, match_type, _ = resolve_lookup_match(plant, taxonomy_row, mocked_lookup)
        assert entry is not None
        assert match_type == 'synonym'

    def test_resolve_fuzzy_scientific(self, mocked_lookup):
        plant = {'plant_id': 'plant_003', 'scientific_name': 'Monstera delicosa', 'common_name': 'Swiss Cheese Plant'}
        taxonomy_row = {'accepted_scientific_name': 'Monstera delicosa'}
        entry, match_type, _ = resolve_lookup_match(plant, taxonomy_row, mocked_lookup)
        assert entry is not None
        assert match_type == 'fuzzy_scientific'

    def test_resolve_fuzzy_common(self, mocked_lookup):
        plant = {'plant_id': 'plant_004', 'scientific_name': 'Unknown species', 'common_name': 'Swis Cheese Plant'}
        taxonomy_row = {'accepted_scientific_name': 'Unknown species'}
        entry, match_type, _ = resolve_lookup_match(plant, taxonomy_row, mocked_lookup)
        assert entry is not None
        assert match_type == 'fuzzy_common'

    def test_build_safety_record_unknown(self):
        record = build_safety_record(
            plant={'plant_id': 'plant_999', 'scientific_name': 'Missing plant'},
            matched_entry=None,
            match_type=None,
        )
        assert record['toxicity_to_cats'] == 'Unknown'
        assert record['toxicity_to_dogs'] == 'Unknown'
        assert record['_aspca_found'] is False


class TestValidation:
    def test_run_known_set_validation_passes(self, mocked_lookup, monkeypatch):
        monkeypatch.setattr(
            'scrape_aspca.KNOWN_TOXIC',
            [('Monstera deliciosa', 'cats', 'Yes')],
        )
        monkeypatch.setattr(
            'scrape_aspca.KNOWN_SAFE',
            [('Chlorophytum comosum', 'cats', 'No')],
        )
        run_known_set_validation(mocked_lookup)

    def test_run_known_set_validation_fails(self, mocked_lookup, monkeypatch):
        monkeypatch.setattr(
            'scrape_aspca.KNOWN_TOXIC',
            [('Monstera deliciosa', 'cats', 'No')],
        )
        monkeypatch.setattr('scrape_aspca.KNOWN_SAFE', [])
        with pytest.raises(SystemExit) as exc:
            run_known_set_validation(mocked_lookup)
        assert exc.value.code == 1

    def test_run_known_set_validation_handles_genus_variant(self, monkeypatch):
        lookup = {
            'by_scientific_name': {
                normalize_key('Spathiphyllum'): {
                    'cats': 'Yes',
                    'dogs': 'Yes',
                    'aspca_common_name': 'Peace Lily',
                },
            },
            'by_common_name': {},
        }
        monkeypatch.setattr(
            'scrape_aspca.KNOWN_TOXIC',
            [('Spathiphyllum wallisii', 'cats', 'Yes')],
        )
        monkeypatch.setattr('scrape_aspca.KNOWN_SAFE', [])
        run_known_set_validation(lookup)


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'safety', 'scrape_aspca.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--taxonomy-input' in result.stdout

    def test_build_lookup_honors_delay(self, monkeypatch):
        sleep_calls = []

        def fake_fetch_html(url, headers=None):
            if url == ASPCA_CATS_LIST_URL:
                return CATS_HTML
            if url == ASPCA_DOGS_LIST_URL:
                return DOGS_HTML
            raise AssertionError(f'unexpected URL: {url}')

        monkeypatch.setattr('scrape_aspca.fetch_html', fake_fetch_html)
        monkeypatch.setattr('scrape_aspca.time.sleep', lambda seconds: sleep_calls.append(seconds))

        build_lookup(request_delay_seconds=3)
        assert sleep_calls == [3]

    def test_checkpoint_skip(self, isolated_project_root, mocked_lookup, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'},
            {'plant_id': 'plant_002', 'scientific_name': 'Chlorophytum comosum', 'common_name': 'Spider Plant'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Chlorophytum comosum', 'synonyms': []},
        ]
        plant_list_path = isolated_project_root / 'plant_list' / 'input.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'input.json'
        lookup_path = isolated_project_root / 'safety' / 'aspca_lookup.json'
        output_path = isolated_project_root / 'safety' / 'safety.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(lookup_path), mocked_lookup)
        io_utils.save_json(str(isolated_project_root / 'safety' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(output_path),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'toxicity_to_cats': 'Yes',
                    'toxicity_to_dogs': 'Yes',
                    '_aspca_found': True,
                    'aspca_match_type': 'exact_scientific',
                    'aspca_common_name': 'Ceriman',
                    'aspca_url': 'https://www.aspca.org/pet-care/aspca-poison-control/toxic-and-non-toxic-plants/ceriman',
                }
            ],
        )

        monkeypatch.setattr('scrape_aspca.run_known_set_validation', lambda lookup: None)

        _, output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            lookup_output=str(lookup_path),
            output_path=str(output_path),
        )
        assert len(output) == 2
        # First plant is retained from existing output; second is newly processed.
        saved = io_utils.load_json(str(output_path))
        processed_ids = [row['plant_id'] for row in saved]
        assert 'plant_001' in processed_ids
        assert 'plant_002' in processed_ids

    def test_verify_only_writes_nothing(self, isolated_project_root, mocked_lookup, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []},
        ]
        plant_list_path = isolated_project_root / 'plant_list' / 'input.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'input.json'
        lookup_path = isolated_project_root / 'safety' / 'aspca_lookup.json'
        output_path = isolated_project_root / 'safety' / 'safety.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(lookup_path), mocked_lookup)

        monkeypatch.setattr('scrape_aspca.run_known_set_validation', lambda lookup: None)

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            lookup_output=str(lookup_path),
            output_path=str(output_path),
            verify_only=True,
        )
        assert not output_path.exists()
        assert not (isolated_project_root / COMPONENT_NAME / 'checkpoint.json').exists()

    def test_test_mode_only_runs_gate(self, isolated_project_root, mocked_lookup, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []}]
        plant_list_path = isolated_project_root / 'plant_list' / 'input.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'input.json'
        lookup_path = isolated_project_root / 'safety' / 'aspca_lookup.json'
        output_path = isolated_project_root / 'safety' / 'safety.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(lookup_path), mocked_lookup)

        gate_calls = []
        monkeypatch.setattr(
            'scrape_aspca.run_known_set_validation',
            lambda lookup: gate_calls.append('called'),
        )

        _, output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            lookup_output=str(lookup_path),
            output_path=str(output_path),
            test_mode=True,
        )

        assert gate_calls == ['called']
        assert output == []
        assert not output_path.exists()

    def test_invalid_existing_output_is_handled(self, isolated_project_root, mocked_lookup, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []},
        ]
        plant_list_path = isolated_project_root / 'plant_list' / 'input.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'input.json'
        lookup_path = isolated_project_root / 'safety' / 'aspca_lookup.json'
        output_path = isolated_project_root / 'safety' / 'safety.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(lookup_path), mocked_lookup)
        output_path.write_text('')

        monkeypatch.setattr('scrape_aspca.run_known_set_validation', lambda lookup: None)

        _, output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            lookup_output=str(lookup_path),
            output_path=str(output_path),
        )

        assert len(output) == 1
        saved = io_utils.load_json(str(output_path))
        assert len(saved) == 1
        assert saved[0]['plant_id'] == 'plant_001'
