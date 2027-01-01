# Market development

Read ROADMAP.md, docs/market.md and docs/adr-0006-responsible-api-usage.md before changing Market.
Follow ADR 0006 for all external data access: verify provider usage guidance, cache successful and empty responses, honour Retry-After and backoff, deduplicate concurrent requests, and cover request budgets with offline tests.
Keep calculations separate from HTTP and storage. Verify provider fields before using them.
Cover behavior changes with offline tests and run the checks in README.md.
