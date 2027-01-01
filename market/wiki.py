import json
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Collection
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, NewType
from urllib.error import HTTPError, URLError
from urllib.parse import quote as url_quote
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from catalogue import STALE_AFTER, daily_metrics, margin_metrics, quote, validate_event_url
from store import connect_db, import_item_events, table_exists

SOURCE = "OSRS Wiki"
BASE_URL = "https://prices.runescape.wiki/api/v1/osrs"
MEDIAWIKI_API_URL = "https://oldschool.runescape.wiki/api.php"
USER_AGENT = "osrs-market-suite/0.7 (+https://github.com/austin-thompson/osrs-market-suite)"
REQUEST_TIMEOUT = 15
MAPPING_TTL = 86400
DAILY_TTL = 3600
UPDATES_TTL = 7 * 86400
REFRESH_INTERVAL = 60
BACKOFF_BASE = 60
BACKOFF_MAX = 900
RETRY_AFTER_CAP = 3600
VALID_INTERVALS = ("5m", "1h", "6h", "24h")
HISTORY_TTL = {"5m": 300, "1h": 900, "6h": 3600, "24h": 3600}
SCHEMA_VERSION = 4
MAPPING_SCHEMA = "2"
_FETCH_ERRORS = (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError)

_refresh_lock = threading.Lock()
_history_inflight_lock = threading.Lock()
_updates_inflight_lock = threading.Lock()
_stats_lock = threading.Lock()


class _InflightHistory:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.error: str | None = None


class _InflightUpdates:
    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: dict[str, Any] | None = None


_history_inflight: dict[tuple[str, int, str], _InflightHistory] = {}
_updates_inflight: dict[tuple[str, int], _InflightUpdates] = {}
_request_stats: dict[str, int] = {
    "requests": 0,
    "cache_hits": 0,
    "deduped_inflight": 0,
    "backoff_skips": 0,
    "rate_limits": 0,
    "errors": 0,
}


def _record_stat(key: str, delta: int = 1) -> None:
    with _stats_lock:
        _request_stats[key] = _request_stats.get(key, 0) + delta


def get_request_stats() -> dict[str, int]:
    with _stats_lock:
        return dict(_request_stats)


def reset_request_stats() -> None:
    with _stats_lock:
        for key in _request_stats:
            _request_stats[key] = 0


def parse_retry_after(header: str | None, now: int) -> int | None:
    if not header:
        return None
    raw = header.strip()
    if not raw:
        return None
    if raw.isascii() and raw.isdigit():
        return max(1, min(RETRY_AFTER_CAP, int(raw)))
    try:
        dt = parsedate_to_datetime(raw)
    except TypeError, ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    wait = int(dt.timestamp()) - now
    return max(1, min(RETRY_AFTER_CAP, wait))


def compute_backoff_seconds(failures: int, retry_after: int | None = None) -> int:
    if retry_after is not None and retry_after > 0:
        return min(RETRY_AFTER_CAP, retry_after)
    return min(BACKOFF_MAX, BACKOFF_BASE * (2 ** max(0, failures - 1)))


def _close_http_error(exc: Exception) -> None:
    if isinstance(exc, HTTPError):
        exc.close()


def _rate_limit_wait(exc: Exception, now: int) -> int | None:
    if not isinstance(exc, HTTPError):
        return None
    raw = exc.headers.get("Retry-After") if exc.headers else None
    parsed = parse_retry_after(raw, now)
    if exc.code == 429:
        return parsed if parsed is not None else BACKOFF_BASE
    if exc.code == 503 and parsed is not None:
        return parsed
    return None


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


def _parse_data_map(payload: Any, label: str) -> dict[Any, Any]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError(f"{label} payload must contain a JSON object under 'data'")
    version = payload.get("schema", 1)
    if type(version) is not int or version != 1:
        raise ValueError(f"Unsupported {label.lower()} prices schema")
    return payload["data"]


def parse_latest(payload: Any) -> dict[ItemId, Latest]:
    quotes: dict[ItemId, Latest] = {}
    for raw_id, entry in _parse_data_map(payload, "Latest").items():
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
    daily: dict[ItemId, Daily] = {}
    for raw_id, entry in _parse_data_map(payload, "24h").items():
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
    _record_stat("requests")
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
    if version < 3:
        db.execute(
            "CREATE TABLE IF NOT EXISTS history_sync ("
            "source TEXT NOT NULL, "
            "item_id INTEGER NOT NULL, "
            "interval TEXT NOT NULL, "
            "collected_at INTEGER NOT NULL, "
            "PRIMARY KEY (source, item_id, interval))"
        )
    if version < 4:
        db.execute(
            "CREATE TABLE IF NOT EXISTS item_updates_sync ("
            "item_id INTEGER PRIMARY KEY, "
            "fetched_at INTEGER NOT NULL, "
            "source TEXT NOT NULL, "
            "item_count INTEGER NOT NULL DEFAULT 0)"
        )
        db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _read_meta(db: sqlite3.Connection) -> dict[str, str]:
    if not table_exists(db, "sync_meta"):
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
                "consecutive_failures": "0",
                "backoff_until": "",
                "rate_limited_until": "",
            },
        )


def save_daily(
    path: Path,
    daily: dict[ItemId, Daily],
    collected_at: int,
    source: str = SOURCE,
) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.execute("DELETE FROM daily_24h")
        db.executemany(
            "INSERT INTO daily_24h "
            "(item_id, source, avg_high_gp, high_volume, avg_low_gp, low_volume, collected_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (item_id, source, avg_high, high_vol, avg_low, low_vol, collected_at)
                for item_id, (avg_high, high_vol, avg_low, low_vol) in daily.items()
            ],
        )
        _write_meta(db, {"daily_collected": str(collected_at), "daily_error": ""})


def save_sync_error(
    path: Path,
    attempted_at: int,
    message: str,
    *,
    consecutive_failures: int | None = None,
    backoff_until: int | None = None,
    rate_limited_until: int | None = None,
) -> None:
    updates: dict[str, str] = {"last_attempt": str(attempted_at), "last_error": message}
    if consecutive_failures is not None:
        updates["consecutive_failures"] = str(consecutive_failures)
    if backoff_until is not None:
        updates["backoff_until"] = str(backoff_until)
    if rate_limited_until is not None:
        updates["rate_limited_until"] = str(rate_limited_until)
    with closing(_ensure_db(path)) as db, db:
        _write_meta(db, updates)


def _record_rate_limit(path: Path, until: int, attempted_at: int, message: str) -> None:
    try:
        with closing(_ensure_db(path)) as db, db:
            _write_meta(
                db,
                {
                    "rate_limited_until": str(until),
                    "backoff_until": str(until),
                    "last_attempt": str(attempted_at),
                    "last_error": message,
                },
            )
    except sqlite3.Error, OSError:
        pass


def known_item_ids(path: Path) -> set[int]:
    if not path.exists():
        return set()
    with closing(connect_db(path)) as db:
        if not table_exists(db, "items"):
            return set()
        return {row[0] for row in db.execute("SELECT item_id FROM items")}


def _query_live_items(
    db: sqlite3.Connection,
    current: int,
    threshold: int,
    *,
    item_ids: Collection[int] | None = None,
    daily_collected: int | None = None,
) -> list[dict[str, Any]]:
    wanted: tuple[int, ...] | None = None
    if item_ids is not None:
        wanted = tuple(sorted(set(item_ids)))
        if not wanted:
            return []
    tables = {
        row[0]
        for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "items" not in tables:
        return []
    has_quotes = "quotes" in tables
    has_daily = "daily_24h" in tables
    item_cols = {row[1] for row in db.execute("PRAGMA table_info(items)").fetchall()}
    limit_col = "i.buy_limit" if "buy_limit" in item_cols else "NULL"
    quote_cols = (
        "q.high_gp, q.high_time, q.low_gp, q.low_time, q.collected_at"
        if has_quotes
        else "NULL, NULL, NULL, NULL, NULL"
    )
    daily_cols = (
        "d.avg_high_gp, d.high_volume, d.avg_low_gp, d.low_volume, d.collected_at"
        if has_daily
        else "NULL, NULL, NULL, NULL, NULL"
    )
    joins = []
    if has_quotes:
        joins.append("LEFT JOIN quotes q ON i.item_id = q.item_id")
    if has_daily:
        joins.append("LEFT JOIN daily_24h d ON i.item_id = d.item_id")
    if wanted is not None:
        placeholders = ", ".join("?" for _ in wanted)
        where = f"WHERE i.item_id IN ({placeholders}) "
        params: tuple[Any, ...] = wanted
    else:
        where = ""
        params = ()
    sql = (
        f"SELECT i.item_id, i.name, {limit_col}, {quote_cols}, {daily_cols} "
        f"FROM items i {' '.join(joins)} {where}"
        "ORDER BY i.name COLLATE NOCASE, i.item_id"
    )
    items = []
    for (
        row_id,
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
        d_collected,
    ) in db.execute(sql, params).fetchall():
        if (
            daily_collected is not None
            and d_collected is not None
            and d_collected < daily_collected
        ):
            avg_high = high_vol = avg_low = low_vol = None
        high_q = quote(high_gp, high_time, current, threshold)
        low_q = quote(low_gp, low_time, current, threshold)
        items.append(
            dict(
                id=row_id,
                name=name,
                buy_limit=buy_limit,
                collected=q_collected,
                high=high_q,
                low=low_q,
                daily=daily_metrics(high_q, low_q, avg_high, high_vol, avg_low, low_vol),
                metrics=margin_metrics(high_gp, low_gp, buy_limit, row_id),
            )
        )
    return items


def load_live_items(
    path: Path,
    item_ids: Collection[int],
    now: int | None = None,
    threshold: int = STALE_AFTER,
) -> list[dict[str, Any]]:
    if not item_ids or not path.exists():
        return []
    current = int(time.time()) if now is None else now
    with closing(connect_db(path)) as db:
        meta = _read_meta(db)
        return _query_live_items(
            db,
            current,
            threshold,
            item_ids=item_ids,
            daily_collected=_int_meta(meta, "daily_collected"),
        )


def load_live_item(
    path: Path,
    item_id: int,
    now: int | None = None,
    threshold: int = STALE_AFTER,
) -> dict[str, Any] | None:
    items = load_live_items(path, (item_id,), now=now, threshold=threshold)
    return items[0] if items else None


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
            daily_error=None,
            last_attempt=None,
            last_error=None,
            now=current,
            threshold=threshold,
            items=[],
        )
    with closing(connect_db(path)) as db:
        meta = _read_meta(db)
        daily_collected = _int_meta(meta, "daily_collected")
        items = _query_live_items(db, current, threshold, daily_collected=daily_collected)
    last_error = meta.get("last_error") or None
    return dict(
        mode="live",
        source=meta.get("source") or SOURCE,
        collected=_int_meta(meta, "last_collected"),
        mapping_collected=_int_meta(meta, "mapping_collected"),
        daily_collected=daily_collected,
        daily_error=meta.get("daily_error") or None,
        last_attempt=_int_meta(meta, "last_attempt"),
        last_error=last_error,
        now=current,
        threshold=threshold,
        items=items,
    )


def _format_error(exc: Exception) -> str:
    if isinstance(exc, sqlite3.Error):
        return f"Local storage error: {exc}"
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


def _load_refresh_state(path: Path) -> tuple[dict[str, str], bool]:
    if not path.exists():
        return {}, False
    with closing(connect_db(path)) as db:
        meta = _read_meta(db)
        has_items = (
            table_exists(db, "items")
            and db.execute("SELECT 1 FROM items LIMIT 1").fetchone() is not None
        )
        return meta, has_items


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
        db.execute(
            "INSERT INTO history_sync (source, item_id, interval, collected_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(source, item_id, interval) DO UPDATE SET "
            "collected_at = excluded.collected_at",
            (source, item_id, interval, collected_at),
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
    sync_collected: int | None = None
    if path.exists():
        with closing(connect_db(path)) as db:
            if table_exists(db, "price_history"):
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
            if table_exists(db, "history_sync"):
                sync_row = db.execute(
                    "SELECT collected_at FROM history_sync "
                    "WHERE source = ? AND item_id = ? AND interval = ?",
                    (source, item_id, interval),
                ).fetchone()
                if sync_row is not None:
                    sync_collected = int(sync_row[0])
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
    row_collected = max((r[5] for r in rows), default=None)
    if row_collected is None:
        collected = sync_collected
    elif sync_collected is None:
        collected = row_collected
    else:
        collected = max(row_collected, sync_collected)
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
        _record_stat("cache_hits")
        return cached
    meta, _ = _load_refresh_state(path)
    rate_limited_until = _int_meta(meta, "rate_limited_until")
    if rate_limited_until is not None and now < rate_limited_until:
        _record_stat("backoff_skips")
        cached["error"] = f"Rate limited by {SOURCE}; retry after {rate_limited_until - now}s"
        return cached

    key = (str(path.resolve()), item_id, interval)
    with _history_inflight_lock:
        existing = _history_inflight.get(key)
        if existing is None:
            flight = _InflightHistory()
            _history_inflight[key] = flight
            is_leader = True
        else:
            flight = existing
            is_leader = False

    if not is_leader:
        _record_stat("deduped_inflight")
        flight.event.wait()
        result = load_history(path, item_id, interval, start=start, end=end, source=SOURCE)
        if flight.error is not None:
            result["error"] = flight.error
        return result

    url = f"{base_url.rstrip('/')}/timeseries?timestep={interval}&id={item_id}"
    try:
        payload = fetch_json(url, user_agent=user_agent, opener=opener)
        buckets = parse_timeseries(payload)
        save_history(path, item_id, interval, buckets, now, source=SOURCE)
        return load_history(path, item_id, interval, start=start, end=end, source=SOURCE)
    except _FETCH_ERRORS as e:
        message = _format_error(e)
        flight.error = message
        _record_stat("errors")
        rl_wait = _rate_limit_wait(e, now)
        _close_http_error(e)
        if rl_wait is not None:
            _record_stat("rate_limits")
            _record_rate_limit(path, now + rl_wait, now, message)
        cached["error"] = message
        return cached
    finally:
        with _history_inflight_lock:
            _history_inflight.pop(key, None)
        flight.event.set()


def refresh(
    path: Path,
    *,
    base_url: str = BASE_URL,
    user_agent: str = USER_AGENT,
    mapping_ttl: int = MAPPING_TTL,
    daily_ttl: int = DAILY_TTL,
    force_mapping: bool = False,
    force_daily: bool = False,
    respect_backoff: bool = True,
    now_fn: Callable[[], int] = lambda: int(time.time()),
    opener: Callable[..., Any] = urlopen,
) -> dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Refresh already in progress"}
    try:
        attempted_at = now_fn()
        base = base_url.rstrip("/")
        meta: dict[str, str] = {}
        try:
            meta, has_items = _load_refresh_state(path)
            rate_limited_until = _int_meta(meta, "rate_limited_until")
            if rate_limited_until is not None and attempted_at < rate_limited_until:
                _record_stat("backoff_skips")
                remaining = rate_limited_until - attempted_at
                return {
                    "ok": False,
                    "busy": False,
                    "throttled": True,
                    "retry_after": remaining,
                    "error": meta.get("last_error")
                    or f"Rate limited by {SOURCE}; retry after {remaining}s",
                    "attempted": attempted_at,
                }
            if respect_backoff:
                backoff_until = _int_meta(meta, "backoff_until")
                if backoff_until is not None and attempted_at < backoff_until:
                    _record_stat("backoff_skips")
                    remaining = backoff_until - attempted_at
                    return {
                        "ok": False,
                        "busy": False,
                        "throttled": True,
                        "retry_after": remaining,
                        "error": meta.get("last_error")
                        or f"Backing off {SOURCE}; retry after {remaining}s",
                        "attempted": attempted_at,
                    }
            cached_mapping = _int_meta(meta, "mapping_collected")
            mapping_schema = meta.get("mapping_schema")
            cached_daily = _int_meta(meta, "daily_collected")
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
            else:
                _record_stat("cache_hits")
            latest_payload = fetch_json(f"{base}/latest", user_agent=user_agent, opener=opener)
            latest_quotes = parse_latest(latest_payload)
            save_quotes(path, latest_quotes, attempted_at, source=SOURCE)
        except (*_FETCH_ERRORS, sqlite3.Error) as e:
            message = _format_error(e)
            _record_stat("errors")
            failures = (_int_meta(meta, "consecutive_failures") or 0) + 1
            rl_wait = _rate_limit_wait(e, attempted_at)
            _close_http_error(e)
            if rl_wait is not None:
                _record_stat("rate_limits")
            wait = compute_backoff_seconds(failures, rl_wait)
            backoff_until = attempted_at + wait
            rate_limited_until = attempted_at + rl_wait if rl_wait is not None else None
            try:
                save_sync_error(
                    path,
                    attempted_at,
                    message,
                    consecutive_failures=failures,
                    backoff_until=backoff_until,
                    rate_limited_until=rate_limited_until,
                )
            except sqlite3.Error, OSError:
                pass
            return {
                "ok": False,
                "busy": False,
                "error": message,
                "attempted": attempted_at,
                "retry_after": wait,
            }

        refreshed_daily = False
        daily_error: str | None = None
        need_daily = (
            force_daily or cached_daily is None or (attempted_at - cached_daily) >= daily_ttl
        )
        if need_daily:
            try:
                daily_payload = fetch_json(f"{base}/24h", user_agent=user_agent, opener=opener)
                daily_rows = parse_24h(daily_payload)
                save_daily(path, daily_rows, attempted_at, source=SOURCE)
                refreshed_daily = True
            except (*_FETCH_ERRORS, sqlite3.Error) as e:
                daily_error = _format_error(e)
                _record_stat("errors")
                rl_wait = _rate_limit_wait(e, attempted_at)
                _close_http_error(e)
                if rl_wait is not None:
                    _record_stat("rate_limits")
                    _record_rate_limit(path, attempted_at + rl_wait, attempted_at, daily_error)
                try:
                    with closing(_ensure_db(path)) as db, db:
                        _write_meta(db, {"daily_error": daily_error})
                except sqlite3.Error, OSError:
                    pass
        else:
            _record_stat("cache_hits")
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


_SUBJECT_CHANGE_START = re.compile(r"\{\{\s*Subject\s+changes\b", re.IGNORECASE)
_WIKI_LINK_RE = re.compile(r"\[\[([^|\]]+\|)?([^\]]+)\]\]")
_POLL_RE = re.compile(r"\bpoll\b", re.IGNORECASE)
_PROPOSAL_RE = re.compile(r"\b(dev(?:eloper)?\s+blog|proposal)\b", re.IGNORECASE)
_RELEASE_RE = re.compile(r"^(added|released|introduced)\b", re.IGNORECASE)


def _clean_wikitext(raw: str) -> str:
    text = _WIKI_LINK_RE.sub(r"\2", raw)
    text = re.sub(r"'''?", "", text)
    text = re.sub(r"<ref[^>]*>.*?</ref>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    return " ".join(text.split()).strip()


def _parse_wiki_date(raw: str) -> int | None:
    clean = _clean_wikitext(raw)
    if not clean:
        return None
    for fmt in ("%d %B %Y", "%d %b %Y", "%Y-%m-%d", "%B %d, %Y"):
        try:
            dt = datetime.strptime(clean, fmt).replace(tzinfo=UTC)
            return int(dt.timestamp())
        except ValueError:
            continue
    return None


def _split_template_params(body: str) -> dict[str, str]:
    params: dict[str, str] = {}
    parts: list[str] = []
    depth_brace = 0
    depth_bracket = 0
    start = 0
    i = 0
    n = len(body)
    while i < n:
        ch = body[i : i + 2]
        if ch == "{{":
            depth_brace += 1
            i += 2
            continue
        if ch == "}}" and depth_brace > 0:
            depth_brace -= 1
            i += 2
            continue
        if ch == "[[":
            depth_bracket += 1
            i += 2
            continue
        if ch == "]]" and depth_bracket > 0:
            depth_bracket -= 1
            i += 2
            continue
        if body[i] == "|" and depth_brace == 0 and depth_bracket == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    parts.append(body[start:])
    for part in parts[1:]:
        if "=" not in part:
            continue
        key, val = part.split("=", 1)
        params[key.strip().lower()] = val.strip()
    return params


def _extract_subject_change_blocks(wikitext: str) -> list[str]:
    blocks: list[str] = []
    pos = 0
    n = len(wikitext)
    while pos < n:
        match = _SUBJECT_CHANGE_START.search(wikitext, pos)
        if match is None:
            break
        start = match.start()
        depth = 0
        i = start
        end = -1
        while i < n:
            pair = wikitext[i : i + 2]
            if pair == "{{":
                depth += 1
                i += 2
            elif pair == "}}":
                depth -= 1
                i += 2
                if depth == 0:
                    end = i
                    break
            else:
                i += 1
        if end == -1:
            break
        inner = wikitext[start + 2 : end - 2]
        header_part = inner.split("|", 1)[0].strip().lower()
        if header_part == "subject changes":
            blocks.append(inner)
        pos = end
    return blocks


def parse_subject_changes(wikitext: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int]] = set()
    for block in _extract_subject_change_blocks(wikitext):
        params = _split_template_params(block)
        published_at = _parse_wiki_date(params.get("date", ""))
        if published_at is None or published_at < 0:
            continue
        raw_update = _clean_wikitext(params.get("update", ""))
        summary = _clean_wikitext(params.get("change", ""))[:280]
        title = raw_update[:200] if raw_update else (summary[:200] or "Game update")
        if raw_update:
            slug = url_quote(raw_update.replace(" ", "_"), safe=":_(),-")
            raw_url = f"https://oldschool.runescape.wiki/w/Update:{slug}"
        else:
            raw_url = "https://oldschool.runescape.wiki/w/Game_updates"
        try:
            source_url = validate_event_url(raw_url)
        except ValueError:
            continue
        if _POLL_RE.search(title):
            stage = "poll"
        elif _PROPOSAL_RE.search(title):
            stage = "proposal"
        elif _RELEASE_RE.search(summary):
            stage = "release"
        else:
            stage = "update"
        dedup_key = (source_url, stage, published_at)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        entries.append(
            dict(
                title=title,
                source_url=source_url,
                stage=stage,
                published_at=published_at,
                summary=summary,
                source_label=SOURCE,
            )
        )
    entries.sort(key=lambda e: (e["published_at"], e["title"]))
    return entries


def parse_mediawiki_wikitext(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        raise ValueError("MediaWiki payload must be a JSON object")
    query = payload.get("query")
    if not isinstance(query, dict):
        raise ValueError("MediaWiki payload missing 'query' object")
    pages = query.get("pages")
    if not isinstance(pages, list) or not pages:
        return None
    page = pages[0]
    if not isinstance(page, dict) or page.get("missing"):
        return None
    revisions = page.get("revisions")
    if not isinstance(revisions, list) or not revisions:
        return None
    rev = revisions[0]
    if not isinstance(rev, dict):
        return None
    slots = rev.get("slots")
    if isinstance(slots, dict) and isinstance(slots.get("main"), dict):
        content = slots["main"].get("content")
        return content if isinstance(content, str) else None
    content = rev.get("content")
    return content if isinstance(content, str) else None


def _load_updates_sync(path: Path, item_id: int) -> int | None:
    if not path.exists():
        return None
    with closing(connect_db(path)) as db:
        if not table_exists(db, "item_updates_sync"):
            return None
        row = db.execute(
            "SELECT fetched_at FROM item_updates_sync WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        return int(row[0]) if row is not None else None


def _save_updates_sync(
    path: Path, item_id: int, fetched_at: int, item_count: int, source: str = SOURCE
) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.execute(
            "INSERT INTO item_updates_sync (item_id, fetched_at, source, item_count) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "fetched_at = excluded.fetched_at, source = excluded.source, "
            "item_count = excluded.item_count",
            (item_id, fetched_at, source, item_count),
        )


def fetch_item_updates(
    path: Path,
    item_id: int,
    item_name: str,
    *,
    mediawiki_url: str = MEDIAWIKI_API_URL,
    user_agent: str = USER_AGENT,
    updates_ttl: int = UPDATES_TTL,
    force: bool = False,
    now_fn: Callable[[], int] = lambda: int(time.time()),
    opener: Callable[..., Any] = urlopen,
) -> dict[str, Any]:
    now = now_fn()
    last_fetched = _load_updates_sync(path, item_id)
    if not force and last_fetched is not None and (now - last_fetched) < updates_ttl:
        _record_stat("cache_hits")
        return {
            "ok": True,
            "cached": True,
            "source": SOURCE,
            "fetched_at": last_fetched,
            "imported": 0,
            "skipped_dismissed": 0,
            "error": None,
        }
    meta, _ = _load_refresh_state(path)
    rl_until = _int_meta(meta, "mediawiki_rate_limited_until")
    if rl_until is not None and now < rl_until:
        _record_stat("backoff_skips")
        remaining = rl_until - now
        return {
            "ok": False,
            "cached": False,
            "throttled": True,
            "retry_after": remaining,
            "source": SOURCE,
            "error": f"Rate limited by {SOURCE}; retry after {remaining}s",
        }

    key = (str(path.resolve()), item_id)
    with _updates_inflight_lock:
        existing = _updates_inflight.get(key)
        if existing is None:
            flight = _InflightUpdates()
            _updates_inflight[key] = flight
            is_leader = True
        else:
            flight = existing
            is_leader = False

    if not is_leader:
        _record_stat("deduped_inflight")
        flight.event.wait()
        return (
            dict(flight.result) if flight.result is not None else {"ok": False, "error": "Failed"}
        )

    params = urlencode(
        {
            "action": "query",
            "titles": item_name,
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "redirects": "1",
            "format": "json",
            "formatversion": "2",
        }
    )
    url = f"{mediawiki_url}?{params}"
    try:
        payload = fetch_json(url, user_agent=user_agent, opener=opener)
        wikitext = parse_mediawiki_wikitext(payload)
        entries = parse_subject_changes(wikitext) if wikitext else []
        counts = import_item_events(path, item_id, entries, now)
        _save_updates_sync(path, item_id, now, len(entries), source=SOURCE)
        result: dict[str, Any] = {
            "ok": True,
            "cached": False,
            "source": SOURCE,
            "fetched_at": now,
            "found": len(entries),
            **counts,
            "error": None,
        }
        flight.result = result
        return result
    except (*_FETCH_ERRORS, sqlite3.Error) as e:
        message = _format_error(e)
        _record_stat("errors")
        rl_wait = _rate_limit_wait(e, now)
        _close_http_error(e)
        if rl_wait is not None:
            _record_stat("rate_limits")
            try:
                with closing(_ensure_db(path)) as db, db:
                    _write_meta(db, {"mediawiki_rate_limited_until": str(now + rl_wait)})
            except sqlite3.Error, OSError:
                pass
        err_result: dict[str, Any] = {
            "ok": False,
            "cached": False,
            "source": SOURCE,
            "error": message,
        }
        if rl_wait is not None:
            err_result["retry_after"] = rl_wait
        flight.result = err_result
        return err_result
    finally:
        with _updates_inflight_lock:
            _updates_inflight.pop(key, None)
        flight.event.set()
