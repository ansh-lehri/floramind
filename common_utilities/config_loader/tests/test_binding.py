from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

import pytest

from config_loader.binder import bind_mapping
from config_loader.errors import BindError


@dataclass
class Db:
    host: str
    port: int


@dataclass
class Features:
    flags: List[str]
    limits: Dict[str, int]


@dataclass
class Service:
    name: str
    db: Db
    features: Features
    debug: bool = False
    replicas: int = 1


@dataclass
class OptionalModel:
    value: Optional[int] = None


def test_bind_nested_dataclass() -> None:
    payload = {
        "name": "svc",
        "db": {"host": "localhost", "port": "5432"},
        "features": {"flags": ["a", "b"], "limits": {"x": "1"}},
    }
    bound = bind_mapping(payload, Service)

    assert bound == Service(
        name="svc",
        db=Db(host="localhost", port=5432),
        features=Features(flags=["a", "b"], limits={"x": 1}),
        debug=False,
        replicas=1,
    )


def test_bind_missing_required_field_raises() -> None:
    with pytest.raises(BindError):
        bind_mapping({"db": {"host": "x", "port": 1}, "features": {"flags": [], "limits": {}}}, Service)


def test_bind_strict_unknown_fields_raises() -> None:
    payload = {
        "name": "svc",
        "db": {"host": "localhost", "port": 5432},
        "features": {"flags": [], "limits": {}},
        "unknown": 1,
    }
    with pytest.raises(BindError):
        bind_mapping(payload, Service, strict=True)


def test_bind_lenient_ignores_unknown_fields() -> None:
    payload = {
        "name": "svc",
        "db": {"host": "localhost", "port": 5432},
        "features": {"flags": [], "limits": {}},
        "unknown": 1,
    }
    bound = bind_mapping(payload, Service, strict=False)
    assert bound.name == "svc"


def test_bind_bool_coercion() -> None:
    @dataclass
    class Flag:
        enabled: bool

    model = bind_mapping({"enabled": "true"}, Flag)
    assert model.enabled is True


def test_bind_optional_none() -> None:
    model = bind_mapping({"value": None}, OptionalModel)
    assert model.value is None


def test_bind_optional_value() -> None:
    model = bind_mapping({"value": "12"}, OptionalModel)
    assert model.value == 12


def test_bind_invalid_bool_raises() -> None:
    @dataclass
    class Flag:
        enabled: bool

    with pytest.raises(BindError):
        bind_mapping({"enabled": "not-a-bool"}, Flag)


def test_bind_tuple_exact_length() -> None:
    @dataclass
    class TupleModel:
        point: Tuple[int, int]

    model = bind_mapping({"point": ["1", "2"]}, TupleModel)
    assert model.point == (1, 2)


def test_bind_list_type_mismatch_raises() -> None:
    @dataclass
    class ListModel:
        items: List[int]

    with pytest.raises(BindError):
        bind_mapping({"items": "abc"}, ListModel)


def test_bind_direct_dict_generic() -> None:
    payload = {"a": "1", "b": "2"}
    bound = bind_mapping(payload, Dict[str, int])
    assert bound == {"a": 1, "b": 2}
