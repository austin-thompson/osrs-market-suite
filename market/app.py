import argparse
import sqlite3
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

import wiki
from catalogue import ITEMS, catalogue, pins, simulated_history

DATABASE = Path.home() / ".osrs-market" / "market.sqlite3"
OFFLINE = False
WIKI_BASE_URL = wiki.BASE_URL
REFRESH_INTERVAL = wiki.REFRESH_INTERVAL


def _refresh_once():
    return wiki.refresh(DATABASE, base_url=WIKI_BASE_URL)


def _refresh_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        _refresh_once()
        stop.wait(REFRESH_INTERVAL)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    stop = threading.Event()
    worker = None
    if not OFFLINE:
        worker = threading.Thread(target=_refresh_loop, args=(stop,), daemon=True)
        worker.start()
    try:
        yield
    finally:
        stop.set()
        if worker is not None:
            worker.join(timeout=2)


app = FastAPI(title="OSRS Market", openapi_url=None, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.get("/market.js")
def script():
    return FileResponse(Path(__file__).with_name("market.js"), media_type="text/javascript")


@app.get("/catalogue")
def snapshot():
    if OFFLINE:
        return dict(catalogue(), mode="offline", last_error=None, last_attempt=None)
    try:
        return wiki.load_live_catalogue(DATABASE)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Catalogue storage unavailable") from exc


@app.post("/refresh")
def refresh_now():
    if OFFLINE:
        raise HTTPException(409, "Refresh is disabled in offline simulated mode")
    result = _refresh_once()
    return result


@app.get("/items/{item_id}/history")
def item_history(
    item_id: int,
    interval: str = "1h",
    start: int | None = None,
    end: int | None = None,
    refresh: bool = False,
):
    if interval not in wiki.VALID_INTERVALS:
        raise HTTPException(400, f"Invalid interval; choose from {', '.join(wiki.VALID_INTERVALS)}")
    if start is not None and end is not None and start > end:
        raise HTTPException(400, "start must be <= end")
    valid = item_id in ITEMS if OFFLINE else item_id in wiki.known_item_ids(DATABASE)
    if not valid:
        raise HTTPException(404, "Unknown item")
    if OFFLINE:
        return simulated_history(item_id, interval, start=start, end=end)
    try:
        return wiki.fetch_history(
            DATABASE,
            item_id,
            interval,
            start=start,
            end=end,
            base_url=WIKI_BASE_URL,
            force=refresh,
        )
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "History storage unavailable") from exc


def watchlist(item_id=None, pinned=False):
    try:
        return pins(DATABASE, item_id, pinned)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Watchlist storage unavailable") from exc


@app.get("/pins")
def saved():
    return watchlist()


@app.put("/pins/{item_id}")
@app.delete("/pins/{item_id}")
def change(item_id: int, request: Request):
    if request.method == "PUT":
        valid = item_id in ITEMS if OFFLINE else item_id in wiki.known_item_ids(DATABASE)
        if not valid:
            raise HTTPException(404, "Unknown item")
    else:
        existing = watchlist()
        if item_id not in existing:
            known = item_id in ITEMS if OFFLINE else item_id in wiki.known_item_ids(DATABASE)
            if not known:
                raise HTTPException(404, "Unknown item")
    return watchlist(item_id, request.method == "PUT")


@app.get("/")
async def home() -> FileResponse:
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Start OSRS Market on localhost")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run with the fixed simulated catalogue and no network requests",
    )
    parser.add_argument(
        "--wiki-base-url",
        default=wiki.BASE_URL,
        help="Override the OSRS Wiki prices API base URL",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")
    OFFLINE = args.offline
    WIKI_BASE_URL = args.wiki_base_url
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
