"""
test_utils — Comprehensive pytest test suite for utils.py and enums.py.

All tests pure Python. Uses tmp_path for filesystem tests,
responses library for HTTP mocking.
"""

import json
import os
import sys

import pytest
import responses

# Ensure project root is on sys.path so `import utils` / `import enums` works
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import utils
import utils.io
from enums import (
    STYLE_TAGS, CLIMATE_ZONES, COLOR_TAGS, LEAF_SIZE_ENUMS,
    SCORE_ENUMS, PRICE_TIER_ENUMS, PLACEMENT_TAGS, NEVER_FROM_CLAUDE,
    LIGHT_ENUMS, BOOL_FIELDS, SILHOUETTE_TAGS, TEXTURE_TAGS,
)


# ═════════════════════════════════════════════════════════════════════
# Enum constant tests
# ═════════════════════════════════════════════════════════════════════


class TestEnumConstants:
    def test_style_tags_are_lowercase(self):
        for tag in STYLE_TAGS:
            assert tag == tag.lower(), f"{tag} is not lowercase"

    def test_color_tags_are_snake_case(self):
        for tag in COLOR_TAGS:
            assert ' ' not in tag, f"{tag} contains spaces"
            assert tag == tag.lower(), f"{tag} is not lowercase"

    def test_leaf_size_title_case(self):
        for val in LEAF_SIZE_ENUMS:
            assert val == val.title(), f"{val} is not Title Case"

    def test_score_enums_exactly_three(self):
        assert SCORE_ENUMS == ['Low', 'Medium', 'High']

    def test_price_tier_no_mid(self):
        assert 'Mid' not in PRICE_TIER_ENUMS
        assert 'Affordable' in PRICE_TIER_ENUMS

    def test_climate_zones_no_subtropical(self):
        assert 'subtropical' not in CLIMATE_ZONES

    def test_never_from_claude_excludes_pot_diameter(self):
        assert 'recommended_pot_diameter_cm_min' not in NEVER_FROM_CLAUDE
        assert 'min_clearance_width_cm' not in NEVER_FROM_CLAUDE

    def test_bool_fields_count(self):
        assert len(BOOL_FIELDS) == 8

    def test_light_enums_order(self):
        assert LIGHT_ENUMS[0] == 'Deep Shade'
        assert LIGHT_ENUMS[-1] == 'Direct Sunlight'

    def test_placement_tags_count(self):
        assert len(PLACEMENT_TAGS) == 10

    def test_silhouette_tags_all_lowercase(self):
        for tag in SILHOUETTE_TAGS:
            assert tag == tag.lower()

    def test_texture_tags_all_lowercase(self):
        for tag in TEXTURE_TAGS:
            assert tag == tag.lower()


# ═════════════════════════════════════════════════════════════════════
# JSON I/O tests
# ═════════════════════════════════════════════════════════════════════


class TestJsonIO:
    def test_load_json_success(self, tmp_path):
        p = tmp_path / "data.json"
        p.write_text('{"key": "value"}', encoding='utf-8')
        result = utils.load_json(str(p))
        assert result == {"key": "value"}

    def test_load_json_file_not_found(self):
        with pytest.raises(FileNotFoundError):
            utils.load_json("/nonexistent/path.json")

    def test_save_json_atomic_write(self, tmp_path):
        p = tmp_path / "out.json"
        utils.save_json(str(p), {"hello": "world"})
        assert p.exists()
        assert not (tmp_path / "out.json.tmp").exists()
        result = json.loads(p.read_text(encoding='utf-8'))
        assert result == {"hello": "world"}

    def test_save_json_unicode(self, tmp_path):
        p = tmp_path / "unicode.json"
        utils.save_json(str(p), {"name": "Zantedeschia aethiópica"})
        content = p.read_text(encoding='utf-8')
        assert "aethiópica" in content
        assert "\\u" not in content  # ensure_ascii=False


# ═════════════════════════════════════════════════════════════════════
# Checkpoint tests
# ═════════════════════════════════════════════════════════════════════


class TestCheckpoint:
    def test_load_checkpoint_no_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        result = utils.load_checkpoint('test_comp')
        assert result == set()

    def test_save_and_load_checkpoint(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        comp_dir = tmp_path / 'test_comp'
        comp_dir.mkdir()
        utils.save_checkpoint('test_comp', {'plant_1', 'plant_2'})
        loaded = utils.load_checkpoint('test_comp')
        assert loaded == {'plant_1', 'plant_2'}

    def test_is_completed_true_false(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        comp_dir = tmp_path / 'test_comp'
        comp_dir.mkdir()
        utils.save_checkpoint('test_comp', {'plant_1'})
        assert utils.is_completed('plant_1', 'test_comp') is True
        assert utils.is_completed('plant_999', 'test_comp') is False

    def test_mark_completed_writes_immediately(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        comp_dir = tmp_path / 'test_comp'
        comp_dir.mkdir()
        utils.mark_completed('plant_1', 'test_comp')
        # Verify it's on disk immediately
        cp_path = comp_dir / 'checkpoint.json'
        assert cp_path.exists()
        data = json.loads(cp_path.read_text())
        assert 'plant_1' in data

    def test_mark_completed_accumulates(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        comp_dir = tmp_path / 'test_comp'
        comp_dir.mkdir()
        utils.mark_completed('plant_1', 'test_comp')
        utils.mark_completed('plant_2', 'test_comp')
        loaded = utils.load_checkpoint('test_comp')
        assert loaded == {'plant_1', 'plant_2'}


# ═════════════════════════════════════════════════════════════════════
# Name matching tests
# ═════════════════════════════════════════════════════════════════════


class TestNameMatching:
    def test_normalize_name_strips_trailing_plant(self):
        assert utils.normalize_name('Snake Plant') == 'snake'

    def test_normalize_name_strips_trailing_tree(self):
        assert utils.normalize_name('Curry Leaf Tree') == 'curry leaf'

    def test_normalize_name_no_strip_middle(self):
        # 'Plantain' should NOT have 'plant' stripped (it's part of the word)
        # 'Lily' is not in the strip list, so full name preserved
        assert utils.normalize_name('Plantain Lily') == 'plantain lily'

    def test_normalize_name_strips_trailing_vine(self):
        assert utils.normalize_name('Pothos Vine') == 'pothos'

    def test_normalize_name_lowercase_and_strip(self):
        assert utils.normalize_name('  Golden Pothos  ') == 'golden pothos'

    def test_fuzzy_match_exact(self):
        candidates = ['Monstera deliciosa', 'Dracaena trifasciata']
        assert utils.fuzzy_match('Monstera deliciosa', candidates) == 'Monstera deliciosa'

    def test_fuzzy_match_close(self):
        candidates = ['Monstera deliciosa', 'Dracaena trifasciata']
        result = utils.fuzzy_match('Monstera deliciosa plant', candidates, threshold=70)
        assert result == 'Monstera deliciosa'

    def test_fuzzy_match_below_threshold(self):
        candidates = ['Monstera deliciosa', 'Dracaena trifasciata']
        result = utils.fuzzy_match('completely different', candidates)
        assert result is None


# ═════════════════════════════════════════════════════════════════════
# Field mapping tests
# ═════════════════════════════════════════════════════════════════════


class TestFieldMappings:
    def test_map_trefle_light_none(self):
        assert utils.map_trefle_light(None) == (None, None)

    def test_map_trefle_light_deep_shade(self):
        light_min, light_max = utils.map_trefle_light(1)
        assert light_max == 'Deep Shade'
        assert light_min == 'Deep Shade'  # floor: can't go below index 0

    def test_map_trefle_light_low(self):
        light_min, light_max = utils.map_trefle_light(3)
        assert light_max == 'Low Light'
        assert light_min == 'Deep Shade'  # one step below

    def test_map_trefle_light_medium(self):
        light_min, light_max = utils.map_trefle_light(5)
        assert light_max == 'Medium Light'
        assert light_min == 'Low Light'

    def test_map_trefle_light_high(self):
        light_min, light_max = utils.map_trefle_light(7)
        assert light_max == 'High'
        assert light_min == 'Medium Light'

    def test_map_trefle_light_direct(self):
        light_min, light_max = utils.map_trefle_light(10)
        assert light_max == 'Direct Sunlight'
        assert light_min == 'High'

    def test_map_perenual_watering_all(self):
        assert utils.map_perenual_watering('Minimum') == 'Low'
        assert utils.map_perenual_watering('Average') == 'Medium'
        assert utils.map_perenual_watering('Frequent') == 'High'

    def test_map_perenual_watering_case_insensitive(self):
        assert utils.map_perenual_watering('minimum') == 'Low'
        assert utils.map_perenual_watering('AVERAGE') == 'Medium'

    def test_map_perenual_watering_none(self):
        assert utils.map_perenual_watering(None) is None

    def test_map_perenual_watering_unknown(self):
        assert utils.map_perenual_watering('Drench') is None

    def test_map_perenual_care_all(self):
        assert utils.map_perenual_care('Easy') == 'Low'
        assert utils.map_perenual_care('Moderate') == 'Medium'
        assert utils.map_perenual_care('Heavy') == 'High'

    def test_map_perenual_care_none(self):
        assert utils.map_perenual_care(None) is None

    def test_map_perenual_care_unknown(self):
        assert utils.map_perenual_care('Impossible') is None


# ═════════════════════════════════════════════════════════════════════
# Enum validation tests
# ═════════════════════════════════════════════════════════════════════


class TestEnumValidation:
    def test_validate_enum_valid(self):
        assert utils.validate_enum('Low', SCORE_ENUMS) is True

    def test_validate_enum_none_returns_true(self):
        assert utils.validate_enum(None, SCORE_ENUMS) is True

    def test_validate_enum_invalid(self):
        assert utils.validate_enum('SuperHigh', SCORE_ENUMS) is False

    def test_validate_plant_record_clean(self):
        record = {
            'light_min': 'Low Light',
            'light_max': 'High',
            'water_need': 'Medium',
            'style_tags': ['minimalist', 'zen'],
            'color_tags': ['dark_green'],
        }
        errors = utils.validate_plant_record(record)
        assert errors == []

    def test_validate_plant_record_errors(self):
        record = {
            'light_min': 'INVALID',
            'style_tags': ['minimalist', 'WRONG'],
        }
        errors = utils.validate_plant_record(record)
        assert len(errors) == 2
        assert any('light_min' in e for e in errors)
        assert any('WRONG' in e for e in errors)

    def test_validate_plant_record_none_fields_ok(self):
        record = {'light_min': None, 'style_tags': None}
        errors = utils.validate_plant_record(record)
        assert errors == []


# ═════════════════════════════════════════════════════════════════════
# Completeness scoring tests
# ═════════════════════════════════════════════════════════════════════


class TestCompleteness:
    def test_completeness_full_score(self):
        plant = {}
        for f in utils.CRITICAL_FIELDS:
            plant[f] = 'filled'
        for f in utils.IMPORTANT_FIELDS:
            plant[f] = 'filled'
        assert utils.calculate_completeness(plant) == 100

    def test_completeness_missing_one_critical(self):
        plant = {}
        for f in utils.CRITICAL_FIELDS:
            plant[f] = 'filled'
        for f in utils.IMPORTANT_FIELDS:
            plant[f] = 'filled'
        plant['scientific_name'] = None  # remove one critical
        assert utils.calculate_completeness(plant) == 93

    def test_completeness_empty_list_is_missing(self):
        plant = {}
        for f in utils.CRITICAL_FIELDS:
            plant[f] = 'filled'
        for f in utils.IMPORTANT_FIELDS:
            plant[f] = 'filled'
        plant['suitable_placements'] = []  # empty list = missing
        assert utils.calculate_completeness(plant) == 93

    def test_completeness_all_missing(self):
        assert utils.calculate_completeness({}) == 0

    def test_completeness_capped_at_100(self):
        # Even with all fields filled, score is 100 max
        plant = {}
        for f in utils.CRITICAL_FIELDS:
            plant[f] = 'filled'
        for f in utils.IMPORTANT_FIELDS:
            plant[f] = 'filled'
        score = utils.calculate_completeness(plant)
        assert score <= 100


# ═════════════════════════════════════════════════════════════════════
# Category 4 enforcement tests
# ═════════════════════════════════════════════════════════════════════


class TestCategory4:
    def test_enforce_nulls_claude_source(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        plant = {
            'plant_id': 'test_plant',
            'preferred_ph_min': 6.0,
            'comfort_temp_min_c': 10,
            '_sources': {
                'preferred_ph_min': 'claude',
                'comfort_temp_min_c': 'trefle',
            },
        }
        result = utils.enforce_category4_nulls(plant)
        assert result['preferred_ph_min'] is None  # claude → nullified
        assert result['comfort_temp_min_c'] == 10  # trefle → preserved

    def test_enforce_nulls_no_sources_key(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        plant = {'plant_id': 'test', 'preferred_ph_min': 6.0}
        result = utils.enforce_category4_nulls(plant)
        assert result['preferred_ph_min'] == 6.0  # no _sources → no change


# ═════════════════════════════════════════════════════════════════════
# Logging tests
# ═════════════════════════════════════════════════════════════════════


class TestLogging:
    def test_log_error_creates_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        utils.log_error('01_taxonomy', 'plant_1', 'API timeout')
        log_path = tmp_path / 'error_log.json'
        assert log_path.exists()
        data = json.loads(log_path.read_text())
        assert len(data) == 1
        assert data[0]['component'] == '01_taxonomy'
        assert data[0]['plant_id'] == 'plant_1'
        assert data[0]['error'] == 'API timeout'
        assert 'timestamp' in data[0]

    def test_log_error_appends(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        utils.log_error('01_taxonomy', 'plant_1', 'error 1')
        utils.log_error('02_images', 'plant_2', 'error 2')
        data = json.loads((tmp_path / 'error_log.json').read_text())
        assert len(data) == 2

    def test_log_conflict_creates_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(utils.io, '_PROJECT_ROOT', str(tmp_path))
        utils.log_conflict('plant_1', 'water_need', 'trefle', 'Low', 'perenual', 'Medium')
        log_path = tmp_path / 'conflicts.json'
        assert log_path.exists()
        data = json.loads(log_path.read_text())
        assert len(data) == 1
        assert data[0]['field'] == 'water_need'
        assert data[0]['source_a'] == 'trefle'
        assert data[0]['value_a'] == 'Low'


# ═════════════════════════════════════════════════════════════════════
# HTTP retry tests
# ═════════════════════════════════════════════════════════════════════


class TestHTTP:
    @responses.activate
    def test_get_with_retry_success(self):
        responses.add(responses.GET, 'http://example.com/api', json={'ok': True}, status=200)
        resp = utils.get_with_retry('http://example.com/api')
        assert resp is not None
        assert resp.status_code == 200

    @responses.activate
    def test_get_with_retry_500_retries(self):
        responses.add(responses.GET, 'http://example.com/api', status=500)
        responses.add(responses.GET, 'http://example.com/api', status=500)
        responses.add(responses.GET, 'http://example.com/api', json={'ok': True}, status=200)
        resp = utils.get_with_retry('http://example.com/api', max_retries=3, backoff_base=0.01)
        assert resp is not None
        assert resp.status_code == 200

    @responses.activate
    def test_get_with_retry_429_raises_rate_limit(self):
        responses.add(
            responses.GET, 'http://example.com/api', status=429,
            headers={'Retry-After': '120'},
        )
        with pytest.raises(utils.RateLimitError) as exc_info:
            utils.get_with_retry('http://example.com/api')
        assert exc_info.value.retry_after == 120

    @responses.activate
    def test_get_with_retry_exhausted_returns_none(self):
        responses.add(responses.GET, 'http://example.com/api', status=500)
        responses.add(responses.GET, 'http://example.com/api', status=500)
        resp = utils.get_with_retry('http://example.com/api', max_retries=2, backoff_base=0.01)
        assert resp is None

    @responses.activate
    def test_get_with_retry_4xx_returns_response(self):
        responses.add(responses.GET, 'http://example.com/api', status=404)
        resp = utils.get_with_retry('http://example.com/api')
        assert resp is not None
        assert resp.status_code == 404
