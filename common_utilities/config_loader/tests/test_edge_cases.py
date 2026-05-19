from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from config_loader import ConfigLoader, DirectorySource, FileSource, MapSource
from config_loader.errors import BindError, ResolutionError, SourceError
from config_loader.resolver import ConfigResolver, resolve_dynamic_values


@dataclass
class Simple:
    name: str


def test_file_source_with_parser_hint_on_extensionless_file(tmp_path: Path) -> None:
    path = tmp_path / "config"
    path.write_text("a=1\n", encoding="utf-8")

    loader = ConfigLoader([FileSource(str(path), parser_hint=".config")])
    loader.load()
    assert loader.get("a") == 1


def test_file_source_invalid_utf8_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.config"
    path.write_bytes(b"\xff\xfe\x00")

    loader = ConfigLoader([FileSource(str(path))])
    with pytest.raises(SourceError):
        loader.load()


def test_directory_source_missing_optional_returns_empty(tmp_path: Path) -> None:
    loader = ConfigLoader([DirectorySource(str(tmp_path / "missing"), required=False)])
    snap = loader.load()
    assert snap.to_dict() == {}


def test_loader_empty_sources_stays_empty() -> None:
    loader = ConfigLoader([])
    snap = loader.load()
    assert snap.version == 0
    assert snap.to_dict() == {}


def test_decode_to_dataclass_with_non_mapping_raises(tmp_path: Path) -> None:
    cfg = tmp_path / "a.config"
    cfg.write_text("name=svc\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    with pytest.raises(BindError):
        loader.decode("name", Simple)


def test_resolver_nested_fallback_placeholder() -> None:
    resolved = resolve_dynamic_values(
        {"x": "${env:MISSING:-${literal:abc}}"},
        env={},
    )
    assert resolved["x"] == "abc"


def test_resolver_max_passes_guard() -> None:
    resolver = ConfigResolver(max_string_passes=3)
    with pytest.raises(ResolutionError):
        resolver.resolve({"a": "${a}"})


def test_map_source_signature_handles_non_serializable() -> None:
    class NonSerializable:
        def __str__(self) -> str:
            return "ok"

    source = MapSource({"x": NonSerializable()})
    sig = source.signature()
    assert isinstance(sig, str)


def test_resolution_of_missing_config_with_no_fallback_raises() -> None:
    with pytest.raises(ResolutionError):
        resolve_dynamic_values({"x": "${config:nope.path}"})
