"""Immutable snapshot container."""

from __future__ import annotations

import time
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

from .utils import MISSING, deep_copy, get_by_path


@dataclass(frozen=True)
class ConfigSnapshot:
    data: Mapping[str, Any]
    version: int
    created_at: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", _deep_freeze_mapping(self.data))

    @classmethod
    def empty(cls) -> "ConfigSnapshot":
        return cls(data={}, version=0, created_at=time.time())

    def get(self, path: str = "", default: Any = MISSING) -> Any:
        try:
            value = get_by_path(self.data, path, default=default)
        except KeyError:
            if default is MISSING:
                raise
            return default
        return deep_copy(value)

    def require(self, path: str) -> Any:
        return self.get(path)

    def to_dict(self) -> dict[str, Any]:
        return deep_copy(dict(self.data))


def _deep_freeze_mapping(data: Mapping[str, Any]) -> Mapping[str, Any]:
    frozen = {str(key): _deep_freeze_value(value) for key, value in data.items()}
    return MappingProxyType(frozen)


def _deep_freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _deep_freeze_mapping(value)
    if isinstance(value, list):
        return tuple(_deep_freeze_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_deep_freeze_value(item) for item in value)
    return deep_copy(value)
