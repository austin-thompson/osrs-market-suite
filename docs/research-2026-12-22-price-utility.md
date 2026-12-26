# Should we archive the OSRS forecaster?

2026-12-22 · [Suite boundaries](adr-0001-suite-boundaries.md) · [Roadmap](../ROADMAP.md)

## Historical recommendation

The [suite decision](adr-0001-suite-boundaries.md) supersedes the reuse plan and revisit trigger below. The implementation findings describe the original forecaster.

Pause forecast development. Keep the repository through one working local screen. Confidence is high that useful components exist and moderate that the current stack will be convenient enough. A fresh start would simplify deployment but would mean rebuilding ingestion, history and saved lists.

Design for the question **What changed in my items since I last checked, and what might explain it?**

## Evidence

All sources inspected 2026-12-22. Product descriptions are vendor claims. Local observations come from static inspection of the forecaster at commit `136b73d`.

| Source | Observation | Design implication |
| --- | --- | --- |
| Local `src/osrs_price_forecaster/infrastructure/clients/osrs_wiki.py` | Handles mapping, latest, five-minute and hourly data | Verify which timestamps and volumes survive storage before designing quotes |
| Local `src/osrs_price_forecaster/api/routes/v1.py` | Item list is paginated with names and IDs, prices are per item, saved lists exist | Add one batch watchlist query and full-catalogue search |
| Local `docker-compose.yml` and tracked files | PostgreSQL, API, collector and forecaster. No browser UI or community feed found | Test a same-origin page with forecaster off and bind published ports to loopback |
| [GE Tracker](https://www.ge-tracker.com/) | Item prices and alerts | Start with fast lookup. Defer alerts |
| [07Flip](https://07flip.com/about) | Already offers update impact analysis alongside trading tools | Prioritize filtering updates to personal holdings |
| [FlipSmart](https://flipsmart.net/pricing) | Ranked recommendations and flip slots | Borrow the short list format. Let the user choose items |
| [Jagex](https://oldschool.runescape.com/) | Dated news and updates | Link each chart marker to its source |
| [Reddit policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) | Explicit approval required for API access | Keep automated collection disabled pending approval for the intended analysis |

## First screen

Open directly to a saved watchlist with one search box. Show item, latest high and low with separate ages, estimated margin after tax, 24h change and volume, and a small update indicator. Hide unavailable metrics. Never turn missing prices into zero. Verify tax rules and exemptions before displaying estimates.

Select a row to open a price and volume chart beside the list. Keep the selected range and sort order. Below the chart, show official events and community discussion separately. Save the last successful visit locally so returning users can filter to new events. Keep forecasts and system diagnostics off the main screen.

For example, a proposed weapon buff gets a proposal marker. A later release gets its own marker. Show price movement around both dates without attributing the move to either event. Allow manual links to related supplies when a post omits their names.

## Product boundaries

Build OSRS Market first in the [local tool suite](adr-0001-suite-boundaries.md). The other three products remain candidates outside the current delivery roadmap.

| Product | Question it answers | Owns | When to consider a separate build |
| --- | --- | --- | --- |
| Price utility | What is this item trading for, and what changed? | Item catalogue, prices, history, volume, margins, watchlists, filters, price alerts and official news links | Build first. Success means routine price checks are faster than visiting another site |
| Game and community tracker | What is Jagex proposing, and how are players responding? | Proposal and poll histories, release calendar, topic subscriptions, discussion sources, mention counts and sentiment | You want to follow an update across multiple posts even when no tradeable item is involved |
| Trade journal | What do I own, and how did my trades perform? | Private holdings, executed trades, cost basis, realized profit and bank imports | You want a persistent transaction history and reconciliation across sessions |
| Research lab | Does a market hypothesis hold up historically? | Custom indices, correlations, event studies, models, backtests and experiment results | You have a repeatable research question, a baseline and a way to evaluate the result |

### Where features cross the line

- A watchlist records interest. Adding quantities, purchase prices or completed trades starts a journal. A hypothetical margin calculator stays in the utility.
- The utility can show a dated Jagex link on a chart. Tracking a proposal through revisions, polls and release belongs to the tracker. A news marker never implies causation.
- Sorting observed volume or showing a heatmap stays in the utility if useful. Testing whether volume predicts returns belongs in the lab.
- Price threshold alerts belong to the utility. Topic alerts belong to the tracker. A combined notification inbox can wait for demand.

### Integration rules

Follow the [suite conventions](adr-0001-suite-boundaries.md#conventions-for-the-first-market-build). Optional sentiment summaries should include a source, sample size and observation window.

Acceptance test for independence — with no community credentials, holdings, model jobs or news access, search, charts and saved lists still work from available market data. An unavailable sentiment feed shows no reading, never a neutral score.

## Proposed price utility plan

One maintainer in the existing project. Each step can ship independently.

| Step | Files or components | Acceptance check | Rollback |
| --- | --- | --- | --- |
| 1. Local utility | Compose, API routes, repository queries, new static page | One command from configured checkout. Find an item beyond page one, pin it, restart, see history with forecasts off. Disconnect the feed and show cached values marked stale | Disable page and batch route, preserve data |
| 2. Official updates | New event table, collector and chart markers | Start with manually entered Jagex links. Verify permitted feed access before polling. Deduplicate edits by URL, distinguish proposal, poll and release, allow correction of false item matches | Disable collector and markers |
| 3. Everyday monitoring | Saved filters and local price alerts | Add only after daily use reveals a repeated check. Verify stale quotes cannot trigger alerts | Disable alerts and retain watchlists |

Community tracker discovery can begin with external search links for r/2007scape and r/OSRSflipping. Test synthetic discussions offline. With approved access, distinguish sparse samples from mixed views and support removal of cached discussion data. This work is independent of price utility milestones.

## Revisit trigger

After a week of personal use, check whether lookup, restart and stale data recovery work without manual database or model maintenance. If these pass, retain the project and update its product docs. If ordinary use requires running forecasts or repeated database repair, compare a small SQLite prototype against the same checks. Archive only after verifying a replacement can reopen exported watchlists and history and obtaining explicit approval.

No runtime tests, live ingestion, source permissions or sentiment accuracy were verified in this review.
