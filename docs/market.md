# Market implementation guide

[Decision 0005](adr-0005-local-market.md) | [Decision 0006](adr-0006-responsible-api-usage.md) | [Suite boundaries](adr-0001-suite-boundaries.md) | [Roadmap](../ROADMAP.md)

## Foundation

[Run and test](../README.md#getting-started) from `market/`. One process serves the page and
`GET /health` (process availability only). CLI flags are `--port` (loopback port, default
8765), `--offline` (fixed local simulation), and `--wiki-base-url` (override for the OSRS
Wiki API base URL). Uvicorn logs startup, errors and requests to the console. Keep private values out of URLs.
No database or network fetch is needed at launch.

Keep FastAPI at the HTTP boundary. Use plain HTML, CSS and JavaScript (offline-safe inline
SVG sprites, browser `localStorage` for view/filter/visit preferences, and `/?item=<id>&popout=1`
for multi-monitor pop-out windows). Cover frontend behavior with `market/test_market_js.mjs`.
Preserve keyboard focus on pin changes and insert provider names as text.
When upgrading dependencies, resolve in a clean environment, review transitive
pins and Windows markers, then run the README checks.

## Storage and refresh

- M1 owns `~/.osrs-market/market.sqlite3` via standard library sqlite3. Create it on
  first use, outside the checkout. Pass a temporary path in tests. Surface write failures.
- Use integer item IDs across renames. Record source and UTC Unix seconds for collection
  and each side's trade independently. High and low are separate observations in integer GP.
  Keep unknown fields null. Zero volume is a known count.
- Compute freshness in pure functions with explicit current time and threshold.
  Missing price means unavailable. Missing or future trade time means unknown age.
  A known trade is stale when its age exceeds the threshold. Show last successful
  collection separately. A failed refresh cannot renew a quote.
- Historical aggregates are keyed by source, item, interval and UTC bucket start. Repeated
  buckets are replaced without adding volume, and averages stay separate from latest trades.
- Refresh runs through one operation both manually and on an in-process timer.
  HTTP parsing and SQL stay outside calculations (`market/test_boundaries.py` enforces
  module boundaries against root `debt.json`). See ADR 0005 for scaling triggers.
- External API access follows [ADR 0006](adr-0006-responsible-api-usage.md):
  - Bulk endpoints are cached in SQLite (`/mapping` 24h, `/24h` 1h, `/latest` 60s).
  - Historical `/timeseries` requests are on-demand, cached for 5m–60m by interval
    (including empty responses via `history_sync`), and coalesced across concurrent
    callers (single-flight).
  - Game Updates are strictly user-triggered (`POST /items/{id}/updates/fetch`) from the
    OSRS Wiki MediaWiki API (`action=query`, `Subject changes` templates via `wikitext.py`),
    cached for 7 days per item (including confirmed missing pages and empty histories via
    `item_updates_sync`; malformed responses are rejected without caching), coalesced
    across concurrent callers, and respect persistent user hides (`dismissed_event_items`).
    Each imported update links back to the OSRS Wiki with explicit source attribution.
    Background Game Updates collection remains disabled pending explicit Weird Gloop
    (`#wiki-tech`) confirmation under [Weird Gloop Terms](https://weirdgloop.org/terms).
  - Explicit rate limits (`HTTP 429` or `Retry-After` headers) honour the full valid
    provider deadline, preserve the longest active cooldown atomically in `sync_meta`
    (never shortened by concurrent refreshes), and are enforced across background and
    manual requests. Repeated background failures apply capped exponential backoff
    (60s base, 900s cap) while preserving cached data.
  - Every outbound request sends a descriptive `User-Agent`, and offline tests verify
    request budgets, caching, deduplication and backoff.

Provider tests cover distinct trade, bucket and arrival times, a missing side, stale cached
data and recovery after a failed refresh. Historical examples are available with
`git show 00a1805:tests/unit/test_osrs_client.py`.

## Product ownership

| Tool | Owns | Exchange when useful |
| --- | --- | --- |
| Market | Search, quotes, charts, lists, filters, price alerts | Publish read-only observations and stable item links |
| Intelligence | Blogs, polls, revisions and discussion analysis | Supply sourced, dated markers to Market and Research |
| Portfolio | Private holdings, transactions and realized returns | Read quotes without disclosing positions |
| Research | Forecasts, experiments and historical evaluations | Read dated snapshots with known availability times |

Only Market is scheduled. Direct official links belong in Market. Topic tracking belongs in Intelligence. Forecasts remain separate from observations.
