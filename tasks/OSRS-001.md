# OSRS-001 — v0.9.0: Portfolio foundation, ledger & dashboard

Status: active

- Priority: High
- Repository: .
- Milestone: M9 (`v0.9.0`)
- Scope: Implement private Portfolio SQLite storage (`portfolio.sqlite3`), pure calculation module (`portfolio.py`), single-profile & source-provenance foundation, Investments & Flips positions/transactions (average cost, partial sales, unknown-cost openings, GE tax, break-even, dual instant/patient valuations, custom tags, targets & notes), FastAPI `/portfolio*` endpoints, and the rearrangeable/collapsible Portfolio dashboard tab in the frontend.
- Exclusions: Bank snapshots, Wealth Events, Capital Allocation (`OSRS-002`), Analytics/Market chart markers/Backup (`OSRS-003`), RuneLite sync and multi-account UI (post-`v1.0.0`).
- [ ] `market/portfolio.py` implements pure position replay, weighted average cost, partial/full sales, unknown-cost openings, exact post-tax break-even, and dual instant/patient valuations with zero SQLite/HTTP imports.
- [ ] `market/portfolio_store.py` implements `~/.osrs-market/portfolio.sqlite3` with `profiles`, `positions`, `transactions`, `tags`, `position_tags`, source provenance (`source`, `external_id`) and atomic writes; `--offline` uses an isolated simulation DB.
- [ ] `market/test_boundaries.py`, CI (`ci.yml`), `README.md` and workspace `config/checks.json` enforce boundaries and `mypy` on `portfolio.py` and `portfolio_store.py`.
- [ ] FastAPI routes serve Portfolio dashboard, position CRUD, transaction logging, and tag CRUD without leaking private data to `wiki.py`.
- [ ] Frontend adds top-level **Market | Portfolio** tab navigation, rearrangeable & collapsible **Investments / Bank & Wealth (placeholder) / Flips** sections persisted in `localStorage`, position tables with compact tags, dual instant/patient toggle, and quick trade entry.
- [ ] Offline Python and Node.js regression tests pass (`pip check`, `ruff`, `mypy`, `unittest`, `node --check`, `node --test`).
- [ ] Next action: Branch off `origin/main` after foundation PR merges and implement `portfolio.py`, `portfolio_store.py`, API routes, UI and tests.
