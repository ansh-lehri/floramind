"""Polling watcher for config loader reloads."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .errors import WatchError
from .sources import source_signature

if False:  # pragma: no cover
    from .loader import ConfigLoader


@dataclass
class WatchHandle:
    """Represents an active watcher thread."""

    stop_event: threading.Event
    thread: threading.Thread
    last_error: Optional[BaseException] = None

    def stop(self) -> None:
        self.stop_event.set()

    def join(self, timeout: Optional[float] = None) -> None:
        self.thread.join(timeout=timeout)

    @property
    def alive(self) -> bool:
        return self.thread.is_alive()


class ConfigWatcher:
    """Background poller that reloads a loader when sources change."""

    def __init__(
        self,
        loader: "ConfigLoader",
        poll_interval: float = 1.0,
        on_update: Optional[Callable[[object], None]] = None,
    ) -> None:
        if poll_interval <= 0:
            raise WatchError("poll_interval must be > 0")

        self._loader = loader
        self._poll_interval = poll_interval
        self._on_update = on_update

    def start(self) -> WatchHandle:
        stop_event = threading.Event()
        handle = WatchHandle(stop_event=stop_event, thread=None)  # type: ignore[arg-type]

        def _run() -> None:
            previous_signature = source_signature(self._loader.sources)
            while not stop_event.is_set():
                try:
                    current_signature = source_signature(self._loader.sources)
                    if current_signature != previous_signature:
                        snapshot = self._loader.reload()
                        previous_signature = current_signature
                        if self._on_update is not None:
                            self._on_update(snapshot)
                except BaseException as exc:  # capture for calling code to inspect
                    handle.last_error = exc
                stop_event.wait(self._poll_interval)

        thread = threading.Thread(target=_run, daemon=True, name="config-loader-watcher")
        handle.thread = thread
        thread.start()
        return handle
