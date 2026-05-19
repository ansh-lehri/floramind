# Fixes: 2026-04-01

This note summarizes recent behavior fixes that may affect package users.

## 1) Snapshot immutability is now enforced

- `ConfigSnapshot.data` is now deep-frozen.
- External mutation of `loader.snapshot.data` is no longer possible.
- This preserves snapshot integrity and avoids accidental state corruption.

User impact:
- Code that tried mutating `snapshot.data` will now fail with `TypeError`.
- Use source updates + `reload()` to change config instead of mutating snapshots.

## 2) Thread-safety improvement for `bind()` cache

- `bind()` cache access is now synchronized with loader locking.
- Prevents race conditions between concurrent `bind()` and `reload()` calls.

User impact:
- More stable behavior under concurrent access.
- No API changes required.

## 3) Environment placeholders refresh on reload

- When no explicit `resolver_env` is provided, `${env:...}` now reads current `os.environ` at resolve time.
- `reload()` now picks up environment variable changes in long-running processes.

User impact:
- Runtime env changes are now reflected after `reload()`.
- If you need fixed env behavior, pass explicit `resolver_env` to `ConfigLoader`.

## 4) Internal copy behavior hardened

- Deep-copy utility now supports immutable mapping wrappers used by snapshots.

User impact:
- No action required; this prevents internal copy errors for nested values.
