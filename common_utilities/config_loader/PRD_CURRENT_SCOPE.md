# PRD: Portable Dynamic Config Loader (Current Scope)

## 1. Objective
Build a reusable package that can load dynamic configuration values across deployment environments (local instance, VM, container, Kubernetes pod) without forcing repeated declaration or repeated loading patterns.

## 2. Problem Statement
Applications often duplicate config loading logic across services and runtimes. They need:
- One consistent API for loading config from files, env vars, and runtime maps.
- Support for common config formats.
- Safe concurrent reads in async and multithreaded execution.
- Deterministic source precedence and predictable overrides.

## 3. Scope (In)
- Source abstraction with implementations:
  - `FileSource`
  - `DirectorySource` (Kubernetes mounted config directory support)
  - `EnvSource`
  - `MapSource`
- Parser registry for:
  - `.config`, `.yaml`, `.yml`, `.txt`, `.json`, `.toml`, `.ini`, `.env`
- Multi-source deterministic deep merge.
- Dynamic placeholder resolution using `${...}`.
- Thread-safe immutable snapshots and atomic reload.
- Sync + async-friendly API surface.
- Validation hook.
- Binding/decoding into typed structures (dataclasses and typed containers).
- Polling watcher for reload-on-change.
- Comprehensive tests including edge and concurrency cases.

## 4. Scope (Out)
- Logging integration.
- Secret-manager specific connectors (AWS/GCP/Vault).
- Distributed config propagation.

## 5. Functional Requirements
1. Must parse supported file formats with consistent error taxonomy.
2. Must merge multiple sources in order with later source precedence.
3. Must support nested key access via dotted paths.
4. Must resolve dynamic references safely with cycle detection.
5. Must expose immutable snapshots for read-heavy concurrent workloads.
6. Must provide async wrappers for reload/get/bind.
7. Must avoid redundant loading and binding where possible.
8. Must work without environment-specific assumptions.

## 6. Non-Functional Requirements
- Thread safety for simultaneous reads and reloads.
- Deterministic behavior and precedence.
- Minimal dependencies.
- No logging side effects in current scope.

## 7. API Contract (Current)
- `ConfigLoader(sources, enable_resolution=True, validator=None)`
- `load()`, `reload()`, `async_reload()`
- `snapshot`, `get(path, default)`, `require(path)`
- `bind(model, path=None, strict=False)`
- `decode(path, target, strict=False)`
- `watch(poll_interval, on_update=None)`, `close()`

## 8. Merge + Resolution Rules
- Source order defines precedence; later overrides earlier.
- Dict-to-dict merges are deep; scalar/list replaces target.
- `${env:KEY}` and `${env:KEY:-fallback}` supported.
- `${config:path.to.key}` and `${config:path.to.key:-fallback}` supported.
- Bare `${path.to.key}` treated as config reference.
- Cyclic references must raise deterministic resolution errors.

## 9. Validation
- Optional validator callback receives merged/resolved map.
- Validator can raise validation errors to block snapshot publish.

## 10. Testing Strategy
- Unit coverage: parsers, merge, resolver, binder, snapshot, watcher.
- Edge coverage: malformed files, missing files, empty files, cyclic refs, conflicting types, unknown fields, large nested maps, concurrent read/reload.
- Contract coverage: no-op reload semantics, precedence guarantees, atomic snapshot swaps.

## 11. Success Criteria
- Package can be imported and used in a service with <10 lines of setup.
- Test suite passes with broad edge-case validation.
- Loader works identically whether app runs on a host instance or in Kubernetes.
