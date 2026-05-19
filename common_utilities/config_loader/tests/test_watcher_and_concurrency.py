from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from config_loader import ConfigLoader
from config_loader.errors import WatchError
from config_loader.sources import FileSource


def wait_until(predicate, timeout: float = 2.0, interval: float = 0.02) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def test_watcher_detects_file_change(tmp_path: Path) -> None:
    cfg = tmp_path / "a.config"
    cfg.write_text("x=1\n", encoding="utf-8")

    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    seen_versions: list[int] = []

    def on_update(snapshot) -> None:
        seen_versions.append(snapshot.version)

    handle = loader.watch(poll_interval=0.05, on_update=on_update)
    try:
        cfg.write_text("x=2\n", encoding="utf-8")
        assert wait_until(lambda: loader.get("x") == 2)
        assert wait_until(lambda: len(seen_versions) >= 1)
    finally:
        handle.stop()
        handle.join(timeout=1.0)


def test_watcher_invalid_interval_raises(tmp_path: Path) -> None:
    cfg = tmp_path / "a.config"
    cfg.write_text("x=1\n", encoding="utf-8")
    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    with pytest.raises(WatchError):
        loader.watch(poll_interval=0)


def test_close_stops_all_watchers(tmp_path: Path) -> None:
    cfg = tmp_path / "a.config"
    cfg.write_text("x=1\n", encoding="utf-8")

    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    h1 = loader.watch(poll_interval=0.1)
    h2 = loader.watch(poll_interval=0.1)
    loader.close()

    assert not h1.alive
    assert not h2.alive


def test_multithreaded_reads_during_reload(tmp_path: Path) -> None:
    cfg = tmp_path / "a.config"
    cfg.write_text("x=1\n", encoding="utf-8")

    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    stop_event = threading.Event()
    errors: list[BaseException] = []

    def reader() -> None:
        try:
            while not stop_event.is_set():
                _ = loader.get("x")
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=reader) for _ in range(8)]
    for t in threads:
        t.start()

    try:
        for i in range(2, 40):
            cfg.write_text(f"x={i}\n", encoding="utf-8")
            loader.reload()
    finally:
        stop_event.set()
        for t in threads:
            t.join(timeout=1.0)

    assert not errors
    assert isinstance(loader.get("x"), int)


@dataclass
class AppCfg:
    name: str
    debug: bool


def test_concurrent_bind_and_reload(tmp_path: Path) -> None:
    cfg = tmp_path / "app.yaml"
    cfg.write_text("app:\n  name: svc\n  debug: false\n", encoding="utf-8")

    loader = ConfigLoader([FileSource(str(cfg))])
    loader.load()

    stop_event = threading.Event()
    errors: list[BaseException] = []

    def binder() -> None:
        try:
            while not stop_event.is_set():
                bound = loader.bind(AppCfg, path="app")
                assert isinstance(bound.name, str)
        except BaseException as exc:  # pragma: no cover
            errors.append(exc)

    binders = [threading.Thread(target=binder) for _ in range(6)]
    for thread in binders:
        thread.start()

    try:
        for i in range(20):
            value = "true" if i % 2 else "false"
            cfg.write_text(f"app:\n  name: svc-{i}\n  debug: {value}\n", encoding="utf-8")
            loader.reload()
    finally:
        stop_event.set()
        for thread in binders:
            thread.join(timeout=1.0)

    assert not errors
