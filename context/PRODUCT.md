# Product Definition

## Problem statement

Players need a quick local check of Grand Exchange prices, trade ages, volume and recent changes. Market should support finding an item, inspecting its history and following it without running a forecast. See [suite ownership](MARKET.md#product-ownership).

## Existing analyst workflow

The following audience and forecasting use cases apply to the retained backend and future Research tool.

### Target user

- Individual players, makers, and analysts who want reproducible local analysis.
- Developers who want a clean forecasting architecture without cloud lock-in.

### Core use cases

- Track selected item prices over time with data provenance.
- Generate forecasts for configured horizons.
- Compare forecast quality by model and horizon.
- Audit historical predictions against realized outcomes.

## Product principles

- A forecast without an evaluation history is merely a decorated opinion.
- Historical integrity is mandatory: never rewrite past predictions.
- Keep architecture simple until complexity is justified by measured bottlenecks.
- Prefer explicit contracts over hidden conventions.

## MVP boundaries

The current MVP focus remains:

- Item mapping + 5-minute and 1-hour observation ingestion.
- Baseline forecasting candidates.
- Walk-forward evaluation and per-item/per-horizon champion selection.
- API endpoints for items, prices, forecasts, and model performance.
- Readable synthesis and recommendation outputs that explain the current signal.

## Current MVP-slice status (Phases 5-8)

The current implementation has completed the initial MVP slices for the later analyst-facing phases:

- Phase 5: ranking and recommendation outputs now expose synthesis-backed scores, signal labels, reason codes, and champion-model metadata for requested horizons.
- Phase 6: analysis-summary, enriched explanation, and cohort-comparison endpoints provide compact signal views, evidence narratives, and side-by-side comparisons.
- Phase 7: the operational-summary endpoint exposes service health, configurable freshness status, stable warning codes, structured warning classifications, and the latest ingested observation timestamp.
- Phase 8: persisted watchlists and saved-analysis preferences provide reusable item sets, filters, horizons, and top-N choices.

What remains beyond these first slices:

- Phase 5 still benefits from richer portfolio-style ranking behavior and more sophisticated watchlist workflows.
- Phase 6 can still benefit from benchmark-history workflows beyond the current single-item and cohort views.
- Phase 7 can expand only as concrete operational monitoring needs emerge.
- Phase 8 may later add local annotations without introducing accounts or collaboration.

The next expansion phases are intended to improve usability and comparability for analysts, not to broaden the product into unrelated experiences. The current Phase 5-8 slices keep the scope tight while proving the API contract for ranking, analysis summaries, operational visibility, and simple saved watchlists without drifting into UI polish or speculative features. While the MVP is still being completed, future phase design should stay tightly scoped to transparent forecasting, ranking, explainability, reliability, and lightweight personalization work.

## Cycle 3 product boundary

Cycle 3 delivered reusable saved-analysis preferences, clearer evidence narratives, and more actionable
operational status. Saved preferences configure existing ranking workflows; they do not introduce a
generic settings platform, user accounts, collaboration, or automatic execution. The first contract
supports a saved name, horizon, ranking filters, top-N limit, and an optional watchlist reference.

## Non-goals

- Automated trading.
- Guaranteed-profit recommendations.
- Public multi-tenant hosting in MVP.
- RuneLite account integration.

## Risks and limitations

- External API schema changes may break ingestion.
- Low-liquidity items can produce unstable forecasts.
- Data latency and staleness can impact apparent model quality.

## Attribution and disclaimers

- This project is not affiliated with Jagex, RuneLite, or the OSRS Wiki.
- Forecasts are experimental and are not guaranteed profit signals.
