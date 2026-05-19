"""Tests for floramind/enrich_floramind.py."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'floramind'))

import utils.io as io_utils
from enrich_floramind import (  # noqa: E402
    COMPONENT_NAME,
    PASS_6B_FIELDS_EFFECTIVE,
    REQUIRED_NULL_PREFERENCE_LINE,
    parse_json_list_from_text,
    run,
)


def _write_prompts(prompts_dir: str) -> None:
    os.makedirs(prompts_dir, exist_ok=True)
    with open(os.path.join(prompts_dir, 'pass_6a_template.txt'), 'w', encoding='utf-8') as file:
        file.write(
            '\n'.join(
                [
                    'Return JSON array only.',
                    REQUIRED_NULL_PREFERENCE_LINE,
                    'Plants to classify:',
                    '{plants_json}',
                ]
            )
        )
    with open(os.path.join(prompts_dir, 'pass_6b_common_template.txt'), 'w', encoding='utf-8') as file:
        file.write(
            '\n'.join(
                [
                    REQUIRED_NULL_PREFERENCE_LINE,
                    'Never output these fields: preferred_ph_min, preferred_ph_max, comfort_temp_min_c, comfort_temp_max_c, absolute_temp_min_c, direct_sun_hours_max.',
                    'Plants to enrich:',
                    '{plants_json}',
                ]
            )
        )
    with open(os.path.join(prompts_dir, 'pass_6b_regional_template.txt'), 'w', encoding='utf-8') as file:
        file.write(
            '\n'.join(
                [
                    REQUIRED_NULL_PREFERENCE_LINE,
                    'Never output these fields: preferred_ph_min, preferred_ph_max, comfort_temp_min_c, comfort_temp_max_c, absolute_temp_min_c, direct_sun_hours_max.',
                    'Plant:',
                    '{plant_json}',
                    'target_fields:',
                    '{target_fields_json}',
                ]
            )
        )
    with open(os.path.join(prompts_dir, 'pass_6c_template.txt'), 'w', encoding='utf-8') as file:
        file.write('Review these plant records for obvious inconsistencies.\nPlants:\n{plants_json}')


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('enrich_floramind._PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_PLANT_LIST_PATH',
        os.path.join(str(tmp_path), 'plant_list', 'plant_list.json'),
    )
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_TAXONOMY_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'taxonomy.json'),
    )
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_CARE_PATH',
        os.path.join(str(tmp_path), 'care', 'care_data.json'),
    )
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_OUTPUT_PATH',
        os.path.join(str(tmp_path), 'floramind', 'floramind_fields.json'),
    )
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_VALIDATION_OUTPUT_PATH',
        os.path.join(str(tmp_path), 'floramind', 'validation_report.json'),
    )
    monkeypatch.setattr(
        'enrich_floramind.DEFAULT_PROMPTS_DIR',
        os.path.join(str(tmp_path), 'floramind', 'prompts'),
    )

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'care', exist_ok=True)
    os.makedirs(tmp_path / 'floramind' / 'prompts', exist_ok=True)
    _write_prompts(str(tmp_path / 'floramind' / 'prompts'))
    return tmp_path


def _write_inputs(tmp_path, plants, taxonomy, care):
    plant_list_path = tmp_path / 'plant_list' / 'input.json'
    taxonomy_path = tmp_path / 'taxonomy' / 'input.json'
    care_path = tmp_path / 'care' / 'input.json'
    output_path = tmp_path / 'floramind' / 'floramind_fields.json'
    validation_path = tmp_path / 'floramind' / 'validation_report.json'
    prompts_dir = tmp_path / 'floramind' / 'prompts'

    io_utils.save_json(str(plant_list_path), plants)
    io_utils.save_json(str(taxonomy_path), taxonomy)
    io_utils.save_json(str(care_path), care)
    return plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir


def _make_plant(plant_id: str, scientific_name: str, region: str = 'global') -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'common_name': scientific_name,
        'region': region,
        'category': 'indoor',
    }


def _sample_6a_row(plant_id: str, scientific_name: str) -> dict[str, Any]:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'style_tags': ['minimalist', 'boho'],
        'silhouette_tags': ['upright'],
        'suitable_placements': ['floor', 'corner'],
        'mess_score_hint': 'Low',
        'fragility_score_hint': 'Medium',
        'stability_score_hint': 'Dynamic',
        'air_purifying_score': 'Medium',
        'color_tags': ['dark_green'],
        'texture_tags': ['glossy'],
        'leaf_size': 'Large',
        'flowering_behavior': 'Non-Blooming',
        'flowering_season': 'N/A',
        'fragrance_level': 'None',
        'fragrance_time': 'N/A',
        'description': 'A beautiful indoor plant. It thrives in bright indirect light.',
        'price_tier': 'Affordable',
        'typical_price_min': 150.0,
        'typical_price_max': 500.0,
        'common_in_nurseries': 1,
        'plant_type': 'vine',
        'life_cycle': 'perennial',
        'growth_habit': 'trailing',
        'hanging_required': 1,
        'climbing_support_required': 0,
        'min_clearance_width_cm': 45.0,
        'recommended_pot_diameter_cm_min': 15.0,
        'recommended_pot_diameter_cm_max': 25.0,
        'wind_tolerance': 'Low',
        'rain_tolerance': 'Low',
        'foot_traffic_tolerance': 'Medium',
        'potting_mix_notes': 'Use a loose, draining mix.',
        'light_notes': 'Avoid harsh afternoon sun.',
    }


def _sample_6b_value(field: str):
    mapping = {
        'water_need': 'Low',
        'light_min': 'Low Light',
        'light_max': 'High',
        'humidity_pref': 'Medium',
        'dry_air_tolerance': 'Medium',
        'waterlogging_tolerance': 'Low',
        'drought_tolerance': 'Medium',
        'heat_tolerance': 'Medium',
        'growth_rate': 'Medium',
        'fertilizer_frequency': 'monthly',
        'beginner_friendly': 1,
        'care_difficulty': 'Low',
        'soil_texture': 'loamy',
        'soil_drainage': 'good',
        'salt_tolerance': 'Low',
        'toxicity_to_kids': 'Yes',
        'irritant_sap': 0,
        'thorns_spines': 0,
        'choking_hazard': 0,
        'allergen_risk': 'Low',
        'pest_attraction_risk': 'Low',
        'is_edible': 0,
        'edible_parts': [],
    }
    return mapping.get(field)


def _extract_unique_plant_ids(prompt: str) -> list[str]:
    seen = set()
    ordered = []
    for plant_id in re.findall(r'"plant_id"\s*:\s*"([^"]+)"', prompt):
        if plant_id not in seen:
            seen.add(plant_id)
            ordered.append(plant_id)
    return ordered


def _fake_claude_factory(calls: list[tuple[str, str]], toxicity_value='Yes'):
    def _fake_call(_client, model, prompt, max_tokens=0):  # noqa: ARG001
        calls.append((model, prompt))
        ids = _extract_unique_plant_ids(prompt)

        if 'Review these plant records' in prompt:
            return [{'plant_id': pid, 'issues': ['check placement'] if pid.endswith('2') else []} for pid in ids]

        if 'fields_to_fill' in prompt or 'target_fields' in prompt:
            rows = []
            for pid in ids:
                row = {'plant_id': pid}
                for field in PASS_6B_FIELDS_EFFECTIVE:
                    if field == 'toxicity_to_kids':
                        row[field] = toxicity_value
                    else:
                        row[field] = _sample_6b_value(field)
                rows.append(row)
            return rows

        rows = []
        for pid in ids:
            rows.append(_sample_6a_row(pid, f'Plant {pid}'))
        return rows

    return _fake_call


class TestHelpers:
    def test_parse_json_list_from_fenced_text(self):
        text = """```json
        [{"plant_id":"plant_001","style_tags":["minimalist"]}]
        ```"""
        parsed = parse_json_list_from_text(text)
        assert isinstance(parsed, list)
        assert parsed[0]['plant_id'] == 'plant_001'


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'floramind', 'enrich_floramind.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--prompts-dir' in result.stdout

    def test_missing_plant_id_raises_clear_error(self, isolated_project_root):
        plants = [{'scientific_name': 'Monstera deliciosa', 'common_name': 'Swiss Cheese Plant', 'region': 'global'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        with pytest.raises(ValueError, match='missing required \"plant_id\"'):
            run(
                plant_list_input=str(plant_list_path),
                taxonomy_input=str(taxonomy_path),
                care_input=str(care_path),
                output_path=str(output_path),
                validation_output_path=str(validation_path),
                prompts_dir=str(prompts_dir),
                request_delay_seconds=0,
            )

    def test_verify_only_writes_nothing(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
            care,
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_floramind.call_claude_json_array', _fake_claude_factory(calls))

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            verify_only=True,
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert output_path.exists() is False
        assert validation_path.exists() is False
        assert not (isolated_project_root / COMPONENT_NAME / 'checkpoint.json').exists()
        assert calls

    def test_global_uses_haiku_and_regional_uses_sonnet(self, isolated_project_root, monkeypatch):
        plants = [
            _make_plant('plant_001', 'Monstera deliciosa', region='global'),
            _make_plant('plant_002', 'Murraya koenigii', region='south_asia'),
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Murraya koenigii'},
        ]
        care = [
            {'plant_id': 'plant_001', '_sources': {}},
            {'plant_id': 'plant_002', '_sources': {}},
        ]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_floramind.call_claude_json_array', _fake_claude_factory(calls))

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        models = [model for model, _prompt in calls]
        assert 'claude-haiku-4-5' in models
        assert 'claude-sonnet-4-5' in models

    def test_pass6b_does_not_overwrite_existing_api_field(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', 'water_need': 'High', '_sources': {'water_need': 'trefle'}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_floramind.call_claude_json_array', _fake_claude_factory(calls))

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        assert output[0]['water_need'] == 'High'
        assert output[0]['_sources']['water_need'] == 'trefle'

    def test_toxicity_to_kids_defaults_yes(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr(
            'enrich_floramind.call_claude_json_array',
            _fake_claude_factory(calls, toxicity_value=None),
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        assert output[0]['toxicity_to_kids'] == 'Yes'
        assert output[0]['_sources']['toxicity_to_kids'] == 'rule_default'

    def test_validation_report_flags_toxicity_no(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr(
            'enrich_floramind.call_claude_json_array',
            _fake_claude_factory(calls, toxicity_value='No'),
        )

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        report = io_utils.load_json(str(validation_path))
        assert any(
            row.get('plant_id') == 'plant_001'
            and row.get('flag_type') == 'toxicity_to_kids_manual_review'
            for row in report
        )

    def test_checkpoint_skip(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa'), _make_plant('plant_002', 'Epipremnum aureum')]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Epipremnum aureum'},
        ]
        care = [{'plant_id': 'plant_001', '_sources': {}}, {'plant_id': 'plant_002', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )
        io_utils.save_json(str(isolated_project_root / 'floramind' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(output_path),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    '_sources': {},
                    '_6c_issues': [],
                    '_pass_6a_model': None,
                }
            ],
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_floramind.call_claude_json_array', _fake_claude_factory(calls))

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        plant_001 = [row for row in output if row['plant_id'] == 'plant_001'][0]
        plant_002 = [row for row in output if row['plant_id'] == 'plant_002'][0]
        assert plant_001.get('_pass_6a_model') is None
        assert plant_002.get('_pass_6a_model') == 'claude-haiku-4-5'

    def test_missing_key_fallback_still_outputs(self, isolated_project_root, monkeypatch):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: None)

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            request_delay_seconds=0,
        )
        assert len(output) == 1
        assert output[0]['toxicity_to_kids'] == 'Yes'
        assert output_path.exists()

    def test_pass_6a_batches_of_10(self, isolated_project_root, monkeypatch):
        plants = [_make_plant(f'plant_{i:03d}', f'Plant {i}') for i in range(1, 12)]
        taxonomy = [
            {'plant_id': f'plant_{i:03d}', 'accepted_scientific_name': f'Plant {i}'}
            for i in range(1, 12)
        ]
        care = []
        for i in range(1, 12):
            row = {'plant_id': f'plant_{i:03d}', '_sources': {}}
            for field in PASS_6B_FIELDS_EFFECTIVE:
                row[field] = _sample_6b_value(field)
            care.append(row)

        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        calls = []
        monkeypatch.setattr('enrich_floramind.FloraMindEnricher._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('enrich_floramind.call_claude_json_array', _fake_claude_factory(calls))

        run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            care_input=str(care_path),
            output_path=str(output_path),
            validation_output_path=str(validation_path),
            prompts_dir=str(prompts_dir),
            batch_size_6a=10,
            request_delay_seconds=0,
        )

        pass_6a_calls = [prompt for _model, prompt in calls if 'Plants to classify:' in prompt]
        assert len(pass_6a_calls) == 2

    def test_prompt_contract_missing_null_pref_raises(self, isolated_project_root):
        plants = [_make_plant('plant_001', 'Monstera deliciosa')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        care = [{'plant_id': 'plant_001', '_sources': {}}]
        plant_list_path, taxonomy_path, care_path, output_path, validation_path, prompts_dir = _write_inputs(
            isolated_project_root, plants, taxonomy, care
        )

        # Break 6a prompt contract.
        with open(os.path.join(prompts_dir, 'pass_6a_template.txt'), 'w', encoding='utf-8') as file:
            file.write('Plants to classify:\n{plants_json}')

        with pytest.raises(ValueError):
            run(
                plant_list_input=str(plant_list_path),
                taxonomy_input=str(taxonomy_path),
                care_input=str(care_path),
                output_path=str(output_path),
                validation_output_path=str(validation_path),
                prompts_dir=str(prompts_dir),
                verify_only=True,
                request_delay_seconds=0,
            )
