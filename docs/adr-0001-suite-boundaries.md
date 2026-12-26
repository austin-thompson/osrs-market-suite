# ADR 0001 · OSRS tool suite boundaries

2026-12-22 · Suite direction accepted. Product names and integration details are working proposals.

[Roadmap](../ROADMAP.md) · [Market guide](market.md) · [Product boundaries and build criteria](research-2026-12-22-price-utility.md#product-boundaries) · [ADR 0005](adr-0005-local-market.md)

## Context and constraints

The goal is a locally hosted suite with a consistent experience. Start with everyday price checks. Each tool should remain useful when the others are absent or offline.

## Options and trade-offs

Independent builds risk incompatible item histories and duplicate collection. A shared platform built upfront would delay the first useful screen. Start with one application and agree on the meaning of exchanged data. Choose the transport when a second tool needs it.

## Decision and rationale

| Tool | Owns | Potential connections | Priority |
| --- | --- | --- | --- |
| OSRS Market | Catalogue, quotes, history, watchlists and price alerts | Supplies market data and opens item charts from other tools | First build |
| OSRS Intelligence | Development blogs, polls, releases and community analysis | Supplies sourced event markers to Market and historical events to Research | Future candidate |
| OSRS Portfolio | Holdings, transactions and realized results | Reads Market quotes for valuation. Keeps quantities and purchase prices private | Future candidate |
| OSRS Research | Hypotheses, backtests, indices and forecasts | Reads dated Market and Intelligence snapshots. Keeps experimental outputs separate from observed prices | Experimental |

### Conventions for the first Market build

- Key items by numeric OSRS item ID. Treat names as display labels. Give each item a stable local route such as `/items/{id}` so other tools can link directly to its chart.
- Preserve source, UTC observation time and collection time. Keep high and low timestamps separate. Identify the interval for aggregated prices and volumes. Use integer GP for trade prices and item counts for volume. Preserve missing values and flag stale data.
- Keep the Wiki client behind Market's data access layer. Give other tools read-only views or exports when needed. Each tool controls changes to its own records.
- Reuse item search, GP formatting, freshness labels and chart conventions as screens appear. Keep the local base URL configurable for links between apps.

### When a second tool needs data

Start with a link for navigation or a versioned local snapshot for analysis. Add a local API only if live reads justify it. Document fields and units with a small example and a compatibility test. Avoid direct access to another tool's tables. Defer a shared package, background service or message broker until there is a concrete need.

For example, Intelligence can link one proposal to several item IDs. Give the event a stable ID, source URL, stage, publication time and first-seen time. Market can mark the chart, Portfolio can link to that chart without sending holdings, and Research can exclude revisions unavailable at the simulated date. Preserve dated revisions if historical replay is needed.

## Consequences, verification and revisit trigger

The current product milestones and suite triggers live in [ROADMAP.md](../ROADMAP.md). Use [market.md](market.md) for data and storage conventions. Keep dependencies shallow and isolate the Market runtime from the forecaster dependency set.

2026-12-22 · [ADR 0005](adr-0005-local-market.md) supersedes the PostgreSQL reuse plan for Market. Build fresh in the same repository with FastAPI, SQLite and one process. Keep the forecaster in Git history for reference. Revisit scaling only after measured demand.

For Market, check a renamed item still opens by ID and a missing quote stays unknown. With the other tools disabled, verify search, charts and watchlists using cached data.

When the first consumer is chosen, test one exchange end to end, including stale data and an unsupported schema version. Confirm no private positions appear in shared data. Revisit packaging and deployment then. Before M2, retire the forecaster and standalone preview from the working tree. Project commit `00a1805` retains both, including Wiki fixtures and the simulated chart UI. Leave existing databases untouched.
