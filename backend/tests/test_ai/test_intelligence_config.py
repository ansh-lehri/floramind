"""Tests for intelligence config loader integration."""

from pathlib import Path

from app.ai.intelligence_config import load_intelligence_config
from app.config import settings


def test_load_intelligence_config_defaults(monkeypatch):
    monkeypatch.setattr(settings, "INTELLIGENCE_CONFIG_PATH", "")
    cfg = load_intelligence_config()
    models = cfg["llm"]["models"]
    assert len(models) >= 2
    assert models[0]["model_name"] == "openai/gpt-oss-20b"


def test_load_intelligence_config_with_yaml_override(monkeypatch, tmp_path: Path):
    config_path = tmp_path / "intelligence.yaml"
    config_path.write_text(
        "llm:\n"
        "  models:\n"
        "    - model_provider: groqcloud\n"
        "      model_name: custom/model-a\n"
        "      model_interface_framework_type: langchain\n"
        "      temperature: 0.2\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "INTELLIGENCE_CONFIG_PATH", str(config_path))

    cfg = load_intelligence_config()
    models = cfg["llm"]["models"]
    assert len(models) == 1
    assert models[0]["model_name"] == "custom/model-a"

