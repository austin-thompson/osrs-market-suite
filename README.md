# OSRS Market Suite

Local tools for the Old School RuneScape economy. Market is the first product. Intelligence, Portfolio and Research are future candidates.

## Run Market

The [roadmap](context/ROADMAP.md) defines the active scope. Market runs offline with eight simulated items.
Use CPython 3.14 with pip. From the repository root in PowerShell, set up once with network access.

```powershell
cd market
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Start offline from `market/` with **`.venv\Scripts\python -m app`**.
Open [Market](http://127.0.0.1:8765/). Use `--port 8766` if busy. Stop with Ctrl+C.
On POSIX replace `.venv\Scripts\python` with `.venv/bin/python`.
Search for Dragon boots or 11840. Press Enter on the star, restart Market and
open Watchlist to check persistence. Pins live in `~/.osrs-market/market.sqlite3`
from the first write.

The simulation clock is fixed. Dragon boots show a recent high and a stale low
(over 15 minutes old). Shark has an unknown high trade time. Toxic blowpipe
has no low quote. These examples do not represent current prices.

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
