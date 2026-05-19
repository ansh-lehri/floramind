"""Tests for images/fetch_images.py."""

from __future__ import annotations

import os
import subprocess
import sys
from io import BytesIO

import pytest
import responses
from PIL import Image
from responses import matchers

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, PROJECT_ROOT)
sys.path.insert(0, os.path.join(PROJECT_ROOT, 'images'))

import utils.io as io_utils
from utils import RateLimitError
from fetch_images import (  # noqa: E402
    COMPONENT_NAME,
    DEFAULT_HEADERS,
    INAT_TAXA_URL,
    INAT_TAXON_URL,
    WIKI_API_URL,
    choose_best_candidate,
    extract_inat_candidates,
    extract_wiki_candidates,
    is_license_allowed,
    normalize_license,
    process_plant,
    quality_failure_reason,
    run,
    search_inat_taxa,
    search_wiki_file_candidates,
)


class MockResponse:
    """Simple response object for get_with_retry stubs."""

    def __init__(self, payload=None, status_code=200, content=b''):
        self._payload = payload
        self.status_code = status_code
        self.content = content

    def json(self):
        return self._payload


def make_image_bytes(width: int = 1200, height: int = 800, mode: str = 'RGB') -> bytes:
    image = Image.new(mode, (width, height), color=(90, 160, 90))
    stream = BytesIO()
    image.save(stream, format='JPEG')
    return stream.getvalue()


def make_plant(plant_id: str, scientific_name: str, common_name: str) -> dict:
    return {
        'plant_id': plant_id,
        'scientific_name': scientific_name,
        'common_name': common_name,
        'category': 'indoor',
        'region': 'global',
        'powo_verified': True,
    }


@pytest.fixture
def isolated_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(io_utils, '_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr('fetch_images._PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(
        'fetch_images.DEFAULT_TAXONOMY_PATH',
        os.path.join(str(tmp_path), 'taxonomy', 'taxonomy.json'),
    )
    monkeypatch.setattr(
        'fetch_images.DEFAULT_PLANT_LIST_PATH',
        os.path.join(str(tmp_path), 'plant_list', 'plant_list.json'),
    )
    monkeypatch.setattr(
        'fetch_images.IMAGE_DIR',
        os.path.join(str(tmp_path), 'images', 'images'),
    )
    monkeypatch.setattr(
        'fetch_images.IMAGE_INDEX_PATH',
        os.path.join(str(tmp_path), 'images', 'image_index.json'),
    )

    os.makedirs(tmp_path / 'plant_list', exist_ok=True)
    os.makedirs(tmp_path / 'taxonomy', exist_ok=True)
    os.makedirs(tmp_path / 'images' / 'images', exist_ok=True)
    return tmp_path


class TestHelpers:
    def test_normalize_license(self):
        assert normalize_license('CC BY-SA 4.0') == 'cc-by-sa'
        assert normalize_license('all rights reserved') == 'all-rights-reserved'

    def test_is_license_allowed(self):
        assert is_license_allowed('iNaturalist', 'cc-by')
        assert is_license_allowed('Wikimedia Commons', 'CC BY-SA 4.0')
        assert not is_license_allowed('iNaturalist', 'all-rights-reserved')
        assert not is_license_allowed('iNaturalist', 'cc-by-nd')

    def test_quality_failure_reason(self):
        assert quality_failure_reason(500, 300, 'photo') == 'image too small (500x300)'
        assert quality_failure_reason(1200, 800, 'herbarium specimen') == "rejected keyword 'herbarium'"
        assert quality_failure_reason(1200, 800, 'healthy plant') is None
        assert quality_failure_reason(500, 300, 'photo', min_width=400, min_height=250) is None

    def test_choose_best_candidate_prefers_landscape(self):
        candidates = [
            {'url': 'a', 'width': 700, 'height': 900},
            {'url': 'b', 'width': 1200, 'height': 800},
            {'url': 'c', 'width': 900, 'height': 600},
        ]
        ranked = choose_best_candidate(candidates)
        assert ranked[0]['url'] == 'b'

    def test_search_inat_taxa_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse({'results': [{'id': 11, 'name': 'Monstera deliciosa'}]})

        monkeypatch.setattr('fetch_images.get_with_retry', fake_get)
        result = search_inat_taxa('Monstera deliciosa')

        assert result['id'] == 11
        assert captured['url'] == INAT_TAXA_URL
        assert captured['params'] == {'q': 'Monstera deliciosa', 'rank': 'species', 'per_page': '5'}
        assert captured['headers'] == DEFAULT_HEADERS

    def test_search_wiki_file_candidates_uses_headers(self, monkeypatch):
        captured = {}

        def fake_get(url, params=None, headers=None):
            captured['url'] = url
            captured['params'] = params
            captured['headers'] = headers
            return MockResponse({'query': {'pages': {}}})

        monkeypatch.setattr('fetch_images.get_with_retry', fake_get)
        search_wiki_file_candidates('Monstera deliciosa')

        assert captured['url'] == WIKI_API_URL
        assert captured['params']['generator'] == 'search'
        assert captured['headers'] == DEFAULT_HEADERS

    def test_extract_inat_candidates_default_first(self):
        payload = {
            'default_photo': {
                'id': 1,
                'medium_url': 'https://example.com/default.jpg',
                'license_code': 'cc-by',
                'attribution': '(c) author',
                'original_dimensions': {'width': 800, 'height': 600},
            },
            'taxon_photos': [
                {
                    'photo': {
                        'id': 2,
                        'medium_url': 'https://example.com/alt.jpg',
                        'license_code': 'cc-by-sa',
                        'attribution': '(c) author 2',
                        'original_dimensions': {'width': 1200, 'height': 800},
                    }
                }
            ],
        }
        candidates = extract_inat_candidates(payload)
        assert len(candidates) == 2
        assert candidates[0]['url'] == 'https://example.com/default.jpg'

    def test_extract_inat_candidates_prefers_original_url(self):
        payload = {
            'default_photo': {
                'id': 1,
                'medium_url': 'https://example.com/default-medium.jpg',
                'original_url': 'https://example.com/default-original.jpg',
                'license_code': 'cc-by',
                'attribution': '(c) author',
                'original_dimensions': {'width': 1200, 'height': 900},
            },
            'taxon_photos': [],
        }
        candidates = extract_inat_candidates(payload)
        assert candidates[0]['url'] == 'https://example.com/default-original.jpg'

    def test_extract_wiki_candidates_rejects_svg(self):
        payload = {
            'query': {
                'pages': {
                    '1': {
                        'title': 'File:Plant.svg',
                        'imageinfo': [
                            {
                                'url': 'https://upload.wikimedia.org/example.svg',
                                'width': 1000,
                                'height': 1000,
                                'extmetadata': {'LicenseShortName': {'value': 'CC BY 4.0'}},
                            }
                        ],
                    }
                }
            }
        }
        assert extract_wiki_candidates(payload) == []


class TestProcessing:
    def test_process_plant_inat_success(self, isolated_project_root, monkeypatch):
        plant = make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant')
        taxonomy_lookup = {
            'plant_001': {'accepted_scientific_name': 'Monstera deliciosa'},
        }
        index_records = {}
        image_bytes = make_image_bytes(1200, 800)

        monkeypatch.setattr(
            'fetch_images.search_inat_taxa',
            lambda term: {'id': 47244, 'name': term},
        )
        monkeypatch.setattr(
            'fetch_images.fetch_inat_taxon_details',
            lambda taxon_id: {
                'default_photo': {
                    'id': 10,
                    'medium_url': 'https://example.com/monstera.jpg',
                    'license_code': 'cc-by-nc',
                    'attribution': '(c) naturalist',
                    'original_dimensions': {'width': 1200, 'height': 800},
                },
                'taxon_photos': [],
            },
        )
        monkeypatch.setattr('fetch_images.download_binary', lambda url: image_bytes)

        found = process_plant(plant, taxonomy_lookup, index_records)

        assert found is True
        record = index_records['plant_001']
        assert record['_image_found'] is True
        assert record['source'] == 'iNaturalist'
        assert os.path.exists(isolated_project_root / 'images' / 'images' / 'plant_001.jpg')

    def test_process_plant_falls_back_to_wikimedia(self, isolated_project_root, monkeypatch):
        plant = make_plant('plant_002', 'Unknown species', 'Unknown')
        taxonomy_lookup = {'plant_002': {'accepted_scientific_name': 'Unknown species'}}
        index_records = {}
        image_bytes = make_image_bytes(800, 600)

        monkeypatch.setattr('fetch_images.search_inat_taxa', lambda term: None)
        monkeypatch.setattr(
            'fetch_images.fetch_wikimedia_candidates',
            lambda term: [
                {
                    'source': 'Wikimedia Commons',
                    'url': 'https://example.com/wiki.jpg',
                    'license': 'CC BY-SA 4.0',
                    'attribution': 'Photo by Commons User',
                    'width': 800,
                    'height': 600,
                    'candidate_text': 'healthy plant',
                }
            ],
        )
        monkeypatch.setattr('fetch_images.download_binary', lambda url: image_bytes)

        found = process_plant(plant, taxonomy_lookup, index_records)

        assert found is True
        assert index_records['plant_002']['source'] == 'Wikimedia Commons'

    def test_process_plant_not_found_logs_error(self, monkeypatch):
        plant = make_plant('plant_999', 'Missing species', 'Missing')
        taxonomy_lookup = {}
        index_records = {}
        logged = []

        monkeypatch.setattr('fetch_images.search_inat_taxa', lambda term: None)
        monkeypatch.setattr('fetch_images.fetch_wikimedia_candidates', lambda term: [])
        monkeypatch.setattr(
            'fetch_images.log_error',
            lambda component, plant_id, error: logged.append((component, plant_id, error)),
        )

        found = process_plant(plant, taxonomy_lookup, index_records)

        assert found is False
        assert index_records['plant_999']['_image_found'] is False
        assert logged and logged[0][0] == COMPONENT_NAME


class TestRunBehavior:
    def test_cli_help_runs(self):
        result = subprocess.run(
            [sys.executable, os.path.join(PROJECT_ROOT, 'images', 'fetch_images.py'), '--help'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0
        assert '--taxonomy-input' in result.stdout

    def test_checkpoint_skip(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant'),
            make_plant('plant_002', 'Epipremnum aureum', 'Golden Pothos'),
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Epipremnum aureum'},
        ]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(isolated_project_root / 'images' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(isolated_project_root / 'images' / 'image_index.json'),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'image_url': 'https://example.com/monstera.jpg',
                    'local_path': 'images/images/plant_001.jpg',
                    'source': 'inaturalist',
                    'license': 'CC-BY',
                    'attribution': 'Example Photographer',
                    'width': 800,
                    'height': 800,
                    '_image_found': True,
                }
            ],
        )

        processed = []
        monkeypatch.setattr(
            'fetch_images.process_plant',
            lambda plant, taxonomy_lookup, index_records, max_attempts=3, min_width=600, min_height=400: processed.append(plant['plant_id']) or True,
        )
        monkeypatch.setattr('fetch_images.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_images.time.sleep', lambda seconds: None)

        run(
            taxonomy_input=str(taxonomy_path),
            plant_list_input=str(plant_list_path),
        )
        assert processed == ['plant_002']

    def test_checkpoint_retries_previous_not_found(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        io_utils.save_json(str(isolated_project_root / 'images' / 'checkpoint.json'), ['plant_001'])
        io_utils.save_json(
            str(isolated_project_root / 'images' / 'image_index.json'),
            [
                {
                    'plant_id': 'plant_001',
                    'scientific_name': 'Monstera deliciosa',
                    'image_url': None,
                    'local_path': None,
                    'source': None,
                    'license': None,
                    'attribution': None,
                    'width': None,
                    'height': None,
                    '_image_found': False,
                }
            ],
        )

        processed = []
        monkeypatch.setattr(
            'fetch_images.process_plant',
            lambda plant, taxonomy_lookup, index_records, max_attempts=3, min_width=600, min_height=400: processed.append(plant['plant_id']) or True,
        )
        monkeypatch.setattr('fetch_images.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_images.time.sleep', lambda seconds: None)

        run(
            taxonomy_input=str(taxonomy_path),
            plant_list_input=str(plant_list_path),
        )
        assert processed == ['plant_001']

    def test_status_output_during_run(self, isolated_project_root, monkeypatch, capsys):
        plants = [make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        monkeypatch.setattr('fetch_images.process_plant', lambda plant, taxonomy_lookup, index_records, max_attempts=3, min_width=600, min_height=400: True)
        monkeypatch.setattr('fetch_images.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_images.time.sleep', lambda seconds: None)

        run(
            taxonomy_input=str(taxonomy_path),
            plant_list_input=str(plant_list_path),
        )
        captured = capsys.readouterr()
        assert 'Starting image fetch RUN' in captured.out
        assert 'Processing plant_001 - Monstera deliciosa' in captured.out
        assert 'Writing image index output' in captured.out

    def test_rate_limit_propagates(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'

        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        monkeypatch.setattr(
            'fetch_images.process_plant',
            lambda plant, taxonomy_lookup, index_records, max_attempts=3, min_width=600, min_height=400: (_ for _ in ()).throw(RateLimitError(60)),
        )

        with pytest.raises(RateLimitError):
            run(
                taxonomy_input=str(taxonomy_path),
                plant_list_input=str(plant_list_path),
            )


class TestIntegration:
    @responses.activate
    @pytest.mark.integration
    def test_integration_monstera_found(self, isolated_project_root, monkeypatch):
        plants = [make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant')]
        taxonomy = [{'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'}]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)
        monkeypatch.setattr('fetch_images.time.sleep', lambda seconds: None)

        image_url = 'https://example.com/monstera.jpg'
        responses.add(
            responses.GET,
            INAT_TAXA_URL,
            json={'results': [{'id': 47244, 'name': 'Monstera deliciosa'}]},
            match=[matchers.query_param_matcher({'q': 'Monstera deliciosa', 'rank': 'species', 'per_page': '5'})],
        )
        responses.add(
            responses.GET,
            INAT_TAXON_URL.format(taxon_id=47244),
            json={
                'results': [
                    {
                        'id': 47244,
                        'name': 'Monstera deliciosa',
                        'default_photo': {
                            'id': 900,
                            'medium_url': image_url,
                            'license_code': 'cc-by',
                            'attribution': '(c) naturalist',
                            'original_dimensions': {'width': 1200, 'height': 800},
                        },
                        'taxon_photos': [],
                    }
                ]
            },
            match=[matchers.query_param_matcher({'per_page': '1'})],
        )
        responses.add(
            responses.GET,
            image_url,
            body=make_image_bytes(1200, 800),
            content_type='image/jpeg',
        )

        output = run(
            taxonomy_input=str(taxonomy_path),
            plant_list_input=str(plant_list_path),
        )
        assert len(output) == 1
        assert output[0]['_image_found'] is True
        assert output[0]['source'] == 'iNaturalist'


class TestSystem:
    @pytest.mark.system
    def test_system_all_plants_have_entry(self, isolated_project_root, monkeypatch):
        plants = [
            make_plant('plant_001', 'Monstera deliciosa', 'Swiss Cheese Plant'),
            make_plant('plant_002', 'Epipremnum aureum', 'Golden Pothos'),
        ]
        taxonomy = [
            {'plant_id': 'plant_001', 'accepted_scientific_name': 'Monstera deliciosa'},
            {'plant_id': 'plant_002', 'accepted_scientific_name': 'Epipremnum aureum'},
        ]
        plant_list_path = isolated_project_root / 'plant_list' / 'custom.json'
        taxonomy_path = isolated_project_root / 'taxonomy' / 'custom.json'
        io_utils.save_json(str(plant_list_path), plants)
        io_utils.save_json(str(taxonomy_path), taxonomy)

        def fake_process(plant, taxonomy_lookup, index_records, max_attempts=3, min_width=600, min_height=400):
            index_records[plant['plant_id']] = {
                'plant_id': plant['plant_id'],
                'scientific_name': plant['scientific_name'],
                'image_url': 'https://example.com/x.jpg',
                'local_path': f"images/images/{plant['plant_id']}.jpg",
                'source': 'iNaturalist',
                'license': 'cc-by',
                'attribution': '(c) user',
                'width': 800,
                'height': 600,
                '_image_found': True,
            }
            return True

        monkeypatch.setattr('fetch_images.process_plant', fake_process)
        monkeypatch.setattr('fetch_images.mark_completed', lambda plant_id, component: None)
        monkeypatch.setattr('fetch_images.time.sleep', lambda seconds: None)

        output = run(
            taxonomy_input=str(taxonomy_path),
            plant_list_input=str(plant_list_path),
        )
        assert {record['plant_id'] for record in output} == {'plant_001', 'plant_002'}
