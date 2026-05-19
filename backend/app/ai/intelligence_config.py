"""Intelligence runtime configuration loading via config_loader."""

from __future__ import annotations

from typing import Any

from config_loader import ConfigLoader, FileSource, MapSource

from app.config import settings


DEFAULT_INTELLIGENCE_CONFIG: dict[str, Any] = {
    "llm": {
        "models": [
            {
                "model_provider": "groqcloud",
                "model_name": "openai/gpt-oss-20b",
                "model_interface_framework_type": "langchain",
                "temperature": 0.7,
                "streaming": True,
                "tool_calling": True,
                "tools": [],
            },
            {
                "model_provider": "groqcloud",
                "model_name": "openai/gpt-oss-120b",
                "model_interface_framework_type": "langchain",
                "temperature": 0.1,
            },
        ]
    }
}


def _validate_snapshot(data: dict[str, Any]) -> None:
    llm = data.get("llm", {})
    models = llm.get("models", [])
    if not isinstance(models, list) or not models:
        raise ValueError("intelligence config must define llm.models list")
    for idx, model in enumerate(models):
        if not isinstance(model, dict):
            raise ValueError(f"llm.models[{idx}] must be an object")
        for key in ("model_provider", "model_name", "model_interface_framework_type"):
            if key not in model or not model.get(key):
                raise ValueError(f"llm.models[{idx}] missing required key: {key}")


def load_intelligence_config() -> dict[str, Any]:
    """Load defaults + optional override file using config_loader."""
    sources = [MapSource(DEFAULT_INTELLIGENCE_CONFIG)]
    if settings.INTELLIGENCE_CONFIG_PATH:
        sources.append(FileSource(settings.INTELLIGENCE_CONFIG_PATH, required=False))
    loader = ConfigLoader(sources=sources, validator=_validate_snapshot)
    snapshot = loader.load()
    return snapshot.data

