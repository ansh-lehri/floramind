"""Source adapters for config loading."""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

from .errors import ParseError, SourceError
from .merge import merge_documents
from .parsers import ParserRegistry
from .utils import coerce_scalar, deep_copy, set_by_path


class Source(ABC):
    """Abstract config source."""

    @abstractmethod
    def load(self, registry: ParserRegistry) -> Dict[str, Any]:
        """Load source data as mapping."""

    @abstractmethod
    def signature(self) -> Any:
        """Return a change signature for watcher comparison."""


@dataclass
class FileSource(Source):
    path: str
    parser_hint: Optional[str] = None
    encoding: str = "utf-8"
    required: bool = True

    def load(self, registry: ParserRegistry) -> Dict[str, Any]:
        file_path = Path(self.path)
        if not file_path.exists():
            if self.required:
                raise SourceError(f"File source does not exist: {self.path}")
            return {}
        if not file_path.is_file():
            raise SourceError(f"File source is not a file: {self.path}")

        try:
            text = file_path.read_text(encoding=self.encoding)
        except (OSError, UnicodeError) as exc:
            raise SourceError(f"Failed reading file source '{self.path}': {exc}") from exc

        try:
            return registry.parse_file(self.path, text, parser_hint=self.parser_hint)
        except ParseError as exc:
            raise SourceError(f"Failed parsing file source '{self.path}': {exc}") from exc

    def signature(self) -> Any:
        file_path = Path(self.path)
        if not file_path.exists():
            return (self.path, "missing")
        stat = file_path.stat()
        return (self.path, stat.st_mtime_ns, stat.st_size)


@dataclass
class DirectorySource(Source):
    path: str
    recursive: bool = False
    extensions: tuple[str, ...] = (
        ".yaml",
        ".yml",
        ".json",
        ".toml",
        ".ini",
        ".config",
        ".env",
        ".txt",
    )
    required: bool = True

    def load(self, registry: ParserRegistry) -> Dict[str, Any]:
        root = Path(self.path)
        if not root.exists():
            if self.required:
                raise SourceError(f"Directory source does not exist: {self.path}")
            return {}
        if not root.is_dir():
            raise SourceError(f"Directory source is not a directory: {self.path}")

        files = self._iter_files(root)
        docs = []
        for file_path in files:
            try:
                text = file_path.read_text(encoding="utf-8")
                docs.append(registry.parse_file(str(file_path), text))
            except (OSError, ParseError) as exc:
                raise SourceError(f"Failed loading directory file '{file_path}': {exc}") from exc
        return merge_documents(docs)

    def signature(self) -> Any:
        root = Path(self.path)
        if not root.exists():
            return (self.path, "missing")
        if not root.is_dir():
            return (self.path, "not_dir")

        signatures: list[Any] = []
        for file_path in self._iter_files(root):
            stat = file_path.stat()
            signatures.append((str(file_path), stat.st_mtime_ns, stat.st_size))
        return tuple(signatures)

    def _iter_files(self, root: Path) -> list[Path]:
        iterator = root.rglob("*") if self.recursive else root.glob("*")
        files = [
            p
            for p in iterator
            if p.is_file() and p.suffix.lower() in {ext.lower() for ext in self.extensions}
        ]
        return sorted(files)


@dataclass
class EnvSource(Source):
    prefix: str = ""
    delimiter: str = "__"
    strip_prefix: bool = True
    include_unprefixed: bool = False
    env: Optional[Mapping[str, str]] = None

    def load(self, registry: ParserRegistry) -> Dict[str, Any]:
        _ = registry  # not needed, kept for source interface consistency

        env_map = dict(os.environ if self.env is None else self.env)
        config: Dict[str, Any] = {}

        for raw_key, raw_value in env_map.items():
            if self.prefix and raw_key.startswith(self.prefix):
                key = raw_key[len(self.prefix) :] if self.strip_prefix else raw_key
            elif self.prefix and not self.include_unprefixed:
                continue
            else:
                key = raw_key

            normalized = key.replace(self.delimiter, ".").lower()
            set_by_path(config, normalized, coerce_scalar(raw_value))

        return config

    def signature(self) -> Any:
        env_map = dict(os.environ if self.env is None else self.env)
        filtered: Dict[str, str] = {}

        for key, value in env_map.items():
            if self.prefix and key.startswith(self.prefix):
                filtered[key] = value
            elif not self.prefix and self.include_unprefixed:
                filtered[key] = value
            elif not self.prefix:
                filtered[key] = value

        return json.dumps(filtered, sort_keys=True)


@dataclass
class MapSource(Source):
    data: Mapping[str, Any] = field(default_factory=dict)

    def load(self, registry: ParserRegistry) -> Dict[str, Any]:
        _ = registry
        return deep_copy(dict(self.data))

    def signature(self) -> Any:
        return json.dumps(self.data, sort_keys=True, default=str)


def source_signature(sources: Iterable[Source]) -> tuple[Any, ...]:
    return tuple(source.signature() for source in sources)
