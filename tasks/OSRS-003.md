# OSRS-003 — v0.11.0: Analytics, Market integration & backup/restore

Status: active

- Priority: High
- Repository: .
- Milestone: M11 (`v0.11.0`)
- Scope: Implement flip & investment performance analytics, wealth growth attribution drill-down, Market historical chart buy/sell trade markers, Market inspector position summary & quick trade entry, transaction edit/delete corrections with chronological integrity validation, and versioned JSON backup/restore.
- Exclusions: Release hardening and final live-test polish (`OSRS-004`), post-`v1.0.0` sync/multi-account.
- [ ] `portfolio.py` computes flip/investment analytics (realized P&L by period, win rate, avg profit per flip, avg hold duration, total GE tax, top/bottom items) and wealth growth attribution between snapshots.
- [ ] `portfolio_store.py` supports atomic transaction edit/delete (rejecting edits that cause negative open quantity) and versioned JSON backup export + atomic validated restore.
- [ ] FastAPI routes expose `/portfolio/analytics`, `PATCH/DELETE /portfolio/transactions/{id}`, `GET /portfolio/items/{item_id}` (for Market inspector & chart markers) and `GET/POST /portfolio/backup`.
- [ ] Frontend overlays buy/sell markers on Market SVG charts, renders a compact **My position** card and **Record trade** button in the Market inspector, adds analytics & growth attribution panels, transaction edit/delete UI, and backup/restore controls.
- [ ] Offline Python and Node.js regression tests cover analytics, attribution, transaction correction validation, backup/restore round-trip and Market chart markers.
- [ ] Next action: Start after `OSRS-002` (`v0.10.0`) is merged.
