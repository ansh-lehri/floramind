# PRD: Logger v0.1 (Current Scope)

## Objective

Provide a lightweight Python logger for standard application logs and agentic runtime events with async + multithreaded safety.

## In Scope (Implemented)

- Standard levels: `debug`, `info`, `warn`, `error`, `exception`
- Structured JSON output (`JsonFormatter`) and readable text output (`TextFormatter`)
- Handlers:
  - `ConsoleHandler`
  - `FileHandler`
  - custom pluggable handler interface
- Concurrency support:
  - thread-safe writes
  - optional background queue worker (`use_queue=True`)
- Async compatibility:
  - `alog(...)` for async log calls
  - context propagation via `contextvars`
- Function tracing:
  - `@logger.trace(...)` for sync and async functions
  - emits start/end, duration, and error status
- Agent event support:
  - `set_context`, `with_context`, `clear_context`
  - `agent_action(...)` for structured agent action events
- Tests for:
  - normal logs
  - async calls
  - multithreaded calls
  - tracing behavior
  - agent action/context behavior

## Out of Scope (Not Implemented Yet)

- Log rotation and retention
- Remote observability exporters (Datadog, ELK, OpenTelemetry, etc.)
- PII redaction and policy-based field masking
- Schema versioning and strict event validation
- Advanced batching/backpressure/drop metrics
- Frontend/browser-native logger SDK
