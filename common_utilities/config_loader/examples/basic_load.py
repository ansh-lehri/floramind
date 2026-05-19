from __future__ import annotations

import os
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, EnvSource, FileSource


def main() -> None:
    root = Path(__file__).resolve().parent
    data_dir = root / "data" / "basic"

    # Example runtime env override.
    os.environ.setdefault("DB_PORT", "7432")
    os.environ.setdefault("APP_DB__HOST", "db.internal")

    loader = ConfigLoader(
        sources=[
            FileSource(str(data_dir / "base.yaml")),
            FileSource(str(data_dir / "override.config")),
            EnvSource(prefix="APP_", delimiter="__"),
        ]
    )

    snapshot = loader.load()
    print("version:", snapshot.version)
    print("app.name:", loader.get("app.name"))
    print("app.debug:", loader.get("app.debug"))
    print("db.host:", loader.get("db.host"))
    print("db.port:", loader.get("db.port"))
    print("db.url:", loader.get("db.url"))
    print("service.timeout:", loader.get("service.timeout"))


if __name__ == "__main__":
    main()
