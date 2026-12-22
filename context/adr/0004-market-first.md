# ADR 0004 · Market first

Status · Superseded for Market by [ADR 0005](0005-local-market.md). Retained as the Phase 0 baseline.

## Context

Routine checks need dependable observations and a fast interface. The current analyst workflow includes optional forecasting. See the [baseline](../MARKET.md).

## Decision

Keep the modular monolith and PostgreSQL under ADRs 0001 and 0002 for the first connected Market screen. Serve the eventual UI alongside FastAPI. Market reads catalogue, observations and lists without requiring forecast output. Preserve ADR 0003 for Research. The standalone HTML preview tests interaction only.

## Consequences

Keep current package paths, migrations and endpoints compatible. Bind local services to loopback before the single-user rollout. Introduce a read-only, versioned exchange when a second consumer needs it. Use item IDs, UTC source and collection times, explicit units and missing values. Each tool controls its own writes. Keep holdings and trade history private to Portfolio.

## Alternatives considered

SQLite would remove a service but needs substitutes for PostgreSQL-specific types and upserts. Revisit if restart or maintenance remains burdensome after a week of daily use. Splitting services now adds deployment work without a second active consumer. Revisit when another tool needs independent operation.
