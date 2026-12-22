# ADR 0005 · A fresh local Market application

Status · Accepted direction, 2026-12-22. Supersedes [ADR 0004](0004-market-first.md) for Market. ADRs 0001–0003 remain historical decisions for the forecaster.

## Context

One player wants convenient price checks on one machine. The old backend couples setup to PostgreSQL, tracked items and analyst workflows. Adapting those assumptions adds work before the first useful price check.

## Decision

Build Market afresh in this repository. Default to one loopback FastAPI process serving the browser UI, one SQLite file and one in-process refresh task while the app is open. Refresh on launch, serve cached results immediately and show their age. Use the preview as a design reference. Review useful Wiki parsing and test fixtures individually.

## Shallow dependencies

Keep calculations independent of HTTP, SQLite and scheduling. Isolate Wiki parsing and SQL in focused modules. Use the same refresh function for manual and scheduled runs. Prefer plain functions and direct imports. Add a library when its maintenance benefit justifies the transitive dependencies. Skip generic repositories, extra services and shared packages until there is a concrete use.

Keep Market's startup and test dependencies independent of the legacy forecaster. Check that the first workflow runs without PostgreSQL, Docker, forecast packages or a network connection.

## Consequences

Keep the legacy code, database and migrations untouched. Begin with a separate empty store. Preserve numeric item IDs, separate UTC trade and collection times, and distinguish missing prices from zero. A repeated historical bucket must not double volume.

## Alternatives and scaling note

Keeping the current stack would reuse persistence but require extra services. If history grows, measure queries and adjust indexing or retention first. If collection must continue while closed, run it separately. Consider PostgreSQL for sustained write contention or shared access. Only consider multiple web instances and orchestration after measuring a single host bottleneck and establishing one owner for refresh jobs. None of these are MVP tasks.
