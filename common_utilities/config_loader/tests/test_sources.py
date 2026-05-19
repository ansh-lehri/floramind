from __future__ import annotations

from pathlib import Path

import pytest

from config_loader.errors import SourceError
from config_loader.parsers import ParserRegistry
from config_loader.sources import (
    DirectorySource,
    EnvSource,
    FileSource,
    MapSource,
    source_signature,
)


def test_file_source_loads_yaml(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("app:\n  name: api\n", encoding="utf-8")

    src = FileSource(str(path))
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {"app": {"name": "api"}}


def test_file_source_missing_required_raises(tmp_path: Path) -> None:
    src = FileSource(str(tmp_path / "missing.yml"), required=True)
    with pytest.raises(SourceError):
        src.load(ParserRegistry.with_defaults())


def test_file_source_missing_optional_returns_empty(tmp_path: Path) -> None:
    src = FileSource(str(tmp_path / "missing.yml"), required=False)
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {}


def test_directory_source_merges_sorted_files(tmp_path: Path) -> None:
    d = tmp_path / "cfg"
    d.mkdir()
    (d / "01-base.yaml").write_text("db:\n  host: localhost\n  port: 5432\n", encoding="utf-8")
    (d / "02-override.config").write_text("db.port=9999\n", encoding="utf-8")

    src = DirectorySource(str(d))
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {"db": {"host": "localhost", "port": 9999}}


def test_directory_source_non_recursive_ignores_nested(tmp_path: Path) -> None:
    d = tmp_path / "cfg"
    d.mkdir()
    nested = d / "nested"
    nested.mkdir()
    (nested / "x.yaml").write_text("a: 1\n", encoding="utf-8")

    src = DirectorySource(str(d), recursive=False)
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {}


def test_directory_source_recursive_loads_nested(tmp_path: Path) -> None:
    d = tmp_path / "cfg"
    d.mkdir()
    nested = d / "nested"
    nested.mkdir()
    (nested / "x.yaml").write_text("a: 1\n", encoding="utf-8")

    src = DirectorySource(str(d), recursive=True)
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {"a": 1}


def test_env_source_prefix_and_delimiter() -> None:
    src = EnvSource(
        prefix="APP_",
        delimiter="__",
        env={"APP_DB__HOST": "localhost", "APP_DB__PORT": "5432", "OTHER": "x"},
    )

    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {"db": {"host": "localhost", "port": 5432}}


def test_env_source_include_unprefixed() -> None:
    src = EnvSource(prefix="", include_unprefixed=True, env={"A": "1", "B__C": "2"})
    parsed = src.load(ParserRegistry.with_defaults())
    assert parsed == {"a": 1, "b": {"c": 2}}


def test_map_source_deep_copy() -> None:
    payload = {"a": {"b": 1}}
    src = MapSource(payload)

    parsed = src.load(ParserRegistry.with_defaults())
    payload["a"]["b"] = 999
    assert parsed == {"a": {"b": 1}}


def test_source_signature_changes_after_file_update(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("x: 1\n", encoding="utf-8")

    src = FileSource(str(path))
    sig1 = source_signature([src])
    path.write_text("x: 2\n", encoding="utf-8")
    sig2 = source_signature([src])
    assert sig1 != sig2
