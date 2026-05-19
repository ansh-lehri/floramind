from __future__ import annotations

import pytest

from config_loader.errors import ParseError
from config_loader.parsers import ParserRegistry, parse_mapping


def test_yaml_parse() -> None:
    parsed = parse_mapping("a: 1\nb:\n  c: true\n", extension=".yaml")
    assert parsed == {"a": 1, "b": {"c": True}}


def test_yml_parse() -> None:
    registry = ParserRegistry.with_defaults()
    parsed = registry.parse("hello: world", extension=".yml")
    assert parsed == {"hello": "world"}


def test_json_parse() -> None:
    parsed = parse_mapping('{"name": "svc", "port": 8080}', extension="json")
    assert parsed == {"name": "svc", "port": 8080}


def test_toml_parse() -> None:
    parsed = parse_mapping("[db]\nhost='localhost'\nport=5432\n", extension=".toml")
    assert parsed == {"db": {"host": "localhost", "port": 5432}}


def test_ini_parse() -> None:
    parsed = parse_mapping("[server]\nport=9000\nssl=true\n", extension=".ini")
    assert parsed == {"server": {"port": 9000, "ssl": True}}


def test_config_parse_key_values() -> None:
    parsed = parse_mapping("a=1\nb=true\nname=svc\n", extension=".config")
    assert parsed == {"a": 1, "b": True, "name": "svc"}


def test_txt_parse_plain_text_fallback() -> None:
    parsed = parse_mapping("free-form-not-key-value", extension=".txt")
    assert parsed == {"value": "free-form-not-key-value"}


def test_empty_text_parse_returns_empty_mapping() -> None:
    parsed = parse_mapping("\n\n", extension=".txt")
    assert parsed == {}


def test_parse_unknown_extension_uses_sniffing() -> None:
    registry = ParserRegistry.with_defaults()
    parsed = registry.parse('{"x": 1}', extension=".unknown")
    assert parsed == {"x": 1}


def test_parse_invalid_json_raises() -> None:
    with pytest.raises(ParseError):
        parse_mapping('{"x":', extension=".json")


def test_parse_non_mapping_root_raises() -> None:
    with pytest.raises(ParseError):
        parse_mapping("[1,2,3]", extension=".json")


def test_key_value_parser_ignores_comments() -> None:
    parsed = parse_mapping("# c1\n; c2\na=1\n", extension=".config")
    assert parsed == {"a": 1}


def test_key_value_parser_empty_key_raises() -> None:
    with pytest.raises(ParseError):
        parse_mapping("=1\n", extension=".config")


def test_registry_custom_parser() -> None:
    registry = ParserRegistry.with_defaults()

    def custom(text: str) -> dict[str, object]:
        return {"raw": text.strip()}

    registry.register(".custom", custom)
    parsed = registry.parse("  abc  ", extension=".custom")
    assert parsed == {"raw": "abc"}


def test_dotless_extension_supported() -> None:
    registry = ParserRegistry.with_defaults()
    parsed = registry.parse("x=1", extension="config")
    assert parsed == {"x": 1}
