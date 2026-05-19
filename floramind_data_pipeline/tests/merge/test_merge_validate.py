"""Tests for merge/merge_validate.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'merge'))

import utils.io as io_utils
import merge_validate as merge_module
from merge_validate import DEFAULT_ALIASES_PATH, run  # noqa: E402


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('merge_validate._PROJECT_ROOT', str(tmp_path))

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'images', exist_ok=True)
    os.makedirs(tmp_path / 'care', exist_ok=True)
    os.makedirs(tmp_path / 'safety', exist_ok=True)
    os.makedirs(tmp_path / 'geography', exist_ok=True)
    os.makedirs(tmp_path / 'floramind', exist_ok=True)
    os.makedirs(tmp_path / 'aliases', exist_ok=True)
    os.makedirs(tmp_path / 'merge', exist_ok=True)
    return tmp_path


def _write_json(path, payload):
    io_utils.save_json(str(path), payload)


def _base_paths(tmp_path):
    return {
        'plant_list': tmp_path / 'plant_list' / 'plant_list.json',
        'taxonomy': tmp_path / 'taxonomy' / 'taxonomy.json',
        'images': tmp_path / 'images' / 'image_index.json',
        'care': tmp_path / 'care' / 'care_data.json',
        'safety': tmp_path / 'safety' / 'safety.json',
        'geography': tmp_path / 'geography' / 'geography.json',
        'floramind': tmp_path / 'floramind' / 'floramind_fields.json',
        'aliases': tmp_path / 'aliases' / 'aliases.json',
        'output_final': tmp_path / 'merge' / 'plants_final.json',
        'output_aliases': tmp_path / 'merge' / 'plants_aliases.json',
        'output_validation': tmp_path / 'merge' / 'validation_report.json',
    }


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'merge', 'merge_validate.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--output-final' in result.stdout
        assert '--strict-inputs' in result.stdout

    def test_run_merges_priority_and_outputs(self, isolated_project_root):
        paths = _base_paths(isolated_project_root)
        _write_json(
            paths['plant_list'],
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'common_name': 'Swiss Cheese Plant',
                    'category': 'indoor',
                    'region': 'global',
                }
            ],
        )
        _write_json(
            paths['taxonomy'],
            [
                {
                    'plant_id': 'plant_001',
                    'accepted_scientific_name': 'Monstera deliciosa Liebm.',
                    'family': 'Araceae',
                    'genus': 'Monstera',
                    'native_distribution': ['MEX'],
                    'powo_id': 'urn:lsid:ipni.org:names:87478-1',
                    '_evidence_urls': ['https://powo.science.kew.org/api/2/search?q=Monstera+deliciosa'],
                }
            ],
        )
        _write_json(
            paths['images'],
            [
                {
                    'plant_id': 'plant_001',
                    'image_url': 'https://example.com/m.jpg',
                    'license': 'cc-by',
                    'attribution': 'Photo by Test',
                    'source': 'iNaturalist',
                    'width': 1200,
                    'height': 900,
                    'local_path': 'images/plant_001.jpg',
                    '_evidence_urls': ['https://api.inaturalist.org/v1/taxa?q=Monstera+deliciosa'],
                }
            ],
        )
        _write_json(
            paths['care'],
            [
                {
                    'plant_id': 'plant_001',
                    'water_need': 'Medium',
                    'care_difficulty': 'Low',
                    'light_min': 'Low Light',
                    'light_max': 'Medium Light',
                    'preferred_ph_min': 5.5,
                    'preferred_ph_max': 6.5,
                    '_sources': {
                        'water_need': 'perenual',
                        'care_difficulty': 'perenual',
                        'light_min': 'trefle',
                        'light_max': 'trefle',
                        'preferred_ph_min': 'trefle',
                        'preferred_ph_max': 'trefle',
                    },
                    '_evidence_urls': ['https://trefle.io/api/v1/plants/search?q=Monstera+deliciosa'],
                }
            ],
        )
        _write_json(
            paths['safety'],
            [
                {
                    'plant_id': 'plant_001',
                    'toxicity_to_cats': 'Yes',
                    'toxicity_to_dogs': 'Yes',
                    'aspca_match_type': 'exact_scientific',
                    'aspca_common_name': 'Ceriman',
                    '_evidence_urls': ['https://www.aspca.org/pet-care/animal-poison-control/cats-plant-list'],
                }
            ],
        )
        _write_json(
            paths['geography'],
            [
                {
                    'plant_id': 'plant_001',
                    'availability_regions': ['Global'],
                    'outdoor_suitable_climates': ['tropical'],
                    'invasive_in_regions': [],
                    '_evidence_urls': ['https://api.gbif.org/v1/occurrence/search?scientificName=Monstera+deliciosa'],
                }
            ],
        )
        _write_json(
            paths['floramind'],
            [
                {
                    'plant_id': 'plant_001',
                    'water_need': 'Low',
                    'toxicity_to_cats': 'Unknown',
                    'toxicity_to_kids': 'No',
                    'description': 'A popular tropical aroid for homes. It has split leaves.',
                    'style_tags': ['minimalist'],
                    'suitable_placements': ['floor'],
                    '_6c_issues': [],
                    '_sources': {
                        'water_need': 'claude',
                        'toxicity_to_cats': 'claude',
                        'toxicity_to_kids': 'claude',
                        'description': 'claude',
                        'style_tags': 'claude',
                        'suitable_placements': 'claude',
                    },
                    '_evidence_urls': ['https://internal/claude/pass6b'],
                }
            ],
        )
        _write_json(
            paths['aliases'],
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'aliases': [
                        {'alias': 'Windowleaf', 'locale': 'en-GB', 'alias_type': 'trade_name'},
                        {'alias': 'Broken Row', 'locale': '', 'alias_type': 'trade_name'},
                    ],
                    '_evidence_urls': ['https://api.gbif.org/v1/species/match?name=Monstera+deliciosa'],
                }
            ],
        )

        final_rows, alias_rows, validation = run(
            plant_list_input=str(paths['plant_list']),
            taxonomy_input=str(paths['taxonomy']),
            images_input=str(paths['images']),
            care_input=str(paths['care']),
            safety_input=str(paths['safety']),
            geography_input=str(paths['geography']),
            floramind_input=str(paths['floramind']),
            aliases_input=str(paths['aliases']),
            output_final=str(paths['output_final']),
            output_aliases=str(paths['output_aliases']),
            output_validation=str(paths['output_validation']),
        )

        assert len(final_rows) == 1
        row = final_rows[0]
        assert row['scientific_name'] == 'Monstera deliciosa Liebm.'
        assert row['water_need'] == 'Medium'
        assert row['toxicity_to_cats'] == 'Yes'
        assert row['toxicity_to_dogs'] == 'Yes'
        assert row['image_license'] == 'cc-by'
        assert row['_sources']['toxicity_to_cats'] == 'aspca'
        assert row['preferred_ph_min'] == 5.5
        assert row['_evidence_urls']['taxonomy'] == ['https://powo.science.kew.org/api/2/search?q=Monstera+deliciosa']
        assert row['_evidence_urls']['images'] == ['https://api.inaturalist.org/v1/taxa?q=Monstera+deliciosa']
        assert row['_evidence_urls']['care'] == ['https://trefle.io/api/v1/plants/search?q=Monstera+deliciosa']
        assert row['_evidence_urls']['safety'] == ['https://www.aspca.org/pet-care/animal-poison-control/cats-plant-list']
        assert row['_evidence_urls']['geography'] == ['https://api.gbif.org/v1/occurrence/search?scientificName=Monstera+deliciosa']
        assert row['_evidence_urls']['floramind'] == ['https://internal/claude/pass6b']
        assert row['_evidence_urls']['aliases'] == ['https://api.gbif.org/v1/species/match?name=Monstera+deliciosa']

        assert len(alias_rows) == 1
        assert alias_rows[0]['alias'] == 'Windowleaf'
        assert alias_rows[0]['locale'] == 'en-GB'
        assert alias_rows[0]['alias_type'] == 'trade_name'

        flag_types = {f['flag_type'] for f in validation['flags']}
        assert 'toxicity_kids_no' in flag_types
        assert 'no_image' not in flag_types
        assert 'no_description' not in flag_types

        assert paths['output_final'].exists()
        assert paths['output_aliases'].exists()
        assert paths['output_validation'].exists()

    def test_category4_claude_ph_is_nulled(self, isolated_project_root):
        paths = _base_paths(isolated_project_root)
        _write_json(
            paths['plant_list'],
            [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'}],
        )
        _write_json(paths['taxonomy'], [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}])
        _write_json(paths['images'], [])
        _write_json(paths['care'], [])
        _write_json(paths['safety'], [])
        _write_json(paths['geography'], [])
        _write_json(
            paths['floramind'],
            [
                {
                    'plant_id': 'plant_001',
                    'preferred_ph_min': 6.2,
                    'description': 'Two sentence description. Still two sentences.',
                    '_sources': {'preferred_ph_min': 'claude', 'description': 'claude'},
                }
            ],
        )
        _write_json(paths['aliases'], [])

        final_rows, _, validation = run(
            plant_list_input=str(paths['plant_list']),
            taxonomy_input=str(paths['taxonomy']),
            images_input=str(paths['images']),
            care_input=str(paths['care']),
            safety_input=str(paths['safety']),
            geography_input=str(paths['geography']),
            floramind_input=str(paths['floramind']),
            aliases_input=str(paths['aliases']),
            output_final=str(paths['output_final']),
            output_aliases=str(paths['output_aliases']),
            output_validation=str(paths['output_validation']),
        )

        assert final_rows[0]['preferred_ph_min'] is None
        flag_types = {f['flag_type'] for f in validation['flags']}
        assert 'ph_from_claude' in flag_types

    def test_invalid_enum_flag_and_nulling(self, isolated_project_root):
        paths = _base_paths(isolated_project_root)
        _write_json(
            paths['plant_list'],
            [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'}],
        )
        _write_json(paths['taxonomy'], [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}])
        _write_json(paths['images'], [])
        _write_json(paths['care'], [])
        _write_json(paths['safety'], [])
        _write_json(paths['geography'], [])
        _write_json(
            paths['floramind'],
            [
                {
                    'plant_id': 'plant_001',
                    'style_tags': ['minimalist', 'INVALID_STYLE'],
                    'description': 'Two sentence description. Still two sentences.',
                    '_sources': {'style_tags': 'claude', 'description': 'claude'},
                }
            ],
        )
        _write_json(paths['aliases'], [])

        final_rows, _, validation = run(
            plant_list_input=str(paths['plant_list']),
            taxonomy_input=str(paths['taxonomy']),
            images_input=str(paths['images']),
            care_input=str(paths['care']),
            safety_input=str(paths['safety']),
            geography_input=str(paths['geography']),
            floramind_input=str(paths['floramind']),
            aliases_input=str(paths['aliases']),
            output_final=str(paths['output_final']),
            output_aliases=str(paths['output_aliases']),
            output_validation=str(paths['output_validation']),
        )

        assert final_rows[0]['style_tags'] == []
        assert any(flag['flag_type'] == 'invalid_enum' for flag in validation['flags'])

    def test_verify_only_writes_nothing(self, isolated_project_root):
        paths = _base_paths(isolated_project_root)
        _write_json(paths['plant_list'], [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}])
        _write_json(paths['taxonomy'], [])
        _write_json(paths['images'], [])
        _write_json(paths['care'], [])
        _write_json(paths['safety'], [])
        _write_json(paths['geography'], [])
        _write_json(paths['floramind'], [])
        _write_json(paths['aliases'], [])

        run(
            plant_list_input=str(paths['plant_list']),
            taxonomy_input=str(paths['taxonomy']),
            images_input=str(paths['images']),
            care_input=str(paths['care']),
            safety_input=str(paths['safety']),
            geography_input=str(paths['geography']),
            floramind_input=str(paths['floramind']),
            aliases_input=str(paths['aliases']),
            output_final=str(paths['output_final']),
            output_aliases=str(paths['output_aliases']),
            output_validation=str(paths['output_validation']),
            verify_only=True,
        )

        assert not paths['output_final'].exists()
        assert not paths['output_aliases'].exists()
        assert not paths['output_validation'].exists()
        assert not (isolated_project_root / 'merge' / 'checkpoint.json').exists()

    def test_aliases_fallback_path_is_used(self, isolated_project_root, monkeypatch):
        paths = _base_paths(isolated_project_root)
        canonical_aliases = isolated_project_root / 'aliases' / 'aliases.json'
        fallback_aliases = isolated_project_root / 'aliases' / 'alias.json'

        _write_json(
            paths['plant_list'],
            [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant'}],
        )
        _write_json(paths['taxonomy'], [])
        _write_json(paths['images'], [])
        _write_json(paths['care'], [])
        _write_json(paths['safety'], [])
        _write_json(paths['geography'], [])
        _write_json(paths['floramind'], [])
        _write_json(
            fallback_aliases,
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'aliases': [{'alias': 'Windowleaf', 'locale': 'en-GB', 'alias_type': 'trade_name'}],
                }
            ],
        )
        if canonical_aliases.exists():
            canonical_aliases.unlink()

        monkeypatch.setitem(merge_module.FALLBACK_INPUTS, DEFAULT_ALIASES_PATH, str(fallback_aliases))

        _, alias_rows, _ = run(
            plant_list_input=str(paths['plant_list']),
            taxonomy_input=str(paths['taxonomy']),
            images_input=str(paths['images']),
            care_input=str(paths['care']),
            safety_input=str(paths['safety']),
            geography_input=str(paths['geography']),
            floramind_input=str(paths['floramind']),
            aliases_input=DEFAULT_ALIASES_PATH,
            output_final=str(paths['output_final']),
            output_aliases=str(paths['output_aliases']),
            output_validation=str(paths['output_validation']),
        )

        assert len(alias_rows) == 1
        assert alias_rows[0]['alias'] == 'Windowleaf'

    def test_strict_inputs_raises_for_missing_optional(self, isolated_project_root):
        paths = _base_paths(isolated_project_root)
        _write_json(paths['plant_list'], [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}])
        _write_json(paths['taxonomy'], [])
        _write_json(paths['images'], [])
        # Intentionally skip care file.
        _write_json(paths['safety'], [])
        _write_json(paths['geography'], [])
        _write_json(paths['floramind'], [])
        _write_json(paths['aliases'], [])

        with pytest.raises(FileNotFoundError):
            run(
                plant_list_input=str(paths['plant_list']),
                taxonomy_input=str(paths['taxonomy']),
                images_input=str(paths['images']),
                care_input=str(paths['care']),
                safety_input=str(paths['safety']),
                geography_input=str(paths['geography']),
                floramind_input=str(paths['floramind']),
                aliases_input=str(paths['aliases']),
                output_final=str(paths['output_final']),
                output_aliases=str(paths['output_aliases']),
                output_validation=str(paths['output_validation']),
                strict_inputs=True,
            )
