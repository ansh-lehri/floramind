"""Tests for aliases/build_aliases.py."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'aliases'))

import utils.io as io_utils
from build_aliases import (  # noqa: E402
    COMPONENT_NAME,
    _map_locale,
    _normalize_language,
    parse_json_list_from_text,
    run,
)


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('build_aliases._PROJECT_ROOT', str(tmp_path))

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'aliases' / 'prompts', exist_ok=True)
    return tmp_path


def _write_inputs(tmp_path, plants, taxonomy):
    plant_list_path = tmp_path / 'plant_list' / 'input.json'
    taxonomy_path = tmp_path / 'taxonomy' / 'input.json'
    output_path = tmp_path / 'aliases' / 'aliases.json'
    prompt_path = tmp_path / 'aliases' / 'prompts' / 'cultivar_trade_template.txt'

    io_utils.save_json(str(plant_list_path), plants)
    io_utils.save_json(str(taxonomy_path), taxonomy)
    with open(prompt_path, 'w', encoding='utf-8') as file:
        file.write(
            (
                'Plant {scientific_name} ({common_name}) in {region}.\n'
                'Return [] when unsure.\n'
                'A null is correct and expected. A guessed value is a critical error.\n'
            )
        )
    return plant_list_path, taxonomy_path, output_path, prompt_path


class TestHelpers:
    def test_parse_json_list_from_text_fenced(self):
        text = """```json
        [{"alias":"Thai Constellation","locale":"en-general","alias_type":"cultivar"}]
        ```"""
        rows = parse_json_list_from_text(text)
        assert rows[0]['alias'] == 'Thai Constellation'

    def test_language_and_locale_mapping(self):
        assert _normalize_language('eng') == 'en'
        assert _normalize_language('fra') == 'fr'
        assert _map_locale('en', 'IN') == 'en-IN'
        assert _map_locale('en', 'GB') == 'en-GB'
        assert _map_locale('en', None) == 'en-general'
        assert _map_locale('fr', 'FR') == 'fr-FR'


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'aliases', 'build_aliases.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--taxonomy-input' in result.stdout
        assert '--anthropic-api-key' in result.stdout

    def test_run_merges_taxonomy_gbif_and_claude(self, isolated_project_root, monkeypatch):
        plants = [
            {
                'plant_id': 'plant_001',
                'scientific_name': 'Monstera deliciosa',
                'common_name': 'Swiss Cheese Plant',
                'region': 'south_asia',
            }
        ]
        taxonomy = [
            {
                'plant_id': 'plant_001',
                'accepted_scientific_name': 'Monstera deliciosa',
                'synonyms': ['Monstera borsigiana', 'Swiss Cheese Plant'],
            }
        ]
        plant_list_path, taxonomy_path, output_path, prompt_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
        )

        monkeypatch.setattr('build_aliases.AliasBuilder._build_anthropic_client', lambda self: object())
        monkeypatch.setattr('build_aliases.resolve_gbif_usage_key', lambda scientific_name: 47244)
        monkeypatch.setattr(
            'build_aliases.fetch_gbif_vernacular_names',
            lambda usage_key, page_limit=200: [
                {'vernacularName': 'Money Plant, Swiss Cheese Plant', 'language': 'eng', 'country': 'IN'},
                {'vernacularName': 'Windowleaf', 'language': 'en', 'country': 'GB'},
                {'vernacularName': 'Plante gruyere', 'language': 'fra', 'country': 'FR'},
                {'vernacularName': 'Ignored Name', 'language': 'jpn', 'country': 'JP'},
            ],
        )
        monkeypatch.setattr(
            'build_aliases.call_claude_aliases',
            lambda client, model, prompt, max_tokens=700: [
                {'alias': 'Thai Constellation', 'locale': 'en-general', 'alias_type': 'cultivar'},
                {'alias': 'Swiss Cheese Plant', 'locale': 'en-general', 'alias_type': 'trade_name'},
                {'alias': 'Monstera deliciosa', 'locale': 'en-general', 'alias_type': 'trade_name'},
                {'alias': 'Windowleaf', 'locale': 'en-GB', 'alias_type': 'trade_name'},
                {'alias': 'ignored-locale', 'locale': 'fr-FR', 'alias_type': 'trade_name'},
            ],
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            prompt_template_path=str(prompt_path),
            request_delay_seconds=0,
        )
        assert len(output) == 1
        record = output[0]
        assert record['plant_id'] == 'plant_001'
        aliases = record['aliases']

        alias_keys = {(row['alias'], row['locale'], row['alias_type']) for row in aliases}
        assert ('Monstera borsigiana', 'scientific', 'old_scientific') in alias_keys
        assert ('Money Plant', 'en-IN', 'regional_common') in alias_keys
        assert ('Windowleaf', 'en-GB', 'regional_common') in alias_keys
        assert ('Plante gruyere', 'fr-FR', 'regional_common') in alias_keys
        assert ('Thai Constellation', 'en-general', 'cultivar') in alias_keys
        assert ('Windowleaf', 'en-GB', 'trade_name') in alias_keys
        assert all(row['alias'].casefold() != 'swiss cheese plant' for row in aliases)
        assert all(row['alias'].casefold() != 'monstera deliciosa' for row in aliases)

        saved = io_utils.load_json(str(output_path))
        assert saved == output
        checkpoint_path = isolated_project_root / COMPONENT_NAME / 'checkpoint.json'
        checkpoint = io_utils.load_json(str(checkpoint_path))
        assert checkpoint == ['plant_001']

    def test_verify_only_writes_no_files(self, isolated_project_root):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []}]
        plant_list_path, taxonomy_path, output_path, prompt_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
        )

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            prompt_template_path=str(prompt_path),
            verify_only=True,
            skip_gbif=True,
            skip_claude=True,
            request_delay_seconds=0,
        )

        assert len(output) == 1
        assert not output_path.exists()
        assert not (isolated_project_root / COMPONENT_NAME / 'checkpoint.json').exists()

    def test_checkpoint_skip_creates_stub_for_skipped_plant(self, isolated_project_root):
        plants = [
            {'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'scientific_name': 'Lavandula angustifolia'},
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []},
            {
                'plant_id': 'plant_002',
                'accepted_scientific_name': 'Lavandula angustifolia',
                'synonyms': ['Lavandula officinalis'],
            },
        ]
        plant_list_path, taxonomy_path, output_path, prompt_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
        )
        checkpoint_path = isolated_project_root / COMPONENT_NAME / 'checkpoint.json'
        io_utils.save_json(str(checkpoint_path), ['plant_001'])

        output = run(
            plant_list_input=str(plant_list_path),
            taxonomy_input=str(taxonomy_path),
            output_path=str(output_path),
            prompt_template_path=str(prompt_path),
            skip_gbif=True,
            skip_claude=True,
            request_delay_seconds=0,
        )

        by_id = {row['plant_id']: row for row in output}
        assert by_id['plant_001']['aliases'] == []
        assert by_id['plant_002']['aliases'] == [
            {
                'alias': 'Lavandula officinalis',
                'locale': 'scientific',
                'alias_type': 'old_scientific',
            }
        ]
        checkpoint = io_utils.load_json(str(checkpoint_path))
        assert checkpoint == ['plant_001', 'plant_002']

    def test_prompt_contract_is_enforced_when_claude_is_enabled(self, isolated_project_root, monkeypatch):
        plants = [{'plant_id': 'plant_001', 'scientific_name': 'Monstera deliciosa'}]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa', 'synonyms': []}]
        plant_list_path, taxonomy_path, output_path, prompt_path = _write_inputs(
            isolated_project_root,
            plants,
            taxonomy,
        )
        with open(prompt_path, 'w', encoding='utf-8') as file:
            file.write('missing required null preference line')

        monkeypatch.setattr('build_aliases.AliasBuilder._build_anthropic_client', lambda self: object())

        with pytest.raises(ValueError):
            run(
                plant_list_input=str(plant_list_path),
                taxonomy_input=str(taxonomy_path),
                output_path=str(output_path),
                prompt_template_path=str(prompt_path),
                request_delay_seconds=0,
            )
