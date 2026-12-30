import argparse
import sqlite3
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import store
import wiki
from catalogue import ITEMS, catalogue, evaluate_alert, pins, simulated_history

DATABASE = Path.home() / ".osrs-market" / "market.sqlite3"
OFFLINE = False
WIKI_BASE_URL = wiki.BASE_URL
REFRESH_INTERVAL = wiki.REFRESH_INTERVAL


def _refresh_once() -> dict[str, Any]:
    return wiki.refresh(DATABASE, base_url=WIKI_BASE_URL)


def _refresh_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        _refresh_once()
        stop.wait(REFRESH_INTERVAL)


def _is_known(item_id: int) -> bool:
    return item_id in (ITEMS if OFFLINE else wiki.known_item_ids(DATABASE))


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    stop = threading.Event()
    worker: threading.Thread | None = None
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
def script() -> FileResponse:
    return FileResponse(Path(__file__).with_name("market.js"), media_type="text/javascript")


@app.get("/catalogue")
def snapshot() -> dict[str, Any]:
    if OFFLINE:
        return dict(catalogue(), mode="offline", last_error=None, last_attempt=None)
    try:
        return wiki.load_live_catalogue(DATABASE)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Catalogue storage unavailable") from exc


@app.post("/refresh")
def refresh_now() -> dict[str, Any]:
    if OFFLINE:
        raise HTTPException(409, "Refresh is disabled in offline simulated mode")
    return _refresh_once()


@app.get("/items/{item_id}/history")
def item_history(
    item_id: int,
    interval: str = "1h",
    start: int | None = None,
    end: int | None = None,
    refresh: bool = False,
) -> dict[str, Any]:
    if interval not in wiki.VALID_INTERVALS:
        raise HTTPException(400, f"Invalid interval; choose from {', '.join(wiki.VALID_INTERVALS)}")
    if start is not None and end is not None and start > end:
        raise HTTPException(400, "start must be <= end")
    if not _is_known(item_id):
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


def watchlist(item_id: int | None = None, pinned: bool = False) -> list[int]:
    try:
        return pins(DATABASE, item_id, pinned)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Watchlist storage unavailable") from exc


@app.get("/pins")
def saved() -> list[int]:
    return watchlist()


@app.put("/pins/{item_id}")
@app.delete("/pins/{item_id}")
def change(item_id: int, request: Request) -> list[int]:
    pinned = request.method == "PUT"
    # Unpinning an already-saved id stays allowed even if it left the catalogue.
    if (pinned or item_id not in watchlist()) and not _is_known(item_id):
        raise HTTPException(404, "Unknown item")
    return watchlist(item_id, pinned)


class AlertCreate(BaseModel):
    item_id: int
    side: Literal["high", "low"]
    direction: Literal["above", "below"]
    threshold_gp: int


def _current_items_by_id() -> dict[int, dict[str, Any]]:
    snap = catalogue() if OFFLINE else wiki.load_live_catalogue(DATABASE)
    return {item["id"]: item for item in snap["items"]}


@app.get("/alerts")
def get_alerts() -> dict[str, Any]:
    try:
        saved_alerts = store.list_alerts(DATABASE)
        items_by_id = _current_items_by_id()
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Alert storage unavailable") from exc
    evaluated = [evaluate_alert(alert, items_by_id.get(alert["item_id"])) for alert in saved_alerts]
    return {
        "alerts": evaluated,
        "triggered_count": sum(1 for a in evaluated if a["triggered"]),
    }


@app.post("/alerts", status_code=201)
def add_alert(body: AlertCreate) -> dict[str, Any]:
    if not 0 < body.threshold_gp < 2**63:
        raise HTTPException(400, "threshold_gp must be a positive integer")
    if not _is_known(body.item_id):
        raise HTTPException(404, "Unknown item")
    try:
        created = store.create_alert(
            DATABASE,
            body.item_id,
            body.side,
            body.direction,
            body.threshold_gp,
            int(time.time()),
        )
        items_by_id = _current_items_by_id()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Alert storage unavailable") from exc
    return evaluate_alert(created, items_by_id.get(body.item_id))


@app.delete("/alerts/{alert_id}")
def remove_alert(alert_id: int) -> dict[str, int]:
    try:
        deleted = store.delete_alert(DATABASE, alert_id)
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, "Alert storage unavailable") from exc
    if not deleted:
        raise HTTPException(404, "Alert not found")
    return {"deleted": alert_id}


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
