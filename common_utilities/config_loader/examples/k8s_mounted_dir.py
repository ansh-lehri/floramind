from __future__ import annotations

import os
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, DirectorySource


def main() -> None:
    root = Path(__file__).resolve().parent
    mount_dir = root / "data" / "k8s_mount"

    # Simulate values supplied by pod env.
    os.environ.setdefault("SERVICE_REPLICAS", "5")

    loader = ConfigLoader(
        sources=[
            DirectorySource(str(mount_dir), recursive=False),
        ]
    )
    loader.load()

    print("service.name:", loader.get("service.name"))
    print("service.replicas:", loader.get("service.replicas"))
    print("resources.cpu:", loader.get("resources.cpu"))
    print("resources.memory:", loader.get("resources.memory"))


if __name__ == "__main__":
    main()
