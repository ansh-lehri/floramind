"""Main config loader orchestration."""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import is_dataclass
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Type, TypeVar

from .binder import bind_mapping
from .errors import BindError, ValidationError
from .merge import merge_documents
from .parsers import ParserRegistry
from .resolver import ConfigResolver
from .snapshot import ConfigSnapshot
from .sources import FileSource, Source
from .utils import MISSING, deep_copy
from .watcher import ConfigWatcher, WatchHandle

T = TypeVar("T")


class ConfigLoader:
    """Thread-safe dynamic configuration loader with immutable snapshots."""

    def __init__(
        self,
        sources: Sequence[Source] | None = None,
        enable_resolution: bool = True,
        validator: Optional[Callable[[Mapping[str, Any]], None]] = None,
        parser_registry: Optional[ParserRegistry] = None,
        resolver_env: Mapping[str, str] | None = None,
    ) -> None:
        self.sources: list[Source] = list(sources or [])
        self.enable_resolution = enable_resolution
        self.validator = validator
        self.parser_registry = parser_registry or ParserRegistry.with_defaults()
        self._resolver = ConfigResolver(env=resolver_env) if enable_resolution else None

        self._lock = threading.RLock()
        self._snapshot = ConfigSnapshot.empty()
        self._bind_cache: Dict[tuple[int, Type[Any], str, bool], Any] = {}
        self._watchers: list[WatchHandle] = []

    @classmethod
    def from_files(
        cls,
        paths: Sequence[str],
        enable_resolution: bool = True,
        validator: Optional[Callable[[Mapping[str, Any]], None]] = None,
        parser_registry: Optional[ParserRegistry] = None,
        resolver_env: Mapping[str, str] | None = None,
    ) -> "ConfigLoader":
        sources = [FileSource(path) for path in paths]
        return cls(
            sources=sources,
            enable_resolution=enable_resolution,
            validator=validator,
            parser_registry=parser_registry,
            resolver_env=resolver_env,
        )

    @property
    def snapshot(self) -> ConfigSnapshot:
        return self._snapshot

    def load(self) -> ConfigSnapshot:
        return self.reload()

    def reload(self) -> ConfigSnapshot:
        with self._lock:
            docs = [source.load(self.parser_registry) for source in self.sources]
            merged = merge_documents(docs)

            if self._resolver is not None:
                merged = self._resolver.resolve(merged)

            if self.validator is not None:
                try:
                    self.validator(merged)
                except ValidationError:
                    raise
                except Exception as exc:
                    raise ValidationError(str(exc)) from exc

            if merged == self._snapshot.data:
                return self._snapshot

            next_version = self._snapshot.version + 1
            self._snapshot = ConfigSnapshot(
                data=deep_copy(merged),
                version=next_version,
                created_at=time.time(),
            )
            self._bind_cache = {}
            return self._snapshot

    async def async_reload(self) -> ConfigSnapshot:
        return await asyncio.to_thread(self.reload)

    def get(self, path: str = "", default: Any = MISSING) -> Any:
        return self._snapshot.get(path=path, default=default)

    async def async_get(self, path: str = "", default: Any = MISSING) -> Any:
        return await asyncio.to_thread(self.get, path, default)

    def require(self, path: str) -> Any:
        return self._snapshot.require(path)

    def bind(self, model: Type[T], path: str = "", strict: bool = False) -> T:
        with self._lock:
            snapshot = self._snapshot
            cache_key = (snapshot.version, model, path, strict)
            if cache_key in self._bind_cache:
                return deep_copy(self._bind_cache[cache_key])
            value = snapshot.get(path)

        if not isinstance(value, Mapping):
            raise BindError(f"Cannot bind non-mapping value at '{path}' to {model}")

        bound = bind_mapping(value, model, strict=strict)
        with self._lock:
            self._bind_cache[cache_key] = deep_copy(bound)
        return bound

    async def async_bind(self, model: Type[T], path: str = "", strict: bool = False) -> T:
        return await asyncio.to_thread(self.bind, model, path, strict)

    def decode(self, path: str, target: Type[T], strict: bool = False) -> T:
        value = self.get(path)

        if isinstance(value, Mapping):
            return bind_mapping(value, target, strict=strict)

        if is_dataclass(target):
            raise BindError(f"Expected mapping at '{path}' for dataclass {target}")

        try:
            return target(value)  # type: ignore[misc]
        except Exception as exc:
            raise BindError(f"Failed to decode path '{path}' into {target}: {exc}") from exc

    def watch(
        self,
        poll_interval: float = 1.0,
        on_update: Optional[Callable[[ConfigSnapshot], None]] = None,
    ) -> WatchHandle:
        watcher = ConfigWatcher(loader=self, poll_interval=poll_interval, on_update=on_update)
        handle = watcher.start()
        self._watchers.append(handle)
        return handle

    def close(self) -> None:
        for handle in self._watchers:
            handle.stop()
        for handle in self._watchers:
            handle.join(timeout=1.0)
        self._watchers = []
