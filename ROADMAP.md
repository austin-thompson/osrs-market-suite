# Roadmap

## Market product

**M4 complete (Post-MVP expansion) · v0.5.2 reliability hardened.** [Run Market](README.md#getting-started) for live OSRS Wiki prices, sortable Activity (`24h Vol`, `vs 24h Avg`) and Margins (`Margin`, `ROI %`) views, pagination, local price alerts, manual official Jagex event markers, 4h buy limits, post-tax margins, and historical price/volume charts.

**Next — v0.6.0 (Everyday usefulness).** Validate through routine price checks and prioritize practical daily workflow improvements:
- **Watchlist-first experience** — remember view mode, sort state and pagination across visits.
- **Changes since last visit** — highlight meaningful price and volume movements since the previous check.
- **Opportunity filtering** — filter by minimum volume, margin, ROI, freshness and capital requirements.
- **Chart usability** — hover readouts, selectable date ranges and clearer event marker context.

The original simulated chart and sorting demo is available with `git show 00a1805:prototype/index.html`.

| Milestone | Scope | Done when |
| --- | --- | --- |
| M1 · Offline workflow | Local browser UI, fixture catalogue, high and low quotes, SQLite pins | One command after setup. Search by ID or name, pin and unpin across restarts, distinguish a missing side from an old trade and handle no results |
| M2 · Live prices | Wiki mapping and latest prices, background refresh while open | Verify provider usage guidance and attribution before live access. Show separate trade ages and last successful sync. Test cold start offline, cached startup, failed refresh and recovery without losing pins |
| M3 · Complete MVP | Historical price and volume charts, sortable market table | Repeated buckets do not inflate volume, overlapping ranges agree, missing values sort last and selecting a row opens the right history |
| M4 · Post-MVP utility | 24h volume & `vs 24h Avg`, local price alerts, manual Jagex event markers, buy limits & post-tax margins | Stale/unknown quotes suppress alerts, official URLs are allowlisted, GE tax rules are isolated and tested, and table views stay compact |

**Later.** After v0.6.0 and routine personal use, evaluate whether Market fully replaces everyday price checks before starting a second suite product.

## Suite roadmap

Only Market is currently scheduled. **Portfolio** is the preferred second suite product because it has a clearer initial scope and connects directly to Market quotes; **Intelligence** and **Research** are deferred until a concrete need justifies their larger scope.

| Candidate | Priority | Start when | Smallest useful connection |
| --- | --- | --- | --- |
| Portfolio | Preferred next | Personal cost basis and realized returns matter | Value manually entered holdings from Market quotes. Keep holdings private |
| Intelligence | Deferred | Following proposals through release becomes repetitive | Link a dated Jagex event to an item chart. Defer community ingestion until access is approved |
| Research | Deferred | A specific hypothesis and baseline can be tested | Replay a dated snapshot using only data available at the time |

**Considerations**. Keep item IDs, units and UTC timestamps consistent now. Introduce shared code or an exchange format only when a second tool consumes it. See [suite boundaries](docs/adr-0001-suite-boundaries.md), [design and storage](docs/market.md) and [ADR 0005](docs/adr-0005-local-market.md).
