# Roadmap

## Market product

This is the active product and suite plan. The numbered forecaster phases below are historical.

Phase 0 delivered the [forecaster assessment](MARKET.md) and [offline preview](../prototype/index.html). [ADR 0005](adr/0005-local-market.md) supersedes the PostgreSQL reuse plan. The earlier assessment and the new implementation foundation are separate deliverables.

**Now (implementation Phase 0)**. [Start Market](../README.md#run-market) without the legacy stack, check the landing page and health response offline, reject invalid ports and pass the isolated test and lint job.

**Next**. Start M1 after local verification. M2 and M3 follow in order.

| Milestone | Scope | Done when |
| --- | --- | --- |
| M1 · Offline workflow | Local browser UI, fixture catalogue, high and low quotes, SQLite pins | One command after setup. Search by ID or name, pin and unpin across restarts, distinguish a missing side from an old trade and handle no results |
| M2 · Live prices | Wiki mapping and latest prices, background refresh while open | Verify provider usage guidance and attribution before live access. Show separate trade ages and last successful sync. Test cold start offline, cached startup, failed refresh and recovery without losing pins |
| M3 · Complete MVP | Historical price and volume charts, sortable market table | Repeated buckets do not inflate volume, overlapping ranges agree, missing values sort last and selecting a row opens the right history |

**Later**. After a week of routine use, review whether Market replaces everyday price checks. Prioritize the biggest remaining friction. Candidate additions include verified margins, buy limits, official news links, alerts and event markers.

## Suite roadmap

Only Market is scheduled. Pick the next tool by the first recurring need. These are alternatives, not sequential phases.

| Candidate | Start when | Smallest useful connection |
| --- | --- | --- |
| Intelligence | Following proposals through release becomes repetitive | Link a dated Jagex event to an item chart. Defer community ingestion until access is approved |
| Portfolio | Personal cost basis and realized returns matter | Value manually entered holdings from Market quotes. Keep holdings private |
| Research | A specific hypothesis and baseline can be tested | Replay a dated snapshot using only data available at the time |

**Considerations**. Keep item IDs, units and UTC timestamps consistent now. Introduce shared code or an exchange format only when a second tool consumes it. Scaling guidance lives in [ADR 0005](adr/0005-local-market.md).

## Forecaster history and original phase definitions

All phases below refer to the original backend roadmap.

Cycle 3 completed on `feat/cycle3_analyst-workflow` on 2026-08-16. It delivered saved analysis preferences, deeper explanation and cohort evidence, and configurable, classified operational freshness warnings. See [cycles/cycle3.md](cycles/cycle3.md) for scope and verification links.

## Phase 0: Architecture and repository foundation

Status: Completed (verified 2026-08-01).

Objective:
Create a coherent executable skeleton with explicit boundaries.

Scope:
Documentation, project structure, health endpoints, async database wiring, migration baseline, OSRS adapter skeleton, forecasting interfaces, worker entrypoints, and CI/tooling.

Deliverables:

- Complete context docs and ADRs.
- FastAPI liveness/readiness endpoints.
- SQLAlchemy async session and initial migration.
- OSRS client and forecasting interfaces.
- Docker, compose, and quality tooling.

Acceptance criteria:

- docker compose up --build starts postgres and api.
- Liveness/readiness work.
- Alembic applies initial migration.
- Lint, typecheck, and tests pass.

Non-goals:
No production ingestion, no production forecasting, no frontend, no auth.

Major risks:

- Documentation drift.
- Boundary violations in early code.

Exit conditions:

- Repository validates architecture and developer workflow reliably.

## Phase 1: MVP data and baseline forecasting

Status: Completed (verified 2026-08-02).

Objective:
Deliver local end-to-end ingestion, baseline forecasts, and evaluation.

Scope:

- Mapping sync + 5m/1h data collection.
- Idempotent persistence and backfill.
- Baseline models, walk-forward evaluation, model selection.
- Forecast and model-performance APIs.

Deliverables:
As listed in product roadmap requirements.

Acceptance criteria:

- Configurable tracked item universe ingested reliably.
- Forecasts for 1h/6h/24h generated and persisted.
- Champion model selected per item and horizon with stored rationale.

Non-goals:
No guaranteed-profit claims, no distributed infra, no deep learning.

Major risks:

- Poor data quality for low-liquidity items.
- Data leakage in evaluation.

Exit conditions:

- Demonstrable reproducible baseline quality reports.

## Phase 2: Forecast quality and market intelligence

Status: Completed (verified 2026-08-03).

Objective:
Improve uncertainty handling, quality, and market context.

Scope:
Prediction intervals, liquidity filters, richer features, additional models, drift detection, and backtesting reports.

Deliverables:
Calibrated uncertainty outputs and model leaderboard insights.

Acceptance criteria:

- Benchmark set is documented and reproducible from local commands.
- Out-of-sample MAE comparison is reported against the Phase 1 baseline across tracked item/horizon cells, with at least 2 improving cells and worst-cell regression no worse than -2%.
- Prediction-interval readiness is demonstrated via persisted interval metadata fields and a reproducible empirical-coverage query for realized benchmark windows.
- Backtesting report endpoint returns leaderboard rows and trend fields for all enabled candidate models.
- Drift signals (`improved`, `stable`, `worsened`) are computed and persisted in forecast metadata and selection rationale.

Non-goals:
No large-scale distributed serving.

Major risks:
Increased complexity without measurable benefit.

Exit conditions:

- Additional model families justify maintenance cost.

## Phase 3: Synthesis layer

Status: Completed (verified 2026-08-08).

Objective:
Turn raw forecasts, evaluation artifacts, and market context into analyst-facing summaries that are easier to consume than raw rows.

Scope:
Curated item summaries, market-state snapshots, synthetic signal bundles, and explainability views that combine forecast, liquidity, drift, and model-performance evidence into a single consumable shape.

Deliverables:
A synthesized read model for each tracked item and horizon, plus API endpoints that expose that model in a stable contract.

Acceptance criteria:
A client can request one summary endpoint and receive a compact view of current forecast state, confidence, liquidity health, drift, recency, and champion-model rationale. A signal endpoint returns a simple label such as stable/caution/avoid and a reason code list. An explanation endpoint returns the evidence used to derive that label.

Non-goals:
No public-facing UI, no autonomous trading decisions, no multi-tenant operations.

Major risks:
Over-abstracting the data model before the signal semantics are stable.

Exit conditions:
The backend exposes a clear synthesis contract that downstream phases can build on without re-deriving the same evidence.

## Phase 4: Decision signals and recommendation layer

Status: Completed (verified 2026-08-08).

Objective:
Convert synthesized evidence into actionable signals such as stable, caution, or avoid, with guardrails and reason codes.

Scope:
Confidence gating, freshness checks, minimum-liquidity rules, risk-adjusted scoring, and evidence-backed recommendation payloads.

Deliverables:
Recommendation endpoints and signal payloads that explain why each item is prioritized or deprioritized.

Acceptance criteria:
Each recommendation includes its scoring basis, guardrail status, and supporting evidence references.

Non-goals:
No guaranteed-profit claims and no automated execution.

Major risks:
Signals become too opaque or too brittle without clear governance.

Exit conditions:
The platform can communicate a practical next action for each tracked item.

## Phase 5: Portfolio ranking and watchlists

Status: MVP slice implemented (2026-08-08); cycle 2 completed for MVP scope.

Objective:
Move from single-item interpretation to ranked, comparable outputs across the tracked universe.

Scope:
Cross-item ranking, watchlists, horizon-based prioritization, and top-N opportunity views with filters for liquidity, confidence, volatility, and drift.

Deliverables:
Ranking APIs and watchlist-oriented views for analysts and downstream consumers.

Acceptance criteria:
A caller can retrieve a ranked list of items for a given horizon and understand why each item ranks where it does.

Non-goals:
No portfolio optimization engine and no financial advice.

Major risks:
Ranking heuristics drift without clear evaluation criteria.

Exit conditions:
The system can surface the most actionable opportunities from the tracked universe in a consistent order.

## Phase 6: Analysis workflows and explanation depth

Status: MVP slice implemented (2026-08-08); cycle 2 completed for MVP scope.

Objective:
Make the platform more usable as an analyst tool by improving how summaries, comparisons, and evidence are surfaced.

Scope:
Richer item summaries, cohort comparisons, benchmark history, and explanation narratives for signals, drift, liquidity, and model selection.

Deliverables:
Comparison endpoints, a cohort comparison view, benchmark-history views, and improved synthesis explanations for downstream consumers.

Acceptance criteria:
A user can inspect an item or cohort and quickly understand its current signal, recent performance, and supporting evidence.

Non-goals:
No public-facing UI and no autonomous decision-making.

Major risks:
Feature work becomes too broad if it drifts into UI polish or speculative analytics before the core contract is stable.

Exit conditions:
The backend provides a practical analysis workflow that is easy to reason about and consume.

## Phase 7: Reliability and observability

Status: Implemented (verified 2026-08-08); cycle 2 completed for MVP scope.

Objective:
Make the system dependable enough for repeated use and monitoring.

Scope:
Ingestion health reporting, forecast freshness monitoring, data-quality warnings, and basic operational alerting hooks.

Deliverables:
Operational reporting surfaces and monitoring hooks for stale data, weak signals, or broken ingestion paths.

Acceptance criteria:
Operators can quickly identify when data freshness, ingestion, or forecast quality has degraded.

Non-goals:
No large-scale hosted deployment and no complex enterprise monitoring stack.

Major risks:
Operational work can expand beyond the MVP if it is not kept tightly scoped.

Exit conditions:
The backend can be operated with predictable visibility and simple recovery steps.

## Phase 8: Personalization and saved analysis

Status: MVP slice implemented (2026-08-08); cycle 2 completed for MVP scope.

Objective:
Let users preserve their own analytical context without turning the project into a full application platform.

Scope:
Saved watchlists, saved filters and horizon preferences, and optional local-first annotations or notes.

Deliverables:
Persistence for user preferences and watchlist state.

Acceptance criteria:
A user can save a preferred analysis setup and return to it later without reconfiguring everything.

Non-goals:
No multi-user account system and no social or collaborative features.

Major risks:
Personalization features can create avoidable complexity before the core MVP is complete.

Exit conditions:
The product supports repeatable analyst workflows with minimal setup overhead.

## Cycle 3 delivery

Cycle 3 sharpened the analyst workflow without expanding into a broad application platform. Delivered themes were:

- richer saved-analysis workflows, including saved filters and horizon preferences;
- deeper explanation and comparison views for signal behavior and model selection;
- operational reliability improvements around ingestion freshness, health reporting, and regression coverage.

The cycle remained scoped to transparent forecasting, analyst usability, and repeatable local workflows. UI polish, autonomous decision-making, and multi-user collaboration remain deferred.

## Historical forecaster scope guardrail

Additional phase design should remain tightly scoped to the core user value of transparent, local-first forecasting and analysis. If a proposal would expand the product into UI polish, autonomous trading, multi-user collaboration, or broad operational platform work before the core value is fully validated, the roadmap should call that out explicitly and keep the proposal deferred.
