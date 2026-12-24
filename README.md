# OSRS Market Suite

Local tools for the Old School RuneScape economy. Market is the first product. Intelligence, Portfolio and Research are future candidates.

## Run Market

The [roadmap](context/ROADMAP.md) defines the active scope.
Use CPython 3.14 with pip. From the repository root in PowerShell, set up once with network access.

```powershell
cd market
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Start live against the OSRS Wiki Real-time Prices API from `market/` with **`.venv\Scripts\python -m app`**.
Market launches immediately from the local cache in `~/.osrs-market/market.sqlite3` (if present),
refreshes `/mapping` (cached 24 hours) and `/latest` (every 60 seconds) in the background while open,
and sends a descriptive `User-Agent` header. Select any row to load cached historical average prices
and volume (`5m`, `1h`, `6h`, `24h`), sort columns with missing values last, and page results
(`10`, `25`, `50`, `100`, `250` per page; default `10`).

Start offline with eight simulated items using **`.venv\Scripts\python -m app --offline`**.
Open [Market](http://127.0.0.1:8765/). Use `--port 8766` if busy. Stop with Ctrl+C.
On POSIX replace `.venv\Scripts\python` with `.venv/bin/python`.
Search for Dragon boots or 11840. Press Enter on the star, restart Market and
open Watchlist to check persistence. Pins live in `~/.osrs-market/market.sqlite3`
from the first write.

In `--offline` mode, the simulation clock is fixed. Dragon boots show a recent high and a stale low
(over 15 minutes old). Shark has an unknown high trade time. Toxic blowpipe
has no low quote. These examples do not represent current prices.

Price data in live mode is provided by the [OSRS Wiki Real-time Prices API](https://prices.runescape.wiki/).
This is a fan-made tool and is not affiliated with Jagex Ltd.

For runtime only use `requirements.txt`. See [design and storage](context/MARKET.md).

Run the same checks as the Market CI job from that directory.

```powershell
.venv\Scripts\python -m pip check
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m unittest -v
```

## License

Licensed under the [Apache License 2.0](LICENSE).
