"""Type binding utilities for config snapshots."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple, Type, TypeVar, Union, get_args, get_origin, get_type_hints

from .errors import BindError
from .utils import deep_copy

T = TypeVar("T")


def bind_mapping(data: Mapping[str, Any], model: Type[T], strict: bool = False) -> T:
    try:
        return _decode_value(data, model, strict)
    except BindError:
        raise
    except Exception as exc:  # pragma: no cover - safety net
        raise BindError(str(exc)) from exc


def _decode_value(value: Any, target_type: Any, strict: bool) -> Any:
    if target_type in (Any, object):
        return deep_copy(value)

    if target_type is None or target_type is type(None):
        if value is None:
            return None
        raise BindError(f"Expected None, got {type(value).__name__}")

    origin = get_origin(target_type)
    args = get_args(target_type)

    if origin is Union:
        last_error: Exception | None = None
        for member in args:
            try:
                return _decode_value(value, member, strict)
            except Exception as exc:
                last_error = exc
        raise BindError(f"Value {value!r} does not match union type {target_type}: {last_error}")

    if dataclasses.is_dataclass(target_type):
        return _decode_dataclass(value, target_type, strict)

    if origin in (list, List):
        if not isinstance(value, list):
            raise BindError(f"Expected list, got {type(value).__name__}")
        item_type = args[0] if args else Any
        return [_decode_value(item, item_type, strict) for item in value]

    if origin in (tuple, Tuple):
        if not isinstance(value, tuple) and not isinstance(value, list):
            raise BindError(f"Expected tuple/list, got {type(value).__name__}")
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_decode_value(item, args[0], strict) for item in value)
        if args and len(value) != len(args):
            raise BindError(f"Tuple length mismatch: expected {len(args)}, got {len(value)}")
        if not args:
            return tuple(value)
        return tuple(_decode_value(item, expected, strict) for item, expected in zip(value, args))

    if origin in (dict, Dict, Mapping):
        if not isinstance(value, Mapping):
            raise BindError(f"Expected mapping, got {type(value).__name__}")
        key_type = args[0] if args else Any
        value_type = args[1] if len(args) > 1 else Any
        output = {}
        for k, v in value.items():
            output[_decode_value(k, key_type, strict)] = _decode_value(v, value_type, strict)
        return output

    if target_type is bool:
        return _to_bool(value)
    if target_type is int:
        if isinstance(value, bool):
            raise BindError("Boolean cannot be coerced to int")
        return int(value)
    if target_type is float:
        return float(value)
    if target_type is str:
        return str(value)
    if target_type is Path:
        return Path(str(value))

    # Best effort fallback for plain classes accepting **kwargs.
    if isinstance(value, Mapping) and hasattr(target_type, "__annotations__"):
        try:
            return target_type(**dict(value))
        except Exception as exc:
            raise BindError(f"Failed constructing {target_type}: {exc}") from exc

    # Last resort direct constructor call.
    try:
        return target_type(value)
    except Exception as exc:
        raise BindError(f"Cannot coerce {value!r} to {target_type}: {exc}") from exc


def _decode_dataclass(value: Any, target_type: Any, strict: bool) -> Any:
    if not isinstance(value, Mapping):
        raise BindError(f"Expected mapping for dataclass {target_type.__name__}")

    input_map = dict(value)
    field_defs = dataclasses.fields(target_type)
    type_hints = get_type_hints(target_type)
    output: Dict[str, Any] = {}
    known_fields = {f.name for f in field_defs}

    for field_def in field_defs:
        field_type = type_hints.get(field_def.name, field_def.type)
        if field_def.name in input_map:
            output[field_def.name] = _decode_value(
                input_map[field_def.name],
                field_type,
                strict,
            )
            continue

        if field_def.default is not dataclasses.MISSING:
            output[field_def.name] = field_def.default
            continue

        if field_def.default_factory is not dataclasses.MISSING:  # type: ignore[attr-defined]
            output[field_def.name] = field_def.default_factory()  # type: ignore[misc]
            continue

        raise BindError(f"Missing required field '{field_def.name}' for {target_type.__name__}")

    if strict:
        extras = set(input_map.keys()) - known_fields
        if extras:
            raise BindError(
                f"Unknown fields for {target_type.__name__}: {', '.join(sorted(extras))}"
            )

    return target_type(**output)


def _to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "y", "on"}:
            return True
        if lowered in {"false", "0", "no", "n", "off"}:
            return False
    raise BindError(f"Cannot coerce {value!r} to bool")
