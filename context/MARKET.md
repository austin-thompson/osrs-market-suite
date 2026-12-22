# OSRS Market Suite · Implementation guide

2026-12-22 · Inspected commit `136b73d` · [Decision 0005](adr/0005-local-market.md) · [Roadmap](ROADMAP.md)

## Foundation

[Run and test](../README.md#run-market) from `market/`. One process serves the page and
`GET /health` (process availability only). The only setting is the loopback port, default
8765. Uvicorn logs startup, errors and requests to the console. Keep private values out of URLs.
No database or network fetch is needed at launch.

FastAPI buys route validation and response handling for M1 at the cost of Starlette,
Pydantic and their dependencies. Keep it at the HTTP boundary. Plain Uvicorn supplies
ASGI serving with Click and h11, without reload or optimized protocol extras.
Replace the runner independently of routes. Pins start from the required subset of
the forecaster lock for Python 3.14. Market owns these files independently.
On upgrade resolve the two direct requirements in a clean environment, review the
full freeze including Windows markers and retest. Ruff is development-only.
Standard library unittest and urllib exercise actual startup without an HTTP test dependency.

Prefer plain HTML, CSS and small browser modules for M1. The preview demonstrates
search and detail selection without a build step. Server templates would still need
interaction code. A component framework may earn its tooling cost if synchronizing
multiple views becomes difficult. Keep the responsive split view and explicit empty
states. Preserve keyboard focus on pin changes, insert provider names as text and
derive overlapping chart ranges from the same buckets. The preview rebuilds rows
and generates volume by array position, so copying its renderer would lose both guarantees.

## Transition and data rules

Leave the root project, history, migrations and database in place. Never run legacy
setup as part of Market. Review the [Wiki field aliases](../src/osrs_price_forecaster/infrastructure/clients/osrs_wiki.py)
and [sample payloads](../tests/unit/test_osrs_client.py) before M2. Extract fixture
values only after checking their meaning. Old interval ingestion times cannot prove
trade times. Before any future archive or import, obtain approval, inventory local
work and data, verify a backup restores separately and reconcile IDs and timestamps
on a copy. Keep the original available for rollback.

- M1 owns `~/.osrs-market/market.sqlite3` via standard library sqlite3. Create it on
  first use, outside the checkout. Pass a temporary path in tests. Surface write failures.
- Use integer item IDs across renames. Record source and UTC Unix seconds for collection
  and each side's trade independently. High and low are separate observations in integer GP.
  Keep unknown fields null. Zero volume is a known count.
- Compute freshness in pure functions with explicit current time and threshold.
  Missing price means unavailable. Missing or future trade time means unknown age.
  A known trade is stale when its age exceeds the threshold. Show last successful
  collection separately. A failed refresh cannot renew a quote.
- For M3 key aggregates by source, item, interval and UTC bucket start. Replace
  repeated buckets without adding volume. Keep averages separate from latest trades.
- When M2 needs refresh, call one operation manually and on an in-process timer.
  Keep HTTP parsing and SQL outside calculations. See ADR 0005 for scaling triggers.

## Preview walkthrough

Open [prototype/index.html](../prototype/index.html) directly in a browser. Search for 11840, star Dragon boots, reload and open Watchlist. Switch to 7D, then try Toxic blowpipe under All items to see missing history. Search for an unknown ID to check the empty state. The 24h heading sorts change.

All eight items use simulated values. Chart bars illustrate relative volume. Pins use browser storage for the preview only and may be lost if the file moves or storage is restricted. The official link opens an external site on request. There is no live feed or backend connection.

## Product ownership

| Tool | Owns | Exchange when useful |
| --- | --- | --- |
| Market | Search, quotes, charts, lists, filters, price alerts | Publish read-only observations and stable item links |
| Intelligence | Blogs, polls, revisions and discussion analysis | Supply sourced, dated markers to Market and Research |
| Portfolio | Private holdings, transactions and realized returns | Read quotes without disclosing positions |
| Research | Forecasts, experiments and historical evaluations | Read dated snapshots with known availability times |

Only Market is scheduled. Direct official links belong in Market. Topic tracking belongs in Intelligence. Forecasts remain separate from observations.

## Historical reuse assessment (superseded by ADR 0005)

| Inspected path | Observed behavior | Original proposals only |
| --- | --- | --- |
| [Packaging](../pyproject.toml) and [lock](../uv.lock) | Python 3.12+, FastAPI, async SQLAlchemy, asyncpg, Alembic, HTTPX and Pydantic. Existing test and lint tools are development dependencies | Keep the locked environment. The preview adds no dependency |
| [Models](../src/osrs_price_forecaster/infrastructure/database/models.py) and [repositories](../src/osrs_price_forecaster/infrastructure/database/repositories.py) | PostgreSQL JSONB, UUID and dialect-specific upserts | Keep migrations and verify restart with persisted lists |
| [Wiki client](../src/osrs_price_forecaster/infrastructure/clients/osrs_wiki.py) and [ingestion](../src/osrs_price_forecaster/application/ingestion/service.py) | Client models latest high and low times and mapping limits. Mapping sync drops limits. Interval snapshots use ingestion time as source time. Only tracked IDs get history | Preserve limits and upstream bucket time separately. Store latest sides independently. Never label an average as a latest trade |
| [Worker](../src/osrs_price_forecaster/workers/collector.py), [startup](../scripts/start_local_env.sh) and [Compose](../docker-compose.yml) | Startup launches database and API, then migrates. Collector runs once, exits on placeholder identity and reads Compose example settings. Published ports lack a loopback restriction | Supply real user-agent configuration locally, restrict ports, arrange recurring collection with backoff and avoid repeated backfills |
| [API](../src/osrs_price_forecaster/api/routes/v1.py) | Catalogue uses offset and limit up to 500. Per-item history supports 5m and 1h intervals. Saved list endpoints exist | Add catalogue-wide search and a batch quote read. Test adding an untracked item and distinguish pending history from zero volume |

## Earlier preview and forecaster verification

Headless Edge passed search by ID, row selection, pin persistence across reload, removal, empty results, 7D rendering and unavailable history. The preview does not establish runtime backend health.

Windows Python 3.14 lacked pytest. WSL Python 3.10 was below the project minimum. Neither environment exposed uv or Docker on PATH. No installations, migrations, live collection or database tests were performed. Reproduce backend checks in a configured environment with `uv run --frozen pytest tests/unit tests/contract`, then run integration tests against a disposable PostgreSQL database per [testing guidance](TESTING.md).

Before relying on live prices, use fixtures with different trade, bucket and arrival times, a missing side and repeated collection of one bucket. Verify exact source times, no duplicate volume and no fabricated price. Keep an unavailable timestamp unknown. Test stale cached data while disconnected.
