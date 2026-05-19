# logger

`logger` is a lightweight Python logging package built for:

- normal application logs (`debug`, `info`, `warn`, `error`)
- async workloads
- multithreaded workloads
- structured event logs for modern agentic platforms

## Install

```bash
cd /Users/anshlehri/Desktop/personal/agentic_logging_pkg
pip install -e .
```

## Quick start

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
logger.warn("cache miss", key="user:42")
logger.error("request failed", endpoint="/v1/jobs")
```

## Async and sync tracing

```python
import asyncio
from logger import Logger

logger = Logger(level="DEBUG")

@logger.trace("sync_work")
def sync_work(x):
    return x * 2

@logger.trace("async_work")
async def async_work():
    await asyncio.sleep(0.1)
    return "ok"
```

## Agent action logging

```python
from logger import Logger

logger = Logger(name="agent-runtime")

logger.set_context(agent_id="a-123", run_id="r-456", span_id="sp-1")
logger.agent_action(
    "tool_call",
    tool_name="web_search",
    step_id="s-12",
    prompt_tokens=321,
)
```

This emits structured JSON with consistent fields (`agent_id`, `run_id`, `step_id`, `action`, etc.) so logs can be consumed by observability systems and agent orchestration platforms.

## Imports

Use:

- `from logger import Logger`

## Run tests

```bash
pip install -e .[dev]
pytest -q
```
