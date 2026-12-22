# OSRS Market Suite

Local tools for the Old School RuneScape economy. Market is the first product. Intelligence, Portfolio and Research are future candidates.

**Try the [offline Market preview](prototype/index.html)** by opening the local file in a browser. It uses simulated prices and browser-only pins. No setup is required.

## Run Market

The [roadmap](context/ROADMAP.md) defines the active scope. Market runs offline with eight simulated items.
Use CPython 3.14 with pip. From the repository root in PowerShell, set up once with network access.

```powershell
cd market
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Start offline from `market/` with **`.venv\Scripts\python -m app`**.
Open [Market](http://127.0.0.1:8765/). Use `--port 8766` if busy. Stop with Ctrl+C.
On POSIX replace `.venv\Scripts\python` with `.venv/bin/python`.
Search for Dragon boots or 11840. Press Enter on the star, restart Market and
open Watchlist to check persistence. Pins live in `~/.osrs-market/market.sqlite3`
from the first write. The standalone preview keeps separate pins.

The simulation clock is fixed. Dragon boots show a recent high and a stale low
(over 15 minutes old). Shark has an unknown high trade time. Toxic blowpipe
has no low quote. These examples do not represent current prices.

For runtime only use `requirements.txt`. See [design and storage](context/MARKET.md).

Run the same checks as the Market CI job from that directory.

```powershell
.venv\Scripts\python -m pip check
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m unittest -v
```

## Legacy forecaster reference

Everything below applies only to the retained forecaster. Its root environment, containers and migrations are independent of Market.

## Architecture overview

- Modular monolith with explicit boundaries.
- Shared domain/application code used by API and workers.
- Async PostgreSQL access with SQLAlchemy 2.x and asyncpg.
- External OSRS Wiki integration through typed adapter contracts.

See full architecture source of truth in context/README.md.

## Repository map

- context/: product, architecture, roadmap, data model, ADRs.
- src/osrs_price_forecaster/: API, domain, application, infrastructure, workers.
- migrations/: Alembic migration assets.
- tests/: unit, integration, contract, and fixtures.

## Local setup

1. Install uv.
2. Install dependencies:
   make install
3. Copy environment template if desired:
   cp .env.example .env
4. Start the local API and database workflow:
   bash scripts/start_local_env.sh
5. Stop the local workflow when finished:
   bash scripts/stop_local_env.sh
6. Run a broader live verification pass when needed:
   bash scripts/live_verification.sh

## Common commands

- make format
- make lint
- make typecheck
- make test
- make test-integration
- make run-api
- make run-collector
- make run-forecaster

## Completed foundation (Phase 0)

- FastAPI app factory
- /health/live and /health/ready
- Async database session wiring
- Initial schema and migration
- OSRS API client interface and skeletal adapter
- Forecasting interfaces and model registry skeleton
- Worker entrypoint skeletons

Phase 0 verification completed on 2026-08-01 against roadmap acceptance criteria.

## Completed MVP scope (Phase 1)

- Item mapping sync
- 5m/1h ingestion and timeseries backfill
- Baseline forecasting and walk-forward evaluation
- Per-item/per-horizon champion selection
- Forecast and model-performance endpoints

Phase 1 verification completed on 2026-08-02 against roadmap acceptance criteria.

## Completed Phase 2 scope

- Liquidity filtering in forecasting workflow (minimum volume threshold).
- Prediction-interval metadata persisted with forecasts.
- Additional candidate models: EWMA, linear trend, spread-adjusted rolling model.
- Drift signal classification from evaluation-history MAE ratios.
- Backtesting report API endpoint:
  - GET /api/v1/items/{item_id}/backtesting-report?horizon_hours=...

Runtime verification evidence for these capabilities is documented in context/TESTING.md under "Phase 2 Verification Evidence (2026-08-02)".
Phase 2 benchmark run and closure evidence are documented in context/TESTING.md under "Phase 2 Benchmark Run (2026-08-03)".

## Completed Phase 5-8 MVP slices

The project now includes the first analyst-facing MVP slices for the later roadmap phases:

- Phase 5: ranking and recommendation endpoints now expose synthesis-backed scores, signal labels, reason codes, and champion-model metadata, with filters for signal, liquidity, drift, and top-N selection.
- Phase 6: analysis-summary and cohort-comparison endpoints surface current signal state, supporting evidence, and side-by-side multi-item comparisons.
- Phase 7: the operational-summary endpoint reports service health, configurable freshness status, stable warning codes, structured warning classifications, and the latest ingested observation timestamp.
- Phase 8: persisted watchlists and saved-analysis preferences support reusable item sets, filters, horizons, and top-N choices.

Cycle 3 completed on 2026-08-16 with live verification of saved preferences, enriched explanation
and cohort responses, operational classifications, collection, forecasting, and persistence. See
[context/cycles/cycle3.md](context/cycles/cycle3.md) and [context/TESTING.md](context/TESTING.md).

## Remaining work in the Phase 5-8 MVP implementation

These slices remain intentionally narrow, but the core analyst-facing contract is now in place:

- Phase 5: continue expanding portfolio-style ranking behavior and richer watchlist workflows.
- Phase 6: add benchmark-history context where it materially improves analyst workflows.
- Phase 7: keep observability coverage aligned with ingestion health as the data pipeline evolves.
- Phase 8: consider local annotations while keeping personalization single-user and local-first.

## Contribution guidelines

When making changes, follow these expectations to keep the repository consistent:

- Read the relevant context documents before modifying behavior or architecture, especially [context/README.md](context/README.md), [context/ARCHITECTURE.md](context/ARCHITECTURE.md), [context/PRODUCT.md](context/PRODUCT.md), [context/FORECASTING.md](context/FORECASTING.md), [context/API_DESIGN.md](context/API_DESIGN.md), and the ADRs in [context/adr/README.md](context/adr/README.md) when the change affects those areas.
- Update the relevant context document or ADR whenever an architectural decision, API contract, data model, or workflow changes.
- Preserve the existing domain boundaries and avoid changing forecast semantics or storage assumptions without updating the supporting documentation.
- Add or update tests for behavior changes, especially when modifying forecasting, ingestion, synthesis, or API behavior.
- Keep commit messages concise and descriptive. The repository’s recent history uses a conventional style such as "feat: initial commit"; follow that pattern with a short imperative subject. Approved prefixes for this repository are:
  - feat: new user-facing or product functionality
  - fix: bug fixes and corrective changes
  - refactor: internal restructuring without behavior change
  - test: test additions or updates
  - docs: documentation-only changes
  - chore: maintenance, tooling, or non-functional updates
    Examples: "feat: add recommendation endpoint", "fix: correct freshness status calculation", or "docs: update contribution guidelines".
- For milestone or preview releases, tag only after a squash-merge into main. Use a semver-style tag and create a matching GitHub Release immediately after:
  ```bash
  git tag v0.x.0-alpha
  git push origin v0.x.0-alpha
  gh release create v0.x.0-alpha --title "v0.x.0-alpha" --notes "Brief description of what this cycle delivered."
  ```
  Do not tag feature branches or intermediate commits on main.

## Data-source attribution

This project consumes data from the OSRS Wiki Prices API.

## Disclaimer

This project is not affiliated with Jagex, RuneLite, or the OSRS Wiki.
Forecast outputs are experimental and are not guaranteed profit signals.
