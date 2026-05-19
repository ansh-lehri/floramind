import asyncio
import json
import threading

from logger import Logger


class InMemoryHandler:
    def __init__(self):
        self.lines = []
        self._lock = threading.Lock()

    def emit(self, record, formatter):
        with self._lock:
            self.lines.append(formatter.format(record))

    def close(self):
        return None


def test_info_log_written():
    handler = InMemoryHandler()
    logger = Logger(name="t", handlers=[handler], use_queue=False)
    logger.info("hello", service="x")
    assert len(handler.lines) == 1
    payload = json.loads(handler.lines[0])
    assert payload["level"] == "INFO"
    assert payload["message"] == "hello"
    assert payload["data"]["service"] == "x"


def test_threaded_logging():
    handler = InMemoryHandler()
    logger = Logger(name="t", handlers=[handler], use_queue=True)

    def worker(idx):
        logger.info("thread event", idx=idx)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    logger.flush()
    logger.close()

    assert len(handler.lines) == 50


def test_async_logging():
    handler = InMemoryHandler()
    logger = Logger(name="t", handlers=[handler], use_queue=True)

    async def run():
        await asyncio.gather(*(logger.alog("INFO", f"a{i}") for i in range(20)))

    asyncio.run(run())
    logger.flush()
    logger.close()
    assert len(handler.lines) == 20


def test_trace_sync_and_error():
    handler = InMemoryHandler()
    logger = Logger(name="t", level="DEBUG", handlers=[handler], use_queue=False)

    @logger.trace("sum_fn")
    def sum_fn(a, b):
        return a + b

    @logger.trace("bad_fn")
    def bad_fn():
        raise RuntimeError("boom")

    assert sum_fn(1, 2) == 3
    try:
        bad_fn()
    except RuntimeError:
        pass

    messages = [json.loads(x)["message"] for x in handler.lines]
    assert any("sum_fn started" == m for m in messages)
    assert any("sum_fn completed" == m for m in messages)
    assert any("bad_fn failed" == m for m in messages)


def test_agent_context_and_action():
    handler = InMemoryHandler()
    logger = Logger(name="t", handlers=[handler], use_queue=False)
    logger.set_context(agent_id="agent-1", run_id="run-1")
    logger.agent_action("tool_call", tool_name="search", step_id="s-1")

    payload = json.loads(handler.lines[0])
    assert payload["event"] == "agent_action"
    assert payload["data"]["agent_id"] == "agent-1"
    assert payload["data"]["run_id"] == "run-1"
    assert payload["data"]["action"] == "tool_call"
    assert payload["data"]["tool_name"] == "search"


