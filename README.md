# OSRS Market Suite

Local tools for the Old School RuneScape economy. **Market** and **Portfolio** run together in one local browser application; Intelligence and Research remain future candidates.

## Getting started

Use CPython 3.14 with pip. From the repository root in PowerShell, set up the environment once with network access, then launch the offline simulation.

```powershell
cd market
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m app --offline
```

Open [Market](http://127.0.0.1:8765/) and expect eight simulated items. Use `--port 8766` if busy. Stop with Ctrl+C. On POSIX, replace `.venv\Scripts\python` with `.venv/bin/python`.

Search for Dragon boots or 11840. Press Enter on the star, restart Market and
open Watchlist to check persistence. Pins live in `~/.osrs-market/market.sqlite3`
from the first write.

In `--offline` mode, the simulation clock is fixed. Dragon boots show a recent high and a stale low
(over 15 minutes old). Shark has an unknown high trade time. Toxic blowpipe
has no low quote. These examples do not represent current prices.

## Live prices

From `market/`, run `.venv\Scripts\python -m app`. Market starts from the local cache
in `~/.osrs-market/market.sqlite3` when present. While open, it refreshes `/mapping`
(cached 24 hours), `/24h` (cached 1 hour) and `/latest` (every 60 seconds) in the
background and sends a descriptive `User-Agent` header. Switch between **Opportunities**, **Watchlist**, and **Alerts** scopes, toggle **Margins**
and **Activity** columns, use quick filter chips (`Recent only`, `ROI >= 1%`, `Vol >= 1k`) or
advanced opportunity filters, review changes since your last check, inspect items with inline
item sprites, freshness badges, and contextual **Overview / Alerts / Game Updates** tabs (with user-triggered OSRS Wiki change-history imports cached for 7 days), open an
independent multi-monitor chart window via **Pop out ↗** (`/?item=<id>&popout=1`), or explore
cached historical average prices and volumes (`5m`, `1h`, `6h`, `24h`) with hover readouts and
date-range slices (`24H`, `7D`, `30D`, `ALL`). Scope, view, sort, filter, range, and
watchlist-first preferences persist locally in the browser.

Price data in live mode is provided by the [OSRS Wiki Real-time Prices API](https://prices.runescape.wiki/).
Market follows [ADR 0006](docs/adr-0006-responsible-api-usage.md) for responsible API usage: persistent local caching, bulk endpoints, single-flight history requests, `Retry-After` enforcement and capped exponential backoff.
This is a fan-made tool and is not affiliated with Jagex Ltd.

## Portfolio

Switch to the **Portfolio** tab to track private **Investments**, **Bank & Wealth** and **Flips** in one rearrangeable, collapsible dashboard:

- **Investments & Flips:** Separate positions per trading style with weighted average cost, partial/full sales, unknown-cost opening positions, exact post-tax break-even prices, dual **Instant (Low)** and **Patient (High)** valuations, optional strategy tags, targets and notes.
- **Bank & Wealth:** Hybrid wealth snapshots (bank, equipped gear, inventory, GE assets, cash stack included in total), SVG wealth history chart, **Wealth Events & milestones** (supporting both merchants and Ironman progression), growth attribution and GP / `%` **Capital Allocation** with estimated cash reconciliation and explicit rebalance.
- **Market integration & safety:** Buy/sell trade markers appear on Market item charts, the Market inspector shows your open position and a **+ Trade** prefill button, and all private records live strictly in `~/.osrs-market/portfolio.sqlite3` (never sent to external APIs, isolated in `--offline` mode, with versioned JSON export/restore). See [Portfolio specification](docs/portfolio.md) and [ADR 0007](docs/adr-0007-portfolio-architecture.md).

For runtime only use `requirements.txt`. See [design and storage](docs/market.md), [Portfolio design](docs/portfolio.md), [suite boundaries](docs/adr-0001-suite-boundaries.md), [ADR 0005](docs/adr-0005-local-market.md), [ADR 0006](docs/adr-0006-responsible-api-usage.md) and [ADR 0007](docs/adr-0007-portfolio-architecture.md).

See the [roadmap](ROADMAP.md) for active scope.

## Verify

Run the same checks as CI (`lint-type-test` and `market`) from `market/` (Node.js 24+ is used for the frontend regression tests; the Market app runtime itself remains Python-only).

```powershell
.venv\Scripts\python -m pip check
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m mypy wiki.py app.py catalogue.py store.py portfolio.py portfolio_store.py
.venv\Scripts\python -m unittest -v
node --check market.js
node --check portfolio.js
node --test test_market_js.mjs test_portfolio_js.mjs
```

Optional repository-local pre-commit guardrails (delegates to `ws guard --staged` when `ws` is on `PATH`, or runs standalone branch and whitespace checks):

```bash
git config --local core.hooksPath .githooks
```

## License

Licensed under the [Apache License 2.0](LICENSE).
