import json
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from catalogue import STALE_AFTER, quote

SOURCE = "OSRS Wiki"
BASE_URL = "https://prices.runescape.wiki/api/v1/osrs"
USER_AGENT = "osrs-market-suite/0.3 (+https://github.com/austin-thompson/osrs-market-suite)"
REQUEST_TIMEOUT = 15
MAPPING_TTL = 86400
REFRESH_INTERVAL = 60

_refresh_lock = threading.Lock()


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def parse_mapping(payload: Any) -> list[tuple[int, str]]:
    if not isinstance(payload, list):
        raise ValueError("Mapping payload must be a JSON list")
    items: list[tuple[int, str]] = []
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        item_id = _as_int(entry.get("id"))
        name = entry.get("name")
        if item_id is None or item_id <= 0 or not isinstance(name, str) or not name.strip():
            continue
        items.append((item_id, name.strip()))
    if not items:
        raise ValueError("Mapping payload contained no valid items")
    return items


def parse_latest(payload: Any) -> dict[int, tuple[int | None, int | None, int | None, int | None]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("Latest payload must contain a JSON object under 'data'")
    quotes: dict[int, tuple[int | None, int | None, int | None, int | None]] = {}
    for raw_id, entry in payload["data"].items():
        if not isinstance(raw_id, str) or not raw_id.isdigit() or not isinstance(entry, dict):
            continue
        item_id = int(raw_id)
        if item_id <= 0:
            continue
        high_gp = _as_int(entry.get("high"))
        high_time = _as_int(entry.get("highTime"))
        low_gp = _as_int(entry.get("low"))
        low_time = _as_int(entry.get("lowTime"))
        quotes[item_id] = (high_gp, high_time, low_gp, low_time)
    return quotes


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
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    _init_schema(db)
    return db


def save_mapping(path: Path, items: list[tuple[int, str]], collected_at: int) -> None:
    with closing(_ensure_db(path)) as db, db:
        db.executemany(
            "INSERT INTO items (item_id, name, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "name = excluded.name, updated_at = excluded.updated_at",
            [(item_id, name, collected_at) for item_id, name in items],
        )
        _write_meta(db, {"mapping_collected": str(collected_at)})


def save_quotes(
    path: Path,
    quotes: dict[int, tuple[int | None, int | None, int | None, int | None]],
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


def save_sync_error(path: Path, attempted_at: int, message: str) -> None:
    with closing(_ensure_db(path)) as db, db:
        _write_meta(db, {"last_attempt": str(attempted_at), "last_error": message})


def known_item_ids(path: Path) -> set[int]:
    if not path.exists():
        return set()
    with closing(sqlite3.connect(path)) as db:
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
            last_attempt=None,
            last_error=None,
            now=current,
            threshold=threshold,
            items=[],
        )
    with closing(sqlite3.connect(path)) as db:
        meta = _read_meta(db)
        has_items = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'items'"
        ).fetchone()
        has_quotes = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'quotes'"
        ).fetchone()
        rows = []
        if has_items and has_quotes:
            rows = db.execute(
                "SELECT i.item_id, i.name, q.high_gp, q.high_time, q.low_gp, q.low_time, "
                "q.collected_at FROM items i LEFT JOIN quotes q ON i.item_id = q.item_id "
                "ORDER BY i.name COLLATE NOCASE, i.item_id"
            ).fetchall()
        elif has_items:
            rows = db.execute(
                "SELECT item_id, name, NULL, NULL, NULL, NULL, NULL FROM items "
                "ORDER BY name COLLATE NOCASE, item_id"
            ).fetchall()
    last_error = meta.get("last_error") or None
    return dict(
        mode="live",
        source=meta.get("source") or SOURCE,
        collected=_int_meta(meta, "last_collected"),
        mapping_collected=_int_meta(meta, "mapping_collected"),
        last_attempt=_int_meta(meta, "last_attempt"),
        last_error=last_error,
        now=current,
        threshold=threshold,
        items=[
            dict(
                id=item_id,
                name=name,
                collected=q_collected,
                high=quote(high_gp, high_time, current, threshold),
                low=quote(low_gp, low_time, current, threshold),
            )
            for item_id, name, high_gp, high_time, low_gp, low_time, q_collected in rows
        ],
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


def _mapping_collected(path: Path) -> int | None:
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        return _int_meta(_read_meta(db), "mapping_collected")


def refresh(
    path: Path,
    *,
    base_url: str = BASE_URL,
    user_agent: str = USER_AGENT,
    mapping_ttl: int = MAPPING_TTL,
    force_mapping: bool = False,
    now_fn: Callable[[], int] = lambda: int(time.time()),
    opener: Callable[..., Any] = urlopen,
) -> dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        return {"ok": False, "busy": True, "error": "Refresh already in progress"}
    try:
        attempted_at = now_fn()
        base = base_url.rstrip("/")
        try:
            cached_mapping = _mapping_collected(path)
            has_items = bool(known_item_ids(path))
            need_mapping = (
                force_mapping
                or not has_items
                or cached_mapping is None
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
            return {
                "ok": True,
                "busy": False,
                "collected": attempted_at,
                "updated_quotes": len(latest_quotes),
                "refreshed_mapping": need_mapping,
                "error": None,
            }
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, ValueError, OSError) as e:
            message = _format_error(e)
            try:
                save_sync_error(path, attempted_at, message)
            except sqlite3.Error, OSError:
                pass
            return {"ok": False, "busy": False, "error": message, "attempted": attempted_at}
    finally:
        _refresh_lock.release()
