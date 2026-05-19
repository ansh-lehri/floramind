"""Utility helpers for dictionary path and coercion operations."""

from __future__ import annotations

import copy
from typing import Any, Dict, Iterable, List, Mapping


MISSING = object()


def deep_copy(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): deep_copy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [deep_copy(v) for v in value]
    if isinstance(value, tuple):
        return tuple(deep_copy(v) for v in value)
    return copy.deepcopy(value)


def ensure_mapping(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return {str(k): deep_copy(v) for k, v in value.items()}
    raise TypeError("Expected mapping-like value")


def path_parts(path: str) -> List[str]:
    if not path:
        return []
    return [part for part in path.split(".") if part]


def get_by_path(data: Mapping[str, Any], path: str, default: Any = MISSING) -> Any:
    if not path:
        return data
    current: Any = data
    for part in path_parts(path):
        if isinstance(current, Mapping) and part in current:
            current = current[part]
        else:
            if default is MISSING:
                raise KeyError(path)
            return default
    return current


def set_by_path(data: Dict[str, Any], path: str, value: Any) -> None:
    parts = path_parts(path)
    if not parts:
        raise ValueError("Path cannot be empty for set_by_path")
    current: Dict[str, Any] = data
    for part in parts[:-1]:
        next_obj = current.get(part)
        if not isinstance(next_obj, dict):
            next_obj = {}
            current[part] = next_obj
        current = next_obj
    current[parts[-1]] = value


def flatten_mapping(data: Mapping[str, Any], prefix: str = "") -> Iterable[tuple[str, Any]]:
    for key, value in data.items():
        current_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            for item in flatten_mapping(value, current_key):
                yield item
        else:
            yield current_key, value


def coerce_scalar(value: str) -> Any:
    stripped = value.strip()
    lowered = stripped.lower()
    if lowered in {"true", "yes", "on"}:
        return True
    if lowered in {"false", "no", "off"}:
        return False
    if lowered in {"null", "none", "~"}:
        return None

    # int
    if stripped and stripped[0] in {"+", "-"}:
        int_candidate = stripped[1:]
    else:
        int_candidate = stripped
    if int_candidate.isdigit():
        try:
            return int(stripped)
        except ValueError:
            pass

    # float
    try:
        if any(c in stripped for c in (".", "e", "E")):
            return float(stripped)
    except ValueError:
        pass

    return stripped
