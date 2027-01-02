# ADR 0007 · Portfolio architecture and data ownership

Status · Accepted direction, 2027-01-01.

[Suite boundaries](adr-0001-suite-boundaries.md) · [ADR 0005](adr-0005-local-market.md) · [ADR 0006](adr-0006-responsible-api-usage.md) · [Portfolio guide](portfolio.md) · [Roadmap](../ROADMAP.md)

## Context

Portfolio is the second product in the OSRS Market Suite. It tracks private personal financial records—long-term investments, short-term flips, hybrid bank and equipment wealth snapshots, wealth events and milestones, and trading capital allocations—while valuing positions using live and cached Grand Exchange quotes from Market.

[ADR 0001](adr-0001-suite-boundaries.md) requires that personal holdings, quantities and purchase prices remain strictly private and separate from Market's public price cache, while [ADR 0005](adr-0005-local-market.md) favours a single local loopback process, standard-library SQLite, shallow dependencies and strict module boundaries between pure calculations, storage and HTTP.

## Decision

### 1. Separate local SQLite store (`~/.osrs-market/portfolio.sqlite3`)

Store all private Portfolio records in a dedicated SQLite database at `~/.osrs-market/portfolio.sqlite3`, physically separate from `~/.osrs-market/market.sqlite3`.

- Clearing or rebuilding Market's price cache never risks personal holdings or transaction history.
- Backup and restore operate solely on private Portfolio data without bundling cached Wiki timeseries or item mappings.
- Uses Python standard-library `sqlite3` with `PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON` and `PRAGMA busy_timeout = 5000`, matching `store.py`.
- Created lazily on first Portfolio write, never at startup unless accessed.
- In `--offline` mode, Portfolio uses an isolated deterministic in-memory/temporary simulation database (seeded with representative offline positions, snapshots, wealth events and budgets) so exploring `--offline` never reads or mutates the user's real `~/.osrs-market/portfolio.sqlite3`. Tests always pass an explicit temporary path.

### 2. Strict module boundaries

Extend the existing boundary architecture enforced by `market/test_boundaries.py`:

- **`market/portfolio.py`** — Pure calculation and domain validation module. Zero imports of `sqlite3`, `fastapi`, `app`, `wiki`, `store`, `portfolio_store`, `http` or `urllib`. Reuses `catalogue.ge_tax` for Grand Exchange tax calculations. Computes weighted average cost, remaining quantity, break-even price, realized P&L, dual unrealized P&L (instant `low` and patient `high`), capital allocation summaries, wealth growth attribution and flip/investment analytics from plain Python dicts.
- **`market/portfolio_store.py`** — SQLite schema, migrations, CRUD, atomic transaction handling and versioned JSON backup/restore. Zero imports of `app`, `wiki`, `wikitext`, `fastapi`, `http` or `urllib`.
- **`market/app.py`** — Loopback FastAPI boundary serving both Market and Portfolio endpoints (`/portfolio*`) in the same local process (`127.0.0.1:8765`). Joins private Portfolio positions with read-only Market quotes in memory at response time; never passes private positions or item quantities to `wiki.py` or outbound HTTP requests.

### 3. Single-profile foundation

Introduce a `profiles` table initialized with a single default local profile (`id = 1`, `name = 'Default'`). Every private table (`positions`, `transactions`, `tags`, `wealth_snapshots`, `wealth_events`, `capital_allocations`) carries a non-null `profile_id` foreign key referencing `profiles(id)`.

- The UI operates on the default profile with no account switcher, login or RuneScape character credentials in `v0.9.0`–`v1.0.0`.
- Multi-account support can later be enabled without schema rewrites or data migration.

### 4. Source provenance for future synchronization

Every transaction, wealth snapshot and wealth event records:

- `source TEXT NOT NULL DEFAULT 'manual'` (`'manual'`, reserved `'import'`, `'runelite'`).
- `external_id TEXT` (nullable), enforced unique per `(profile_id, source, external_id)` where `external_id IS NOT NULL`.

This enables idempotent reconciliation if file imports or RuneLite synchronization are introduced post-`v1.0.0`, while keeping `v0.9.0`–`v1.0.0` strictly manual and offline-safe.

### 5. Accounting invariants

- **Separate positions per style:** Investments (`category = 'investment'`) and Flips (`category = 'flip'`) are stored as separate positions even for the same `item_id`, preventing short-term flip activity from distorting long-term cost basis.
- **Weighted average cost:** Additional buys update a position's weighted average unit cost; partial sells reduce remaining quantity and realize P&L against the position's average cost at the time of sale (deterministic chronological replay of the position's transactions).
- **Unknown acquisition cost:** Opening positions may omit `unit_price_gp` (`NULL`) for previously owned items so users never have to fabricate purchase prices. Cost basis and ROI remain `null` until known, while quantity and current Market valuation still display.
- **Hybrid bank non-double-counting:** Wealth snapshots represent total account wealth (bank + equipped gear + inventory + GE assets). Tracked investment and flip positions are components within total wealth and are never added on top of a bank snapshot.
- **Quote honesty:** Unrealized valuations always preserve Market quote freshness (`Recent`, `Stale`, `Age unknown`, `Unavailable`). Missing quotes yield `null` unrealized P&L—never `0`.
- **Zero additional runtime dependencies:** Portfolio uses the existing Python stdlib + FastAPI/Uvicorn backend and plain HTML/CSS/JS frontend.

## Consequences

- `market/test_boundaries.py`, `market/ruff.toml`, `README.md`, `.github/workflows/ci.yml` and workspace `config/checks.json` will include `portfolio.py` and `portfolio_store.py` once added.
- Private Portfolio data never touches external APIs, preserving [ADR 0006](adr-0006-responsible-api-usage.md) with zero additional upstream traffic.
- Running Market and Portfolio in one local process delivers seamless navigation (tabs, inspector integration, chart markers) without requiring a second server or IPC layer.

## Revisit triggers

- A second separate process needs direct read/write access to Portfolio data.
- Multi-account management or RuneLite synchronization is scheduled post-`v1.0.0`.
- Portfolio history grows large enough to require incremental rollup tables instead of on-demand replay.
