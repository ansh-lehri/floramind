from __future__ import annotations

import asyncio
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, FileSource


async def main() -> None:
    root = Path(__file__).resolve().parent
    data_dir = root / "data" / "basic"

    loader = ConfigLoader(
        sources=[
            FileSource(str(data_dir / "base.yaml")),
            FileSource(str(data_dir / "override.config")),
        ]
    )

    snap = await loader.async_reload()
    app_name = await loader.async_get("app.name")
    db_port = await loader.async_get("db.port")

    print("snapshot.version:", snap.version)
    print("app.name:", app_name)
    print("db.port:", db_port)


if __name__ == "__main__":
    asyncio.run(main())
