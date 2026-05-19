"""Tests for geography/enrich_geography.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'geography'))

import utils.io as io_utils
from enrich_geography import (  # noqa: E402
    COMPONENT_NAME,
    GeographyEnricher,
    build_batch_prompt,
    map_country_counts_to_regions,
    normalize_climates,
    parse_json_list_from_text,
    run,
    threshold_region_signal,
)


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('enrich_geography._PROJECT_ROOT', str(tmp_path))

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'care', exist_ok=True)
    os.makedirs(tmp_path / 'geography', exist_ok=True)
    return tmp_path


def _write_inputs(tmp_path, plants, taxonomy, care):
    plant_list_path = tmp_path / 'plant_list' / 'input.json'
    taxonomy_path = tmp_path / 'taxonomy' / 'input.json'
    care_path = tmp_path / 'care' / 'input.json'
    output_path = tmp_path / 'geography' / 'geography.json'

    io_utils.save_json(str(plant_list_path), plants)
    io_utils.save_json(str(taxonomy_path), taxonomy)
    io_utils.save_json(str(care_path), care)
    return plant_list_path, taxonomy_path, care_path, output_path


class TestHelpers:
    def test_country_mapping(self):
        counts = {'IN': 90, 'GB': 60, 'US': 40, 'ZZ': 500}
        region_counts = map_country_counts_to_regions(counts)
        assert region_counts['south_asia'] == 90
        assert region_counts['europe'] == 60
        assert region_counts['north_america'] == 40
        assert 'ZZ' not in region_counts

    def test_threshold_signal(self):
        region_counts = {'south_asia': 30, 'europe': 51, 'north_america': 50}
        assert threshold_region_signal(region_counts, threshold=50) == ['europe']

    def test_prompt_has_null_preference_and_climates(self):
        prompt = build_batch_prompt(
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'common_name': 'Swiss Cheese Plant',
                    'region': 'global',
                    'native_distribution': ['MEX'],
                    'gbif_signal': {'north_america': 800},
                    'gbif_positive_regions': ['north_america'],
                    'absolute_temp_min_c': 12.0,
                }
            ]
        )
        assert 'If uncertain, prefer null/empty arrays over guesses' in prompt
        assert '["tropical","arid","temperate","cold"]' in prompt
        assert 'subtropical' in prompt
        assert 'mediterranean' in prompt
        assert 'continental' in prompt

    def test_parse_json_from_fenced_text(self):
        text = """```json
        [{"plant_id":"plant_001","availability_regions":["Global"]}]
        ```"""
        parsed = parse_json_list_from_text(text)
        assert isinstance(parsed, list)
        assert parsed[0]['plant_id'] == 'plant_001'

    def test_normalize_climates_rejects_invalid(self, monkeypatch):
        logged = []
        monkeypatch.setattr('enrich_geography.log_error', lambda *args: logged.append(args))
        climates = normalize_climates(['tropical', 'subtropical', 'cold'], plant_id='plant_001')
        assert climates == ['tropical', 'cold']
        assert logged

    def test_anthropic_init_failure_falls_back(self, monkeypatch):
        class FakeAnthropicModule:
            class Anthropic:  # noqa: D401
                def __init__(self, api_key):
                    raise TypeError('Client.__init__() got an unexpected keyword argument proxies')

        monkeypatch.setenv('ANTHROPIC_API_KEY', 'dummy')
        monkeypatch.setitem(sys.modules, 'anthropic', FakeAnthropicModule)
        logged = []
        monkeypatch.setattr('enrich_geography.log_error', lambda *args: logged.append(args))

        client = GeographyEnricher()._build_anthropic_client()
        assert client is None
        assert logged


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'geography', 'enrich_geography.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--care-input' in result.stdout

    def test_run_writes_output(self, isolated_project_root, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant', 'region': 'global'},
            {'plant_id': 'plant_002', 'scientific_name': 'Lavandula angustifolia', 'common_name': 'English Lavender', 'region': 'europe'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': ['MEX']},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Lavandula angustifolia', 'native_distribution': ['FRA']},
        ]
        care = [
            {'plant_id': 'plant_001', 'absolute_temp_min_c': 10},
            {'plant_id': 'plant_002', 'absolute_temp_min_c': -5},
        ]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr(
            'enrich_geography.fetch_gbif_country_counts',
            lambda scientific_name, facet_limit=250, headers=None: {'IN': 120, 'GB': 80, 'US': 30},
        )

        def fake_claude_batch(_client, _model, batch_contexts, max_tokens=1400):
            rows = []
            for ctx in batch_contexts:
                rows.append(
                    {
                        'plant_id': ctx['plant_id'],
                        'scientific_name': ctx['scientific_name'],
                        'availability_regions': ['Global'],
                        'outdoor_suitable_climates': ['tropical', 'temperate'],
                        'invasive_in_regions': [],
                    }
                )
            return rows

        monkeypatch.setattr('enrich_geography.call_claude_batch', fake_claude_batch)

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(output) == 2
        saved = io_utils.load_json(str(output_path))
        assert len(saved) == 2
        assert saved[0]['plant_id'] == 'plant_001'
        assert saved[0]['outdoor_suitable_climates'] == ['tropical', 'temperate']

    def test_verify_only_writes_nothing(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 12}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'availability_regions': [],
                    'outdoor_suitable_climates': ['tropical'],
                    'invasive_in_regions': [],
                }
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            verify_only=True,
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert not output_path.exists()
        assert not (isolated_project_root / COMPONENT_NAME / 'checkpoint.json').exists()

    def test_checkpoint_skip(self, isolated_project_root, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'scientific_name': 'Lavandula angustifolia'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Lavandula angustifolia', 'native_distribution': []},
        ]
        care = [
            {'plant_id': 'plant_001', 'absolute_temp_min_c': 10},
            {'plant_id': 'plant_002', 'absolute_temp_min_c': -5},
        ]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )
        io_utils.save_json(str(isolated_project_root / 'geography' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(output_path),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'availability_regions': ['South America'],
                    'outdoor_suitable_climates': ['tropical'],
                    'invasive_in_regions': [],
                    'gbif_occurrence_signal': {},
                    '_source': 'claude_sonnet',
                }
            ],
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_002',
                    'scientific_name': 'Lavandula angustifolia',
                    'availability_regions': ['Europe'],
                    'outdoor_suitable_climates': ['temperate'],
                    'invasive_in_regions': [],
                }
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(output) == 2
        output_by_id = {row['plant_id']: row for row in output}
        assert output_by_id['plant_001']['availability_regions'] == ['South America']
        assert output_by_id['plant_002']['availability_regions'] == ['Europe']

    def test_batch_size_five(self, isolated_project_root, monkeypatch):
        plants = [
            {'plant_id': f'plant_{i:03d}', 'scientific_name': f'Plantus {i}'}
            for i in range(1, 7)
        ]
        taxonomy = [
            {'plant_id': f'plant_{i:03d}', 'accepted_scientific_name': f'Plantus {i}', 'native_distribution': []}
            for i in range(1, 7)
        ]
        care = [{'plant_id': f'plant_{i:03d}', 'absolute_temp_min_c': None} for i in range(1, 7)]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})

        batch_sizes = []

        def fake_claude_batch(_client, _model, batch_contexts, max_tokens=1400):
            batch_sizes.append(len(batch_contexts))
            return [
                {
                    'plant_id': ctx['plant_id'],
                    'scientific_name': ctx['scientific_name'],
                    'availability_regions': [],
                    'outdoor_suitable_climates': ['temperate'],
                    'invasive_in_regions': [],
                }
                for ctx in batch_contexts
            ]

        monkeypatch.setattr('enrich_geography.call_claude_batch', fake_claude_batch)

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            batch_size=5,
            request_delay_seconds=0,
        )
        assert batch_sizes == [5, 1]

    def test_plant_id_filter(self, isolated_project_root, monkeypatch):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'scientific_name': 'Lavandula angustifolia'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Lavandula angustifolia', 'native_distribution': []},
        ]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 10}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_002',
                    'scientific_name': 'Lavandula angustifolia',
                    'availability_regions': ['Europe'],
                    'outdoor_suitable_climates': ['temperate'],
                    'invasive_in_regions': [],
                }
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            plant_id='plant_002',
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert output[0]['plant_id'] == 'plant_002'

    def test_invalid_existing_output_is_handled(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 12}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )
        output_path.write_text('')

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'availability_regions': ['Global'],
                    'outdoor_suitable_climates': ['tropical'],
                    'invasive_in_regions': [],
                }
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(output) == 1
        saved = io_utils.load_json(str(output_path))
        assert saved[0]['plant_id'] == 'plant_001'

    def test_claude_failure_uses_fallback(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 12}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {'IN': 120})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError('bad json')),
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert output[0]['availability_regions'] == []
        assert output[0]['outdoor_suitable_climates'] == []
        assert output[0]['gbif_occurrence_signal'] == {'south_asia': 120}
        assert output[0]['_source'] == 'gbif_only'

    def test_no_anthropic_key_falls_back_to_gbif_only(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 12}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: None)
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {'GB': 88})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError('Claude should not be called')),
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert output[0]['_source'] == 'gbif_only'
        assert output[0]['availability_regions'] == []
        assert output[0]['outdoor_suitable_climates'] == []
        assert output[0]['gbif_occurrence_signal'] == {'europe': 88}

    def test_gbif_uses_accepted_name(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Legacyus plantus'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Acceptedus plantus', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': None}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        observed = []

        def fake_gbif(scientific_name, facet_limit=250, headers=None):
            observed.append(scientific_name)
            return {}

        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', fake_gbif)
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Acceptedus plantus',
                    'availability_regions': [],
                    'outdoor_suitable_climates': ['temperate'],
                    'invasive_in_regions': [],
                }
            ],
        )

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert observed == ['Acceptedus plantus']

    def test_context_includes_native_distribution_and_temp(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant', 'region': 'global'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': ['MEX', 'GTM']}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 8.5}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {'GB': 77})

        captured = []

        def fake_claude_batch(_client, _model, batch_contexts, max_tokens=1400):
            captured.extend(batch_contexts)
            return [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'availability_regions': ['Global'],
                    'outdoor_suitable_climates': ['tropical'],
                    'invasive_in_regions': [],
                }
            ]

        monkeypatch.setattr('enrich_geography.call_claude_batch', fake_claude_batch)

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert len(captured) == 1
        assert captured[0]['native_distribution'] == ['MEX', 'GTM']
        assert captured[0]['absolute_temp_min_c'] == 8.5
        assert captured[0]['gbif_signal']['europe'] == 77

    def test_invalid_climate_from_claude_is_filtered(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'native_distribution': []}]
        care = [{'plant_id': 'plant_001', 'absolute_temp_min_c': 12}]
        plant_list_path, taxonomy_path, care_path, output_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        monkeypatch.setattr('enrich_geography.GeographyEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_geography.fetch_gbif_country_counts', lambda *args, **kwargs: {})
        monkeypatch.setattr(
            'enrich_geography.call_claude_batch',
            lambda *_args, **_kwargs: [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'availability_regions': ['Global'],
                    'outdoor_suitable_climates': ['subtropical', 'tropical', 'cold'],
                    'invasive_in_regions': [],
                }
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            request_delay_seconds=0,
        )
        assert output[0]['outdoor_suitable_climates'] == ['tropical', 'cold']
