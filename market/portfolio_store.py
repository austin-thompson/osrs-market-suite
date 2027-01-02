"""Private SQLite storage for Portfolio records (~/.osrs-market/portfolio.sqlite3).

No FastAPI, HTTP or Wiki imports (enforced by test_boundaries.py).
"""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import Any

from catalogue import NOW, ge_tax
from portfolio import (
    DEFAULT_PROFILE_NAME,
    VALID_CATEGORIES,
    VALID_SOURCES,
    VALID_TX_SIDES,
    replay_position,
    validate_tag_name,
)

_UNSET: Any = object()
_POSITION_COLS = "id, profile_id, item_id, category, target_sell_gp, notes, created_at, updated_at"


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


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone()
        is not None
    )


def ensure_schema(db: sqlite3.Connection, *, now: int = 0) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS profiles ("
        "id INTEGER PRIMARY KEY, "
        "name TEXT NOT NULL, "
        "created_at INTEGER NOT NULL)"
    )
    db.execute(
        "INSERT OR IGNORE INTO profiles (id, name, created_at) VALUES (1, ?, ?)",
        (DEFAULT_PROFILE_NAME, now),
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS positions ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id), "
        "item_id INTEGER NOT NULL, "
        "category TEXT NOT NULL CHECK(category IN ('investment', 'flip')), "
        "target_sell_gp INTEGER CHECK(target_sell_gp IS NULL OR target_sell_gp > 0), "
        "notes TEXT NOT NULL DEFAULT '', "
        "created_at INTEGER NOT NULL, "
        "updated_at INTEGER NOT NULL)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_positions_profile_item ON positions(profile_id, item_id)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS transactions ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id), "
        "position_id INTEGER NOT NULL REFERENCES positions(id) ON DELETE CASCADE, "
        "side TEXT NOT NULL CHECK(side IN ('buy', 'sell')), "
        "quantity INTEGER NOT NULL CHECK(quantity > 0), "
        "unit_price_gp INTEGER CHECK(unit_price_gp IS NULL OR unit_price_gp >= 0), "
        "ge_tax_gp INTEGER NOT NULL DEFAULT 0 CHECK(ge_tax_gp >= 0), "
        "occurred_at INTEGER NOT NULL, "
        "notes TEXT NOT NULL DEFAULT '', "
        "source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual', 'import', 'runelite')), "
        "external_id TEXT)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_transactions_position "
        "ON transactions(position_id, occurred_at, id)"
    )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_external_id "
        "ON transactions(profile_id, source, external_id) WHERE external_id IS NOT NULL"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS tags ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id), "
        "name TEXT NOT NULL, "
        "UNIQUE(profile_id, name COLLATE NOCASE))"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS position_tags ("
        "position_id INTEGER NOT NULL REFERENCES positions(id) ON DELETE CASCADE, "
        "tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE, "
        "PRIMARY KEY (position_id, tag_id))"
    )


def _load_position_tags(
    db: sqlite3.Connection, position_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    if not position_ids:
        return {}
    placeholders = ",".join("?" for _ in position_ids)
    rows = db.execute(
        "SELECT pt.position_id, t.id, t.name "
        "FROM position_tags pt JOIN tags t ON t.id = pt.tag_id "
        f"WHERE pt.position_id IN ({placeholders}) "
        "ORDER BY t.name COLLATE NOCASE ASC",
        position_ids,
    ).fetchall()
    result: dict[int, list[dict[str, Any]]] = {pid: [] for pid in position_ids}
    for pid, tag_id, tag_name in rows:
        result[pid].append({"id": tag_id, "name": tag_name})
    return result


def _load_position_transactions(
    db: sqlite3.Connection, position_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    if not position_ids:
        return {}
    placeholders = ",".join("?" for _ in position_ids)
    rows = db.execute(
        "SELECT id, profile_id, position_id, side, quantity, unit_price_gp, ge_tax_gp, "
        "occurred_at, notes, source, external_id "
        f"FROM transactions WHERE position_id IN ({placeholders}) "
        "ORDER BY occurred_at ASC, id ASC",
        position_ids,
    ).fetchall()
    result: dict[int, list[dict[str, Any]]] = {pid: [] for pid in position_ids}
    for row in rows:
        result[row[2]].append(
            {
                "id": row[0],
                "profile_id": row[1],
                "position_id": row[2],
                "side": row[3],
                "quantity": row[4],
                "unit_price_gp": row[5],
                "ge_tax_gp": row[6],
                "occurred_at": row[7],
                "notes": row[8],
                "source": row[9],
                "external_id": row[10],
            }
        )
    return result


def _hydrate_positions(db: sqlite3.Connection, rows: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
    if not rows:
        return []
    pids = [int(r[0]) for r in rows]
    tags_by_pid = _load_position_tags(db, pids)
    txs_by_pid = _load_position_transactions(db, pids)
    out: list[dict[str, Any]] = []
    for row in rows:
        pid = int(row[0])
        out.append(
            {
                "id": pid,
                "profile_id": row[1],
                "item_id": row[2],
                "category": row[3],
                "target_sell_gp": row[4],
                "notes": row[5],
                "created_at": row[6],
                "updated_at": row[7],
                "tags": tags_by_pid.get(pid, []),
                "transactions": txs_by_pid.get(pid, []),
            }
        )
    return out


def _sync_position_tags(
    db: sqlite3.Connection, position_id: int, tag_names: Iterable[str], *, profile_id: int = 1
) -> None:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in tag_names:
        name = validate_tag_name(raw)
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(name)
    db.execute("DELETE FROM position_tags WHERE position_id = ?", (position_id,))
    for name in cleaned:
        row = db.execute(
            "SELECT id FROM tags WHERE profile_id = ? AND name = ? COLLATE NOCASE",
            (profile_id, name),
        ).fetchone()
        if row is None:
            cur = db.execute(
                "INSERT INTO tags (profile_id, name) VALUES (?, ?)",
                (profile_id, name),
            )
            tag_id = int(cur.lastrowid or 0)
        else:
            tag_id = int(row[0])
        db.execute(
            "INSERT OR IGNORE INTO position_tags (position_id, tag_id) VALUES (?, ?)",
            (position_id, tag_id),
        )


def get_profile(path: Path, *, profile_id: int = 1) -> dict[str, Any]:
    if not path.exists():
        return {"id": profile_id, "name": DEFAULT_PROFILE_NAME}
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "profiles"):
            return {"id": profile_id, "name": DEFAULT_PROFILE_NAME}
        row = db.execute(
            "SELECT id, name FROM profiles WHERE id = ?",
            (profile_id,),
        ).fetchone()
        if row is None:
            return {"id": profile_id, "name": DEFAULT_PROFILE_NAME}
        return {"id": row[0], "name": row[1]}


def list_positions(path: Path, *, profile_id: int = 1) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "positions"):
            return []
        rows = db.execute(
            f"SELECT {_POSITION_COLS} "
            "FROM positions WHERE profile_id = ? ORDER BY updated_at DESC, id DESC",
            (profile_id,),
        ).fetchall()
        return _hydrate_positions(db, rows)


def get_position(path: Path, position_id: int, *, profile_id: int = 1) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "positions"):
            return None
        row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, position_id),
        ).fetchone()
        if row is None:
            return None
        return _hydrate_positions(db, [row])[0]


def create_position(
    path: Path,
    *,
    item_id: int,
    category: str,
    quantity: int,
    unit_price_gp: int | None,
    occurred_at: int,
    now: int,
    target_sell_gp: int | None = None,
    notes: str = "",
    tx_notes: str = "",
    tag_names: Iterable[str] = (),
    source: str = "manual",
    external_id: str | None = None,
    profile_id: int = 1,
) -> dict[str, Any]:
    if not _is_int64(item_id, min_value=1):
        raise ValueError("item_id must be a positive integer")
    if category not in VALID_CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(VALID_CATEGORIES)}")
    if not _is_int64(quantity, min_value=1):
        raise ValueError("quantity must be a positive integer")
    if unit_price_gp is not None and not _is_int64(unit_price_gp, min_value=0):
        raise ValueError("unit_price_gp must be a non-negative integer or null")
    if target_sell_gp is not None and not _is_int64(target_sell_gp, min_value=1):
        raise ValueError("target_sell_gp must be a positive integer or null")
    if not _is_int64(occurred_at, min_value=0):
        raise ValueError("occurred_at must be a non-negative integer")
    if source not in VALID_SOURCES:
        raise ValueError(f"source must be one of {', '.join(VALID_SOURCES)}")
    clean_notes = notes.strip() if isinstance(notes, str) else ""
    clean_tx_notes = tx_notes.strip() if isinstance(tx_notes, str) else ""

    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        cur = db.execute(
            "INSERT INTO positions "
            "(profile_id, item_id, category, target_sell_gp, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (profile_id, item_id, category, target_sell_gp, clean_notes, now, now),
        )
        position_id = int(cur.lastrowid or 0)
        db.execute(
            "INSERT INTO transactions "
            "(profile_id, position_id, side, quantity, unit_price_gp, ge_tax_gp, occurred_at, "
            "notes, source, external_id) "
            "VALUES (?, ?, 'buy', ?, ?, 0, ?, ?, ?, ?)",
            (
                profile_id,
                position_id,
                quantity,
                unit_price_gp,
                occurred_at,
                clean_tx_notes,
                source,
                external_id,
            ),
        )
        if tag_names:
            _sync_position_tags(db, position_id, tag_names, profile_id=profile_id)
        row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE id = ?",
            (position_id,),
        ).fetchone()
        assert row is not None
        return _hydrate_positions(db, [row])[0]


def update_position(
    path: Path,
    position_id: int,
    *,
    now: int,
    category: Any = _UNSET,
    target_sell_gp: Any = _UNSET,
    notes: Any = _UNSET,
    tag_names: Any = _UNSET,
    profile_id: int = 1,
) -> dict[str, Any] | None:
    if not path.exists():
        return None
    if category is not _UNSET and category not in VALID_CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(VALID_CATEGORIES)}")
    if target_sell_gp is not _UNSET and target_sell_gp is not None:
        if not _is_int64(target_sell_gp, min_value=1):
            raise ValueError("target_sell_gp must be a positive integer or null")

    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "positions"):
            return None
        row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, position_id),
        ).fetchone()
        if row is None:
            return None
        new_category = row[3] if category is _UNSET else category
        new_target = row[4] if target_sell_gp is _UNSET else target_sell_gp
        new_notes = row[5] if notes is _UNSET else (notes.strip() if isinstance(notes, str) else "")
        db.execute(
            "UPDATE positions SET category = ?, target_sell_gp = ?, notes = ?, updated_at = ? "
            "WHERE id = ?",
            (new_category, new_target, new_notes, now, position_id),
        )
        if tag_names is not _UNSET:
            _sync_position_tags(db, position_id, tag_names or (), profile_id=profile_id)
        updated = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE id = ?",
            (position_id,),
        ).fetchone()
        assert updated is not None
        return _hydrate_positions(db, [updated])[0]


def delete_position(path: Path, position_id: int, *, profile_id: int = 1) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "positions"):
            return False
        cur = db.execute(
            "DELETE FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, position_id),
        )
        return cur.rowcount > 0


def add_transaction(
    path: Path,
    position_id: int,
    *,
    side: str,
    quantity: int,
    unit_price_gp: int | None,
    occurred_at: int,
    now: int,
    ge_tax_gp: int | None = None,
    notes: str = "",
    source: str = "manual",
    external_id: str | None = None,
    profile_id: int = 1,
) -> dict[str, Any] | None:
    if side not in VALID_TX_SIDES:
        raise ValueError(f"side must be one of {', '.join(VALID_TX_SIDES)}")
    if not _is_int64(quantity, min_value=1):
        raise ValueError("quantity must be a positive integer")
    if unit_price_gp is None:
        raise ValueError("unit_price_gp is required for subsequent transactions")
    if not _is_int64(unit_price_gp, min_value=0):
        raise ValueError("unit_price_gp must be a non-negative integer")
    if not _is_int64(occurred_at, min_value=0):
        raise ValueError("occurred_at must be a non-negative integer")
    if source not in VALID_SOURCES:
        raise ValueError(f"source must be one of {', '.join(VALID_SOURCES)}")
    if not path.exists():
        return None

    clean_notes = notes.strip() if isinstance(notes, str) else ""
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "positions"):
            return None
        row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, position_id),
        ).fetchone()
        if row is None:
            return None
        pos = _hydrate_positions(db, [row])[0]
        item_id = int(pos["item_id"])

        if side == "buy":
            computed_tax = 0
        elif ge_tax_gp is None:
            computed_tax = ge_tax(unit_price_gp, item_id) * quantity
        else:
            if not _is_int64(ge_tax_gp, min_value=0):
                raise ValueError("ge_tax_gp must be a non-negative integer")
            computed_tax = ge_tax_gp

        candidate_tx = {
            "id": 2**62,
            "profile_id": profile_id,
            "position_id": position_id,
            "side": side,
            "quantity": quantity,
            "unit_price_gp": unit_price_gp,
            "ge_tax_gp": computed_tax,
            "occurred_at": occurred_at,
            "notes": clean_notes,
            "source": source,
            "external_id": external_id,
        }
        # Validate chronological replay before writing.
        replay_position(pos, [*pos["transactions"], candidate_tx])

        db.execute(
            "INSERT INTO transactions "
            "(profile_id, position_id, side, quantity, unit_price_gp, ge_tax_gp, occurred_at, "
            "notes, source, external_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                profile_id,
                position_id,
                side,
                quantity,
                unit_price_gp,
                computed_tax,
                occurred_at,
                clean_notes,
                source,
                external_id,
            ),
        )
        db.execute("UPDATE positions SET updated_at = ? WHERE id = ?", (now, position_id))
        updated = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE id = ?",
            (position_id,),
        ).fetchone()
        assert updated is not None
        return _hydrate_positions(db, [updated])[0]


def list_tags(path: Path, *, profile_id: int = 1) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "tags"):
            return []
        rows = db.execute(
            "SELECT id, name FROM tags WHERE profile_id = ? ORDER BY name COLLATE NOCASE ASC",
            (profile_id,),
        ).fetchall()
    return [{"id": row[0], "name": row[1]} for row in rows]


def create_tag(path: Path, name: str, *, now: int, profile_id: int = 1) -> dict[str, Any]:
    clean = validate_tag_name(name)
    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        existing = db.execute(
            "SELECT id, name FROM tags WHERE profile_id = ? AND name = ? COLLATE NOCASE",
            (profile_id, clean),
        ).fetchone()
        if existing is not None:
            return {"id": existing[0], "name": existing[1]}
        cur = db.execute(
            "INSERT INTO tags (profile_id, name) VALUES (?, ?)",
            (profile_id, clean),
        )
        return {"id": int(cur.lastrowid or 0), "name": clean}


def delete_tag(path: Path, tag_id: int, *, profile_id: int = 1) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "tags"):
            return False
        cur = db.execute(
            "DELETE FROM tags WHERE profile_id = ? AND id = ?",
            (profile_id, tag_id),
        )
        return cur.rowcount > 0


def seed_offline_portfolio(path: Path) -> None:
    """Populate deterministic simulated Portfolio data in an isolated DB for --offline."""
    if path.exists():
        return
    # Investment 1: Abyssal whip (4151) — profitable multi-buy hold with tags.
    p1 = create_position(
        path,
        item_id=4151,
        category="investment",
        quantity=10,
        unit_price_gp=1_410_000,
        occurred_at=NOW - 14 * 86400,
        now=NOW - 14 * 86400,
        target_sell_gp=1_650_000,
        notes="Holding ahead of melee rebalance discussion",
        tag_names=["Long-term", "Upcoming update"],
    )
    add_transaction(
        path,
        p1["id"],
        side="buy",
        quantity=10,
        unit_price_gp=1_450_000,
        occurred_at=NOW - 7 * 86400,
        now=NOW - 7 * 86400,
        notes="Added on dip",
    )
    # Investment 2: Dragon boots (11840) — unknown opening cost basis.
    create_position(
        path,
        item_id=11840,
        category="investment",
        quantity=25,
        unit_price_gp=None,
        occurred_at=NOW - 30 * 86400,
        now=NOW - 30 * 86400,
        notes="Long-held bank stack (original cost unknown)",
        tag_names=["Long-term"],
    )
    # Active flip: Death rune (560) — partial sell already recorded.
    p3 = create_position(
        path,
        item_id=560,
        category="flip",
        quantity=20_000,
        unit_price_gp=170,
        occurred_at=NOW - 5400,
        now=NOW - 5400,
        target_sell_gp=180,
        notes="Quick rune margin flip",
    )
    add_transaction(
        path,
        p3["id"],
        side="sell",
        quantity=8_000,
        unit_price_gp=179,
        occurred_at=NOW - 1800,
        now=NOW - 1800,
        notes="Partial fill",
    )
    # Closed flip: Shark (385) — completed profitable flip.
    p4 = create_position(
        path,
        item_id=385,
        category="flip",
        quantity=5_000,
        unit_price_gp=860,
        occurred_at=NOW - 21600,
        now=NOW - 21600,
        notes="Overnight food flip",
    )
    add_transaction(
        path,
        p4["id"],
        side="sell",
        quantity=5_000,
        unit_price_gp=902,
        occurred_at=NOW - 7200,
        now=NOW - 7200,
    )
