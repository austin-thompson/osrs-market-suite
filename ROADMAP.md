# Roadmap

## Market product

**M4 complete (Post-MVP expansion).** [Run Market](README.md#getting-started) for live OSRS Wiki prices, sortable Activity (`24h Vol`, `vs 24h Avg`) and Margins (`Margin`, `ROI %`) views, pagination, local price alerts, manual official Jagex event markers, 4h buy limits, post-tax margins, and historical price/volume charts.

**Next up is real-world use.** Use Market for everyday price checks and let actual friction guide further additions or a second suite tool.
The original simulated chart and sorting demo is available with `git show 00a1805:prototype/index.html`.

| Milestone | Scope | Done when |
| --- | --- | --- |
| M1 · Offline workflow | Local browser UI, fixture catalogue, high and low quotes, SQLite pins | One command after setup. Search by ID or name, pin and unpin across restarts, distinguish a missing side from an old trade and handle no results |
| M2 · Live prices | Wiki mapping and latest prices, background refresh while open | Verify provider usage guidance and attribution before live access. Show separate trade ages and last successful sync. Test cold start offline, cached startup, failed refresh and recovery without losing pins |
| M3 · Complete MVP | Historical price and volume charts, sortable market table | Repeated buckets do not inflate volume, overlapping ranges agree, missing values sort last and selecting a row opens the right history |
| M4 · Post-MVP utility | 24h volume & `vs 24h Avg`, local price alerts, manual Jagex event markers, buy limits & post-tax margins | Stale/unknown quotes suppress alerts, official URLs are allowlisted, GE tax rules are isolated and tested, and table views stay compact |

**Later**. After a week of routine use, review whether Market replaces everyday price checks. Prioritize the biggest remaining friction. Candidate additions include verified margins, buy limits, official news links, alerts and event markers.

## Suite roadmap

Only Market is scheduled. Pick the next tool by the first recurring need. These are alternatives, not sequential phases.

| Candidate | Start when | Smallest useful connection |
| --- | --- | --- |
| Intelligence | Following proposals through release becomes repetitive | Link a dated Jagex event to an item chart. Defer community ingestion until access is approved |
| Portfolio | Personal cost basis and realized returns matter | Value manually entered holdings from Market quotes. Keep holdings private |
| Research | A specific hypothesis and baseline can be tested | Replay a dated snapshot using only data available at the time |

**Considerations**. Keep item IDs, units and UTC timestamps consistent now. Introduce shared code or an exchange format only when a second tool consumes it. See [suite boundaries](docs/adr-0001-suite-boundaries.md), [design and storage](docs/market.md) and [ADR 0005](docs/adr-0005-local-market.md).
