from __future__ import annotations

import pytest

from config_loader.errors import ResolutionError
from config_loader.merge import deep_merge, merge_documents
from config_loader.resolver import resolve_dynamic_values


def test_deep_merge_nested_maps() -> None:
    base = {"db": {"host": "localhost", "pool": {"min": 1, "max": 5}}}
    override = {"db": {"pool": {"max": 50}, "port": 5432}}
    merged = deep_merge(base, override)

    assert merged == {
        "db": {
            "host": "localhost",
            "pool": {"min": 1, "max": 50},
            "port": 5432,
        }
    }


def test_deep_merge_scalar_overrides_map() -> None:
    merged = deep_merge({"x": {"a": 1}}, {"x": 3})
    assert merged == {"x": 3}


def test_merge_documents_ordered_precedence() -> None:
    merged = merge_documents([
        {"a": 1, "b": 1},
        {"b": 2},
        {"c": 3},
    ])
    assert merged == {"a": 1, "b": 2, "c": 3}


def test_resolve_env_reference() -> None:
    resolved = resolve_dynamic_values({"token": "${env:API_TOKEN}"}, env={"API_TOKEN": "abc"})
    assert resolved == {"token": "abc"}


def test_resolve_config_reference() -> None:
    resolved = resolve_dynamic_values({"a": "v1", "b": "${a}"})
    assert resolved == {"a": "v1", "b": "v1"}


def test_resolve_config_reference_with_prefix_suffix() -> None:
    resolved = resolve_dynamic_values({"name": "svc", "url": "https://${name}.example.com"})
    assert resolved == {"name": "svc", "url": "https://svc.example.com"}


def test_resolve_fallback_when_env_missing() -> None:
    resolved = resolve_dynamic_values({"x": "${env:NOPE:-fallback}"}, env={})
    assert resolved == {"x": "fallback"}


def test_resolve_fallback_when_config_missing() -> None:
    resolved = resolve_dynamic_values({"x": "${config:missing.path:-42}"})
    assert resolved == {"x": "42"}


def test_resolve_non_string_when_whole_placeholder() -> None:
    resolved = resolve_dynamic_values({"port": 5432, "copy": "${port}"})
    assert resolved == {"port": 5432, "copy": 5432}


def test_resolve_nested_placeholders() -> None:
    resolved = resolve_dynamic_values(
        {
            "a": "hello",
            "b": "${a}",
            "c": "${b}",
        }
    )
    assert resolved["c"] == "hello"


def test_resolve_list_items() -> None:
    resolved = resolve_dynamic_values({"host": "localhost", "items": ["${host}", "x"]})
    assert resolved == {"host": "localhost", "items": ["localhost", "x"]}


def test_resolve_cycle_raises() -> None:
    with pytest.raises(ResolutionError):
        resolve_dynamic_values({"a": "${b}", "b": "${a}"})


def test_unresolvable_placeholder_raises() -> None:
    with pytest.raises(ResolutionError):
        resolve_dynamic_values({"x": "${env:NOPE}"}, env={})


def test_literal_placeholder() -> None:
    resolved = resolve_dynamic_values({"x": "${literal:abc}"})
    assert resolved == {"x": "abc"}


def test_unknown_placeholder_kind_raises() -> None:
    with pytest.raises(ResolutionError):
        resolve_dynamic_values({"x": "${vault:key}"})
