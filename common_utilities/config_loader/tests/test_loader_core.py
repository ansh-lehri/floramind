from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

import pytest

from config_loader import ConfigLoader
from config_loader.errors import BindError, ValidationError
from config_loader.sources import FileSource, MapSource


@dataclass
class DbCfg:
    host: str
    port: int


@dataclass
class AppCfg:
    name: str
    debug: bool = False


def test_loader_load_and_get(tmp_path: Path) -> None:
    path = tmp_path / "base.yaml"
    path.write_text("db:\n  host: localhost\n", encoding="utf-8")

    loader = ConfigLoader(
        sources=[
            FileSource(str(path)),
            MapSource({"db": {"port": 5432}}),
        ]
    )
    snap = loader.load()

    assert snap.version == 1
    assert loader.get("db.host") == "localhost"
    assert loader.get("db.port") == 5432


def test_loader_reload_no_change_returns_same_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("a=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])

    s1 = loader.load()
    s2 = loader.reload()
    assert s1 is s2


def test_loader_reload_change_increments_version(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("a=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])

    s1 = loader.load()
    path.write_text("a=2\n", encoding="utf-8")
    s2 = loader.reload()

    assert s1.version == 1
    assert s2.version == 2


def test_snapshot_data_is_immutable(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("a=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    with pytest.raises(TypeError):
        loader.snapshot.data["a"] = 2  # type: ignore[index]


def test_loader_get_default_and_require(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("x=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    assert loader.get("missing", default=99) == 99
    with pytest.raises(KeyError):
        loader.require("missing")


def test_loader_bind_dataclass(tmp_path: Path) -> None:
    path = tmp_path / "db.yaml"
    path.write_text("db:\n  host: localhost\n  port: 5432\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    cfg = loader.bind(DbCfg, path="db")
    assert cfg == DbCfg(host="localhost", port=5432)


def test_loader_bind_cache_returns_copy(tmp_path: Path) -> None:
    path = tmp_path / "app.yaml"
    path.write_text("app:\n  name: svc\n  debug: true\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    first = loader.bind(AppCfg, path="app")
    second = loader.bind(AppCfg, path="app")

    assert first == second
    assert first is not second


def test_loader_bind_non_mapping_raises(tmp_path: Path) -> None:
    path = tmp_path / "app.config"
    path.write_text("name=svc\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    with pytest.raises(BindError):
        loader.bind(AppCfg, path="name")


def test_loader_decode_scalar(tmp_path: Path) -> None:
    path = tmp_path / "app.config"
    path.write_text("port=8080\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()

    port = loader.decode("port", int)
    assert port == 8080


def test_loader_resolution_can_be_disabled(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("x=${env:API_TOKEN}\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))], enable_resolution=False)
    loader.load()

    assert loader.get("x") == "${env:API_TOKEN}"


def test_loader_resolution_uses_latest_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.config"
    path.write_text("x=${env:API_TOKEN}\n", encoding="utf-8")

    monkeypatch.setenv("API_TOKEN", "first")
    loader = ConfigLoader([FileSource(str(path))])
    loader.load()
    assert loader.get("x") == "first"

    monkeypatch.setenv("API_TOKEN", "second")
    loader.reload()
    assert loader.get("x") == "second"


def test_loader_validator_passes(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("port=1234\n", encoding="utf-8")

    def validator(data: dict[str, object]) -> None:
        assert "port" in data

    loader = ConfigLoader([FileSource(str(path))], validator=validator)
    loader.load()
    assert loader.get("port") == 1234


def test_loader_validator_raises_validation_error(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("port=1234\n", encoding="utf-8")

    def validator(_: dict[str, object]) -> None:
        raise RuntimeError("bad config")

    loader = ConfigLoader([FileSource(str(path))], validator=validator)
    with pytest.raises(ValidationError):
        loader.load()


def test_loader_from_files_factory(tmp_path: Path) -> None:
    a = tmp_path / "a.config"
    b = tmp_path / "b.config"
    a.write_text("x=1\n", encoding="utf-8")
    b.write_text("x=2\ny=3\n", encoding="utf-8")

    loader = ConfigLoader.from_files([str(a), str(b)])
    loader.load()
    assert loader.get("x") == 2
    assert loader.get("y") == 3


def test_loader_async_methods(tmp_path: Path) -> None:
    path = tmp_path / "a.config"
    path.write_text("x=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(path))])

    async def run() -> tuple[int, int]:
        snap = await loader.async_reload()
        x = await loader.async_get("x")
        return snap.version, x

    version, x = asyncio.run(run())
    assert version == 1
    assert x == 1
