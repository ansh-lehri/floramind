from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, FileSource


@dataclass
class DbConfig:
    host: str
    port: int
    url: str


@dataclass
class AppConfig:
    name: str
    debug: bool


def main() -> None:
    root = Path(__file__).resolve().parent
    data_dir = root / "data" / "basic"

    loader = ConfigLoader(
        sources=[
            FileSource(str(data_dir / "base.yaml")),
            FileSource(str(data_dir / "override.config")),
        ]
    )
    loader.load()

    app = loader.bind(AppConfig, path="app")
    db = loader.bind(DbConfig, path="db")

    print("AppConfig:", app)
    print("DbConfig:", db)


if __name__ == "__main__":
    main()
