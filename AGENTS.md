# Agent instructions

Shared rules for any coding agent. [Copilot instructions](.github/copilot-instructions.md) carry the same guidance.

- Read the [roadmap](ROADMAP.md) and [Market design](docs/market.md) before changing Market.
- Keep calculations separate from HTTP and storage. Verify provider fields before using them.
- Cover behavior changes with offline tests. Run the [Verify](README.md#verify) checks from `market/`; they match CI and `config/checks.json` in the workspace.
- Tasks live in [`tasks/`](tasks/README.md). Delete closed tasks once merged.
