# Agent instructions

Shared rules for any coding agent. [Copilot instructions](.github/copilot-instructions.md) carry the same guidance.

- Read the [roadmap](ROADMAP.md) and [Market design](docs/market.md) before changing Market.
- Follow [ADR 0006](docs/adr-0006-responsible-api-usage.md) for all external data access. Before introducing or modifying network requests, verify provider usage guidance, evaluate aggregate traffic, document caching and failure behaviour, and cover request frequency and backoff with offline tests. Avoid unbounded retries, unnecessary polling and per-item requests where bulk endpoints exist.
- Keep calculations separate from HTTP and storage. Verify provider fields before using them.
- Cover behavior changes with offline tests. Run the [Verify](README.md#verify) checks from `market/`; they match CI and `config/checks.json` in the workspace.
- Tasks live in [`tasks/`](tasks/README.md). Delete closed tasks once merged.
