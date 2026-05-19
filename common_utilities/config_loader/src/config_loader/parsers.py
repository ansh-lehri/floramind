"""Parser registry and built-in parsers for common config formats."""

from __future__ import annotations

import configparser
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

import yaml

from .errors import ParseError
from .utils import coerce_scalar, ensure_mapping, set_by_path

try:
    import tomllib  # type: ignore[attr-defined]
except ModuleNotFoundError:  # pragma: no cover - Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]

ParserFn = Callable[[str], Dict[str, Any]]


@dataclass
class ParserRegistry:
    """Registry for extension-based parsing."""

    parsers: Dict[str, ParserFn]

    @classmethod
    def with_defaults(cls) -> "ParserRegistry":
        registry = cls(parsers={})
        registry.register_many([".yaml", ".yml"], _parse_yaml)
        registry.register_many([".json"], _parse_json)
        registry.register_many([".toml"], _parse_toml)
        registry.register_many([".ini"], _parse_ini)
        registry.register_many([".config", ".env", ".txt"], _parse_key_value_or_text)
        return registry

    def register(self, extension: str, parser: ParserFn) -> None:
        ext = extension.lower()
        if not ext.startswith("."):
            ext = f".{ext}"
        self.parsers[ext] = parser

    def register_many(self, extensions: list[str], parser: ParserFn) -> None:
        for ext in extensions:
            self.register(ext, parser)

    def parse(self, text: str, extension: Optional[str] = None) -> Dict[str, Any]:
        if extension:
            ext = extension.lower()
            if not ext.startswith("."):
                ext = f".{ext}"
            parser = self.parsers.get(ext)
            if parser is not None:
                return _run_parser(parser, text, ext)

        # Fallback sniffing order (deterministic)
        for ext, parser in [
            (".json", _parse_json),
            (".yaml", _parse_yaml),
            (".toml", _parse_toml),
            (".ini", _parse_ini),
            (".config", _parse_key_value_or_text),
        ]:
            try:
                return _run_parser(parser, text, ext)
            except ParseError:
                continue

        raise ParseError("Could not parse input with known parsers")

    def parse_file(self, path: str, text: str, parser_hint: Optional[str] = None) -> Dict[str, Any]:
        extension = parser_hint or Path(path).suffix.lower()
        return self.parse(text, extension=extension)


def _run_parser(parser: ParserFn, text: str, extension: str) -> Dict[str, Any]:
    try:
        parsed = parser(text)
        return ensure_mapping(parsed)
    except ParseError:
        raise
    except Exception as exc:  # pragma: no cover - guarded path
        raise ParseError(f"Failed parsing as {extension}: {exc}") from exc


def _parse_yaml(text: str) -> Dict[str, Any]:
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ParseError(f"Invalid YAML: {exc}") from exc
    return ensure_mapping(loaded)


def _parse_json(text: str) -> Dict[str, Any]:
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"Invalid JSON: {exc}") from exc
    return ensure_mapping(loaded)


def _parse_toml(text: str) -> Dict[str, Any]:
    try:
        loaded = tomllib.loads(text)
    except Exception as exc:
        raise ParseError(f"Invalid TOML: {exc}") from exc
    return ensure_mapping(loaded)


def _parse_ini(text: str) -> Dict[str, Any]:
    parser = configparser.ConfigParser()
    try:
        parser.read_string(text)
    except configparser.Error as exc:
        raise ParseError(f"Invalid INI: {exc}") from exc

    result: Dict[str, Any] = {}
    if parser.defaults():
        result.update({k: coerce_scalar(v) for k, v in parser.defaults().items()})

    for section in parser.sections():
        result[section] = {k: coerce_scalar(v) for k, v in parser.items(section)}

    return result


def _parse_key_value_or_text(text: str) -> Dict[str, Any]:
    lines = text.splitlines()
    result: Dict[str, Any] = {}
    found_kv = False

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith(";"):
            continue
        if "=" not in stripped:
            continue

        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            raise ParseError("Invalid key-value line with empty key")
        try:
            set_by_path(result, key, coerce_scalar(value))
        except ValueError as exc:
            raise ParseError(f"Invalid key path '{key}': {exc}") from exc
        found_kv = True

    if found_kv:
        return result

    # Fallback for plain text payloads.
    stripped_text = text.strip()
    if stripped_text:
        return {"value": stripped_text}
    return {}


def parser_for_extension(registry: ParserRegistry, ext: str) -> Optional[ParserFn]:
    normalized = ext if ext.startswith(".") else f".{ext}"
    return registry.parsers.get(normalized.lower())


def parse_inline_mapping(text: str, extension: str = ".config") -> Dict[str, Any]:
    registry = ParserRegistry.with_defaults()
    return registry.parse(text, extension=extension)


def parse_mapping(content: str, extension: Optional[str] = None) -> Dict[str, Any]:
    registry = ParserRegistry.with_defaults()
    return registry.parse(content, extension=extension)
