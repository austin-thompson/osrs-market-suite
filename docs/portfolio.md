# Portfolio product specification

[ADR 0007](adr-0007-portfolio-architecture.md) · [ADR 0001](adr-0001-suite-boundaries.md) · [ADR 0006](adr-0006-responsible-api-usage.md) · [Market guide](market.md) · [Roadmap](../ROADMAP.md)

## Overview

Portfolio is the personal wealth and trading ledger inside OSRS Market Suite. It runs in the same local browser application as Market under a dedicated top-level **Portfolio** tab while keeping all personal holdings, transactions, wealth snapshots, events and budgets private in `~/.osrs-market/portfolio.sqlite3`.

### Supported workflows

- **Long-term investors:** Track multi-day or multi-month positions, average cost, target sell prices, strategy tags, thesis notes and dual instant/patient unrealized P&L.
- **Active flippers:** Record quick buys and sells, inspect post-tax break-even prices, realized profit (today / 7D / 30D / all-time), win rate, average holding time and total GE tax paid.
- **Wealth & Ironman progression trackers:** Record hybrid bank snapshots (including equipped gear, inventory and GE assets) and Wealth Events (rare drops, gear upgrades, milestones, expenses) without needing to use trading features—Investments and Flips sections can simply be collapsed.

## Dashboard & navigation

- Top-level navigation switches between **Market** and **Portfolio** without losing state.
- Portfolio contains three primary collapsible, reorderable dashboard sections:
  1. **Investments** (default first)
  2. **Bank & Wealth** (default second)
  3. **Flips** (default third)
- Users can move sections up/down and collapse/expand any section; layout order and collapsed states persist in browser `localStorage`.
- Clicking an item in Portfolio opens it in the Market inspector/chart (or shows its position detail), and the Market inspector offers a quick **Record trade** action with the selected item prefilled.

## Positions & trading ledger (`v0.9.0`)

### Data model

- **Position (`positions`):** Belongs to `profile_id`, references numeric OSRS `item_id`, has `category` (`'investment'` or `'flip'`), optional `target_sell_gp`, optional `notes`, `status` (`'open'` or `'closed'`), `created_at` and `updated_at`. Multiple positions for the same `item_id` are allowed across categories (and separately within a category if desired).
- **Transaction (`transactions`):** Belongs to `position_id` and `profile_id`. Fields:
  - `side`: `'buy'` or `'sell'`
  - `quantity`: positive integer (`> 0`)
  - `unit_price_gp`: non-negative integer GP, or `NULL` only on an opening `'buy'` when acquisition cost is unknown
  - `ge_tax_gp`: integer GP (`>= 0`, defaults to `catalogue.ge_tax(unit_price_gp, item_id) * quantity` for sells, editable for historical/edge-case accuracy; `0` for buys)
  - `occurred_at`: UTC Unix seconds
  - `notes`: optional text
  - `source`: `'manual'` (reserved: `'import'`, `'runelite'`)
  - `external_id`: optional string for future idempotent sync
- **Tags (`tags` & `position_tags`):** Optional user-defined strategy tags (e.g. `Long-term`, `Speculative`, `Upcoming update`, `Seasonal`). Compact display in tables shows up to 1 tag plus a `+N` badge; full tags appear in position detail; tables support filtering by tag and hiding tags.

### Accounting & valuation rules

All position metrics are derived deterministically by replaying the position's transactions in chronological order (`occurred_at ASC, id ASC`):

1. **Weighted average cost:**
   - Each known-cost `buy` adds `quantity` and `quantity * unit_price_gp` to the open cost pool; `avg_cost_gp = round(open_cost_gp / open_qty)`.
   - If a position opens with `unit_price_gp IS NULL`, cost basis is marked unknown (`cost_basis_known = false`, `avg_cost_gp = null`).
2. **Partial and full sells:**
   - Selling cannot exceed current open quantity (validated at write time and on edit/delete replay).
   - Gross proceeds = `sell_qty * unit_price_gp`.
   - Net proceeds = `gross_proceeds - ge_tax_gp`.
   - When cost basis is known: `cost_removed = round(avg_cost_gp * sell_qty)` (or exact remaining `open_cost_gp` on full close), `realized_pnl_gp = net_proceeds - cost_removed`.
   - When cost basis is unknown: `realized_pnl_gp` for that sale is `null` (never fabricated).
   - Position status automatically becomes `'closed'` when `open_qty == 0` and `'open'` when `open_qty > 0`.
3. **Post-tax break-even price:**
   - Minimum integer unit sell price `p` such that `p - ge_tax(p, item_id) >= avg_cost_gp` (exact integer search/formula accounting for 2% tax, 5M cap and tax-exempt items like Old School bonds).
4. **Dual unrealized valuations:**
   - **Instant valuation (default):** Uses Market's latest `low.gp` (instant-sell quote) and preserves `low.status`.
   - **Patient valuation:** Uses Market's latest `high.gp` (patient-sell quote) and preserves `high.status`.
   - For each valuation side, when quote price is available:
     - `gross_value_gp = open_qty * quote_gp`
     - `est_tax_gp = open_qty * ge_tax(quote_gp, item_id)`
     - `net_value_gp = gross_value_gp - est_tax_gp`
     - `unrealized_pnl_gp = net_value_gp - open_cost_gp` (when cost basis known)
     - `unrealized_roi_pct = round((unrealized_pnl_gp / open_cost_gp) * 100, 2)` (when `open_cost_gp > 0`)
   - When quote price is unavailable (`None`), valuation fields are `null` and freshness status is surfaced.

## Bank & Wealth (`v0.10.0`)

### Hybrid wealth snapshots (`wealth_snapshots`)

Manual snapshots capture total account wealth in seconds without itemizing every bank slot:

- `bank_gp` (integer `>= 0`) — bank value (e.g. from RuneLite)
- `equipped_gp` (integer `>= 0`, default `0`) — worn equipment value
- `inventory_gp` (integer `>= 0`, default `0`) — carried inventory value
- `ge_assets_gp` (integer `>= 0`, default `0`) — open GE offers and uncollected proceeds
- `total_wealth_gp` — derived sum `bank_gp + equipped_gp + inventory_gp + ge_assets_gp`
- `cash_gp` (nullable integer `>= 0`) — liquid GP stack, explicitly documented as **included within** `total_wealth_gp` (never added on top)
- `tracked_investments_gp` / `tracked_flips_gp` — optional valuation snapshot recorded at snapshot time so historical growth attribution can measure changes in unrealized P&L
- `recorded_at` (UTC Unix seconds), `notes`, `source`, `external_id`

**Non-double-counting invariant:** Tracked investment and flip positions are components of total wealth, never summed on top of `total_wealth_gp`. Asset breakdown shows Cash, Equipment, Investments, Flips and Other/Unclassified only when reconciled without negative residuals; any ambiguous overlap stays unclassified.

### Wealth Events & milestones (`wealth_events`)

Optional dated entries plotted as markers on the wealth history chart:

- Supported `event_type`: `rare_drop`, `pvm`, `skilling`, `gear_acquisition`, `gear_upgrade`, `major_expense`, `bond`, `loss`, `milestone`, `other`.
- Fields: `title`, `event_type`, `occurred_at`, optional `item_id`, optional `quantity`, optional `value_gp`, `wealth_impact` (`'gain'`, `'loss'`, `'conversion'`, `'neutral'`), `notes`, `source`, `external_id`.
- Distinguishes **asset conversion** (e.g. buying a 100M weapon with existing cash → `conversion`, net wealth impact 0) from **new wealth** (e.g. receiving a 100M raid drop → `gain`).

### Capital allocation (`capital_allocations`)

Optional trading budget planner with **GP** default and **%** toggle:

- `reference_cash_gp`: confirmed cash balance used as the baseline for percentage calculations (updated via snapshot reconciliation or manual edit).
- `mode`: `'gp'` (default) or `'pct'`.
- `trading_budget_gp` / `investment_budget_gp` / `flip_budget_gp` (and percentage equivalents).
- **Deployed capital:** Sum of remaining known cost basis (`open_cost_gp`) across open positions in each category.
- **Estimated cash:** Starts from the latest reconciled cash balance (`reference_cash_gp` at `cash_reconciled_at`) and automatically adjusts for subsequent recorded buys (`- cost`) and sells (`+ net_proceeds`). Taking a new wealth snapshot with `cash_gp` reconciles estimated cash back to actual cash.
- **Soft budget warning:** Exceeding a category or total trading budget shows a warning in the trade entry form without blocking an explicit user override.
- **Predictable budgets:** Trades do not silently resize percentage budgets; an explicit **Rebalance** action recalculates GP budgets from current percentages and reconciled cash on demand.

## Analytics, Market integration & backup (`v0.11.0`)

- **Flip & investment analytics:** Realized profit over `24H`, `7D`, `30D`, `ALL`; completed flip count, win rate, average profit per completed flip, average holding duration, total GE tax paid, and top/bottom items by realized P&L.
- **Growth attribution:** For a selected range between two wealth snapshots, breaks total wealth delta into realized flip P&L, realized investment P&L, change in unrealized position P&L (when snapshot valuations exist), logged wealth events (`gain` / `loss`), and unattributed/other change.
- **Market integration:**
  - Market historical SVG charts overlay buy (▲) and sell (▼) markers for the selected item's Portfolio transactions within the visible date range, with hover tooltip details.
  - Market item inspector shows a compact **My position** summary card when the item is held (quantity, avg cost, instant/patient P&L) and a **Record trade** button that pre-fills the item.
  - Portfolio items link directly to their Market view/chart without exposing private quantities in URLs.
- **Corrections:** Edit or delete individual transactions with full validation (rejecting edits that would cause negative open quantity at any historical point) and deterministic recalculation.
- **Backup & restore:** Versioned JSON export (`schema: 1`) of all Portfolio tables for the active profile, plus atomic restore/import with schema validation so corrupted payloads never partially overwrite existing data.

## Offline simulation & verification (`v0.12.0`)

- In `--offline` mode, Portfolio serves a deterministic simulated dataset (sample investments, active and completed flips, wealth snapshots, wealth events and capital allocation) tied to `catalogue.NOW` using an isolated in-memory/temporary SQLite database.
- Offline Python (`unittest`) and Node.js (`test_market_js.mjs`) regression tests cover:
  - Boundary isolation (`test_boundaries.py`), `mypy`, `ruff` and `pip check`.
  - Average cost, partial sales, full close, unknown-cost positions, GE tax & break-even, dual instant/patient valuations, stale/missing quotes.
  - Snapshot non-double-counting, wealth event impact classification, GP/% capital allocation, cash auto-adjustment and reconciliation, explicit rebalance.
  - Analytics, growth attribution, transaction edit/delete validation, JSON backup/restore round-trip.
  - UI rendering, section reorder/collapse persistence, tag filtering, trade entry, wealth chart, Market trade markers and narrow RuneLite layout responsiveness.
