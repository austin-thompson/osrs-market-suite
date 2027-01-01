# ADR 0006 · Responsible external API usage

Status · Accepted direction, 2027-01-01. Applies across all products in the OSRS Market Suite.

[Suite boundaries](adr-0001-suite-boundaries.md) · [ADR 0005](adr-0005-local-market.md) · [Market guide](market.md) · [Roadmap](../ROADMAP.md)

## Context

The Old School RuneScape community relies on shared volunteer-run infrastructure—principally the OSRS Wiki (hosted by Weird Gloop) and RuneLite—alongside Jagex's official web endpoints.

In 2026, the OSRS Wiki and RuneLite maintainers documented escalating infrastructure strain from automated tools and low-effort AI-generated software:

- On 2026-09-16, the director of the OSRS Wiki and the creator of RuneLite published [OSRS Wiki and RuneLite are increasingly under strain from low-effort AI development](https://oldschool.runescape.wiki/w/User:Cook_Me_Plox/OSRS_Wiki_and_RuneLite_are_increasingly_under_strain_from_low-effort_AI_development), detailing a plugin that hotlinked wiki images per frame and retried failures indefinitely, consuming ~700 TB of bandwidth over three days (versus ~4 TB on a normal day), alongside 2–3 infrastructure incidents per week from poorly designed tools.
- In March 2026, Weird Gloop published [Aggressive AI scrapers are making it kinda suck to run wikis](https://weirdgloop.org/blog/clankers), highlighting how spiky automated traffic degrades shared wiki services.
- The [OSRS Wiki Real-time Prices acceptable use policy](https://oldschool.runescape.wiki/w/RuneScape:Real-time_Prices) requires a descriptive `User-Agent`, favours bulk endpoints over per-item loops, and reserves the right to block abusive traffic.
- The [Weird Gloop API](https://api.weirdgloop.org/) and [Weird Gloop Terms of Use](https://weirdgloop.org/terms) distinguish explicitly documented public API endpoints from unapproved automated scraping.

Because this repository uses AI-assisted development and plans to expand beyond price quotes into game updates and future suite tools, responsible external API consumption must be a permanent architectural standard rather than an afterthought.

## Decision

Every external HTTP integration in the OSRS Market Suite must follow these principles:

1. **Prefer documented APIs and bulk endpoints.** Never scrape HTML when a documented JSON/API endpoint exists, and never loop per-item requests when a bulk endpoint covers the dataset.
2. **Verify provider permissions before enabling automated requests.** Check published terms, acceptable use policies and robots/API guidance before adding a new provider or background collector. When permission for automated polling is unclear, start with user-triggered fetches and confirm with the provider first.
3. **Cache successful and empty responses persistently.** Store fetched data and collection timestamps in local SQLite so restarts do not trigger redundant refetches and empty datasets do not re-query on every view.
4. **Honour rate limits and back off on failure.** Parse and enforce `Retry-After` headers on HTTP 429 and 503 responses across both background and user-triggered requests. Apply capped exponential backoff on repeated failures in background loops. Never retry in a tight or unbounded loop.
5. **Deduplicate concurrent in-flight requests.** Coalesce simultaneous requests for the same resource (single-flight) so multi-window or rapid UI interactions issue at most one upstream call.
6. **Never couple network requests to UI render loops.** Keep external HTTP calls in explicit backend refresh or fetch operations; never hotlink external images or trigger fetches per frame.
7. **Identify the client clearly.** Send a descriptive `User-Agent` header with the project name, version and repository URL on every outbound request.
8. **Design for aggregate traffic.** Evaluate how a request pattern scales across many installations. Never crawl the full item catalogue in the background; prefer on-demand cached fetches or a periodically published shared dataset (subject to redistribution permission) for non-realtime data.
9. **Degrade gracefully offline.** Serve cached local data during provider outages, rate limits or offline sessions without losing user state.
10. **Enforce request budgets in offline tests.** Cover caching TTLs, empty-response caching, `Retry-After` enforcement, exponential backoff and in-flight deduplication with deterministic offline regression tests.

## Consequences

- Provider-specific endpoints, cache TTLs and backoff constants are documented in [docs/market.md](market.md) so they can evolve without rewriting this ADR.
- Coding agent instructions ([AGENTS.md](../AGENTS.md) and [.github/copilot-instructions.md](../.github/copilot-instructions.md)) require checking this ADR before adding or modifying any external network request.
- Any future suite tool (Intelligence, Portfolio, Research) inherits these rules and should reuse cached observations rather than duplicating upstream polling.

## Revisit triggers

- Market moves from single-user local execution to shared or multi-user hosting.
- A provider introduces a new API version (such as Prices API v2), changes its acceptable use policy or offers a bulk export that reduces request volume.
