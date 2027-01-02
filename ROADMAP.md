# Roadmap

## Active products

**Market is complete through M7 (`v0.8.0`).** [Run Market](README.md#getting-started) for a responsive trading-terminal interface (warm charcoal & antique gold palette, inline SVG item sprites, tabular figures), **Opportunities / Watchlist / Alerts** scopes, quick filter chips and advanced opportunity filtering, visible per-row freshness, post-tax margins and buy limits, contextual **Overview / Alerts / Game Updates** inspector tabs with user-triggered OSRS Wiki change-history imports, interactive SVG charts with hover readouts and date ranges, multi-monitor **Pop out ↗** item windows (`/?item=<id>&popout=1`), and suite-wide responsible API caching and rate-limit compliance ([ADR 0006](docs/adr-0006-responsible-api-usage.md)).

**Portfolio is complete through M12 (`v0.9.0`–`v0.12.0`).** Portfolio adds private investment tracking, flip performance, hybrid bank & wealth snapshots, wealth events and milestones (supporting both merchants and Ironman progression), GP/% capital allocation, analytics, Market chart trade markers and JSON backup/restore inside the same local application while keeping personal financial data strictly isolated from Market's cache ([Portfolio design](docs/portfolio.md), [ADR 0007](docs/adr-0007-portfolio-architecture.md)).

**Next up: real-world gameplay evaluation before `v1.0.0`.** `v1.0.0` is reserved for explicit owner approval after testing Market and Portfolio together across live sessions.

The original simulated chart and sorting demo is available with `git show 00a1805:prototype/index.html`.

### Market milestones (complete)

| Milestone | Scope | Done when |
| --- | --- | --- |
| M1 · Offline workflow | Local browser UI, fixture catalogue, high and low quotes, SQLite pins | One command after setup. Search by ID or name, pin and unpin across restarts, distinguish a missing side from an old trade and handle no results |
| M2 · Live prices | Wiki mapping and latest prices, background refresh while open | Verify provider usage guidance and attribution before live access. Show separate trade ages and last successful sync. Test cold start offline, cached startup, failed refresh and recovery without losing pins |
| M3 · Complete MVP | Historical price and volume charts, sortable market table | Repeated buckets do not inflate volume, overlapping ranges agree, missing values sort last and selecting a row opens the right history |
| M4 · Post-MVP utility | 24h volume & `vs 24h Avg`, local price alerts, manual Jagex event markers, buy limits & post-tax margins | Stale/unknown quotes suppress alerts, official URLs are allowlisted, GE tax rules are isolated and tested, and table views stay compact |
| M5 · Everyday usefulness | Watchlist-first defaults & persistent preferences, changes since last visit, opportunity filtering, chart hover & date ranges | Preferences survive reload, stale quotes never fabricate visit deltas, filters combine cleanly, and chart hover/ranges/event context are covered by offline JS tests |
| M6 · UI/UX redesign | Warm charcoal & gold design system, inline item sprites, quick filter chips, Alerts scope, contextual inspector tabs, responsive & multi-monitor pop-out windows | Prototyped 3 directions, preserved zero-dependency architecture and offline safety, and verified all UI flows with Node.js regression tests |
| M7 · Responsible APIs & Game Updates (`v0.8.0`) | Suite-wide [ADR 0006](docs/adr-0006-responsible-api-usage.md), rate-limit & backoff hardening, single-flight & empty-response caching, and user-triggered Game Updates population | Request budgets, `Retry-After` cooldowns, backoff, deduplication and Game Updates imports are covered by offline regression tests |

### Portfolio & `v1.0.0` milestones (active)

| Milestone | Target | Scope | Done when |
| --- | --- | --- | --- |
| M8 · Portfolio foundation | Foundation | Roadmap cleanup, [Portfolio design](docs/portfolio.md), [ADR 0007](docs/adr-0007-portfolio-architecture.md) and milestone tasks | Architecture, accounting rules, privacy boundaries and verification criteria are documented before feature code |
| M9 · Portfolio ledger & dashboard | `v0.9.0` | Private SQLite store (`portfolio.sqlite3`), single-profile & source-provenance foundation, pure calculation module, Investments & Flips positions/transactions (average cost, partial sales, unknown-cost openings, dual instant/patient valuations, custom tags, targets & notes), rearrangeable & collapsible Portfolio tab | Positions, partial sales, GE tax, dual valuations and layout persistence are verified by offline Python and Node.js regression tests with zero Market regressions |
| M10 · Bank, wealth history & capital allocation | `v0.10.0` | Hybrid wealth snapshots (bank, equipped gear, inventory, GE assets, cash), wealth history chart, Wealth Events & milestones (including Ironman progression), GP/% capital allocation budgets, estimated cash tracking & snapshot reconciliation | Snapshots never double-count tracked positions, wealth events distinguish asset conversion from new wealth, GP/% budgets and cash reconciliation are covered by offline tests |
| M11 · Analytics, Market integration & backup | `v0.11.0` | Flip & investment analytics, growth attribution drill-down, Market chart trade markers, Market inspector position summary & quick trade entry, transaction edit/delete corrections, versioned JSON backup & restore | Trade markers align with Market charts, transaction edits recalculate deterministically, and backup/restore round-trips cleanly without leaking private data |
| M12 · Refinement & release hardening | `v0.12.0` | End-to-end integration tests, offline simulation data for Portfolio, stale/missing quote resilience, responsive desktop & narrow RuneLite layout polish, data-integrity verification | Full offline and live-cached workflows pass verification across desktop and narrow layouts with zero critical integrity defects |
| `v1.0.0` · Stable release | Post-evaluation | Real-world gameplay evaluation of Market + Portfolio across multiple trading sessions | Owner approves stability declaration after real-world use |

## Suite roadmap

**Market** (`v0.8.0`) and **Portfolio** (`v0.9.0`–`v0.12.0`) are implemented and ready for real-world gameplay evaluation before `v1.0.0`. **Intelligence** and **Research** remain deferred until a concrete need justifies their larger scope.

| Candidate | Priority | Start when | Smallest useful connection |
| --- | --- | --- | --- |
| Portfolio | Complete (`v0.9.0`–`v0.12.0`) | Ready for evaluation | Value private positions from cached Market quotes without disclosing holdings |
| Intelligence | Deferred | Following proposals through release becomes repetitive | Link a dated Jagex event to an item chart. Defer community ingestion until access is approved |
| Research | Deferred | A specific hypothesis and baseline can be tested | Replay a dated snapshot using only data available at the time |

### Post-`v1.0.0` considerations (explicitly deferred)

- Automatic RuneLite synchronization and file-based bank/GE imports (schema preserves `source` and `external_id` provenance now; plugin and import formats wait for post-`v1.0.0` evaluation).
- Multi-account UI and account switching (schema scopes all records to a default `profile_id` now; multi-profile UI waits for demonstrated need).
- Fully itemized bank inventory tracking and automatic capital rebalancing.
- Background Wiki Game Updates collection (remains disabled pending explicit Weird Gloop confirmation under [ADR 0006](docs/adr-0006-responsible-api-usage.md)).

**Considerations**. Keep item IDs, units and UTC timestamps consistent across products. Introduce shared code or an exchange format only when a second process consumes it. See [suite boundaries](docs/adr-0001-suite-boundaries.md), [Market guide](docs/market.md), [Portfolio guide](docs/portfolio.md), [ADR 0005](docs/adr-0005-local-market.md), [ADR 0006](docs/adr-0006-responsible-api-usage.md) and [ADR 0007](docs/adr-0007-portfolio-architecture.md).
