from __future__ import annotations

import asyncio
import contextvars
import inspect
import json
import queue
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, Optional


LEVELS = {
    "DEBUG": 10,
    "INFO": 20,
    "WARN": 30,
    "WARNING": 30,
    "ERROR": 40,
}


_agent_context: contextvars.ContextVar[Dict[str, Any]] = contextvars.ContextVar(
    "agent_context", default={}
)


def _utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class LogRecord:
    timestamp: str
    level: str
    logger: str
    message: str
    event: str
    data: Dict[str, Any]
    error: Optional[Dict[str, Any]] = None

    def as_dict(self) -> Dict[str, Any]:
        payload = {
            "timestamp": self.timestamp,
            "level": self.level,
            "logger": self.logger,
            "message": self.message,
            "event": self.event,
            "data": self.data,
        }
        if self.error is not None:
            payload["error"] = self.error
        return payload


class Formatter:
    def format(self, record: LogRecord) -> str:
        raise NotImplementedError


class JsonFormatter(Formatter):
    def format(self, record: LogRecord) -> str:
        return json.dumps(record.as_dict(), ensure_ascii=True, default=str)


class TextFormatter(Formatter):
    def format(self, record: LogRecord) -> str:
        base = (
            f"[{record.timestamp}] [{record.level}] "
            f"{record.logger}: {record.message}"
        )
        if record.event and record.event != "log":
            base += f" event={record.event}"
        if record.data:
            data_pairs = ", ".join(f"{k}={v!r}" for k, v in sorted(record.data.items()))
            base += f" data={{ {data_pairs} }}"
        if record.error:
            base += f" error={record.error!r}"
        return base


class Handler:
    def emit(self, record: LogRecord, formatter: Formatter) -> None:
        raise NotImplementedError

    def close(self) -> None:
        return None


class ConsoleHandler(Handler):
    def __init__(self, stream: Any = None) -> None:
        import sys

        self.stream = stream or sys.stdout
        self._lock = threading.Lock()

    def emit(self, record: LogRecord, formatter: Formatter) -> None:
        line = formatter.format(record)
        with self._lock:
            self.stream.write(line + "\n")
            self.stream.flush()


class FileHandler(Handler):
    def __init__(self, path: str) -> None:
        self.path = path
        self._fp = open(path, "a", encoding="utf-8")
        self._lock = threading.Lock()

    def emit(self, record: LogRecord, formatter: Formatter) -> None:
        line = formatter.format(record)
        with self._lock:
            self._fp.write(line + "\n")
            self._fp.flush()

    def close(self) -> None:
        with self._lock:
            self._fp.close()


class Logger:
    def __init__(
        self,
        name: str = "app",
        level: str = "INFO",
        handlers: Optional[Iterable[Handler]] = None,
        formatter: Optional[Formatter] = None,
        use_queue: bool = True,
        queue_maxsize: int = 10000,
    ) -> None:
        self.name = name
        self.level = level.upper()
        self.handlers = list(handlers) if handlers else [ConsoleHandler()]
        self.formatter = formatter or JsonFormatter()
        self.use_queue = use_queue
        self._lock = threading.Lock()
        self._queue: "queue.Queue[Optional[LogRecord]]" = queue.Queue(
            maxsize=queue_maxsize
        )
        self._worker: Optional[threading.Thread] = None
        self._running = False

        if self.use_queue:
            self._start_worker()

    def _start_worker(self) -> None:
        self._running = True
        self._worker = threading.Thread(target=self._consume, daemon=True)
        self._worker.start()

    def _consume(self) -> None:
        while self._running:
            item = self._queue.get()
            if item is None:
                break
            self._dispatch(item)

    def _dispatch(self, record: LogRecord) -> None:
        for handler in self.handlers:
            handler.emit(record, self.formatter)

    def _can_log(self, level: str) -> bool:
        return LEVELS[level] >= LEVELS.get(self.level, 20)

    def set_context(self, **context: Any) -> None:
        existing = dict(_agent_context.get())
        existing.update(context)
        _agent_context.set(existing)

    def clear_context(self) -> None:
        _agent_context.set({})

    def with_context(self, **context: Any):
        logger = self

        class _ContextManager:
            def __enter__(self):
                self.prev = dict(_agent_context.get())
                next_ctx = dict(self.prev)
                next_ctx.update(context)
                _agent_context.set(next_ctx)
                return logger

            def __exit__(self, exc_type, exc, tb):
                _agent_context.set(self.prev)
                return False

        return _ContextManager()

    def log(
        self,
        level: str,
        message: str,
        event: str = "log",
        data: Optional[Dict[str, Any]] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        lvl = level.upper()
        if lvl == "WARNING":
            lvl = "WARN"
        if lvl not in LEVELS:
            raise ValueError(f"Unknown log level: {level}")
        if not self._can_log(lvl):
            return

        merged_data = dict(_agent_context.get())
        if data:
            merged_data.update(data)

        error_payload = None
        if error is not None:
            error_payload = {
                "type": type(error).__name__,
                "message": str(error),
                "traceback": "".join(
                    traceback.format_exception(type(error), error, error.__traceback__)
                ).strip(),
            }

        record = LogRecord(
            timestamp=_utc_timestamp(),
            level=lvl,
            logger=self.name,
            message=message,
            event=event,
            data=merged_data,
            error=error_payload,
        )

        if self.use_queue:
            self._queue.put(record)
        else:
            with self._lock:
                self._dispatch(record)

    def debug(self, message: str, **data: Any) -> None:
        self.log("DEBUG", message, data=data)

    def info(self, message: str, **data: Any) -> None:
        self.log("INFO", message, data=data)

    def warn(self, message: str, **data: Any) -> None:
        self.log("WARN", message, data=data)

    def error(self, message: str, **data: Any) -> None:
        self.log("ERROR", message, data=data)

    def exception(self, message: str, exc: BaseException, **data: Any) -> None:
        self.log("ERROR", message, data=data, error=exc)

    def agent_action(
        self,
        action: str,
        message: str = "",
        status: str = "ok",
        **data: Any,
    ) -> None:
        payload = {"action": action, "status": status}
        payload.update(data)
        self.log("INFO", message or f"Agent action: {action}", event="agent_action", data=payload)

    def trace(self, name: Optional[str] = None):
        logger = self

        def decorator(fn: Callable[..., Any]):
            if inspect.iscoroutinefunction(fn):

                async def async_wrapper(*args: Any, **kwargs: Any):
                    call_name = name or fn.__name__
                    start = time.perf_counter()
                    logger.log("DEBUG", f"{call_name} started", event="call_start")
                    try:
                        result = await fn(*args, **kwargs)
                    except Exception as exc:
                        elapsed = (time.perf_counter() - start) * 1000.0
                        logger.log(
                            "ERROR",
                            f"{call_name} failed",
                            event="call_end",
                            data={"duration_ms": round(elapsed, 3), "status": "error"},
                            error=exc,
                        )
                        raise
                    elapsed = (time.perf_counter() - start) * 1000.0
                    logger.log(
                        "DEBUG",
                        f"{call_name} completed",
                        event="call_end",
                        data={"duration_ms": round(elapsed, 3), "status": "ok"},
                    )
                    return result

                return async_wrapper

            def sync_wrapper(*args: Any, **kwargs: Any):
                call_name = name or fn.__name__
                start = time.perf_counter()
                logger.log("DEBUG", f"{call_name} started", event="call_start")
                try:
                    result = fn(*args, **kwargs)
                except Exception as exc:
                    elapsed = (time.perf_counter() - start) * 1000.0
                    logger.log(
                        "ERROR",
                        f"{call_name} failed",
                        event="call_end",
                        data={"duration_ms": round(elapsed, 3), "status": "error"},
                        error=exc,
                    )
                    raise
                elapsed = (time.perf_counter() - start) * 1000.0
                logger.log(
                    "DEBUG",
                    f"{call_name} completed",
                    event="call_end",
                    data={"duration_ms": round(elapsed, 3), "status": "ok"},
                )
                return result

            return sync_wrapper

        return decorator

    async def alog(
        self,
        level: str,
        message: str,
        event: str = "log",
        data: Optional[Dict[str, Any]] = None,
        error: Optional[BaseException] = None,
    ) -> None:
        await asyncio.to_thread(self.log, level, message, event, data, error)

    def flush(self, timeout: float = 2.0) -> None:
        if not self.use_queue:
            return
        deadline = time.time() + timeout
        while (not self._queue.empty()) and time.time() < deadline:
            time.sleep(0.01)

    def close(self) -> None:
        if self.use_queue:
            self._running = False
            self._queue.put(None)
            if self._worker is not None:
                self._worker.join(timeout=1.0)
        for handler in self.handlers:
            handler.close()
