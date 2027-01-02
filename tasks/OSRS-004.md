# OSRS-004 — v0.12.0: Refinement, offline simulation & release hardening

Status: active

- Priority: High
- Repository: .
- Milestone: M12 (`v0.12.0`)
- Scope: Complete deterministic offline Portfolio simulation data, end-to-end integration tests across Market + Portfolio, stale/missing quote edge-case hardening, narrow RuneLite side-by-side layout polish, documentation sync (`README.md`, `docs/market.md`, `docs/portfolio.md`, `ROADMAP.md`) and pre-`v1.0.0` stability verification.
- Exclusions: Tagging `v1.0.0` (reserved for explicit owner approval after real-world gameplay evaluation).
- [ ] `--offline` mode launches cleanly with rich, deterministic simulated Portfolio data (investments, flips, snapshots, wealth events, capital allocation) completely isolated from `~/.osrs-market/portfolio.sqlite3`.
- [ ] End-to-end tests verify Market + Portfolio together under cold start, stale quotes, missing quotes, unknown-cost positions, transaction corrections, backup/restore and restarts.
- [ ] Desktop, narrow RuneLite side-by-side and pop-out layouts are verified with zero layout regressions.
- [ ] All docs (`README.md`, `ROADMAP.md`, `docs/market.md`, `docs/portfolio.md`) accurately reflect shipped behavior.
- [ ] Full verification suite (`ws check --project osrs-market-suite`, `ws guard`) passes cleanly.
- [ ] Next action: Start after `OSRS-003` (`v0.11.0`) is merged.
