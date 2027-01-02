# Agent instructions

Shared rules for any coding agent working in this repository.

- Read the [roadmap](ROADMAP.md), [Market design](docs/market.md) and [Portfolio design](docs/portfolio.md) before changing Market or Portfolio.
- Follow [ADR 0006](docs/adr-0006-responsible-api-usage.md) for all external data access. Before introducing or modifying network requests, verify provider usage guidance, evaluate aggregate traffic, document caching and failure behaviour, and cover request frequency and backoff with offline tests. Avoid unbounded retries, unnecessary polling and per-item requests where bulk endpoints exist.
- Follow [ADR 0007](docs/adr-0007-portfolio-architecture.md) for private Portfolio data. Keep personal holdings, transactions, snapshots and budgets in `~/.osrs-market/portfolio.sqlite3` (never mixed into `market.sqlite3` or sent to external APIs), and isolate `--offline` simulations from real personal data.
- Keep calculations separate from HTTP and storage. Verify provider fields before using them.
- Cover behavior changes with offline tests. Run the [Verify](README.md#verify) checks from `market/`; they match CI and `config/checks.json` in the workspace.
- Tasks live in [`tasks/`](tasks/README.md). Delete closed tasks once merged.
