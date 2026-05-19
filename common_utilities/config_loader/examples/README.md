# Examples

Run examples from the package root:

```bash
cd /Users/anshlehri/Desktop/personal/config_loader_pkg
python3 examples/basic_load.py
python3 examples/typed_bind.py
python3 examples/async_usage.py
python3 examples/k8s_mounted_dir.py
python3 examples/runtime_agnostic.py
python3 examples/watch_reload.py
```

## What each script demonstrates

- `basic_load.py`
  - Merge order across YAML + `.config` + env source.
  - Dynamic placeholders like `${env:DB_PORT:-6432}` and `${db.host}`.

- `typed_bind.py`
  - Bind loaded config into dataclasses (`AppConfig`, `DbConfig`).

- `async_usage.py`
  - Async APIs: `async_reload()` and `async_get()`.

- `k8s_mounted_dir.py`
  - Kubernetes-style mounted config directory via `DirectorySource`.

- `runtime_agnostic.py`
  - Single runtime-stable source chain for local instance and Kubernetes.
  - Optional local file + optional mount dir + env overrides.
  - Set `CONFIG_MOUNT_DIR` to point at your mounted directory path.

- `watch_reload.py`
  - Polling watcher that reloads automatically when file content changes.
