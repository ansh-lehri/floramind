from __future__ import annotations

import shutil
import time
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, FileSource


def main() -> None:
    root = Path(__file__).resolve().parent
    source_cfg = root / "data" / "basic" / "override.config"
    temp_cfg = root / "data" / "basic" / "watch_demo.config"

    shutil.copyfile(source_cfg, temp_cfg)

    loader = ConfigLoader([FileSource(str(temp_cfg))], enable_resolution=False)
    loader.load()

    print("before:", loader.get("service.timeout"))

    updates = []

    def on_update(snapshot) -> None:
        updates.append(snapshot.version)
        print("updated version:", snapshot.version, "timeout:", snapshot.get("service.timeout"))

    handle = loader.watch(poll_interval=0.1, on_update=on_update)
    try:
        time.sleep(0.2)
        temp_cfg.write_text("service.timeout=99\n", encoding="utf-8")
        deadline = time.time() + 3
        while time.time() < deadline and not updates:
            time.sleep(0.05)
    finally:
        handle.stop()
        handle.join(timeout=1.0)
        temp_cfg.unlink(missing_ok=True)

    print("after:", loader.get("service.timeout"))


if __name__ == "__main__":
    main()
