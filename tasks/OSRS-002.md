# OSRS-002 — v0.10.0: Bank & Wealth, Wealth Events & Capital Allocation

Status: active

- Priority: High
- Repository: .
- Milestone: M10 (`v0.10.0`)
- Scope: Implement hybrid wealth snapshots (bank, equipped gear, inventory, GE assets, cash), wealth history SVG chart with range toggles, Wealth Events & milestones (including Ironman progression and asset-conversion vs new-wealth distinction), and GP/% capital allocation with category budgets, deployed capital tracking, estimated cash auto-adjustment, snapshot reconciliation, soft budget warnings and explicit Rebalance.
- Exclusions: Growth attribution drill-down, flip analytics, Market chart markers and JSON backup/restore (`OSRS-003`).
- [ ] `portfolio_store.py` adds `wealth_snapshots`, `wealth_events` and `capital_allocations` tables with `profile_id`, `source` and `external_id`.
- [ ] `portfolio.py` computes snapshot totals, non-double-counted asset breakdowns, wealth deltas (`24H`, `7D`, `30D`, `ALL`), estimated cash from reconciled baseline + subsequent trades, GP/% budget conversions and rebalance calculations.
- [ ] FastAPI routes expose `/portfolio/snapshots`, `/portfolio/wealth-events`, `/portfolio/allocation` and `/portfolio/allocation/rebalance`.
- [ ] Frontend implements the **Bank & Wealth** dashboard section (snapshot form, SVG wealth history chart with Wealth Event markers, asset breakdown bar, Wealth Events timeline) and **Capital Allocation** panel (GP/% toggle, budget progress bars, soft warning on trade entry, Rebalance action).
- [ ] Offline Python and Node.js regression tests cover snapshot non-double-counting, wealth events, cash reconciliation, GP/% allocation and UI flows.
- [ ] Next action: Start after `OSRS-001` (`v0.9.0`) is merged.
