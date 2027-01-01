import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from catalogue import VALID_EVENT_STAGES, validate_event_url

VALID_SIDES = ("high", "low")
VALID_DIRECTIONS = ("above", "below")


def _is_int64(value: Any, *, min_value: int = 0) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and min_value <= value < 2**63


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
    if not _is_int64(threshold_gp, min_value=1):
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
        "summary TEXT NOT NULL DEFAULT '', "
        "source_label TEXT NOT NULL DEFAULT 'Manual', "
        "UNIQUE(source_url, stage, published_at))"
    )
    cols = {row[1] for row in db.execute("PRAGMA table_info(events)").fetchall()}
    if "summary" not in cols:
        db.execute("ALTER TABLE events ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
    if "source_label" not in cols:
        db.execute("ALTER TABLE events ADD COLUMN source_label TEXT NOT NULL DEFAULT 'Manual'")
    db.execute(
        "CREATE TABLE IF NOT EXISTS event_items ("
        "event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE, "
        "item_id INTEGER NOT NULL, "
        "summary TEXT NOT NULL DEFAULT '', "
        "PRIMARY KEY(event_id, item_id))"
    )
    ei_cols = {row[1] for row in db.execute("PRAGMA table_info(event_items)").fetchall()}
    if "summary" not in ei_cols:
        db.execute("ALTER TABLE event_items ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
    db.execute("CREATE INDEX IF NOT EXISTS idx_event_items_item ON event_items(item_id)")
    db.execute(
        "CREATE TABLE IF NOT EXISTS dismissed_event_items ("
        "item_id INTEGER NOT NULL, "
        "source_url TEXT NOT NULL, "
        "stage TEXT NOT NULL, "
        "published_at INTEGER NOT NULL, "
        "PRIMARY KEY(item_id, source_url, stage, published_at))"
    )


def create_event(
    path: Path,
    title: str,
    source_url: str,
    stage: str,
    published_at: int,
    item_ids: list[int],
    first_seen_at: int,
    *,
    summary: str = "",
    source_label: str = "Manual",
) -> dict[str, Any]:
    clean_title = title.strip()
    if not clean_title or len(clean_title) > 200:
        raise ValueError("title must be 1..200 characters")
    clean_url = validate_event_url(source_url)
    if stage not in VALID_EVENT_STAGES:
        raise ValueError(f"stage must be one of {', '.join(VALID_EVENT_STAGES)}")
    if not _is_int64(published_at):
        raise ValueError("published_at must be a non-negative UTC timestamp")
    unique_items = sorted({i for i in item_ids if _is_int64(i, min_value=1)})
    if not unique_items:
        raise ValueError("item_ids must contain at least one valid item ID")
    clean_summary = summary.strip()[:280]
    clean_source = source_label.strip()[:40] or "Manual"
    with closing(connect_db(path, writable=True)) as db, db:
        _ensure_events_tables(db)
        db.execute(
            "INSERT INTO events "
            "(title, source_url, stage, published_at, first_seen_at, summary, source_label) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(source_url, stage, published_at) DO UPDATE SET "
            "title = excluded.title, "
            "summary = CASE WHEN excluded.summary != '' THEN excluded.summary "
            "ELSE events.summary END, "
            "source_label = excluded.source_label",
            (
                clean_title,
                clean_url,
                stage,
                published_at,
                first_seen_at,
                clean_summary,
                clean_source,
            ),
        )
        row = db.execute(
            "SELECT id, title, source_url, stage, published_at, first_seen_at, "
            "summary, source_label "
            "FROM events WHERE source_url = ? AND stage = ? AND published_at = ?",
            (clean_url, stage, published_at),
        ).fetchone()
        assert row is not None
        event_id = int(row[0])
        db.executemany(
            "INSERT OR IGNORE INTO event_items (event_id, item_id) VALUES (?, ?)",
            [(event_id, item_id) for item_id in unique_items],
        )
        db.executemany(
            "DELETE FROM dismissed_event_items "
            "WHERE item_id = ? AND source_url = ? AND stage = ? AND published_at = ?",
            [(item_id, clean_url, stage, published_at) for item_id in unique_items],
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
        summary=row[6],
        source_label=row[7],
        item_ids=linked,
    )


def import_item_events(
    path: Path,
    item_id: int,
    entries: list[dict[str, Any]],
    first_seen_at: int,
) -> dict[str, int]:
    if not _is_int64(item_id, min_value=1):
        raise ValueError("item_id must be a positive integer")
    imported = 0
    skipped_dismissed = 0
    with closing(connect_db(path, writable=True)) as db, db:
        _ensure_events_tables(db)
        dismissed = {
            (r[0], r[1], int(r[2]))
            for r in db.execute(
                "SELECT source_url, stage, published_at FROM dismissed_event_items "
                "WHERE item_id = ?",
                (item_id,),
            ).fetchall()
        }
        for entry in entries:
            clean_title = str(entry.get("title", "")).strip()[:200]
            if not clean_title:
                continue
            try:
                clean_url = validate_event_url(str(entry.get("source_url", "")))
            except ValueError:
                continue
            stage = str(entry.get("stage", "update"))
            if stage not in VALID_EVENT_STAGES:
                stage = "update"
            published_at = entry.get("published_at")
            if not _is_int64(published_at):
                continue
            if (clean_url, stage, published_at) in dismissed:
                skipped_dismissed += 1
                continue
            clean_summary = str(entry.get("summary", "")).strip()[:280]
            clean_source = str(entry.get("source_label", "OSRS Wiki")).strip()[:40] or "OSRS Wiki"
            db.execute(
                "INSERT INTO events "
                "(title, source_url, stage, published_at, first_seen_at, summary, source_label) "
                "VALUES (?, ?, ?, ?, ?, '', ?) "
                "ON CONFLICT(source_url, stage, published_at) DO UPDATE SET "
                "title = CASE WHEN events.source_label = 'Manual' "
                "THEN events.title ELSE excluded.title END",
                (
                    clean_title,
                    clean_url,
                    stage,
                    published_at,
                    first_seen_at,
                    clean_source,
                ),
            )
            row = db.execute(
                "SELECT id FROM events WHERE source_url = ? AND stage = ? AND published_at = ?",
                (clean_url, stage, published_at),
            ).fetchone()
            assert row is not None
            event_id = int(row[0])
            already_linked = (
                db.execute(
                    "SELECT 1 FROM event_items WHERE event_id = ? AND item_id = ?",
                    (event_id, item_id),
                ).fetchone()
                is not None
            )
            if not already_linked:
                db.execute(
                    "INSERT INTO event_items (event_id, item_id, summary) VALUES (?, ?, ?)",
                    (event_id, item_id, clean_summary),
                )
                imported += 1
            elif clean_summary:
                db.execute(
                    "UPDATE event_items SET summary = ? "
                    "WHERE event_id = ? AND item_id = ? AND summary = ''",
                    (clean_summary, event_id, item_id),
                )
        total_row = db.execute(
            "SELECT COUNT(*) FROM event_items WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        total = int(total_row[0]) if total_row is not None else 0
    return dict(imported=imported, skipped_dismissed=skipped_dismissed, total=total)


def list_item_events(
    path: Path,
    item_id: int,
    start: int | None = None,
    end: int | None = None,
    *,
    include_simulated: bool = False,
) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not table_exists(db, "events"):
            return []
        cols = {row[1] for row in db.execute("PRAGMA table_info(events)").fetchall()}
        ei_cols = {row[1] for row in db.execute("PRAGMA table_info(event_items)").fetchall()}
        has_event_summary = "summary" in cols
        has_source_label = "source_label" in cols
        has_item_summary = "summary" in ei_cols
        clauses = ["ei.item_id = ?"]
        params: list[Any] = [item_id]
        if not include_simulated and has_source_label:
            clauses.append("e.source_label != 'Simulated'")
        if start is not None:
            clauses.append("e.published_at >= ?")
            params.append(start)
        if end is not None:
            clauses.append("e.published_at <= ?")
            params.append(end)
        if has_item_summary and has_event_summary:
            summary_col = "CASE WHEN ei.summary != '' THEN ei.summary ELSE e.summary END"
        elif has_event_summary:
            summary_col = "e.summary"
        else:
            summary_col = "''"
        source_col = "e.source_label" if has_source_label else "'Manual'"
        sql = (
            "SELECT e.id, e.title, e.source_url, e.stage, e.published_at, e.first_seen_at, "
            f"{summary_col}, {source_col}"
            " FROM events e JOIN event_items ei ON e.id = ei.event_id WHERE "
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
            summary=summary,
            source_label=source_label,
        )
        for (
            row_id,
            title,
            source_url,
            stage,
            published_at,
            first_seen_at,
            summary,
            source_label,
        ) in rows
    ]


def unlink_event_item(path: Path, event_id: int, item_id: int) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not table_exists(db, "event_items"):
            return False
        _ensure_events_tables(db)
        ev = db.execute(
            "SELECT source_url, stage, published_at FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()
        cur = db.execute(
            "DELETE FROM event_items WHERE event_id = ? AND item_id = ?",
            (event_id, item_id),
        )
        if cur.rowcount > 0 and ev is not None:
            db.execute(
                "INSERT OR IGNORE INTO dismissed_event_items "
                "(item_id, source_url, stage, published_at) VALUES (?, ?, ?, ?)",
                (item_id, ev[0], ev[1], int(ev[2])),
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
