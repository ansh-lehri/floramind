"""Tests for taxonomy/fetch_powo.py."""

from __future__ import annotations

import os
import subprocess
import sys
from unittest.mock import call

import pytest
import responses
from responses import matchers

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'taxonomy'))

import utils.io as io_utils
from utils import RateLimitError
from fetch_powo import (  # noqa: E402
    COMPONENT_NAME,
    POWO_SEARCH_URL,
    POWO_HEADERS,
    POWO_TAXON_URL,
    REQUEST_DELAY_SECONDS,
    apply_name_updates,
    build_name_change_record,
    build_not_found_record,
    build_search_params,
    build_taxonomy_record,
    extract_native_distribution,
    extract_synonyms,
    fetch_taxon,
    process_plant,
    resolve_search_match,
    run,
    search_powo,
)


class MockResponse:
    """Simple response object for get_with_retry stubs."""

    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


def make_plant(plant_id: str, scientific_name: str, **overrides) -> dict:
    base = {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'common_name': scientific_name,
        'category': 'indoor',
        'region': 'global',
        'powo_verified': False,
    }
    base.update(overrides)
    return base


def make_plant_list() -> list[dict]:
    return [
        make_plant('plant_001', 'Monstera deliciosa', common_name='Swiss Cheese Plant'),
        make_plant('plant_002', 'Sansevieria trifasciata', common_name='Snake Plant'),
        make_plant('plant_003', 'Epipremnum aureum', common_name='Golden Pothos'),
        make_plant('plant_004', 'Spathiphyllum wallisii', common_name='Peace Lily'),
        make_plant('plant_005', 'Chlorophytum comosum', common_name='Spider Plant'),
        make_plant('plant_006', 'Murraya koenigii', common_name='Curry Leaf Tree', region='south_asia'),
        make_plant('plant_007', 'Anigozanthos flavidus', common_name='Kangaroo Paw', region='australia'),
        make_plant('plant_008', 'Lavandula angustifolia', common_name='English Lavender', region='europe'),
        make_plant('plant_009', 'Helianthus annuus', common_name='Sunflower', region='north_america'),
        make_plant('plant_010', 'Zantedeschia aethiopica', common_name='Calla Lily'),
    ]


def mock_search_response(*results) -> dict:
    return {'results': list(results)}


def mock_taxon_response(
    name: str,
    fq_id: str,
    family: str = 'Araceae',
    genus: str = 'Monstera',
    natives: list[dict] | None = None,
    synonyms: list[dict] | None = None,
) -> dict:
    return {
        'name': name,
        'fqId': fq_id,
        'family': family,
        'genus': genus,
        'distribution': {'natives': natives or [{'tdwgCode': 'MEX'}]},
        'synonyms': synonyms or [{'name': f'{name} synonym'}],
    }


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('fetch_powo._PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(
        'fetch_powo.DEFAULT_INPUT_PATH',
        os.path.join(str(tmp_path), 'plant_list', 'plant_list.json'),
    )
    monkeypatch.setattr(
        'fetch_powo.TAXONOMY_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'taxonomy.json'),
    )
    monkeypatch.setattr(
        'fetch_powo.NAME_CHANGES_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'name_changes.json'),
    )
    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    return tmp_path


class TestHelpers:
    def test_build_search_params(self):
        assert build_search_params('Monstera deliciosa') == {
            'q': 'Monstera deliciosa',
            'f': 'accepted,species',
            'perPage': '25',
            'cursor': '*',
        }

    def test_powo_search_accepted_result(self):
        result = resolve_search_match([
            {'fqId': 'fq:1', 'name': 'Monstera deliciosa', 'accepted': True},
            {'fqId': 'fq:2', 'name': 'Monstera dubia', 'accepted': False},
        ])
        assert result['accepted_fq_id'] == 'fq:1'
        assert result['matched_via_synonym'] is False

    def test_powo_search_synonym_followed(self):
        result = resolve_search_match([
            {
                'fqId': 'fq:syn',
                'name': 'Sansevieria trifasciata',
                'accepted': False,
                'synonymOf': {'fqId': 'fq:accepted'},
            }
        ])
        assert result['accepted_fq_id'] == 'fq:accepted'
        assert result['matched_via_synonym'] is True

    def test_powo_search_no_results(self):
        assert resolve_search_match([]) is None

    def test_search_powo_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse(mock_search_response({
                'fqId': 'fq:1',
                'name': 'Monstera deliciosa',
                'accepted': True,
            }))

        monkeypatch.setattr('fetch_powo.get_with_retry', fake_get)
        result = search_powo('Monstera deliciosa')
        assert result['accepted_fq_id'] == 'fq:1'
        assert captured['url'] == POWO_SEARCH_URL
        assert captured['headers'] == POWO_HEADERS

    def test_fetch_taxon_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse(mock_taxon_response('Monstera deliciosa', 'fq:1'))

        monkeypatch.setattr('fetch_powo.get_with_retry', fake_get)
        taxon = fetch_taxon('fq:1')
        assert taxon['fqId'] == 'fq:1'
        assert captured['headers'] == POWO_HEADERS
        assert captured['params'] == {'fields': 'distribution'}

    def test_powo_full_taxon_fields(self):
        taxon = mock_taxon_response(
            name='Monstera deliciosa',
            fq_id='fq:1',
            natives=[{'tdwgCode': 'MEX'}, {'tdwgCode': 'GTM'}],
            synonyms=[{'name': 'Philodendron pertusum'}],
        )
        assert extract_native_distribution(taxon) == ['MEX', 'GTM']
        assert extract_synonyms(taxon) == ['Philodendron pertusum']

    def test_name_change_logged_correctly(self):
        record = build_name_change_record(
            'plant_002',
            'Sansevieria trifasciata',
            'Dracaena trifasciata',
        )
        assert record['plant_id'] == 'plant_002'
        assert record['our_name'] == 'Sansevieria trifasciata'
        assert record['powo_accepted'] == 'Dracaena trifasciata'
        assert record['timestamp'].endswith('Z')

    def test_not_found_record_shape(self):
        plant = make_plant('plant_999', 'Missing species')
        record = build_not_found_record(plant)
        assert record['_powo_found'] is False
        assert record['accepted_scientific_name'] is None
        assert record['native_distribution'] == []

    def test_build_taxonomy_record_same_name(self):
        plant = make_plant('plant_001', 'Monstera deliciosa')
        taxon = mock_taxon_response('Monstera deliciosa', 'fq:1')
        record = build_taxonomy_record(plant, taxon, 'Monstera deliciosa')
        assert record['_powo_found'] is True
        assert record['_name_changed'] is False
        assert record['powo_id'] == 'fq:1'


class TestProcessing:
    def test_name_change_detected(self, monkeypatch):
        plant = make_plant('plant_002', 'Sansevieria trifasciata')
        taxonomy_records = {}
        name_change_records = {}

        monkeypatch.setattr(
            'fetch_powo.get_with_retry',
            lambda url, params=None, headers=None: (
                MockResponse(
                    mock_search_response({
                        'fqId': 'fq:syn',
                        'name': 'Sansevieria trifasciata',
                        'accepted': False,
                        'synonymOf': {'fqId': 'fq:accepted'},
                    })
                )
                if url == POWO_SEARCH_URL
                else MockResponse(
                    mock_taxon_response(
                        'Dracaena trifasciata',
                        'fq:accepted',
                        family='Asparagaceae',
                        genus='Dracaena',
                        synonyms=[{'name': 'Sansevieria trifasciata'}],
                    )
                )
            ),
        )

        resolved = process_plant(plant, taxonomy_records, name_change_records)
        assert resolved is True
        assert taxonomy_records['plant_002']['_name_changed'] is True
        assert name_change_records['plant_002']['powo_accepted'] == 'Dracaena trifasciata'

    def test_no_name_change_when_same(self, monkeypatch):
        plant = make_plant('plant_001', 'Monstera deliciosa')
        taxonomy_records = {}
        name_change_records = {}

        monkeypatch.setattr(
            'fetch_powo.get_with_retry',
            lambda url, params=None, headers=None: (
                MockResponse(mock_search_response({
                    'fqId': 'fq:1',
                    'name': 'Monstera deliciosa',
                    'accepted': True,
                }))
                if url == POWO_SEARCH_URL
                else MockResponse(mock_taxon_response('Monstera deliciosa', 'fq:1'))
            ),
        )

        resolved = process_plant(plant, taxonomy_records, name_change_records)
        assert resolved is True
        assert taxonomy_records['plant_001']['_name_changed'] is False
        assert name_change_records == {}

    def test_not_found_logged(self, monkeypatch):
        plant = make_plant('plant_999', 'Missing species')
        taxonomy_records = {}
        name_change_records = {}
        logged = []

        monkeypatch.setattr('fetch_powo.get_with_retry', lambda url, params=None, headers=None: MockResponse(mock_search_response()))
        monkeypatch.setattr('fetch_powo.log_error', lambda component, plant_id, error: logged.append((component, plant_id, error)))

        resolved = process_plant(plant, taxonomy_records, name_change_records)
        assert resolved is False
        assert taxonomy_records['plant_999']['_powo_found'] is False
        assert logged[0][0] == COMPONENT_NAME

    def test_powo_verified_set_true(self):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_999', 'Missing species'),
        ]
        taxonomy_records = {
            'plant_001': build_taxonomy_record(
                plants[0],
                mock_taxon_response('Monstera deliciosa', 'fq:1'),
                'Monstera deliciosa',
            ),
            'plant_999': build_not_found_record(plants[1]),
        }
        updated = apply_name_updates(plants, taxonomy_records)
        assert updated[0]['powo_verified'] is True
        assert updated[1]['powo_verified'] is False

    def test_rate_limit_propagated(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)
        monkeypatch.setattr('fetch_powo.get_with_retry', lambda url, params=None, headers=None: (_ for _ in ()).throw(RateLimitError(45)))

        with pytest.raises(RateLimitError):
            run(input_path=str(input_path))


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'taxonomy', 'fetch_powo.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--input' in result.stdout

    def test_checkpoint_skip(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)
        io_utils.save_json(str(isolated_project_root / 'taxonomy' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(isolated_project_root / 'taxonomy' / 'taxonomy.json'),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'accepted_scientific_name': 'Monstera deliciosa',
                    'family': 'Araceae',
                    'genus': 'Monstera',
                    'powo_id': 'urn:lsid:ipni.org:names:87478-1',
                    'native_distribution': [],
                    'synonyms': [],
                    '_powo_found': True,
                    '_name_changed': False,
                }
            ],
        )

        processed = []
        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: processed.append(plant['plant_id']) or True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        assert processed == ['plant_002']

    def test_mark_completed_after_each(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        completed = []
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: completed.append((plant_id, component)))
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        assert completed == [
            ('plant_001', COMPONENT_NAME),
            ('plant_002', COMPONENT_NAME),
        ]

    def test_1sec_sleep(self, isolated_project_root, monkeypatch, mocker):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
            make_plant('plant_003', 'Spathiphyllum wallisii'),
        ]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        sleep_mock = mocker.patch('fetch_powo.time.sleep')

        run(input_path=str(input_path))
        assert sleep_mock.mock_calls == [call(REQUEST_DELAY_SECONDS), call(REQUEST_DELAY_SECONDS)]

    def test_verify_only_no_writes(self, isolated_project_root, monkeypatch, mocker):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        mark_mock = mocker.patch('fetch_powo.mark_completed')

        run(input_path=str(input_path), verify_only=True)
        assert not os.path.exists(isolated_project_root / 'taxonomy' / 'taxonomy.json')
        assert not os.path.exists(isolated_project_root / 'taxonomy' / 'name_changes.json')
        assert not os.path.exists(isolated_project_root / 'taxonomy' / 'checkpoint.json')
        mark_mock.assert_not_called()

    def test_plant_list_update_atomic(self, isolated_project_root, monkeypatch, mocker):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        save_mock = mocker.patch('fetch_powo.save_json', wraps=io_utils.save_json)
        run(input_path=str(input_path))
        input_writes = [call_args.args[0] for call_args in save_mock.call_args_list if call_args.args[0] == str(input_path)]
        assert input_writes == [str(input_path)]

    def test_plant_list_not_updated_mid_loop(self, isolated_project_root, monkeypatch, mocker):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        save_mock = mocker.patch('fetch_powo.save_json', wraps=io_utils.save_json)
        run(input_path=str(input_path))
        save_paths = [call_args.args[0] for call_args in save_mock.call_args_list]
        assert save_paths[-1] == str(input_path)

    def test_input_path_configurable(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        custom_input = isolated_project_root / 'plant_list' / 'alt_plant_list.json'
        io_utils.save_json(str(custom_input), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(custom_input))
        saved = io_utils.load_json(str(custom_input))
        assert saved[0]['plant_id'] == 'plant_001'

    def test_status_output_during_run(self, isolated_project_root, monkeypatch, capsys):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr('fetch_powo.process_plant', lambda plant, taxonomy_records, name_change_records: True)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        captured = capsys.readouterr()
        assert 'Starting POWO RUN' in captured.out
        assert 'Processing plant_001 - Monstera deliciosa' in captured.out
        assert 'Writing taxonomy output' in captured.out
        assert 'POWO run complete' in captured.out


class TestIntegration:
    @responses.activate
    @pytest.mark.integration
    def test_integration_monstera(self, isolated_project_root, monkeypatch):
        plant = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plant)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        responses.add(
            responses.GET,
            POWO_SEARCH_URL,
            json=mock_search_response({
                'fqId': 'urn:powo:monstera',
                'name': 'Monstera deliciosa',
                'accepted': True,
            }),
            match=[matchers.query_param_matcher({
                'q': 'Monstera deliciosa',
                'f': 'accepted,species',
                'perPage': '25',
                'cursor': '*',
            })],
        )
        responses.add(
            responses.GET,
            f'{POWO_TAXON_URL}/urn%3Apowo%3Amonstera',
            json=mock_taxon_response(
                'Monstera deliciosa',
                'urn:powo:monstera',
                family='Araceae',
                genus='Monstera',
            ),
            match=[matchers.query_param_matcher({'fields': 'distribution'})],
        )

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert output[0]['family'] == 'Araceae'
        assert output[0]['genus'] == 'Monstera'

    @responses.activate
    @pytest.mark.integration
    def test_integration_snake_plant_reclassified(self, isolated_project_root, monkeypatch):
        plant = [make_plant('plant_002', 'Sansevieria trifasciata')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plant)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        responses.add(
            responses.GET,
            POWO_SEARCH_URL,
            json=mock_search_response({
                'fqId': 'urn:powo:sansevieria',
                'name': 'Sansevieria trifasciata',
                'accepted': False,
                'synonymOf': {
                    'fqId': 'urn:powo:dracaena',
                    'name': 'Dracaena trifasciata',
                    'accepted': True,
                },
            }),
            match=[matchers.query_param_matcher({
                'q': 'Sansevieria trifasciata',
                'f': 'accepted,species',
                'perPage': '25',
                'cursor': '*',
            })],
        )
        responses.add(
            responses.GET,
            f'{POWO_TAXON_URL}/urn%3Apowo%3Adracaena',
            json=mock_taxon_response(
                'Dracaena trifasciata',
                'urn:powo:dracaena',
                family='Asparagaceae',
                genus='Dracaena',
                synonyms=[{'name': 'Sansevieria trifasciata'}],
            ),
            match=[matchers.query_param_matcher({'fields': 'distribution'})],
        )

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        changes = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'name_changes.json'))
        updated_plant_list = io_utils.load_json(str(input_path))

        assert output[0]['accepted_scientific_name'] == 'Dracaena trifasciata'
        assert output[0]['_name_changed'] is True
        assert changes[0]['powo_accepted'] == 'Dracaena trifasciata'
        assert updated_plant_list[0]['scientific_name'] == 'Dracaena trifasciata'

    @responses.activate
    @pytest.mark.integration
    def test_integration_pothos(self, isolated_project_root, monkeypatch):
        plant = [make_plant('plant_003', 'Epipremnum aureum')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plant)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        responses.add(
            responses.GET,
            POWO_SEARCH_URL,
            json=mock_search_response({
                'fqId': 'urn:powo:pothos',
                'name': 'Epipremnum aureum',
                'accepted': True,
            }),
            match=[matchers.query_param_matcher({
                'q': 'Epipremnum aureum',
                'f': 'accepted,species',
                'perPage': '25',
                'cursor': '*',
            })],
        )
        responses.add(
            responses.GET,
            f'{POWO_TAXON_URL}/urn%3Apowo%3Apothos',
            json=mock_taxon_response(
                'Epipremnum aureum',
                'urn:powo:pothos',
                natives=[{'tdwgCode': 'THA'}, {'tdwgCode': 'VNM'}],
                synonyms=[{'name': 'Pothos aureus'}],
            ),
            match=[matchers.query_param_matcher({'fields': 'distribution'})],
        )

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert output[0]['native_distribution'] == ['THA', 'VNM']
        assert output[0]['synonyms'] == ['Pothos aureus']

    @responses.activate
    @pytest.mark.integration
    def test_integration_10_plants(self, isolated_project_root, monkeypatch):
        plants = make_plant_list()
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        for plant in plants:
            fq_id = f"urn:powo:{plant['plant_id']}"
            responses.add(
                responses.GET,
                POWO_SEARCH_URL,
                json=mock_search_response({
                    'fqId': fq_id,
                    'name': plant['scientific_name'],
                    'accepted': True,
                }),
                match=[matchers.query_param_matcher({
                    'q': plant['scientific_name'],
                    'f': 'accepted,species',
                    'perPage': '25',
                    'cursor': '*',
                })],
            )
            responses.add(
                responses.GET,
                f"{POWO_TAXON_URL}/{fq_id.replace(':', '%3A')}",
                json=mock_taxon_response(
                    plant['scientific_name'],
                    fq_id,
                    family='TestFamily',
                    genus=plant['scientific_name'].split()[0],
                    synonyms=[{'name': f"{plant['scientific_name']} alias"}],
                ),
                match=[matchers.query_param_matcher({'fields': 'distribution'})],
            )

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert len(output) == 10
        assert all(record['_powo_found'] for record in output)

    @responses.activate
    @pytest.mark.integration
    def test_integration_synonyms_nonempty(self, isolated_project_root, monkeypatch):
        plant = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plant)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        responses.add(
            responses.GET,
            POWO_SEARCH_URL,
            json=mock_search_response({
                'fqId': 'urn:powo:monstera',
                'name': 'Monstera deliciosa',
                'accepted': True,
            }),
            match=[matchers.query_param_matcher({
                'q': 'Monstera deliciosa',
                'f': 'accepted,species',
                'perPage': '25',
                'cursor': '*',
            })],
        )
        responses.add(
            responses.GET,
            f'{POWO_TAXON_URL}/urn%3Apowo%3Amonstera',
            json=mock_taxon_response(
                'Monstera deliciosa',
                'urn:powo:monstera',
                synonyms=[{'name': 'Philodendron pertusum'}],
            ),
            match=[matchers.query_param_matcher({'fields': 'distribution'})],
        )

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert output[0]['synonyms'] == ['Philodendron pertusum']


class TestSystem:
    @pytest.mark.system
    def test_system_all_plants_have_entry(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa'),
            make_plant('plant_002', 'Epipremnum aureum'),
        ]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr(
            'fetch_powo.process_plant',
            lambda plant, taxonomy_records, name_change_records: taxonomy_records.setdefault(
                plant['plant_id'],
                {
                    'plant_id': plant['plant_id'],
                    'scientific_name': plant['scientific_name'],
                    'accepted_scientific_name': plant['scientific_name'],
                    'family': 'TestFamily',
                    'genus': plant['scientific_name'].split()[0],
                    'powo_id': f"urn:{plant['plant_id']}",
                    'native_distribution': ['MEX'],
                    'synonyms': [],
                    '_powo_found': True,
                    '_name_changed': False,
                },
            ) or True,
        )
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert {record['plant_id'] for record in output} == {'plant_001', 'plant_002'}

    @pytest.mark.system
    def test_system_no_null_accepted_names_for_found(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr(
            'fetch_powo.process_plant',
            lambda plant, taxonomy_records, name_change_records: taxonomy_records.setdefault(
                plant['plant_id'],
                {
                    'plant_id': plant['plant_id'],
                    'scientific_name': plant['scientific_name'],
                    'accepted_scientific_name': plant['scientific_name'],
                    'family': 'TestFamily',
                    'genus': 'Monstera',
                    'powo_id': 'urn:test',
                    'native_distribution': ['MEX'],
                    'synonyms': [],
                    '_powo_found': True,
                    '_name_changed': False,
                },
            ) or True,
        )
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        assert output[0]['accepted_scientific_name'] is not None

    @pytest.mark.system
    def test_system_name_changes_reflected(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_002', 'Sansevieria trifasciata')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        def fake_process(plant, taxonomy_records, name_change_records):
            taxonomy_records[plant['plant_id']] = {
                'plant_id': plant['plant_id'],
                'scientific_name': plant['scientific_name'],
                'accepted_scientific_name': 'Dracaena trifasciata',
                'family': 'Asparagaceae',
                'genus': 'Dracaena',
                'powo_id': 'urn:test',
                'native_distribution': ['KEN'],
                'synonyms': ['Sansevieria trifasciata'],
                '_powo_found': True,
                '_name_changed': True,
            }
            name_change_records[plant['plant_id']] = {
                'plant_id': plant['plant_id'],
                'our_name': 'Sansevieria trifasciata',
                'powo_accepted': 'Dracaena trifasciata',
                'timestamp': '2026-03-26T00:00:00Z',
            }
            return True

        monkeypatch.setattr('fetch_powo.process_plant', fake_process)
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        updated = io_utils.load_json(str(input_path))
        assert updated[0]['scientific_name'] == 'Dracaena trifasciata'
        assert updated[0]['powo_verified'] is True

    @pytest.mark.system
    def test_system_output_loadable_by_downstream(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa')]
        input_path = isolated_project_root / 'plant_list' / 'custom.json'
        io_utils.save_json(str(input_path), plants)

        monkeypatch.setattr(
            'fetch_powo.process_plant',
            lambda plant, taxonomy_records, name_change_records: taxonomy_records.setdefault(
                plant['plant_id'],
                {
                    'plant_id': plant['plant_id'],
                    'scientific_name': plant['scientific_name'],
                    'accepted_scientific_name': plant['scientific_name'],
                    'family': 'Araceae',
                    'genus': 'Monstera',
                    'powo_id': 'urn:test',
                    'native_distribution': ['MEX'],
                    'synonyms': ['Philodendron pertusum'],
                    '_powo_found': True,
                    '_name_changed': False,
                },
            ) or True,
        )
        monkeypatch.setattr('fetch_powo.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_powo.time.sleep', lambda seconds: None)

        run(input_path=str(input_path))
        output = io_utils.load_json(str(isolated_project_root / 'taxonomy' / 'taxonomy.json'))
        record = output[0]
        required_fields = {
            'plant_id',
            'scientific_name',
            'accepted_scientific_name',
            'family',
            'genus',
            'powo_id',
            'native_distribution',
            'synonyms',
            '_powo_found',
            '_name_changed',
        }
        assert required_fields.issubset(record.keys())
