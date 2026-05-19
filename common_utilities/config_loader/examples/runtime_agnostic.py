from __future__ import annotations

import os
from pathlib import Path

import _bootstrap  # noqa: F401
from config_loader import ConfigLoader, DirectorySource, EnvSource, FileSource


def detect_runtime() -> str:
    if os.environ.get("KUBERNETES_SERVICE_HOST"):
        return "kubernetes"
    if Path("/var/run/secrets/kubernetes.io/serviceaccount").exists():
        return "kubernetes"
    return "local"


def main() -> None:
    root = Path(__file__).resolve().parent
    data_dir = root / "data" / "basic"

    runtime = detect_runtime()

    # Stable source chain across environments.
    # - required defaults file
    # - optional local override file
    # - optional mounted directory (e.g., ConfigMap/Secret in Kubernetes)
    # - env overrides at highest priority
    mount_dir = Path(os.environ.get("CONFIG_MOUNT_DIR", "/etc/app-config"))

    os.environ.setdefault("APP_DB__HOST", "runtime.internal")

    loader = ConfigLoader(
        sources=[
            FileSource(str(data_dir / "base.yaml")),
            FileSource(str(data_dir / "override.config"), required=False),
            DirectorySource(str(mount_dir), required=False),
            EnvSource(prefix="APP_", delimiter="__"),
        ]
    )

    snapshot = loader.load()

    print("runtime:", runtime)
    print("mount_dir:", str(mount_dir), "exists:", mount_dir.exists())
    print("snapshot.version:", snapshot.version)
    print("app.name:", loader.get("app.name"))
    print("app.debug:", loader.get("app.debug"))
    print("db.host:", loader.get("db.host"))
    print("db.port:", loader.get("db.port"))
    print("db.url:", loader.get("db.url"))


if __name__ == "__main__":
    main()
