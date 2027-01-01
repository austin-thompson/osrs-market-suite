import argparse
import logging
import sqlite3
import threading
import time
from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import store
import wiki
from catalogue import (
    ITEMS,
    OFFLINE_GAME_UPDATES,
    catalogue,
    evaluate_alert,
    simulated_history,
)

DATABASE = Path.home() / ".osrs-market" / "market.sqlite3"
OFFLINE = False
WIKI_BASE_URL = wiki.BASE_URL
MEDIAWIKI_API_URL = wiki.MEDIAWIKI_API_URL
REFRESH_INTERVAL = wiki.REFRESH_INTERVAL
logger = logging.getLogger(__name__)


def _refresh_once(*, respect_backoff: bool = True) -> dict[str, Any]:
    return wiki.refresh(DATABASE, base_url=WIKI_BASE_URL, respect_backoff=respect_backoff)


def _refresh_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            _refresh_once(respect_backoff=True)
        except Exception:
            logger.exception("Background refresh failed")
        stop.wait(REFRESH_INTERVAL)


@contextmanager
def _storage(label: str) -> Iterator[None]:
    try:
        yield
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(503, f"{label} storage unavailable") from exc


def _known_item_ids(storage_label: str) -> set[int]:
    if OFFLINE:
        return set(ITEMS)
    with _storage(storage_label):
        return wiki.known_item_ids(DATABASE)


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
        return dict(
            catalogue(),
            mode="offline",
            daily_error=None,
            last_error=None,
            last_attempt=None,
        )
    with _storage("Catalogue"):
        return wiki.load_live_catalogue(DATABASE)


@app.post("/refresh")
def refresh_now() -> dict[str, Any]:
    if OFFLINE:
        raise HTTPException(409, "Refresh is disabled in offline simulated mode")
    return _refresh_once(respect_backoff=False)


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
    if item_id not in _known_item_ids("History"):
        raise HTTPException(404, "Unknown item")
    if OFFLINE:
        return simulated_history(item_id, interval, start=start, end=end)
    with _storage("History"):
        return wiki.fetch_history(
            DATABASE,
            item_id,
            interval,
            start=start,
            end=end,
            base_url=WIKI_BASE_URL,
            force=refresh,
        )


def watchlist(item_id: int | None = None, pinned: bool = False) -> list[int]:
    with _storage("Watchlist"):
        return store.pins(DATABASE, item_id, pinned)


@app.get("/pins")
def saved() -> list[int]:
    return watchlist()


@app.put("/pins/{item_id}")
@app.delete("/pins/{item_id}")
def change(item_id: int, request: Request) -> list[int]:
    pinned = request.method == "PUT"
    # Unpinning an already-saved id stays allowed even if it left the catalogue.
    if (pinned or item_id not in watchlist()) and item_id not in _known_item_ids("Watchlist"):
        raise HTTPException(404, "Unknown item")
    return watchlist(item_id, pinned)


class AlertCreate(BaseModel):
    item_id: int
    side: Literal["high", "low"]
    direction: Literal["above", "below"]
    threshold_gp: int


def _current_items_by_id(item_ids: Collection[int]) -> dict[int, dict[str, Any]]:
    wanted = set(item_ids)
    if not wanted:
        return {}
    if OFFLINE:
        return {item["id"]: item for item in catalogue()["items"] if item["id"] in wanted}
    return {item["id"]: item for item in wiki.load_live_items(DATABASE, wanted)}


def _current_item(item_id: int) -> dict[str, Any] | None:
    if OFFLINE:
        return next((item for item in catalogue()["items"] if item["id"] == item_id), None)
    return wiki.load_live_item(DATABASE, item_id)


@app.get("/alerts")
def get_alerts() -> dict[str, Any]:
    with _storage("Alert"):
        saved_alerts = store.list_alerts(DATABASE)
        if not saved_alerts:
            return {"alerts": [], "triggered_count": 0}
        items_by_id = _current_items_by_id({alert["item_id"] for alert in saved_alerts})
    evaluated = [evaluate_alert(alert, items_by_id.get(alert["item_id"])) for alert in saved_alerts]
    return {
        "alerts": evaluated,
        "triggered_count": sum(1 for a in evaluated if a["triggered"]),
    }


@app.post("/alerts", status_code=201)
def add_alert(body: AlertCreate) -> dict[str, Any]:
    if not 0 < body.threshold_gp < 2**63:
        raise HTTPException(400, "threshold_gp must be a positive integer")
    if body.item_id not in _known_item_ids("Alert"):
        raise HTTPException(404, "Unknown item")
    with _storage("Alert"):
        try:
            created = store.create_alert(
                DATABASE,
                body.item_id,
                body.side,
                body.direction,
                body.threshold_gp,
                int(time.time()),
            )
            item = _current_item(body.item_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    return evaluate_alert(created, item)


@app.delete("/alerts/{alert_id}")
def remove_alert(alert_id: int) -> dict[str, int]:
    with _storage("Alert"):
        deleted = store.delete_alert(DATABASE, alert_id)
    if not deleted:
        raise HTTPException(404, "Alert not found")
    return {"deleted": alert_id}


class EventCreate(BaseModel):
    title: str
    source_url: str
    stage: Literal["proposal", "poll", "release", "update"]
    published_at: int
    item_ids: list[int]


@app.get("/items/{item_id}/events")
def item_events(item_id: int, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    if start is not None and end is not None and start > end:
        raise HTTPException(400, "start must be <= end")
    with _storage("Event"):
        events = store.list_item_events(
            DATABASE, item_id, start=start, end=end, include_simulated=OFFLINE
        )
    return {"item_id": item_id, "events": events}


@app.post("/events", status_code=201)
def add_event(body: EventCreate) -> dict[str, Any]:
    if not body.item_ids:
        raise HTTPException(400, "item_ids must not be empty")
    known = _known_item_ids("Event")
    for item_id in body.item_ids:
        if item_id not in known:
            raise HTTPException(404, f"Unknown item {item_id}")
    with _storage("Event"):
        try:
            return store.create_event(
                DATABASE,
                body.title,
                body.source_url,
                body.stage,
                body.published_at,
                body.item_ids,
                int(time.time()),
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.post("/items/{item_id}/updates/fetch")
def fetch_updates(item_id: int) -> dict[str, Any]:
    if OFFLINE:
        if item_id not in ITEMS:
            raise HTTPException(404, "Unknown item")
        entries = OFFLINE_GAME_UPDATES.get(item_id, [])
        with _storage("Event"):
            counts = store.import_item_events(DATABASE, item_id, entries, int(time.time()))
        return {
            "ok": True,
            "cached": False,
            "mode": "offline",
            "source": "Simulated",
            "found": len(entries),
            **counts,
            "error": None,
        }
    with _storage("Event"):
        item = wiki.load_live_item(DATABASE, item_id)
    if item is None:
        raise HTTPException(404, "Unknown item")
    return wiki.fetch_item_updates(
        DATABASE,
        item_id,
        str(item["name"]),
        mediawiki_url=MEDIAWIKI_API_URL,
    )


@app.delete("/events/{event_id}")
def remove_event(event_id: int) -> dict[str, int]:
    with _storage("Event"):
        deleted = store.delete_event(DATABASE, event_id)
    if not deleted:
        raise HTTPException(404, "Event not found")
    return {"deleted": event_id}


@app.delete("/events/{event_id}/items/{item_id}")
def unlink_event(event_id: int, item_id: int) -> dict[str, int]:
    with _storage("Event"):
        removed = store.unlink_event_item(DATABASE, event_id, item_id)
    if not removed:
        raise HTTPException(404, "Event link not found")
    return {"unlinked": item_id, "event_id": event_id}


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
    parser.add_argument(
        "--mediawiki-api-url",
        default=wiki.MEDIAWIKI_API_URL,
        help="Override the OSRS Wiki MediaWiki API URL for Game Updates",
    )
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be in 1..65535")
    OFFLINE = args.offline
    WIKI_BASE_URL = args.wiki_base_url
    MEDIAWIKI_API_URL = args.mediawiki_api_url
    uvicorn.run(app, host="127.0.0.1", port=args.port, proxy_headers=False)
