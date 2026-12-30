import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from catalogue import VALID_EVENT_STAGES, validate_event_url

VALID_SIDES = ("high", "low")
VALID_DIRECTIONS = ("above", "below")


def connect_db(path: Path, *, writable: bool = False) -> sqlite3.Connection:
    if writable:
        path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5.0)
    db.execute("PRAGMA busy_timeout = 5000")
    db.execute("PRAGMA foreign_keys = ON")
    if writable:
        db.execute("PRAGMA journal_mode = WAL")
    return db


def table_exists(db: sqlite3.Connection, name: str) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone()
        is not None
    )


def pins(path: Path, item_id: int | None = None, pinned: bool = False) -> list[int]:
    if item_id is None and not path.exists():
        return []
    with closing(connect_db(path, writable=True)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS pins (item_id INTEGER PRIMARY KEY)")
        if item_id is not None:
            sql = (
                "INSERT OR IGNORE INTO pins VALUES (?)"
                if pinned
                else "DELETE FROM pins WHERE item_id = ?"
            )
            db.execute(sql, (item_id,))
        return [row[0] for row in db.execute("SELECT item_id FROM pins ORDER BY item_id")]


def _ensure_alerts_table(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS alerts ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "item_id INTEGER NOT NULL, "
        "side TEXT NOT NULL CHECK(side IN ('high', 'low')), "
        "direction TEXT NOT NULL CHECK(direction IN ('above', 'below')), "
        "threshold_gp INTEGER NOT NULL CHECK(threshold_gp > 0), "
        "created_at INTEGER NOT NULL)"
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_alerts_item_id ON alerts(item_id)")


def list_alerts(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not table_exists(db, "alerts"):
            return []
        rows = db.execute(
            "SELECT id, item_id, side, direction, threshold_gp, created_at "
            "FROM alerts ORDER BY created_at DESC, id DESC"
        ).fetchall()
    return [
        dict(
            id=row_id,
            item_id=item_id,
            side=side,
            direction=direction,
            threshold_gp=threshold_gp,
            created_at=created_at,
        )
        for row_id, item_id, side, direction, threshold_gp, created_at in rows
    ]


def create_alert(
    path: Path,
    item_id: int,
    side: str,
    direction: str,
    threshold_gp: int,
    created_at: int,
) -> dict[str, Any]:
    if side not in VALID_SIDES:
        raise ValueError("side must be 'high' or 'low'")
    if direction not in VALID_DIRECTIONS:
        raise ValueError("direction must be 'above' or 'below'")
    if (
        isinstance(threshold_gp, bool)
        or not isinstance(threshold_gp, int)
        or not 0 < threshold_gp < 2**63
    ):
        raise ValueError("threshold_gp must be a positive 64-bit integer")
    with closing(connect_db(path, writable=True)) as db, db:
        _ensure_alerts_table(db)
        cur = db.execute(
            "INSERT INTO alerts (item_id, side, direction, threshold_gp, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (item_id, side, direction, threshold_gp, created_at),
        )
        row_id = cur.lastrowid
        assert row_id is not None
    return dict(
        id=int(row_id),
        item_id=item_id,
        side=side,
        direction=direction,
        threshold_gp=threshold_gp,
        created_at=created_at,
    )


def delete_alert(path: Path, alert_id: int) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not table_exists(db, "alerts"):
            return False
        cur = db.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
        return cur.rowcount > 0


def _ensure_events_tables(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "title TEXT NOT NULL, "
        "source_url TEXT NOT NULL, "
        "stage TEXT NOT NULL CHECK(stage IN ('proposal', 'poll', 'release', 'update')), "
        "published_at INTEGER NOT NULL, "
        "first_seen_at INTEGER NOT NULL, "
        "UNIQUE(source_url, stage, published_at))"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS event_items ("
        "event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE, "
        "item_id INTEGER NOT NULL, "
        "PRIMARY KEY(event_id, item_id))"
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_event_items_item ON event_items(item_id)")


def create_event(
    path: Path,
    title: str,
    source_url: str,
    stage: str,
    published_at: int,
    item_ids: list[int],
    first_seen_at: int,
) -> dict[str, Any]:
    clean_title = title.strip()
    if not clean_title or len(clean_title) > 200:
        raise ValueError("title must be 1..200 characters")
    clean_url = validate_event_url(source_url)
    if stage not in VALID_EVENT_STAGES:
        raise ValueError(f"stage must be one of {', '.join(VALID_EVENT_STAGES)}")
    if (
        isinstance(published_at, bool)
        or not isinstance(published_at, int)
        or not 0 <= published_at < 2**63
    ):
        raise ValueError("published_at must be a non-negative UTC timestamp")
    unique_items = sorted(
        {i for i in item_ids if not isinstance(i, bool) and isinstance(i, int) and 0 < i < 2**63}
    )
    if not unique_items:
        raise ValueError("item_ids must contain at least one valid item ID")
    with closing(connect_db(path, writable=True)) as db, db:
        _ensure_events_tables(db)
        db.execute(
            "INSERT INTO events (title, source_url, stage, published_at, first_seen_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(source_url, stage, published_at) DO UPDATE SET title = excluded.title",
            (clean_title, clean_url, stage, published_at, first_seen_at),
        )
        row = db.execute(
            "SELECT id, title, source_url, stage, published_at, first_seen_at "
            "FROM events WHERE source_url = ? AND stage = ? AND published_at = ?",
            (clean_url, stage, published_at),
        ).fetchone()
        assert row is not None
        event_id = int(row[0])
        db.executemany(
            "INSERT OR IGNORE INTO event_items (event_id, item_id) VALUES (?, ?)",
            [(event_id, item_id) for item_id in unique_items],
        )
        linked = [
            r[0]
            for r in db.execute(
                "SELECT item_id FROM event_items WHERE event_id = ? ORDER BY item_id",
                (event_id,),
            ).fetchall()
        ]
    return dict(
        id=event_id,
        title=row[1],
        source_url=row[2],
        stage=row[3],
        published_at=row[4],
        first_seen_at=row[5],
        item_ids=linked,
    )


def list_item_events(
    path: Path,
    item_id: int,
    start: int | None = None,
    end: int | None = None,
) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not table_exists(db, "events"):
            return []
        clauses = ["ei.item_id = ?"]
        params: list[Any] = [item_id]
        if start is not None:
            clauses.append("e.published_at >= ?")
            params.append(start)
        if end is not None:
            clauses.append("e.published_at <= ?")
            params.append(end)
        sql = (
            "SELECT e.id, e.title, e.source_url, e.stage, e.published_at, e.first_seen_at "
            "FROM events e JOIN event_items ei ON e.id = ei.event_id WHERE "
            + " AND ".join(clauses)
            + " ORDER BY e.published_at ASC, e.id ASC"
        )
        rows = db.execute(sql, params).fetchall()
    return [
        dict(
            id=row_id,
            title=title,
            source_url=source_url,
            stage=stage,
            published_at=published_at,
            first_seen_at=first_seen_at,
        )
        for row_id, title, source_url, stage, published_at, first_seen_at in rows
    ]


def unlink_event_item(path: Path, event_id: int, item_id: int) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not table_exists(db, "event_items"):
            return False
        cur = db.execute(
            "DELETE FROM event_items WHERE event_id = ? AND item_id = ?",
            (event_id, item_id),
        )
        return cur.rowcount > 0


def delete_event(path: Path, event_id: int) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not table_exists(db, "events"):
            return False
        cur = db.execute("DELETE FROM events WHERE id = ?", (event_id,))
        return cur.rowcount > 0
