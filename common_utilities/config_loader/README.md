# config-loader

A portable dynamic config loader package for instance-based services, container workloads, and Kubernetes pods.

## Highlights
- Load from files, environment variables, and in-memory maps.
- Supports `.config`, `.yaml`, `.yml`, `.txt`, `.json`, `.toml`, `.ini`, `.env`.
- Deterministic multi-source merge with deep merge semantics.
- Dynamic value resolution with `${...}` references.
- Thread-safe immutable snapshots with atomic reloads.
- Works for sync, async, and multithreaded code.
- No logging dependency in current scope.

## Quick Example
```python
from config_loader import ConfigLoader, FileSource, EnvSource

loader = ConfigLoader(
    sources=[
        FileSource("./base.yaml"),
        FileSource("./override.config"),
        EnvSource(prefix="APP_", delimiter="__"),
    ]
)

snapshot = loader.load()
print(snapshot.get("db.host"))
```

## Development
```bash
cd /Users/anshlehri/Desktop/personal/config_loader_pkg
python3 -m pytest
```

## Examples
See runnable examples in:
- `examples/README.md`
