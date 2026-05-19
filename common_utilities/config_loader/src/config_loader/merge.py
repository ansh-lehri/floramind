"""Deep merge operations for config documents."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping

from .utils import deep_copy


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    """Return a new map with `override` merged into `base`.

    Dict values are merged recursively; non-dict values replace the target.
    """

    merged: Dict[str, Any] = deep_copy(dict(base))
    for key, value in override.items():
        if key in merged and isinstance(merged[key], Mapping) and isinstance(value, Mapping):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = deep_copy(value)
    return merged


def merge_documents(documents: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for doc in documents:
        result = deep_merge(result, doc)
    return result
