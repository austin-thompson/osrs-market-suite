import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from catalogue import connect_db

VALID_SIDES = ("high", "low")
VALID_DIRECTIONS = ("above", "below")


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
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alerts'"
        ).fetchone()
        if not exists:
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
        exists = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'alerts'"
        ).fetchone()
        if not exists:
            return False
        cur = db.execute("DELETE FROM alerts WHERE id = ?", (alert_id,))
        return cur.rowcount > 0
