"""Tests for plant_list/curate_plant_list.py."""

from __future__ import annotations

import os
import sys

import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'plant_list'))

from utils import io as _io
from curate_plant_list import (  # noqa: E402
    ALLOWED_CATEGORIES,
    ALLOWED_REGIONS,
    DISTRIBUTION_TARGETS,
    EXPECTED_TOTAL,
    ValidationError,
    assign_ids,
    check_distribution,
    check_duplicates,
    curate,
    validate_entry,
)


def make_plant(**overrides) -> dict:
    """Return a valid plant record with sensible defaults."""
    base = {
        'scientific_name': 'Monstera deliciosa',
        'common_name': 'Swiss Cheese Plant',
        'category': 'indoor',
        'region': 'global',
    }
    base.update(overrides)
    return base


def make_plant_list(n: int = EXPECTED_TOTAL) -> list[dict]:
    """Return a valid 200-plant list with the target region split."""
    plants: list[dict] = []
    regional_keys = [region for region in DISTRIBUTION_TARGETS if region != 'global']

    for index in range(DISTRIBUTION_TARGETS['global']):
        plants.append(
            make_plant(
                scientific_name=f'Globalis species{index}',
                common_name=f'Global Plant {index}',
                region='global',
            )
        )

    for region in regional_keys:
        for index in range(DISTRIBUTION_TARGETS[region]):
            plants.append(
                make_plant(
                    scientific_name=f'{region} species{index}',
                    common_name=f'{region} plant {index}',
                    region=region,
                )
            )

    assert len(plants) == n, f"Helper generated {len(plants)}, expected {n}"
    return plants


@pytest.fixture
def project_root(tmp_path, monkeypatch):
    """Point output writes at a temp project root."""
    monkeypatch.setattr(_io, '_PROJECT_ROOT', str(tmp_path))
    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    return tmp_path


class TestRequiredFields:
    def test_required_fields_missing_scientific(self):
        entry = make_plant()
        del entry['scientific_name']
        with pytest.raises(ValidationError, match='scientific_name'):
            validate_entry(entry, 0)

    def test_required_fields_missing_common(self):
        entry = make_plant()
        del entry['common_name']
        with pytest.raises(ValidationError, match='common_name'):
            validate_entry(entry, 0)

    def test_required_fields_missing_category(self):
        entry = make_plant()
        del entry['category']
        with pytest.raises(ValidationError, match='category'):
            validate_entry(entry, 0)

    def test_required_fields_missing_region(self):
        entry = make_plant()
        del entry['region']
        with pytest.raises(ValidationError, match='region'):
            validate_entry(entry, 0)

    def test_invalid_category(self):
        entry = make_plant(category='tree')
        with pytest.raises(ValidationError, match='invalid category'):
            validate_entry(entry, 0)
        assert 'tree' not in ALLOWED_CATEGORIES

    def test_invalid_region(self):
        entry = make_plant(region='middle_east')
        with pytest.raises(ValidationError, match='invalid region'):
            validate_entry(entry, 0)
        assert 'middle_east' not in ALLOWED_REGIONS


class TestDuplicates:
    def test_duplicate_scientific_names(self):
        plants = [
            make_plant(plant_id='plant_042', scientific_name='Ficus lyrata'),
            make_plant(plant_id='plant_107', scientific_name='Ficus lyrata'),
        ]
        with pytest.raises(ValidationError, match='Ficus lyrata'):
            check_duplicates(plants)


class TestAssignIds:
    def test_assign_ids_none_present(self):
        plants = make_plant_list()
        result = assign_ids(plants)
        ids = [plant['plant_id'] for plant in result]
        expected = [f'plant_{index:03d}' for index in range(1, EXPECTED_TOTAL + 1)]
        assert ids == expected

    def test_assign_ids_some_present(self):
        plants = [
            make_plant(plant_id='plant_003', scientific_name='Species A'),
            make_plant(scientific_name='Species B'),
            make_plant(scientific_name='Species C'),
        ]
        result = assign_ids(plants)
        assert result[0]['plant_id'] == 'plant_003'
        assert result[1]['plant_id'] == 'plant_001'
        assert result[2]['plant_id'] == 'plant_002'

    def test_ids_zero_padded(self):
        plants = [make_plant(scientific_name=f'Sp {index}') for index in range(5)]
        result = assign_ids(plants)
        assert result[0]['plant_id'] == 'plant_001'
        assert result[4]['plant_id'] == 'plant_005'


class TestPowoVerified:
    def test_powo_verified_set_false(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        for plant in output:
            assert plant['powo_verified'] is False


class TestDistribution:
    def test_distribution_correct_no_warning(self, capsys):
        plants = make_plant_list()
        result = check_distribution(plants)
        assert result is True
        captured = capsys.readouterr()
        assert 'WARNING' not in captured.out

    def test_distribution_wrong_warns(self, capsys):
        plants = make_plant_list()
        for plant in plants:
            if plant['region'] == 'south_asia':
                plant['region'] = 'global'
                break
        result = check_distribution(plants)
        assert result is False
        captured = capsys.readouterr()
        assert 'WARNING' in captured.out

    def test_strict_mode_distribution_fatal(self):
        plants = make_plant_list()
        for plant in plants:
            if plant['region'] == 'south_asia':
                plant['region'] = 'global'
                break
        with pytest.raises(SystemExit):
            check_distribution(plants, strict=True)


class TestTotalCount:
    def test_200_total_enforced(self, project_root):
        plants = make_plant_list()
        plants.append(make_plant(scientific_name='Extra plant'))
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        with pytest.raises(ValidationError, match='Expected exactly 200.*got 201'):
            curate(str(input_path))


class TestOutput:
    def test_output_written(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))
        assert (project_root / 'plant_list' / 'plant_list.json').exists()

    def test_summary_printed(self, project_root, capsys):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))
        captured = capsys.readouterr()
        assert 'Validating 200 plants' in captured.out
        assert 'PASSED' in captured.out
        assert 'global=120' in captured.out


class TestIntegration:
    @pytest.mark.integration
    def test_integration_roundtrip(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)

        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        assert len(output) == EXPECTED_TOTAL

        for plant in output:
            assert 'plant_id' in plant
            assert 'scientific_name' in plant
            assert 'common_name' in plant
            assert 'category' in plant
            assert 'region' in plant
            assert 'powo_verified' in plant
            assert plant['powo_verified'] is False

    @pytest.mark.integration
    def test_integration_strict_fails_on_warning(self, project_root):
        plants = make_plant_list()
        for plant in plants:
            if plant['region'] == 'global':
                plant['region'] = 'south_asia'
                break
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        with pytest.raises(SystemExit):
            curate(str(input_path), strict=True)


class TestSystem:
    @pytest.mark.system
    def test_system_ids_unique(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        ids = [plant['plant_id'] for plant in output]
        assert len(ids) == len(set(ids))

    @pytest.mark.system
    def test_system_downstream_compatible(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        required_fields = {
            'plant_id',
            'scientific_name',
            'common_name',
            'category',
            'region',
            'powo_verified',
        }
        for plant in output:
            assert required_fields.issubset(plant.keys())


class TestAdditional:
    def test_no_regional_as_global(self):
        plants = make_plant_list()
        regional_plants = [plant for plant in plants if plant['region'] != 'global']
        for plant in regional_plants:
            assert plant['region'] != 'global'

    def test_ids_sequential(self, project_root):
        plants = make_plant_list()
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        ids = sorted(plant['plant_id'] for plant in output)
        expected = [f'plant_{index:03d}' for index in range(1, EXPECTED_TOTAL + 1)]
        assert ids == expected

    def test_extra_fields_preserved(self, project_root):
        plants = make_plant_list()
        plants[0]['custom_field'] = 'should_survive'
        plants[0]['notes'] = 'test note'
        input_path = project_root / 'raw.json'
        _io.save_json(str(input_path), plants)
        curate(str(input_path))

        output = _io.load_json(str(project_root / 'plant_list' / 'plant_list.json'))
        first = next(
            plant for plant in output
            if plant['scientific_name'] == plants[0]['scientific_name']
        )
        assert first['custom_field'] == 'should_survive'
        assert first['notes'] == 'test note'
