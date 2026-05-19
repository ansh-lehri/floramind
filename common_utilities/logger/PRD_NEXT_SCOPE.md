# PRD: Logger Next Scope (v0.2+)

## Goal

Evolve `logger` from a local Python logging utility into a production-grade cross-runtime logging foundation for backend + agent systems.

## Proposed Scope

1. Reliability and Operations
- Add rotating file handler support (size/time based)
- Add queue overflow policy controls (drop-oldest, block, fail-fast)
- Expose internal health metrics (queue depth, dropped events, send errors)

2. Security and Governance
- Add configurable field redaction/masking filters (PII/secrets)
- Add allowlist/blocklist policies for payload keys

3. Observability Integrations
- Add optional exporters/transports for:
  - OpenTelemetry logs/traces
  - HTTP JSON sink
  - common SIEM/log backends

4. Schema and Compatibility
- Introduce explicit event schema version (`schema_version`)
- Add validator hooks for event contracts
- Stabilize canonical event fields for agent flows

5. Agent Ecosystem Integration
- Provide integration transport for `agent_event_handler` package
- Add examples showing `UIEventHandler`/`ObservabilityHandler` forwarding into `logger`

6. Frontend Strategy
- Define companion JS schema + ingestion path to backend logger
- Keep schema parity between browser events and Python logs

## Non-Goals for Next Scope

- Building a full analytics dashboard UI
- Replacing existing tracing systems end-to-end

## Acceptance Criteria (High Level)

- Production app can run with bounded memory and predictable logging behavior under load
- Agent event streams from `agent_event_handler` are logged with a stable schema
- Sensitive fields are redacted by default policies where configured
- Integration examples cover normal app logs + agent action logs in one pipeline
