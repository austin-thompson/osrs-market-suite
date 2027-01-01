# Roadmap

## Market product

**M6 complete (v0.7.0 UI/UX redesign).** [Run Market](README.md#getting-started) for a responsive trading-terminal interface with subtle Old School character (warm charcoal & antique gold palette, inline SVG item sprites, tabular figures), **Opportunities / Watchlist / Alerts** scopes, quick filter chips + advanced opportunity filtering, visible per-row freshness, compact Buy/Sell quote cards and post-tax margin summary, contextual **Overview / Alerts / Events** inspector tabs, interactive SVG charts with hover readouts and date ranges, and multi-monitor **Pop out ↗** item windows (`/?item=<id>&popout=1`).

**Next up is real-world evaluation.** Use Market v0.7.0 across desktop, narrow RuneLite side-by-side, and multi-monitor setups before scheduling the next release.

The original simulated chart and sorting demo is available with `git show 00a1805:prototype/index.html`.

| Milestone | Scope | Done when |
| --- | --- | --- |
| M1 · Offline workflow | Local browser UI, fixture catalogue, high and low quotes, SQLite pins | One command after setup. Search by ID or name, pin and unpin across restarts, distinguish a missing side from an old trade and handle no results |
| M2 · Live prices | Wiki mapping and latest prices, background refresh while open | Verify provider usage guidance and attribution before live access. Show separate trade ages and last successful sync. Test cold start offline, cached startup, failed refresh and recovery without losing pins |
| M3 · Complete MVP | Historical price and volume charts, sortable market table | Repeated buckets do not inflate volume, overlapping ranges agree, missing values sort last and selecting a row opens the right history |
| M4 · Post-MVP utility | 24h volume & `vs 24h Avg`, local price alerts, manual Jagex event markers, buy limits & post-tax margins | Stale/unknown quotes suppress alerts, official URLs are allowlisted, GE tax rules are isolated and tested, and table views stay compact |
| M5 · Everyday usefulness | Watchlist-first defaults & persistent preferences, changes since last visit, opportunity filtering, chart hover & date ranges | Preferences survive reload, stale quotes never fabricate visit deltas, filters combine cleanly, and chart hover/ranges/event context are covered by offline JS tests |
| M6 · UI/UX redesign | Warm charcoal & gold design system, inline item sprites, quick filter chips, Alerts scope, contextual inspector tabs, responsive & multi-monitor pop-out windows | Prototyped 3 directions, preserved zero-dependency architecture and offline safety, and verified all UI flows with Node.js regression tests |
| M7 · Responsible APIs & Game Updates | Suite-wide [ADR 0006](docs/adr-0006-responsible-api-usage.md), rate-limit & backoff hardening, single-flight & empty-response caching, and user-triggered Game Updates population | Request budgets, `Retry-After` cooldowns, backoff, deduplication and Game Updates imports are covered by offline regression tests |

**Beyond v0.7.0.** Leave subsequent releases unscheduled until v0.7.0 is evaluated in real-world use. **Portfolio** remains the preferred candidate for a second suite product.

## Suite roadmap

Only Market is currently scheduled. **Portfolio** is the preferred second suite product because it has a clearer initial scope and connects directly to Market quotes; **Intelligence** and **Research** are deferred until a concrete need justifies their larger scope.

| Candidate | Priority | Start when | Smallest useful connection |
| --- | --- | --- | --- |
| Portfolio | Preferred next | Personal cost basis and realized returns matter | Value manually entered holdings from Market quotes. Keep holdings private |
| Intelligence | Deferred | Following proposals through release becomes repetitive | Link a dated Jagex event to an item chart. Defer community ingestion until access is approved |
| Research | Deferred | A specific hypothesis and baseline can be tested | Replay a dated snapshot using only data available at the time |

**Considerations**. Keep item IDs, units and UTC timestamps consistent now. Introduce shared code or an exchange format only when a second tool consumes it. See [suite boundaries](docs/adr-0001-suite-boundaries.md), [design and storage](docs/market.md), [ADR 0005](docs/adr-0005-local-market.md) and [ADR 0006](docs/adr-0006-responsible-api-usage.md).
