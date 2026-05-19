"""Tests for care/fetch_care.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'care'))

import utils.io as io_utils
from utils import RateLimitError
from fetch_care import (  # noqa: E402
    COMPONENT_NAME,
    DEFAULT_HEADERS,
    PERENUAL_SEARCH_URL,
    TREFLE_SEARCH_URL,
    build_taxonomy_lookup,
    map_perenual_fields,
    map_trefle_fields,
    process_plant,
    run,
    select_search_name,
    should_call_perenual,
    trefle_fetch_species_detail,
)


class MockResponse:
    """Simple response object for get_with_retry stubs."""

    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


def make_plant(plant_id: str, scientific_name: str, common_name: str = '') -> dict:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'common_name': common_name or scientific_name,
        'category': 'indoor',
        'region': 'global',
        'powo_verified': True,
    }


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('fetch_care._PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(
        'fetch_care.DEFAULT_PLANT_LIST_PATH',
        os.path.join(str(tmp_path), 'plant_list', 'plant_list.json'),
    )
    monkeypatch.setattr(
        'fetch_care.DEFAULT_TAXONOMY_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'taxonomy.json'),
    )
    monkeypatch.setattr(
        'fetch_care.DEFAULT_OUTPUT_PATH',
        os.path.join(str(tmp_path), 'care', 'care_data.json'),
    )

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'care', exist_ok=True)
    return tmp_path


class TestHelpers:
    def test_build_taxonomy_lookup_and_select_search_name(self):
        taxonomy_lookup = build_taxonomy_lookup([
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Dracaena trifasciata'},
        ])
        plant = make_plant('plant_001', 'Sansevieria trifasciata')
        assert select_search_name(plant, taxonomy_lookup) == 'Dracaena trifasciata'

    def test_should_call_perenual_threshold(self):
        record = {
            'water_need': None,
            'care_difficulty': None,
            'light_min': 'Low Light',
            'light_max': 'High',
            'growth_rate': 'Medium',
        }
        assert should_call_perenual(record) is True

    def test_map_trefle_fields(self):
        detail = {
            'main_species': {
                'growth': {
                    'light': 7,
                    'minimum_temperature': {'deg_c': 10},
                    'ph_minimum': 5.5,
                    'ph_maximum': 6.8,
                    'soil_texture': 'sandy loam',
                    'soil_humidity': 8,
                    'drought_tolerant': True,
                    'growth_rate': 'Fast',
                }
            },
            'edible': True,
            'edible_part': ['fruit', ' aril ', 'fruit'],
        }
        mapped, sources, found = map_trefle_fields(detail)
        assert found is True
        assert mapped['light_min'] == 'Medium Light'
        assert mapped['light_max'] == 'High'
        assert mapped['absolute_temp_min_c'] == 10.0
        assert mapped['preferred_ph_min'] == 5.5
        assert mapped['preferred_ph_max'] == 6.8
        assert mapped['soil_texture'] == 'sandy'
        assert mapped['humidity_pref'] == 'High'
        assert mapped['drought_tolerance'] == 'High'
        assert mapped['is_edible'] == 1
        assert mapped['edible_parts'] == ['fruit', 'aril']
        assert sources['growth_rate'] == 'trefle'
        assert sources['is_edible'] == 'trefle'
        assert sources['edible_parts'] == 'trefle'

    def test_map_trefle_fields_maps_edible_without_growth(self):
        detail = {
            'main_species': {
                'vegetable': True,
                'edible_parts': ['leaf', ' stem ', 'leaf'],
            }
        }
        mapped, sources, found = map_trefle_fields(detail)
        assert found is True
        assert mapped['is_edible'] == 1
        assert mapped['edible_parts'] == ['leaf', 'stem']
        assert sources['is_edible'] == 'trefle'
        assert sources['edible_parts'] == 'trefle'

    def test_map_perenual_fields(self):
        detail = {
            'watering': 'Frequent',
            'care_level': 'Moderate',
            'sunlight': ['Part Shade', 'Full Sun'],
            'growth_rate': 'High',
            'cycle': 'Perennial',
        }
        mapped, sources, context = map_perenual_fields(detail)
        assert mapped['water_need'] == 'High'
        assert mapped['care_difficulty'] == 'Medium'
        assert mapped['light_min'] == 'Medium Light'
        assert mapped['light_max'] == 'Direct Sunlight'
        assert mapped['growth_rate'] == 'High'
        assert sources['water_need'] == 'perenual'
        assert context['_perenual_cycle'] == 'Perennial'

    def test_trefle_search_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse({'data': [{'id': 5, 'scientific_name': 'Monstera deliciosa'}]})

        monkeypatch.setattr('fetch_care.get_with_retry', fake_get)
        from fetch_care import trefle_search

        result = trefle_search('Monstera deliciosa', 'token-123')
        assert result['id'] == 5
        assert captured['url'] == TREFLE_SEARCH_URL
        assert captured['params']['q'] == 'Monstera deliciosa'
        assert captured['headers'] == DEFAULT_HEADERS

    def test_perenual_search_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse({'data': [{'id': 8, 'scientific_name': ['Monstera deliciosa']}]})

        monkeypatch.setattr('fetch_care.get_with_retry', fake_get)
        from fetch_care import perenual_search

        result = perenual_search('Monstera deliciosa', 'key-123')
        assert result['id'] == 8
        assert captured['url'] == PERENUAL_SEARCH_URL
        assert captured['params']['q'] == 'Monstera deliciosa'
        assert captured['headers'] == DEFAULT_HEADERS

    def test_trefle_species_detail_uses_requested_species_id(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse({'data': {'id': 123}})

        monkeypatch.setattr('fetch_care.get_with_retry', fake_get)

        result = trefle_fetch_species_detail(98765, 'token-123')
        assert result == {'id': 123}
        assert captured['url'].endswith('/species/98765')
        assert captured['params'] == {'token': 'token-123'}
        assert captured['headers'] == DEFAULT_HEADERS


class TestProcessing:
    def test_process_plant_trefle_only_success(self, monkeypatch):
        plant = make_plant('plant_001', 'Monstera deliciosa')
        taxonomy_lookup = {'plant_001': {'accepted_scientific_name': 'Monstera deliciosa'}}
        records = {}

        monkeypatch.setattr('fetch_care.trefle_search', lambda name, token: {'id': 11})
        monkeypatch.setattr(
            'fetch_care.trefle_fetch_detail',
            lambda plant_id, token: {
                'main_species': {
                    'growth': {
                        'light': 5,
                        'growth_rate': 'Moderate',
                    }
                }
            },
        )

        found, perenual_attempted = process_plant(
            plant=plant,
            taxonomy_lookup=taxonomy_lookup,
            records_by_plant_id=records,
            trefle_token='trefle-token',
            perenual_key=None,
            skip_perenual=False,
        )

        assert found is True
        assert perenual_attempted is False
        assert records['plant_001']['_trefle_found'] is True
        assert records['plant_001']['growth_rate'] == 'Medium'

    def test_process_plant_perenual_fills_missing_and_no_overwrite(self, monkeypatch):
        plant = make_plant('plant_002', 'Monstera deliciosa')
        taxonomy_lookup = {'plant_002': {'accepted_scientific_name': 'Monstera deliciosa'}}
        records = {}

        monkeypatch.setattr('fetch_care.trefle_search', lambda name, token: {'id': 11})
        monkeypatch.setattr(
            'fetch_care.trefle_fetch_detail',
            lambda plant_id, token: {
                'main_species': {
                    'growth': {
                        'light': 7,
                        'growth_rate': 'Slow',
                    }
                }
            },
        )
        monkeypatch.setattr('fetch_care.perenual_search', lambda name, key: {'id': 100})
        monkeypatch.setattr(
            'fetch_care.perenual_fetch_detail',
            lambda species_id, key: {
                'watering': 'Average',
                'care_level': 'Easy',
                'sunlight': ['Full Sun'],
                'growth_rate': 'High',
                'cycle': 'Perennial',
            },
        )

        found, perenual_attempted = process_plant(
            plant=plant,
            taxonomy_lookup=taxonomy_lookup,
            records_by_plant_id=records,
            trefle_token='trefle-token',
            perenual_key='perenual-key',
            skip_perenual=False,
        )

        assert found is True
        assert perenual_attempted is True
        assert records['plant_002']['_perenual_found'] is True
        assert records['plant_002']['water_need'] == 'Medium'
        assert records['plant_002']['care_difficulty'] == 'Low'
        assert records['plant_002']['growth_rate'] == 'Low'
        assert records['plant_002']['_sources']['growth_rate'] == 'trefle'

    def test_process_plant_trefle_species_fallback(self, monkeypatch):
        plant = make_plant('plant_003', 'Monstera deliciosa')
        taxonomy_lookup = {'plant_003': {'accepted_scientific_name': 'Monstera deliciosa'}}
        records = {}

        monkeypatch.setattr(
            'fetch_care.trefle_search',
            lambda name, token: {'id': 11, 'main_species_id': 99},
        )
        monkeypatch.setattr('fetch_care.trefle_fetch_detail', lambda plant_id, token: {'id': plant_id})
        monkeypatch.setattr(
            'fetch_care.trefle_fetch_species_detail',
            lambda species_id, token: {'growth': {'light': 6, 'growth_rate': 'Moderate'}},
        )

        found, perenual_attempted = process_plant(
            plant=plant,
            taxonomy_lookup=taxonomy_lookup,
            records_by_plant_id=records,
            trefle_token='trefle-token',
            perenual_key=None,
            skip_perenual=False,
        )

        assert found is True
        assert perenual_attempted is False
        assert records['plant_003']['light_max'] == 'Medium Light'
        assert records['plant_003']['growth_rate'] == 'Medium'

    def test_process_plant_rate_limit_preserves_partial_record(self, monkeypatch):
        plant = make_plant('plant_004', 'Monstera deliciosa')
        taxonomy_lookup = {'plant_004': {'accepted_scientific_name': 'Monstera deliciosa'}}
        records = {}

        monkeypatch.setattr('fetch_care.trefle_search', lambda name, token: {'id': 11})
        monkeypatch.setattr(
            'fetch_care.trefle_fetch_detail',
            lambda plant_id, token: {
                'main_species': {
                    'growth': {
                        'light': 7,
                        'growth_rate': 'Moderate',
                    }
                }
            },
        )
        monkeypatch.setattr(
            'fetch_care.perenual_search',
            lambda name, key: (_ for _ in ()).throw(RateLimitError()),
        )

        with pytest.raises(RateLimitError):
            process_plant(
                plant=plant,
                taxonomy_lookup=taxonomy_lookup,
                records_by_plant_id=records,
                trefle_token='trefle-token',
                perenual_key='perenual-key',
                skip_perenual=False,
            )

        assert records['plant_004']['_trefle_found'] is True
        assert records['plant_004']['_perenual_found'] is False
        assert records['plant_004']['light_max'] == 'High'


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'care', 'fetch_care.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--taxonomy-input' in result.stdout

    def test_checkpoint_skip(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Epipremnum aureum'},
        ]

        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        output_path = isolated_project_root / 'care' / 'care_data.json'
        checkpoint_path = isolated_project_root / 'care' / 'checkpoint.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(checkpoint_path), ['plant_001'])
        io_utils.save_json(
            str(output_path),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    '_trefle_found': True,
                    '_perenual_found': False,
                    '_sources': {},
                }
            ],
        )

        processed = []
        monkeypatch.setattr(
            'fetch_care.process_plant',
            lambda plant, taxonomy_lookup, records_by_plant_id, trefle_token, perenual_key, skip_perenual=False: processed.append(plant['plant_id']) or (True, False),
        )
        monkeypatch.setattr('fetch_care.mark_completed', lambda plant_id, component_name: None)
        monkeypatch.setattr('fetch_care.time.sleep', lambda seconds: None)

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            trefle_token='x',
            perenual_key='y',
        )
        assert processed == ['plant_002']

    def test_verify_only_writes_nothing(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]

        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        output_path = isolated_project_root / 'care' / 'care_data.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        def fake_process(plant, taxonomy_lookup, records_by_plant_id, trefle_token, perenual_key, skip_perenual=False):
            records_by_plant_id[plant['plant_id']] = {
                'plant_id': plant['plant_id'],
                'scientific_name': plant['scientific_name'],
                '_trefle_found': True,
                '_perenual_found': False,
            }
            return (True, False)

        monkeypatch.setattr('fetch_care.process_plant', fake_process)

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            verify_only=True,
            trefle_token='x',
        )
        assert not output_path.exists()
        assert not (isolated_project_root / COMPONENT_NAME / 'checkpoint.json').exists()

    def test_rate_limit_exits_cleanly(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]

        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        output_path = isolated_project_root / 'care' / 'care_data.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        def fake_process(
            plant,
            taxonomy_lookup,
            records_by_plant_id,
            trefle_token,
            perenual_key,
            skip_perenual=False,
        ):
            records_by_plant_id[plant['plant_id']] = {
                'plant_id': plant['plant_id'],
                'scientific_name': plant['scientific_name'],
                '_trefle_found': True,
                '_perenual_found': False,
                '_sources': {},
            }
            raise RateLimitError()

        monkeypatch.setattr('fetch_care.process_plant', fake_process)

        writes = []
        original_save = io_utils.save_json

        def capture_save(path, data, indent=2):
            writes.append(path)
            return original_save(path, data, indent=indent)

        monkeypatch.setattr('fetch_care.save_json', capture_save)

        with pytest.raises(SystemExit) as exc:
            run(
                plant_list_input=str(plant_list_path),
                taxonomy_input=str(taxonomy_path),
                output_path=str(output_path),
                trefle_token='x',
                perenual_key='y',
                exit_on_rate_limit=True,
            )

        assert exc.value.code == 0
        assert str(output_path) in writes
        saved = io_utils.load_json(str(output_path))
        assert len(saved) == 1
        assert saved[0]['plant_id'] == 'plant_001'

    def test_rate_limit_continues_with_trefle_only_by_default(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Epipremnum aureum'},
        ]

        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        output_path = isolated_project_root / 'care' / 'care_data.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        calls: list[tuple[str, bool]] = []

        def fake_process(
            plant,
            taxonomy_lookup,
            records_by_plant_id,
            trefle_token,
            perenual_key,
            skip_perenual=False,
        ):
            plant_id = plant['plant_id']
            calls.append((plant_id, bool(skip_perenual)))
            records_by_plant_id[plant_id] = {
                'plant_id': plant_id,
                'scientific_name': plant['scientific_name'],
                '_trefle_found': True,
                '_perenual_found': False,
                '_sources': {},
            }
            if plant_id == 'plant_001':
                raise RateLimitError()
            return (True, False)

        monkeypatch.setattr('fetch_care.process_plant', fake_process)
        monkeypatch.setattr('fetch_care.time.sleep', lambda seconds: None)

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            trefle_token='x',
            perenual_key='y',
            exit_on_rate_limit=False,
        )

        assert [plant_id for plant_id, _ in calls] == ['plant_001', 'plant_002']
        assert calls[0][1] is False
        assert calls[1][1] is True
        assert len(output) == 2
        by_plant = {row['plant_id']: row for row in output}
        assert by_plant['plant_001']['_trefle_found'] is True
        assert by_plant['plant_002']['_trefle_found'] is True
