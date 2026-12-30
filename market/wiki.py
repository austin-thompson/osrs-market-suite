import json
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any, NewType
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from catalogue import STALE_AFTER, connect_db, daily_metrics, margin_metrics, quote

SOURCE = "OSRS Wiki"
BASE_URL = "https://prices.runescape.wiki/api/v1/osrs"
USER_AGENT = "osrs-market-suite/0.4 (+https://github.com/austin-thompson/osrs-market-suite)"
REQUEST_TIMEOUT = 15
MAPPING_TTL = 86400
DAILY_TTL = 3600
REFRESH_INTERVAL = 60
VALID_INTERVALS = ("5m", "1h", "6h", "24h")
HISTORY_TTL = {"5m": 300, "1h": 900, "6h": 3600, "24h": 3600}
SCHEMA_VERSION = 2
MAPPING_SCHEMA = "2"

_refresh_lock = threading.Lock()


ItemId = NewType("ItemId", int)
Gold = NewType("Gold", int)
Quantity = NewType("Quantity", int)
Latest = tuple[Gold | None, int | None, Gold | None, int | None]
Daily = tuple[Gold | None, Quantity | None, Gold | None, Quantity | None]


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < 2**63:
        return None
    return value


def _gold(raw: object) -> Gold | None:
    value = _as_int(raw)
    return None if value is None else Gold(value)


def _quantity(raw: object) -> Quantity | None:
    value = _as_int(raw)
    return None if value is None else Quantity(value)


def parse_mapping(payload: Any) -> list[tuple[int, str, int | None]]:
    if not isinstance(payload, list):
        raise ValueError("Mapping payload must be a JSON list")
    items: list[tuple[int, str, int | None]] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        item_id = _as_int(entry.get("id"))
        name = entry.get("name")
        if item_id is None or item_id <= 0 or not isinstance(name, str) or not name.strip():
            continue
        raw_limit = _as_int(entry.get("limit"))
        buy_limit = raw_limit if raw_limit is not None and raw_limit > 0 else None
        items.append((item_id, name.strip(), buy_limit))
    if not items:
        raise ValueError("Mapping payload contained no valid items")
    return items


def _parse_item_id(raw_id: Any) -> ItemId | None:
    if (
        not isinstance(raw_id, str)
        or not raw_id.isascii()
        or not raw_id.isdigit()
        or len(raw_id) > 19
    ):
        return None
    item_id = int(raw_id)
    if not 0 < item_id < 2**63:
        return None
    return ItemId(item_id)


def parse_latest(payload: Any) -> dict[ItemId, Latest]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("Latest payload must contain a JSON object under 'data'")
    version = payload.get("schema", 1)
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported latest prices schema")
    quotes: dict[ItemId, Latest] = {}
    for raw_id, entry in payload["data"].items():
        item_id = _parse_item_id(raw_id)
        if item_id is None or not isinstance(entry, dict):
            continue
        high_gp = _gold(entry.get("high"))
        high_time = _as_int(entry.get("highTime"))
        low_gp = _gold(entry.get("low"))
        low_time = _as_int(entry.get("lowTime"))
        quotes[item_id] = (high_gp, high_time, low_gp, low_time)
    return quotes


def parse_24h(payload: Any) -> dict[ItemId, Daily]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("24h payload must contain a JSON object under 'data'")
    version = payload.get("schema", 1)
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported 24h prices schema")
    daily: dict[ItemId, Daily] = {}
    for raw_id, entry in payload["data"].items():
        item_id = _parse_item_id(raw_id)
        if item_id is None or not isinstance(entry, dict):
            continue
        avg_high = _gold(entry.get("avgHighPrice"))
        high_vol = _quantity(entry.get("highPriceVolume"))
        avg_low = _gold(entry.get("avgLowPrice"))
        low_vol = _quantity(entry.get("lowPriceVolume"))
        daily[item_id] = (avg_high, high_vol, avg_low, low_vol)
    return daily


def fetch_json(
    url: str,
    *,
    user_agent: str = USER_AGENT,
    timeout: int = REQUEST_TIMEOUT,
    opener: Callable[..., Any] = urlopen,
) -> Any:
    request = Request(
        url,
        headers={"User-Agent": user_agent, "Accept": "application/json"},
    )
    with opener(request, timeout=timeout) as response:
        return json.load(response)


def _init_schema(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS pins (item_id INTEGER PRIMARY KEY)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS items ("
        "item_id INTEGER PRIMARY KEY, "
        "name TEXT NOT NULL, "
        "updated_at INTEGER NOT NULL)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS quotes ("
        "item_id INTEGER PRIMARY KEY, "
        "source TEXT NOT NULL, "
        "high_gp INTEGER, "
        "high_time INTEGER, "
        "low_gp INTEGER, "
        "low_time INTEGER, "
        "collected_at INTEGER NOT NULL)"
    )
    db.execute("CREATE TABLE IF NOT EXISTS sync_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS price_history ("
        "source TEXT NOT NULL, "
        "item_id INTEGER NOT NULL, "
        "interval TEXT NOT NULL, "
        "bucket_start INTEGER NOT NULL, "
        "avg_high_gp INTEGER, "
        "avg_low_gp INTEGER, "
        "high_volume INTEGER, "
        "low_volume INTEGER, "
        "collected_at INTEGER NOT NULL, "
        "PRIMARY KEY (source, item_id, interval, bucket_start))"
    )
    version = int(db.execute("PRAGMA user_version").fetchone()[0])
    if version < 1:
        db.execute(
            "CREATE TABLE IF NOT EXISTS daily_24h ("
            "item_id INTEGER PRIMARY KEY, "
            "source TEXT NOT NULL, "
            "avg_high_gp INTEGER, "
            "high_volume INTEGER, "
            "avg_low_gp INTEGER, "
            "low_volume INTEGER, "
            "collected_at INTEGER NOT NULL)"
        )
    if version < 2:
        cols = {row[1] for row in db.execute("PRAGMA table_info(items)").fetchall()}
        if "buy_limit" not in cols:
            db.execute("ALTER TABLE items ADD COLUMN buy_limit INTEGER")
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _read_meta(db: sqlite3.Connection) -> dict[str, str]:
    exists = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sync_meta'"
    ).fetchone()
    if not exists:
        return {}
    return dict(db.execute("SELECT key, value FROM sync_meta").fetchall())


def _write_meta(db: sqlite3.Connection, updates: dict[str, str]) -> None:
    db.executemany(
        "INSERT INTO sync_meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        list(updates.items()),
    )


def _int_meta(meta: dict[str, str], key: str) -> int | None:
    raw = meta.get(key)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _ensure_db(path: Path) -> sqlite3.Connection:
    db = connect_db(path, writable=True)
    _init_schema(db)
    return db


def save_mapping(path: Path, items: list[tuple[int, str, int | None]], collected_at: int) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.executemany(
            "INSERT INTO items (item_id, name, buy_limit, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "name = excluded.name, buy_limit = excluded.buy_limit, "
            "updated_at = excluded.updated_at",
            [(item_id, name, buy_limit, collected_at) for item_id, name, buy_limit in items],
        )
        _write_meta(
            db,
            {"mapping_collected": str(collected_at), "mapping_schema": MAPPING_SCHEMA},
        )


def save_quotes(
    path: Path,
    quotes: dict[ItemId, Latest],
    collected_at: int,
    source: str = SOURCE,
) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.executemany(
            "INSERT INTO quotes "
            "(item_id, source, high_gp, high_time, low_gp, low_time, collected_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "source = excluded.source, high_gp = excluded.high_gp, "
            "high_time = excluded.high_time, low_gp = excluded.low_gp, "
            "low_time = excluded.low_time, collected_at = excluded.collected_at",
            [
                (item_id, source, high_gp, high_time, low_gp, low_time, collected_at)
                for item_id, (high_gp, high_time, low_gp, low_time) in quotes.items()
            ],
        )
        _write_meta(
            db,
            {
                "source": source,
                "last_collected": str(collected_at),
                "last_attempt": str(collected_at),
                "last_error": "",
            },
        )


def save_daily(
    path: Path,
    daily: dict[ItemId, Daily],
    collected_at: int,
    source: str = SOURCE,
) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.executemany(
            "INSERT INTO daily_24h "
            "(item_id, source, avg_high_gp, high_volume, avg_low_gp, low_volume, collected_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "source = excluded.source, avg_high_gp = excluded.avg_high_gp, "
            "high_volume = excluded.high_volume, avg_low_gp = excluded.avg_low_gp, "
            "low_volume = excluded.low_volume, collected_at = excluded.collected_at",
            [
                (item_id, source, avg_high, high_vol, avg_low, low_vol, collected_at)
                for item_id, (avg_high, high_vol, avg_low, low_vol) in daily.items()
            ],
        )
        _write_meta(db, {"daily_collected": str(collected_at), "daily_error": ""})


def save_sync_error(path: Path, attempted_at: int, message: str) -> None:
    with closing(_ensure_db(path)) as db, db:
        _write_meta(db, {"last_attempt": str(attempted_at), "last_error": message})


def known_item_ids(path: Path) -> set[int]:
    if not path.exists():
        return set()
    with closing(connect_db(path)) as db:
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'items'"
        ).fetchone()
        if not exists:
            return set()
        return {row[0] for row in db.execute("SELECT item_id FROM items")}


def load_live_catalogue(
    path: Path,
    now: int | None = None,
    threshold: int = STALE_AFTER,
) -> dict[str, Any]:
    current = int(time.time()) if now is None else now
    if not path.exists():
        return dict(
            mode="live",
            source=SOURCE,
            collected=None,
            mapping_collected=None,
            daily_collected=None,
            last_attempt=None,
            last_error=None,
            now=current,
            threshold=threshold,
            items=[],
        )
    with closing(connect_db(path)) as db:
        meta = _read_meta(db)
        tables = {
            row[0]
            for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        }
        has_items = "items" in tables
        has_quotes = "quotes" in tables
        has_daily = "daily_24h" in tables
        item_cols = (
            {row[1] for row in db.execute("PRAGMA table_info(items)").fetchall()}
            if has_items
            else set()
        )
        limit_col = "i.buy_limit" if "buy_limit" in item_cols else "NULL"
        rows: list[tuple[Any, ...]] = []
        if has_items and has_quotes and has_daily:
            rows = db.execute(
                f"SELECT i.item_id, i.name, {limit_col}, q.high_gp, q.high_time, q.low_gp, "
                "q.low_time, q.collected_at, d.avg_high_gp, d.high_volume, d.avg_low_gp, "
                "d.low_volume FROM items i "
                "LEFT JOIN quotes q ON i.item_id = q.item_id "
                "LEFT JOIN daily_24h d ON i.item_id = d.item_id "
                "ORDER BY i.name COLLATE NOCASE, i.item_id"
            ).fetchall()
        elif has_items and has_quotes:
            rows = db.execute(
                f"SELECT i.item_id, i.name, {limit_col}, q.high_gp, q.high_time, q.low_gp, "
                "q.low_time, q.collected_at, NULL, NULL, NULL, NULL "
                "FROM items i LEFT JOIN quotes q ON i.item_id = q.item_id "
                "ORDER BY i.name COLLATE NOCASE, i.item_id"
            ).fetchall()
        elif has_items:
            rows = db.execute(
                f"SELECT i.item_id, i.name, {limit_col}, NULL, NULL, NULL, NULL, NULL, "
                "NULL, NULL, NULL, NULL FROM items i ORDER BY i.name COLLATE NOCASE, i.item_id"
            ).fetchall()
    last_error = meta.get("last_error") or None
    items = []
    for (
        item_id,
        name,
        buy_limit,
        high_gp,
        high_time,
        low_gp,
        low_time,
        q_collected,
        avg_high,
        high_vol,
        avg_low,
        low_vol,
    ) in rows:
        high_q = quote(high_gp, high_time, current, threshold)
        low_q = quote(low_gp, low_time, current, threshold)
        items.append(
            dict(
                id=item_id,
                name=name,
                buy_limit=buy_limit,
                collected=q_collected,
                high=high_q,
                low=low_q,
                daily=daily_metrics(high_q, low_q, avg_high, high_vol, avg_low, low_vol),
                metrics=margin_metrics(high_gp, low_gp, buy_limit, item_id),
            )
        )
    return dict(
        mode="live",
        source=meta.get("source") or SOURCE,
        collected=_int_meta(meta, "last_collected"),
        mapping_collected=_int_meta(meta, "mapping_collected"),
        daily_collected=_int_meta(meta, "daily_collected"),
        last_attempt=_int_meta(meta, "last_attempt"),
        last_error=last_error,
        now=current,
        threshold=threshold,
        items=items,
    )


def _format_error(exc: Exception) -> str:
    if isinstance(exc, HTTPError):
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        if exc.code == 429 and retry_after:
            return f"Rate limited by {SOURCE} (HTTP 429; retry after {retry_after}s)"
        return f"{SOURCE} returned HTTP {exc.code}"
    if isinstance(exc, URLError):
        return f"Could not reach {SOURCE}: {exc.reason}"
    if isinstance(exc, TimeoutError):
        return f"Timed out contacting {SOURCE}"
    if isinstance(exc, (json.JSONDecodeError, ValueError)):
        return f"Invalid response from {SOURCE}: {exc}"
    return f"Refresh failed: {exc}"


def _meta_value(path: Path, key: str) -> str | None:
    if not path.exists():
        return None
    with closing(connect_db(path)) as db:
        return _read_meta(db).get(key)


def _meta_timestamp(path: Path, key: str) -> int | None:
    if not path.exists():
        return None
    with closing(connect_db(path)) as db:
        return _int_meta(_read_meta(db), key)


def parse_timeseries(
    payload: Any,
) -> list[tuple[int, int | None, int | None, int | None, int | None]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Timeseries payload must contain a JSON list under 'data'")
    by_bucket: dict[int, tuple[Gold | None, Gold | None, Quantity | None, Quantity | None]] = {}
    for entry in payload["data"]:
        if not isinstance(entry, dict):
            continue
        ts = _as_int(entry.get("timestamp"))
        if ts is None or ts < 0:
            continue
        avg_high = _gold(entry.get("avgHighPrice"))
        avg_low = _gold(entry.get("avgLowPrice"))
        high_vol = _quantity(entry.get("highPriceVolume"))
        low_vol = _quantity(entry.get("lowPriceVolume"))
        # Replace repeated buckets rather than summing volume.
        by_bucket[ts] = (avg_high, avg_low, high_vol, low_vol)
    return [(ts, *vals) for ts, vals in sorted(by_bucket.items())]


def save_history(
    path: Path,
    item_id: int,
    interval: str,
    buckets: list[tuple[int, int | None, int | None, int | None, int | None]],
    collected_at: int,
    source: str = SOURCE,
) -> None:
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    with closing(_ensure_db(path)) as db, db:
        db.executemany(
            "INSERT INTO price_history "
            "(source, item_id, interval, bucket_start, avg_high_gp, avg_low_gp, "
            "high_volume, low_volume, collected_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(source, item_id, interval, bucket_start) DO UPDATE SET "
            "avg_high_gp = excluded.avg_high_gp, avg_low_gp = excluded.avg_low_gp, "
            "high_volume = excluded.high_volume, low_volume = excluded.low_volume, "
            "collected_at = excluded.collected_at",
            [
                (source, item_id, interval, ts, avg_high, avg_low, high_vol, low_vol, collected_at)
                for ts, avg_high, avg_low, high_vol, low_vol in buckets
            ],
        )


def load_history(
    path: Path,
    item_id: int,
    interval: str,
    start: int | None = None,
    end: int | None = None,
    source: str = SOURCE,
) -> dict[str, Any]:
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    rows = []
    if path.exists():
        with closing(connect_db(path)) as db:
            exists = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'price_history'"
            ).fetchone()
            if exists:
                clauses = ["source = ?", "item_id = ?", "interval = ?"]
                params: list[Any] = [source, item_id, interval]
                if start is not None:
                    clauses.append("bucket_start >= ?")
                    params.append(start)
                if end is not None:
                    clauses.append("bucket_start <= ?")
                    params.append(end)
                sql = (
                    "SELECT bucket_start, avg_high_gp, avg_low_gp, high_volume, low_volume, "
                    "collected_at FROM price_history WHERE "
                    + " AND ".join(clauses)
                    + " ORDER BY bucket_start ASC"
                )
                rows = db.execute(sql, params).fetchall()
    buckets = [
        dict(
            timestamp=ts,
            avg_high=avg_high,
            avg_low=avg_low,
            high_volume=high_vol,
            low_volume=low_vol,
        )
        for ts, avg_high, avg_low, high_vol, low_vol, _ in rows
    ]
    collected = max((r[5] for r in rows), default=None)
    high_vols = [b["high_volume"] for b in buckets if b["high_volume"] is not None]
    low_vols = [b["low_volume"] for b in buckets if b["low_volume"] is not None]
    return dict(
        source=source,
        mode="live",
        item_id=item_id,
        interval=interval,
        start=start,
        end=end,
        collected=collected,
        error=None,
        total_high_volume=sum(high_vols) if high_vols else None,
        total_low_volume=sum(low_vols) if low_vols else None,
        buckets=buckets,
    )


def fetch_history(
    path: Path,
    item_id: int,
    interval: str = "1h",
    *,
    start: int | None = None,
    end: int | None = None,
    base_url: str = BASE_URL,
    user_agent: str = USER_AGENT,
    force: bool = False,
    now_fn: Callable[[], int] = lambda: int(time.time()),
    opener: Callable[..., Any] = urlopen,
) -> dict[str, Any]:
    if interval not in VALID_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}")
    now = now_fn()
    cached = load_history(path, item_id, interval, start=start, end=end, source=SOURCE)
    ttl = HISTORY_TTL[interval]
    all_cached_collected = cached["collected"]
    if all_cached_collected is None and (start is not None or end is not None):
        all_cached_collected = load_history(path, item_id, interval, source=SOURCE)["collected"]
    if not force and all_cached_collected is not None and (now - all_cached_collected) < ttl:
        return cached
    url = f"{base_url.rstrip('/')}/timeseries?timestep={interval}&id={item_id}"
    try:
        payload = fetch_json(url, user_agent=user_agent, opener=opener)
        buckets = parse_timeseries(payload)
        save_history(path, item_id, interval, buckets, now, source=SOURCE)
        return load_history(path, item_id, interval, start=start, end=end, source=SOURCE)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as e:
        cached["error"] = _format_error(e)
        return cached


def refresh(
    path: Path,
    *,
    base_url: str = BASE_URL,
    user_agent: str = USER_AGENT,
    mapping_ttl: int = MAPPING_TTL,
    daily_ttl: int = DAILY_TTL,
    force_mapping: bool = False,
    force_daily: bool = False,
    now_fn: Callable[[], int] = lambda: int(time.time()),
    opener: Callable[..., Any] = urlopen,
) -> dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Refresh already in progress"}
    try:
        attempted_at = now_fn()
        base = base_url.rstrip("/")
        try:
            cached_mapping = _meta_timestamp(path, "mapping_collected")
            mapping_schema = _meta_value(path, "mapping_schema")
            has_items = bool(known_item_ids(path))
            need_mapping = (
                force_mapping
                or not has_items
                or cached_mapping is None
                or mapping_schema != MAPPING_SCHEMA
                or (attempted_at - cached_mapping) >= mapping_ttl
            )
            if need_mapping:
                mapping_payload = fetch_json(
                    f"{base}/mapping", user_agent=user_agent, opener=opener
                )
                mapping_items = parse_mapping(mapping_payload)
                save_mapping(path, mapping_items, attempted_at)
            latest_payload = fetch_json(f"{base}/latest", user_agent=user_agent, opener=opener)
            latest_quotes = parse_latest(latest_payload)
            save_quotes(path, latest_quotes, attempted_at, source=SOURCE)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as e:
            message = _format_error(e)
            try:
                save_sync_error(path, attempted_at, message)
            except sqlite3.Error, OSError:
                pass
            return {"ok": False, "busy": False, "error": message, "attempted": attempted_at}

        refreshed_daily = False
        daily_error: str | None = None
        cached_daily = _meta_timestamp(path, "daily_collected")
        need_daily = (
            force_daily or cached_daily is None or (attempted_at - cached_daily) >= daily_ttl
        )
        if need_daily:
            try:
                daily_payload = fetch_json(f"{base}/24h", user_agent=user_agent, opener=opener)
                daily_rows = parse_24h(daily_payload)
                save_daily(path, daily_rows, attempted_at, source=SOURCE)
                refreshed_daily = True
            except (
                HTTPError,
                URLError,
                TimeoutError,
                json.JSONDecodeError,
                ValueError,
                OSError,
            ) as e:
                daily_error = _format_error(e)
                try:
                    with closing(_ensure_db(path)) as db, db:
                        _write_meta(db, {"daily_error": daily_error})
                except sqlite3.Error, OSError:
                    pass
        return {
            "ok": True,
            "busy": False,
            "collected": attempted_at,
            "updated_quotes": len(latest_quotes),
            "refreshed_mapping": need_mapping,
            "refreshed_daily": refreshed_daily,
            "daily_error": daily_error,
            "error": None,
        }
    finally:
        _refresh_lock.release()
