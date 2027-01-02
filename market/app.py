import argparse
import logging
import sqlite3
import tempfile
import threading
import time
from collections.abc import AsyncIterator, Collection, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import portfolio
import portfolio_store
import store
import wiki
from catalogue import (
    ITEMS,
    NOW,
    OFFLINE_GAME_UPDATES,
    catalogue,
    evaluate_alert,
    simulated_history,
)

DATABASE = Path.home() / ".osrs-market" / "market.sqlite3"
DEFAULT_PORTFOLIO_DATABASE = Path.home() / ".osrs-market" / "portfolio.sqlite3"
PORTFOLIO_DATABASE = DEFAULT_PORTFOLIO_DATABASE
_OFFLINE_PORTFOLIO_DIR: tempfile.TemporaryDirectory[str] | None = None
_OFFLINE_PORTFOLIO_PATH: Path | None = None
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


@app.get("/portfolio.js")
def portfolio_script() -> FileResponse:
    return FileResponse(Path(__file__).with_name("portfolio.js"), media_type="text/javascript")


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


def _portfolio_db() -> Path:
    global _OFFLINE_PORTFOLIO_DIR, _OFFLINE_PORTFOLIO_PATH
    if OFFLINE and PORTFOLIO_DATABASE == DEFAULT_PORTFOLIO_DATABASE:
        if _OFFLINE_PORTFOLIO_PATH is None or not _OFFLINE_PORTFOLIO_PATH.exists():
            _OFFLINE_PORTFOLIO_DIR = tempfile.TemporaryDirectory(prefix="osrs-portfolio-offline-")
            _OFFLINE_PORTFOLIO_PATH = (
                Path(_OFFLINE_PORTFOLIO_DIR.name) / "portfolio-offline.sqlite3"
            )
            portfolio_store.seed_offline_portfolio(_OFFLINE_PORTFOLIO_PATH)
        return _OFFLINE_PORTFOLIO_PATH
    return PORTFOLIO_DATABASE


def _now_ts() -> int:
    return NOW if OFFLINE else int(time.time())


def _evaluate_positions(raw_positions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not raw_positions:
        return []
    items_by_id = _current_items_by_id({int(p["item_id"]) for p in raw_positions})
    now_ts = _now_ts()
    return [
        portfolio.replay_position(
            pos, pos["transactions"], items_by_id.get(pos["item_id"]), now=now_ts
        )
        for pos in raw_positions
    ]


class PositionCreate(BaseModel):
    item_id: int
    category: Literal["investment", "flip"]
    quantity: int
    unit_price_gp: int | None = None
    occurred_at: int | None = None
    target_sell_gp: int | None = None
    notes: str = ""
    tx_notes: str = ""
    tags: list[str] = Field(default_factory=list)


class PositionUpdate(BaseModel):
    category: Literal["investment", "flip"] | None = None
    target_sell_gp: int | None = None
    notes: str | None = None
    tags: list[str] | None = None


class TransactionCreate(BaseModel):
    side: Literal["buy", "sell"]
    quantity: int
    unit_price_gp: int
    ge_tax_gp: int | None = None
    occurred_at: int | None = None
    notes: str = ""


class TransactionUpdate(BaseModel):
    side: Literal["buy", "sell"] | None = None
    quantity: int | None = None
    unit_price_gp: int | None = None
    ge_tax_gp: int | None = None
    occurred_at: int | None = None
    notes: str | None = None


class TagCreate(BaseModel):
    name: str


class SnapshotCreate(BaseModel):
    bank_gp: int
    equipped_gp: int = 0
    inventory_gp: int = 0
    ge_assets_gp: int = 0
    cash_gp: int | None = None
    recorded_at: int | None = None
    notes: str = ""


class WealthEventCreate(BaseModel):
    title: str
    event_type: Literal[
        "rare_drop",
        "pvm",
        "skilling",
        "gear_acquisition",
        "gear_upgrade",
        "major_expense",
        "bond",
        "loss",
        "milestone",
        "other",
    ]
    occurred_at: int | None = None
    item_id: int | None = None
    quantity: int | None = None
    value_gp: int | None = None
    wealth_impact: Literal["gain", "loss", "conversion", "neutral"] = "neutral"
    notes: str = ""


class AllocationUpsert(BaseModel):
    mode: Literal["gp", "pct"] = "gp"
    reference_cash_gp: int | None = None
    trading_budget_gp: int | None = None
    investment_budget_gp: int | None = None
    flip_budget_gp: int | None = None
    investment_pct: float | None = None
    flip_pct: float | None = None


@app.get("/portfolio")
def get_portfolio() -> dict[str, Any]:
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        profile = portfolio_store.get_profile(db_path)
        raw_positions = portfolio_store.list_positions(db_path)
        tags = portfolio_store.list_tags(db_path)
        snapshots = portfolio_store.list_wealth_snapshots(db_path)
        wealth_events = portfolio_store.list_wealth_events(db_path)
        raw_alloc = portfolio_store.get_capital_allocation(db_path)
        evaluated = _evaluate_positions(raw_positions)
    investments = [p for p in evaluated if p["category"] == "investment"]
    flips = [p for p in evaluated if p["category"] == "flip"]
    return {
        "mode": "offline" if OFFLINE else "live",
        "profile": profile,
        "investments": {
            "summary": portfolio.summarize_positions(investments, category="investment"),
            "positions": investments,
        },
        "flips": {
            "summary": portfolio.summarize_positions(flips, category="flip"),
            "positions": flips,
        },
        "wealth": {
            "summary": portfolio.summarize_wealth(snapshots, evaluated),
            "snapshots": snapshots,
            "events": wealth_events,
        },
        "allocation": portfolio.compute_allocation(raw_alloc, evaluated),
        "analytics": portfolio.compute_analytics(
            evaluated, snapshots, wealth_events, now=_now_ts()
        ),
        "tags": tags,
    }


@app.get("/portfolio/positions")
def list_portfolio_positions(
    category: str | None = None,
    status: str | None = None,
    tag: str | None = None,
) -> dict[str, Any]:
    if category is not None and category not in portfolio.VALID_CATEGORIES:
        raise HTTPException(400, "Invalid category; choose investment or flip")
    if status is not None and status not in ("open", "closed"):
        raise HTTPException(400, "Invalid status; choose open or closed")
    with _storage("Portfolio"):
        raw = portfolio_store.list_positions(_portfolio_db())
        evaluated = _evaluate_positions(raw)
    if category is not None:
        evaluated = [p for p in evaluated if p["category"] == category]
    if status is not None:
        evaluated = [p for p in evaluated if p["status"] == status]
    if tag is not None:
        tag_key = tag.strip().casefold()
        evaluated = [
            p for p in evaluated if any(t["name"].casefold() == tag_key for t in p["tags"])
        ]
    return {"positions": evaluated}


@app.post("/portfolio/positions", status_code=201)
def create_portfolio_position(body: PositionCreate) -> dict[str, Any]:
    if body.item_id not in _known_item_ids("Portfolio"):
        raise HTTPException(404, "Unknown item")
    now_ts = _now_ts()
    occurred = now_ts if body.occurred_at is None else body.occurred_at
    with _storage("Portfolio"):
        try:
            created = portfolio_store.create_position(
                _portfolio_db(),
                item_id=body.item_id,
                category=body.category,
                quantity=body.quantity,
                unit_price_gp=body.unit_price_gp,
                occurred_at=occurred,
                now=now_ts,
                target_sell_gp=body.target_sell_gp,
                notes=body.notes,
                tx_notes=body.tx_notes,
                tag_names=body.tags,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        item = _current_item(body.item_id)
    return portfolio.replay_position(created, created["transactions"], item, now=now_ts)


@app.get("/portfolio/positions/{position_id}")
def get_portfolio_position(position_id: int) -> dict[str, Any]:
    with _storage("Portfolio"):
        raw = portfolio_store.get_position(_portfolio_db(), position_id)
        if raw is None:
            raise HTTPException(404, "Position not found")
        item = _current_item(int(raw["item_id"]))
    return portfolio.replay_position(raw, raw["transactions"], item, now=_now_ts())


@app.patch("/portfolio/positions/{position_id}")
def patch_portfolio_position(position_id: int, body: PositionUpdate) -> dict[str, Any]:
    fields = body.model_fields_set
    kwargs: dict[str, Any] = {}
    if "category" in fields:
        if body.category is None:
            raise HTTPException(400, "category cannot be null")
        kwargs["category"] = body.category
    if "target_sell_gp" in fields:
        kwargs["target_sell_gp"] = body.target_sell_gp
    if "notes" in fields:
        kwargs["notes"] = body.notes or ""
    if "tags" in fields:
        kwargs["tag_names"] = body.tags or []
    now_ts = _now_ts()
    with _storage("Portfolio"):
        try:
            updated = portfolio_store.update_position(
                _portfolio_db(), position_id, now=now_ts, **kwargs
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if updated is None:
            raise HTTPException(404, "Position not found")
        item = _current_item(int(updated["item_id"]))
    return portfolio.replay_position(updated, updated["transactions"], item, now=now_ts)


@app.delete("/portfolio/positions/{position_id}")
def delete_portfolio_position(position_id: int) -> dict[str, int]:
    with _storage("Portfolio"):
        deleted = portfolio_store.delete_position(_portfolio_db(), position_id)
    if not deleted:
        raise HTTPException(404, "Position not found")
    return {"deleted": position_id}


@app.post("/portfolio/positions/{position_id}/transactions", status_code=201)
def add_portfolio_transaction(position_id: int, body: TransactionCreate) -> dict[str, Any]:
    now_ts = _now_ts()
    occurred = now_ts if body.occurred_at is None else body.occurred_at
    with _storage("Portfolio"):
        try:
            updated = portfolio_store.add_transaction(
                _portfolio_db(),
                position_id,
                side=body.side,
                quantity=body.quantity,
                unit_price_gp=body.unit_price_gp,
                ge_tax_gp=body.ge_tax_gp,
                occurred_at=occurred,
                now=now_ts,
                notes=body.notes,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if updated is None:
            raise HTTPException(404, "Position not found")
        item = _current_item(int(updated["item_id"]))
    return portfolio.replay_position(updated, updated["transactions"], item, now=now_ts)


@app.get("/portfolio/tags")
def get_portfolio_tags() -> dict[str, Any]:
    with _storage("Portfolio"):
        return {"tags": portfolio_store.list_tags(_portfolio_db())}


@app.post("/portfolio/tags", status_code=201)
def create_portfolio_tag(body: TagCreate) -> dict[str, Any]:
    with _storage("Portfolio"):
        try:
            return portfolio_store.create_tag(_portfolio_db(), body.name, now=_now_ts())
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.delete("/portfolio/tags/{tag_id}")
def delete_portfolio_tag(tag_id: int) -> dict[str, int]:
    with _storage("Portfolio"):
        deleted = portfolio_store.delete_tag(_portfolio_db(), tag_id)
    if not deleted:
        raise HTTPException(404, "Tag not found")
    return {"deleted": tag_id}


@app.get("/portfolio/snapshots")
def get_portfolio_snapshots() -> dict[str, Any]:
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        snapshots = portfolio_store.list_wealth_snapshots(db_path)
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
    return {
        "summary": portfolio.summarize_wealth(snapshots, evaluated),
        "snapshots": snapshots,
    }


@app.post("/portfolio/snapshots", status_code=201)
def create_portfolio_snapshot(body: SnapshotCreate) -> dict[str, Any]:
    now_ts = _now_ts()
    recorded = now_ts if body.recorded_at is None else body.recorded_at
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
        inv_val = portfolio.summarize_positions(evaluated, category="investment")["instant"][
            "market_value_gp"
        ]
        flip_val = portfolio.summarize_positions(evaluated, category="flip")["instant"][
            "market_value_gp"
        ]
        try:
            return portfolio_store.create_wealth_snapshot(
                db_path,
                bank_gp=body.bank_gp,
                equipped_gp=body.equipped_gp,
                inventory_gp=body.inventory_gp,
                ge_assets_gp=body.ge_assets_gp,
                cash_gp=body.cash_gp,
                tracked_investments_gp=inv_val if inv_val is not None else 0,
                tracked_flips_gp=flip_val if flip_val is not None else 0,
                recorded_at=recorded,
                now=now_ts,
                notes=body.notes,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.delete("/portfolio/snapshots/{snapshot_id}")
def delete_portfolio_snapshot(snapshot_id: int) -> dict[str, int]:
    with _storage("Portfolio"):
        deleted = portfolio_store.delete_wealth_snapshot(_portfolio_db(), snapshot_id)
    if not deleted:
        raise HTTPException(404, "Snapshot not found")
    return {"deleted": snapshot_id}


@app.get("/portfolio/wealth-events")
def get_portfolio_wealth_events() -> dict[str, Any]:
    with _storage("Portfolio"):
        return {"events": portfolio_store.list_wealth_events(_portfolio_db())}


@app.post("/portfolio/wealth-events", status_code=201)
def create_portfolio_wealth_event(body: WealthEventCreate) -> dict[str, Any]:
    if body.item_id is not None and body.item_id not in _known_item_ids("Portfolio"):
        raise HTTPException(404, "Unknown item")
    now_ts = _now_ts()
    occurred = now_ts if body.occurred_at is None else body.occurred_at
    with _storage("Portfolio"):
        try:
            return portfolio_store.create_wealth_event(
                _portfolio_db(),
                title=body.title,
                event_type=body.event_type,
                occurred_at=occurred,
                now=now_ts,
                item_id=body.item_id,
                quantity=body.quantity,
                value_gp=body.value_gp,
                wealth_impact=body.wealth_impact,
                notes=body.notes,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.delete("/portfolio/wealth-events/{event_id}")
def delete_portfolio_wealth_event(event_id: int) -> dict[str, int]:
    with _storage("Portfolio"):
        deleted = portfolio_store.delete_wealth_event(_portfolio_db(), event_id)
    if not deleted:
        raise HTTPException(404, "Wealth event not found")
    return {"deleted": event_id}


@app.get("/portfolio/allocation")
def get_portfolio_allocation() -> dict[str, Any]:
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        raw_alloc = portfolio_store.get_capital_allocation(db_path)
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
    return portfolio.compute_allocation(raw_alloc, evaluated)


@app.put("/portfolio/allocation")
def put_portfolio_allocation(body: AllocationUpsert) -> dict[str, Any]:
    now_ts = _now_ts()
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        try:
            saved = portfolio_store.upsert_capital_allocation(
                db_path,
                now=now_ts,
                mode=body.mode,
                reference_cash_gp=body.reference_cash_gp,
                trading_budget_gp=body.trading_budget_gp,
                investment_budget_gp=body.investment_budget_gp,
                flip_budget_gp=body.flip_budget_gp,
                investment_pct=body.investment_pct,
                flip_pct=body.flip_pct,
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
    return portfolio.compute_allocation(saved, evaluated)


@app.post("/portfolio/allocation/rebalance")
def post_portfolio_rebalance() -> dict[str, Any]:
    now_ts = _now_ts()
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        try:
            saved = portfolio_store.rebalance_capital_allocation(db_path, now=now_ts)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
    return portfolio.compute_allocation(saved, evaluated)


@app.patch("/portfolio/transactions/{transaction_id}")
def patch_portfolio_transaction(transaction_id: int, body: TransactionUpdate) -> dict[str, Any]:
    fields = body.model_fields_set
    kwargs: dict[str, Any] = {}
    for key in ("side", "quantity", "unit_price_gp", "ge_tax_gp", "occurred_at", "notes"):
        if key in fields:
            kwargs[key] = getattr(body, key)
    now_ts = _now_ts()
    with _storage("Portfolio"):
        try:
            updated = portfolio_store.update_transaction(
                _portfolio_db(), transaction_id, now=now_ts, **kwargs
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if updated is None:
            raise HTTPException(404, "Transaction not found")
        item = _current_item(int(updated["item_id"]))
    return portfolio.replay_position(updated, updated["transactions"], item, now=now_ts)


@app.delete("/portfolio/transactions/{transaction_id}")
def remove_portfolio_transaction(transaction_id: int) -> dict[str, Any]:
    now_ts = _now_ts()
    with _storage("Portfolio"):
        try:
            updated = portfolio_store.delete_transaction(
                _portfolio_db(), transaction_id, now=now_ts
            )
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if updated is None:
            raise HTTPException(404, "Transaction not found")
        item = _current_item(int(updated["item_id"]))
    return portfolio.replay_position(updated, updated["transactions"], item, now=now_ts)


@app.get("/portfolio/analytics")
def get_portfolio_analytics() -> dict[str, Any]:
    with _storage("Portfolio"):
        db_path = _portfolio_db()
        evaluated = _evaluate_positions(portfolio_store.list_positions(db_path))
        snapshots = portfolio_store.list_wealth_snapshots(db_path)
        events = portfolio_store.list_wealth_events(db_path)
    return portfolio.compute_analytics(evaluated, snapshots, events, now=_now_ts())


@app.get("/portfolio/items/{item_id}")
def get_portfolio_item_context(item_id: int) -> dict[str, Any]:
    with _storage("Portfolio"):
        raw = [
            p for p in portfolio_store.list_positions(_portfolio_db()) if p["item_id"] == item_id
        ]
        evaluated = _evaluate_positions(raw)
    trades: list[dict[str, Any]] = []
    for pos in evaluated:
        for tx in pos["transactions"]:
            trades.append(
                {
                    "id": tx["id"],
                    "position_id": pos["id"],
                    "category": pos["category"],
                    "side": tx["side"],
                    "quantity": tx["quantity"],
                    "unit_price_gp": tx["unit_price_gp"],
                    "ge_tax_gp": tx["ge_tax_gp"],
                    "occurred_at": tx["occurred_at"],
                    "realized_pnl_gp": tx["realized_pnl_gp"],
                }
            )
    trades.sort(key=lambda t: (t["occurred_at"], t["id"]))
    return {"item_id": item_id, "positions": evaluated, "transactions": trades}


@app.get("/portfolio/backup")
def get_portfolio_backup() -> dict[str, Any]:
    with _storage("Portfolio"):
        return portfolio_store.export_backup(_portfolio_db(), exported_at=_now_ts())


@app.post("/portfolio/backup")
def post_portfolio_restore(payload: dict[str, Any]) -> dict[str, Any]:
    with _storage("Portfolio"):
        try:
            return portfolio_store.restore_backup(_portfolio_db(), payload, now=_now_ts())
        except (ValueError, KeyError, TypeError) as exc:
            raise HTTPException(400, str(exc)) from exc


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
