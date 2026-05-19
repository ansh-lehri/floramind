"""Dynamic placeholder resolution for config values."""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Mapping, MutableMapping, Sequence

from .errors import ResolutionError
from .utils import MISSING, deep_copy, get_by_path

_PLACEHOLDER = re.compile(r"\$\{([^{}]+)\}")


class ConfigResolver:
    """Resolves `${...}` placeholders in config objects."""

    def __init__(self, env: Mapping[str, str] | None = None, max_string_passes: int = 20) -> None:
        self._env_override = None if env is None else dict(env)
        self._max_string_passes = max_string_passes

    def _env_map(self) -> Mapping[str, str]:
        return os.environ if self._env_override is None else self._env_override

    def resolve(self, data: Mapping[str, Any]) -> Dict[str, Any]:
        root = deep_copy(dict(data))
        cache: Dict[str, Any] = {}
        return self._resolve_node(root, root, "", [], cache)

    def _resolve_node(
        self,
        node: Any,
        root: Mapping[str, Any],
        current_path: str,
        stack: list[str],
        cache: MutableMapping[str, Any],
    ) -> Any:
        if isinstance(node, Mapping):
            output: Dict[str, Any] = {}
            for key, value in node.items():
                key_str = str(key)
                child_path = f"{current_path}.{key_str}" if current_path else key_str
                output[key_str] = self._resolve_node(value, root, child_path, stack, cache)
            return output

        if isinstance(node, Sequence) and not isinstance(node, (str, bytes, bytearray)):
            output = []
            for index, item in enumerate(node):
                child_path = f"{current_path}[{index}]" if current_path else f"[{index}]"
                output.append(self._resolve_node(item, root, child_path, stack, cache))
            return output

        if isinstance(node, str):
            return self._resolve_string(node, root, current_path, stack, cache)

        return deep_copy(node)

    def _resolve_string(
        self,
        value: str,
        root: Mapping[str, Any],
        current_path: str,
        stack: list[str],
        cache: MutableMapping[str, Any],
    ) -> Any:
        resolved: Any = value
        for _ in range(self._max_string_passes):
            if not isinstance(resolved, str):
                return resolved

            matches = list(_PLACEHOLDER.finditer(resolved))
            if not matches:
                return resolved

            if len(matches) == 1 and matches[0].span() == (0, len(resolved)):
                expr = matches[0].group(1)
                resolved = self._resolve_expression(expr, root, current_path, stack, cache)
                continue

            pieces: list[str] = []
            last_end = 0
            for match in matches:
                pieces.append(resolved[last_end : match.start()])
                expr = match.group(1)
                replacement = self._resolve_expression(expr, root, current_path, stack, cache)
                pieces.append("" if replacement is None else str(replacement))
                last_end = match.end()
            pieces.append(resolved[last_end:])
            resolved = "".join(pieces)

        raise ResolutionError(
            f"Exceeded max placeholder passes while resolving path '{current_path}'"
        )

    def _resolve_expression(
        self,
        expr: str,
        root: Mapping[str, Any],
        current_path: str,
        stack: list[str],
        cache: MutableMapping[str, Any],
    ) -> Any:
        expression = expr.strip()
        key_expr, fallback = self._split_fallback(expression)

        if ":" in key_expr:
            kind, target = key_expr.split(":", 1)
            kind = kind.strip().lower()
            target = target.strip()
        else:
            kind = "config"
            target = key_expr.strip()

        if not target and kind != "literal":
            raise ResolutionError(f"Invalid placeholder expression '{expr}'")

        if kind == "env":
            env_map = self._env_map()
            if target in env_map:
                return env_map[target]
            return self._fallback_or_error(fallback, expr, root, current_path, stack, cache)

        if kind == "config":
            try:
                return self._resolve_config_path(target, root, stack, cache)
            except (KeyError, ResolutionError):
                return self._fallback_or_error(fallback, expr, root, current_path, stack, cache)

        if kind == "literal":
            return target

        raise ResolutionError(f"Unsupported placeholder type '{kind}' in '{expr}'")

    def _resolve_config_path(
        self,
        target: str,
        root: Mapping[str, Any],
        stack: list[str],
        cache: MutableMapping[str, Any],
    ) -> Any:
        if target in cache:
            return deep_copy(cache[target])

        if target in stack:
            cycle = " -> ".join(stack + [target])
            raise ResolutionError(f"Config reference cycle detected: {cycle}")

        raw = get_by_path(root, target)
        stack.append(target)
        try:
            resolved = self._resolve_node(raw, root, target, stack, cache)
        finally:
            stack.pop()

        cache[target] = deep_copy(resolved)
        return resolved

    def _split_fallback(self, expression: str) -> tuple[str, Any]:
        if ":-" not in expression:
            return expression, MISSING
        key_expr, fallback = expression.split(":-", 1)
        return key_expr.strip(), fallback

    def _fallback_or_error(
        self,
        fallback: Any,
        expression: str,
        root: Mapping[str, Any],
        current_path: str,
        stack: list[str],
        cache: MutableMapping[str, Any],
    ) -> Any:
        if fallback is MISSING:
            raise ResolutionError(
                f"Unable to resolve placeholder '{expression}' at path '{current_path}'"
            )
        if isinstance(fallback, str) and _PLACEHOLDER.search(fallback):
            return self._resolve_string(fallback, root, current_path, stack, cache)
        return fallback


def resolve_dynamic_values(data: Mapping[str, Any], env: Mapping[str, str] | None = None) -> Dict[str, Any]:
    resolver = ConfigResolver(env=env)
    return resolver.resolve(data)
