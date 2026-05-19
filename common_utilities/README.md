# Common Utilities

Shared Python infrastructure used across FloraMind's Python packages. Contains two independently installable sub-packages: a multi-source config loader and a structured logger built for async, multithreaded, and agentic workloads.

---

## PYTHONPATH

This folder is the root of the Python import tree. All imports are relative to `common_utilities/` — not to the monorepo root.

```bash
PYTHONPATH=/path/to/FloraMind/common_utilities python your_script.py
```

Each sub-package can also be installed as an editable package:

```bash
pip install -e common_utilities/config_loader
pip install -e common_utilities/logger
```

---

## Sub-packages

### `config_loader/`

Portable dynamic config loader for services, containers, and Kubernetes pods.

- Load from files (`.yaml`, `.json`, `.toml`, `.env`, `.ini`, `.config`, `.txt`), environment variables, and in-memory maps
- Deterministic multi-source merge with deep merge semantics
- Dynamic value resolution via `${...}` references
- Thread-safe immutable snapshots with atomic reloads
- Works in sync, async, and multithreaded contexts

```python
from config_loader import ConfigLoader, FileSource, EnvSource

loader = ConfigLoader(
    sources=[
        FileSource("./base.yaml"),
        FileSource("./override.config"),
        EnvSource(prefix="APP_", delimiter="__"),
    ]
)

snapshot = loader.load()
print(snapshot.get("db.host"))
```

### `logger/`

Lightweight structured logger for application logs, async workloads, and agent action tracing.

```python
from logger import Logger, FileHandler, JsonFormatter

logger = Logger(
    name="my-service",
    level="DEBUG",
    handlers=[FileHandler("app.log")],
    formatter=JsonFormatter(),
    use_queue=True,   # non-blocking, thread-safe dispatch
)

logger.info("service started", port=8080)
```

Agent action logging emits structured JSON with consistent fields (`agent_id`, `run_id`, `step_id`, `action`, etc.) consumable by observability systems:

```python
logger.set_context(agent_id="a-123", run_id="r-456", span_id="sp-1")
logger.agent_action("tool_call", tool_name="web_search", prompt_tokens=321)
```

`@logger.trace("span_name")` works on both sync and async functions.

---

## Development

```bash
# Install a sub-package in editable mode with dev dependencies
cd config_loader && pip install -e ".[dev]"
cd logger && pip install -e ".[dev]"

# Run tests
pytest config_loader/tests/
pytest logger/tests/
```
