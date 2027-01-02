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
    VALID_ALLOCATION_MODES,
    VALID_CATEGORIES,
    VALID_SOURCES,
    VALID_TX_SIDES,
    VALID_WEALTH_EVENT_TYPES,
    VALID_WEALTH_IMPACTS,
    rebalance_allocation_values,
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
    db.execute(
        "CREATE TABLE IF NOT EXISTS wealth_snapshots ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id), "
        "bank_gp INTEGER NOT NULL CHECK(bank_gp >= 0), "
        "equipped_gp INTEGER NOT NULL DEFAULT 0 CHECK(equipped_gp >= 0), "
        "inventory_gp INTEGER NOT NULL DEFAULT 0 CHECK(inventory_gp >= 0), "
        "ge_assets_gp INTEGER NOT NULL DEFAULT 0 CHECK(ge_assets_gp >= 0), "
        "total_wealth_gp INTEGER NOT NULL CHECK(total_wealth_gp >= 0), "
        "cash_gp INTEGER CHECK(cash_gp IS NULL OR cash_gp >= 0), "
        "tracked_investments_gp INTEGER "
        "CHECK(tracked_investments_gp IS NULL OR tracked_investments_gp >= 0), "
        "tracked_flips_gp INTEGER CHECK(tracked_flips_gp IS NULL OR tracked_flips_gp >= 0), "
        "recorded_at INTEGER NOT NULL, "
        "notes TEXT NOT NULL DEFAULT '', "
        "source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual', 'import', 'runelite')), "
        "external_id TEXT)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_wealth_snapshots_profile_time "
        "ON wealth_snapshots(profile_id, recorded_at, id)"
    )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_wealth_snapshots_external_id "
        "ON wealth_snapshots(profile_id, source, external_id) WHERE external_id IS NOT NULL"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS wealth_events ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "profile_id INTEGER NOT NULL DEFAULT 1 REFERENCES profiles(id), "
        "title TEXT NOT NULL, "
        "event_type TEXT NOT NULL, "
        "occurred_at INTEGER NOT NULL, "
        "item_id INTEGER, "
        "quantity INTEGER CHECK(quantity IS NULL OR quantity > 0), "
        "value_gp INTEGER CHECK(value_gp IS NULL OR value_gp >= 0), "
        "wealth_impact TEXT NOT NULL DEFAULT 'neutral' "
        "CHECK(wealth_impact IN ('gain', 'loss', 'conversion', 'neutral')), "
        "notes TEXT NOT NULL DEFAULT '', "
        "source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual', 'import', 'runelite')), "
        "external_id TEXT)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_wealth_events_profile_time "
        "ON wealth_events(profile_id, occurred_at, id)"
    )
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_wealth_events_external_id "
        "ON wealth_events(profile_id, source, external_id) WHERE external_id IS NOT NULL"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS capital_allocations ("
        "profile_id INTEGER PRIMARY KEY REFERENCES profiles(id), "
        "mode TEXT NOT NULL DEFAULT 'gp' CHECK(mode IN ('gp', 'pct')), "
        "reference_cash_gp INTEGER CHECK(reference_cash_gp IS NULL OR reference_cash_gp >= 0), "
        "cash_reconciled_at INTEGER, "
        "trading_budget_gp INTEGER CHECK(trading_budget_gp IS NULL OR trading_budget_gp >= 0), "
        "investment_budget_gp INTEGER "
        "CHECK(investment_budget_gp IS NULL OR investment_budget_gp >= 0), "
        "flip_budget_gp INTEGER CHECK(flip_budget_gp IS NULL OR flip_budget_gp >= 0), "
        "investment_pct REAL "
        "CHECK(investment_pct IS NULL OR (investment_pct >= 0 AND investment_pct <= 100)), "
        "flip_pct REAL CHECK(flip_pct IS NULL OR (flip_pct >= 0 AND flip_pct <= 100)), "
        "updated_at INTEGER NOT NULL)"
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


def update_transaction(
    path: Path,
    transaction_id: int,
    *,
    now: int,
    side: Any = _UNSET,
    quantity: Any = _UNSET,
    unit_price_gp: Any = _UNSET,
    ge_tax_gp: Any = _UNSET,
    occurred_at: Any = _UNSET,
    notes: Any = _UNSET,
    profile_id: int = 1,
) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "transactions"):
            return None
        tx_row = db.execute(
            "SELECT id, position_id, side, quantity, unit_price_gp, ge_tax_gp, occurred_at, notes "
            "FROM transactions WHERE profile_id = ? AND id = ?",
            (profile_id, transaction_id),
        ).fetchone()
        if tx_row is None:
            return None
        pos_id = int(tx_row[1])
        pos_row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, pos_id),
        ).fetchone()
        if pos_row is None:
            return None
        pos = _hydrate_positions(db, [pos_row])[0]
        item_id = int(pos["item_id"])

        new_side = tx_row[2] if side is _UNSET else side
        new_qty = tx_row[3] if quantity is _UNSET else quantity
        new_price = tx_row[4] if unit_price_gp is _UNSET else unit_price_gp
        new_occurred = tx_row[6] if occurred_at is _UNSET else occurred_at
        new_notes = (
            tx_row[7] if notes is _UNSET else (notes.strip() if isinstance(notes, str) else "")
        )

        if new_side not in VALID_TX_SIDES:
            raise ValueError(f"side must be one of {', '.join(VALID_TX_SIDES)}")
        if not _is_int64(new_qty, min_value=1):
            raise ValueError("quantity must be a positive integer")
        if new_price is not None and not _is_int64(new_price, min_value=0):
            raise ValueError("unit_price_gp must be a non-negative integer or null")
        if not _is_int64(new_occurred, min_value=0):
            raise ValueError("occurred_at must be a non-negative integer")

        if new_side == "buy":
            new_tax = 0
        elif ge_tax_gp is _UNSET:
            if new_price is None:
                raise ValueError("Sell unit_price_gp cannot be null")
            new_tax = ge_tax(new_price, item_id) * new_qty
        else:
            if not _is_int64(ge_tax_gp, min_value=0):
                raise ValueError("ge_tax_gp must be a non-negative integer")
            new_tax = ge_tax_gp

        candidate_txs = []
        for t in pos["transactions"]:
            if int(t["id"]) == transaction_id:
                candidate_txs.append(
                    {
                        **t,
                        "side": new_side,
                        "quantity": new_qty,
                        "unit_price_gp": new_price,
                        "ge_tax_gp": new_tax,
                        "occurred_at": new_occurred,
                        "notes": new_notes,
                    }
                )
            else:
                candidate_txs.append(t)
        replay_position(pos, candidate_txs)

        db.execute(
            "UPDATE transactions SET side = ?, quantity = ?, unit_price_gp = ?, ge_tax_gp = ?, "
            "occurred_at = ?, notes = ? WHERE id = ?",
            (new_side, new_qty, new_price, new_tax, new_occurred, new_notes, transaction_id),
        )
        db.execute("UPDATE positions SET updated_at = ? WHERE id = ?", (now, pos_id))
        updated = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE id = ?",
            (pos_id,),
        ).fetchone()
        assert updated is not None
        return _hydrate_positions(db, [updated])[0]


def delete_transaction(
    path: Path, transaction_id: int, *, now: int, profile_id: int = 1
) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "transactions"):
            return None
        tx_row = db.execute(
            "SELECT position_id FROM transactions WHERE profile_id = ? AND id = ?",
            (profile_id, transaction_id),
        ).fetchone()
        if tx_row is None:
            return None
        pos_id = int(tx_row[0])
        pos_row = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE profile_id = ? AND id = ?",
            (profile_id, pos_id),
        ).fetchone()
        if pos_row is None:
            return None
        pos = _hydrate_positions(db, [pos_row])[0]
        remaining = [t for t in pos["transactions"] if int(t["id"]) != transaction_id]
        if not remaining:
            raise ValueError(
                "Cannot delete the only transaction on a position; delete the position"
            )
        replay_position(pos, remaining)

        db.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
        db.execute("UPDATE positions SET updated_at = ? WHERE id = ?", (now, pos_id))
        updated = db.execute(
            f"SELECT {_POSITION_COLS} FROM positions WHERE id = ?",
            (pos_id,),
        ).fetchone()
        assert updated is not None
        return _hydrate_positions(db, [updated])[0]


def export_backup(path: Path, *, exported_at: int, profile_id: int = 1) -> dict[str, Any]:
    return {
        "schema": 1,
        "exported_at": exported_at,
        "profile": get_profile(path, profile_id=profile_id),
        "tags": list_tags(path, profile_id=profile_id),
        "positions": list_positions(path, profile_id=profile_id),
        "wealth_snapshots": list_wealth_snapshots(path, profile_id=profile_id),
        "wealth_events": list_wealth_events(path, profile_id=profile_id),
        "capital_allocation": get_capital_allocation(path, profile_id=profile_id),
    }


def restore_backup(
    path: Path, payload: dict[str, Any], *, now: int, profile_id: int = 1
) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        raise ValueError("Unsupported backup schema; expected schema = 1")
    positions = payload.get("positions")
    snapshots = payload.get("wealth_snapshots", [])
    events = payload.get("wealth_events", [])
    allocation = payload.get("capital_allocation")
    if (
        not isinstance(positions, list)
        or not isinstance(snapshots, list)
        or not isinstance(events, list)
    ):
        raise ValueError("Invalid backup payload structure")

    # Validate every position replay before touching the database.
    for pos in positions:
        if not isinstance(pos, dict) or not isinstance(pos.get("transactions"), list):
            raise ValueError("Invalid position entry in backup")
        replay_position(
            {
                "id": int(pos.get("id", 0)),
                "item_id": int(pos["item_id"]),
                "category": pos["category"],
                "created_at": int(pos.get("created_at", now)),
                "updated_at": int(pos.get("updated_at", now)),
            },
            [
                {**tx, "id": int(tx.get("id", idx + 1))}
                for idx, tx in enumerate(pos["transactions"])
            ],
        )

    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        db.execute("DELETE FROM positions WHERE profile_id = ?", (profile_id,))
        db.execute("DELETE FROM tags WHERE profile_id = ?", (profile_id,))
        db.execute("DELETE FROM wealth_snapshots WHERE profile_id = ?", (profile_id,))
        db.execute("DELETE FROM wealth_events WHERE profile_id = ?", (profile_id,))
        db.execute("DELETE FROM capital_allocations WHERE profile_id = ?", (profile_id,))

        for pos in positions:
            cur = db.execute(
                "INSERT INTO positions "
                "(profile_id, item_id, category, target_sell_gp, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    profile_id,
                    int(pos["item_id"]),
                    pos["category"],
                    pos.get("target_sell_gp"),
                    str(pos.get("notes", "")),
                    int(pos.get("created_at", now)),
                    int(pos.get("updated_at", now)),
                ),
            )
            new_pid = int(cur.lastrowid or 0)
            for tx in pos["transactions"]:
                db.execute(
                    "INSERT INTO transactions "
                    "(profile_id, position_id, side, quantity, unit_price_gp, ge_tax_gp, "
                    "occurred_at, notes, source, external_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        profile_id,
                        new_pid,
                        tx["side"],
                        int(tx["quantity"]),
                        tx.get("unit_price_gp"),
                        int(tx.get("ge_tax_gp") or 0),
                        int(tx["occurred_at"]),
                        str(tx.get("notes", "")),
                        tx.get("source", "manual"),
                        tx.get("external_id"),
                    ),
                )
            tag_names = [t["name"] if isinstance(t, dict) else str(t) for t in pos.get("tags", [])]
            if tag_names:
                _sync_position_tags(db, new_pid, tag_names, profile_id=profile_id)

        for s in snapshots:
            bank_gp = int(s["bank_gp"])
            eq_gp = int(s.get("equipped_gp", 0))
            inv_gp = int(s.get("inventory_gp", 0))
            ge_gp = int(s.get("ge_assets_gp", 0))
            if min(bank_gp, eq_gp, inv_gp, ge_gp) < 0:
                raise ValueError("Snapshot wealth components must be non-negative")
            total_gp = bank_gp + eq_gp + inv_gp + ge_gp
            cash_gp = s.get("cash_gp")
            if cash_gp is not None and (int(cash_gp) < 0 or int(cash_gp) > total_gp):
                raise ValueError("Snapshot cash_gp must be within 0..total_wealth_gp")
            db.execute(
                "INSERT INTO wealth_snapshots "
                "(profile_id, bank_gp, equipped_gp, inventory_gp, ge_assets_gp, total_wealth_gp, "
                "cash_gp, tracked_investments_gp, tracked_flips_gp, recorded_at, notes, source, "
                "external_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    profile_id,
                    bank_gp,
                    eq_gp,
                    inv_gp,
                    ge_gp,
                    total_gp,
                    s.get("cash_gp"),
                    s.get("tracked_investments_gp"),
                    s.get("tracked_flips_gp"),
                    int(s["recorded_at"]),
                    str(s.get("notes", "")),
                    s.get("source", "manual"),
                    s.get("external_id"),
                ),
            )

        for ev in events:
            db.execute(
                "INSERT INTO wealth_events "
                "(profile_id, title, event_type, occurred_at, item_id, quantity, value_gp, "
                "wealth_impact, notes, source, external_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    profile_id,
                    str(ev["title"]),
                    str(ev["event_type"]),
                    int(ev["occurred_at"]),
                    ev.get("item_id"),
                    ev.get("quantity"),
                    ev.get("value_gp"),
                    str(ev.get("wealth_impact", "neutral")),
                    str(ev.get("notes", "")),
                    ev.get("source", "manual"),
                    ev.get("external_id"),
                ),
            )

        if isinstance(allocation, dict):
            db.execute(
                "INSERT INTO capital_allocations "
                "(profile_id, mode, reference_cash_gp, cash_reconciled_at, trading_budget_gp, "
                "investment_budget_gp, flip_budget_gp, investment_pct, flip_pct, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    profile_id,
                    allocation.get("mode", "gp"),
                    allocation.get("reference_cash_gp"),
                    allocation.get("cash_reconciled_at"),
                    allocation.get("trading_budget_gp"),
                    allocation.get("investment_budget_gp"),
                    allocation.get("flip_budget_gp"),
                    allocation.get("investment_pct"),
                    allocation.get("flip_pct"),
                    now,
                ),
            )

    return {
        "restored": True,
        "positions": len(positions),
        "wealth_snapshots": len(snapshots),
        "wealth_events": len(events),
    }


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


def _snapshot_row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "profile_id": row[1],
        "bank_gp": row[2],
        "equipped_gp": row[3],
        "inventory_gp": row[4],
        "ge_assets_gp": row[5],
        "total_wealth_gp": row[6],
        "cash_gp": row[7],
        "tracked_investments_gp": row[8],
        "tracked_flips_gp": row[9],
        "recorded_at": row[10],
        "notes": row[11],
        "source": row[12],
        "external_id": row[13],
    }


def list_wealth_snapshots(path: Path, *, profile_id: int = 1) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "wealth_snapshots"):
            return []
        rows = db.execute(
            "SELECT id, profile_id, bank_gp, equipped_gp, inventory_gp, ge_assets_gp, "
            "total_wealth_gp, cash_gp, tracked_investments_gp, tracked_flips_gp, "
            "recorded_at, notes, source, external_id "
            "FROM wealth_snapshots WHERE profile_id = ? ORDER BY recorded_at ASC, id ASC",
            (profile_id,),
        ).fetchall()
    return [_snapshot_row_to_dict(r) for r in rows]


def create_wealth_snapshot(
    path: Path,
    *,
    bank_gp: int,
    recorded_at: int,
    now: int,
    equipped_gp: int = 0,
    inventory_gp: int = 0,
    ge_assets_gp: int = 0,
    cash_gp: int | None = None,
    tracked_investments_gp: int | None = None,
    tracked_flips_gp: int | None = None,
    notes: str = "",
    source: str = "manual",
    external_id: str | None = None,
    profile_id: int = 1,
) -> dict[str, Any]:
    for label, val in (
        ("bank_gp", bank_gp),
        ("equipped_gp", equipped_gp),
        ("inventory_gp", inventory_gp),
        ("ge_assets_gp", ge_assets_gp),
    ):
        if not _is_int64(val, min_value=0):
            raise ValueError(f"{label} must be a non-negative integer")
    total_wealth_gp = bank_gp + equipped_gp + inventory_gp + ge_assets_gp
    if not _is_int64(total_wealth_gp, min_value=0):
        raise ValueError("total_wealth_gp exceeds integer range")
    if cash_gp is not None and not _is_int64(cash_gp, min_value=0):
        raise ValueError("cash_gp must be a non-negative integer or null")
    if cash_gp is not None and cash_gp > total_wealth_gp:
        raise ValueError("cash_gp is included in total wealth and cannot exceed total_wealth_gp")
    if tracked_investments_gp is not None and not _is_int64(tracked_investments_gp, min_value=0):
        raise ValueError("tracked_investments_gp must be non-negative")
    if tracked_flips_gp is not None and not _is_int64(tracked_flips_gp, min_value=0):
        raise ValueError("tracked_flips_gp must be non-negative")
    if not _is_int64(recorded_at, min_value=0):
        raise ValueError("recorded_at must be a non-negative integer")
    if source not in VALID_SOURCES:
        raise ValueError(f"source must be one of {', '.join(VALID_SOURCES)}")
    clean_notes = notes.strip() if isinstance(notes, str) else ""

    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        cur = db.execute(
            "INSERT INTO wealth_snapshots "
            "(profile_id, bank_gp, equipped_gp, inventory_gp, ge_assets_gp, total_wealth_gp, "
            "cash_gp, tracked_investments_gp, tracked_flips_gp, recorded_at, notes, source, "
            "external_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                profile_id,
                bank_gp,
                equipped_gp,
                inventory_gp,
                ge_assets_gp,
                total_wealth_gp,
                cash_gp,
                tracked_investments_gp,
                tracked_flips_gp,
                recorded_at,
                clean_notes,
                source,
                external_id,
            ),
        )
        snap_id = int(cur.lastrowid or 0)
        # Reconcile cash baseline automatically when snapshot includes cash_gp.
        if cash_gp is not None:
            existing = db.execute(
                "SELECT cash_reconciled_at FROM capital_allocations WHERE profile_id = ?",
                (profile_id,),
            ).fetchone()
            if existing is None:
                db.execute(
                    "INSERT INTO capital_allocations "
                    "(profile_id, mode, reference_cash_gp, cash_reconciled_at, updated_at) "
                    "VALUES (?, 'gp', ?, ?, ?)",
                    (profile_id, cash_gp, recorded_at, now),
                )
            elif existing[0] is None or recorded_at >= int(existing[0]):
                db.execute(
                    "UPDATE capital_allocations "
                    "SET reference_cash_gp = ?, cash_reconciled_at = ?, updated_at = ? "
                    "WHERE profile_id = ?",
                    (cash_gp, recorded_at, now, profile_id),
                )
        row = db.execute(
            "SELECT id, profile_id, bank_gp, equipped_gp, inventory_gp, ge_assets_gp, "
            "total_wealth_gp, cash_gp, tracked_investments_gp, tracked_flips_gp, "
            "recorded_at, notes, source, external_id FROM wealth_snapshots WHERE id = ?",
            (snap_id,),
        ).fetchone()
        assert row is not None
        return _snapshot_row_to_dict(row)


def delete_wealth_snapshot(path: Path, snapshot_id: int, *, profile_id: int = 1) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "wealth_snapshots"):
            return False
        cur = db.execute(
            "DELETE FROM wealth_snapshots WHERE profile_id = ? AND id = ?",
            (profile_id, snapshot_id),
        )
        return cur.rowcount > 0


def _wealth_event_row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": row[0],
        "profile_id": row[1],
        "title": row[2],
        "event_type": row[3],
        "occurred_at": row[4],
        "item_id": row[5],
        "quantity": row[6],
        "value_gp": row[7],
        "wealth_impact": row[8],
        "notes": row[9],
        "source": row[10],
        "external_id": row[11],
    }


def list_wealth_events(path: Path, *, profile_id: int = 1) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "wealth_events"):
            return []
        rows = db.execute(
            "SELECT id, profile_id, title, event_type, occurred_at, item_id, quantity, "
            "value_gp, wealth_impact, notes, source, external_id "
            "FROM wealth_events WHERE profile_id = ? ORDER BY occurred_at DESC, id DESC",
            (profile_id,),
        ).fetchall()
    return [_wealth_event_row_to_dict(r) for r in rows]


def create_wealth_event(
    path: Path,
    *,
    title: str,
    event_type: str,
    occurred_at: int,
    now: int,
    item_id: int | None = None,
    quantity: int | None = None,
    value_gp: int | None = None,
    wealth_impact: str = "neutral",
    notes: str = "",
    source: str = "manual",
    external_id: str | None = None,
    profile_id: int = 1,
) -> dict[str, Any]:
    clean_title = title.strip() if isinstance(title, str) else ""
    if not clean_title or len(clean_title) > 160:
        raise ValueError("title must be 1..160 characters")
    if event_type not in VALID_WEALTH_EVENT_TYPES:
        raise ValueError(f"event_type must be one of {', '.join(VALID_WEALTH_EVENT_TYPES)}")
    if wealth_impact not in VALID_WEALTH_IMPACTS:
        raise ValueError(f"wealth_impact must be one of {', '.join(VALID_WEALTH_IMPACTS)}")
    if not _is_int64(occurred_at, min_value=0):
        raise ValueError("occurred_at must be a non-negative integer")
    if item_id is not None and not _is_int64(item_id, min_value=1):
        raise ValueError("item_id must be a positive integer or null")
    if quantity is not None and not _is_int64(quantity, min_value=1):
        raise ValueError("quantity must be a positive integer or null")
    if value_gp is not None and not _is_int64(value_gp, min_value=0):
        raise ValueError("value_gp must be a non-negative integer or null")
    if source not in VALID_SOURCES:
        raise ValueError(f"source must be one of {', '.join(VALID_SOURCES)}")
    clean_notes = notes.strip() if isinstance(notes, str) else ""

    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        cur = db.execute(
            "INSERT INTO wealth_events "
            "(profile_id, title, event_type, occurred_at, item_id, quantity, value_gp, "
            "wealth_impact, notes, source, external_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                profile_id,
                clean_title,
                event_type,
                occurred_at,
                item_id,
                quantity,
                value_gp,
                wealth_impact,
                clean_notes,
                source,
                external_id,
            ),
        )
        ev_id = int(cur.lastrowid or 0)
        row = db.execute(
            "SELECT id, profile_id, title, event_type, occurred_at, item_id, quantity, "
            "value_gp, wealth_impact, notes, source, external_id "
            "FROM wealth_events WHERE id = ?",
            (ev_id,),
        ).fetchone()
        assert row is not None
        return _wealth_event_row_to_dict(row)


def delete_wealth_event(path: Path, event_id: int, *, profile_id: int = 1) -> bool:
    if not path.exists():
        return False
    with closing(connect_db(path, writable=True)) as db, db:
        if not _table_exists(db, "wealth_events"):
            return False
        cur = db.execute(
            "DELETE FROM wealth_events WHERE profile_id = ? AND id = ?",
            (profile_id, event_id),
        )
        return cur.rowcount > 0


def _alloc_row_to_dict(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "profile_id": row[0],
        "mode": row[1],
        "reference_cash_gp": row[2],
        "cash_reconciled_at": row[3],
        "trading_budget_gp": row[4],
        "investment_budget_gp": row[5],
        "flip_budget_gp": row[6],
        "investment_pct": row[7],
        "flip_pct": row[8],
        "updated_at": row[9],
    }


def get_capital_allocation(path: Path, *, profile_id: int = 1) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with closing(connect_db(path)) as db:
        if not _table_exists(db, "capital_allocations"):
            return None
        row = db.execute(
            "SELECT profile_id, mode, reference_cash_gp, cash_reconciled_at, "
            "trading_budget_gp, investment_budget_gp, flip_budget_gp, "
            "investment_pct, flip_pct, updated_at "
            "FROM capital_allocations WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
    return _alloc_row_to_dict(row) if row is not None else None


def upsert_capital_allocation(
    path: Path,
    *,
    now: int,
    mode: str = "gp",
    reference_cash_gp: int | None = None,
    cash_reconciled_at: int | None = None,
    trading_budget_gp: int | None = None,
    investment_budget_gp: int | None = None,
    flip_budget_gp: int | None = None,
    investment_pct: float | None = None,
    flip_pct: float | None = None,
    profile_id: int = 1,
) -> dict[str, Any]:
    if mode not in VALID_ALLOCATION_MODES:
        raise ValueError(f"mode must be one of {', '.join(VALID_ALLOCATION_MODES)}")
    for label, val in (
        ("reference_cash_gp", reference_cash_gp),
        ("trading_budget_gp", trading_budget_gp),
        ("investment_budget_gp", investment_budget_gp),
        ("flip_budget_gp", flip_budget_gp),
    ):
        if val is not None and not _is_int64(val, min_value=0):
            raise ValueError(f"{label} must be a non-negative integer or null")
    for label, pct in (("investment_pct", investment_pct), ("flip_pct", flip_pct)):
        if pct is not None and (pct < 0 or pct > 100):
            raise ValueError(f"{label} must be between 0 and 100")
    if investment_pct is not None and flip_pct is not None and investment_pct + flip_pct > 100:
        raise ValueError("investment_pct + flip_pct cannot exceed 100%")

    if mode == "pct" and reference_cash_gp is not None:
        if investment_pct is not None or flip_pct is not None:
            trading_budget_gp, investment_budget_gp, flip_budget_gp = rebalance_allocation_values(
                reference_cash_gp, investment_pct, flip_pct
            )
    elif trading_budget_gp is None and (
        investment_budget_gp is not None or flip_budget_gp is not None
    ):
        trading_budget_gp = (investment_budget_gp or 0) + (flip_budget_gp or 0)

    reconciled_ts: int | None = cash_reconciled_at if cash_reconciled_at is not None else now
    if reference_cash_gp is None:
        reconciled_ts = None

    with closing(connect_db(path, writable=True)) as db, db:
        ensure_schema(db, now=now)
        db.execute(
            "INSERT INTO capital_allocations "
            "(profile_id, mode, reference_cash_gp, cash_reconciled_at, trading_budget_gp, "
            "investment_budget_gp, flip_budget_gp, investment_pct, flip_pct, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(profile_id) DO UPDATE SET "
            "mode = excluded.mode, "
            "reference_cash_gp = excluded.reference_cash_gp, "
            "cash_reconciled_at = excluded.cash_reconciled_at, "
            "trading_budget_gp = excluded.trading_budget_gp, "
            "investment_budget_gp = excluded.investment_budget_gp, "
            "flip_budget_gp = excluded.flip_budget_gp, "
            "investment_pct = excluded.investment_pct, "
            "flip_pct = excluded.flip_pct, "
            "updated_at = excluded.updated_at",
            (
                profile_id,
                mode,
                reference_cash_gp,
                reconciled_ts,
                trading_budget_gp,
                investment_budget_gp,
                flip_budget_gp,
                investment_pct,
                flip_pct,
                now,
            ),
        )
        row = db.execute(
            "SELECT profile_id, mode, reference_cash_gp, cash_reconciled_at, "
            "trading_budget_gp, investment_budget_gp, flip_budget_gp, "
            "investment_pct, flip_pct, updated_at "
            "FROM capital_allocations WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
        assert row is not None
        return _alloc_row_to_dict(row)


def rebalance_capital_allocation(path: Path, *, now: int, profile_id: int = 1) -> dict[str, Any]:
    current = get_capital_allocation(path, profile_id=profile_id)
    if current is None or current["reference_cash_gp"] is None:
        raise ValueError("Set a reference cash balance before rebalancing")
    inv_pct = current["investment_pct"]
    flip_pct = current["flip_pct"]
    if inv_pct is None and flip_pct is None:
        raise ValueError("Set percentage allocations before rebalancing")
    trading_gp, inv_gp, flip_gp = rebalance_allocation_values(
        int(current["reference_cash_gp"]), inv_pct, flip_pct
    )
    return upsert_capital_allocation(
        path,
        now=now,
        mode=current["mode"],
        reference_cash_gp=current["reference_cash_gp"],
        cash_reconciled_at=current["cash_reconciled_at"],
        trading_budget_gp=trading_gp,
        investment_budget_gp=inv_gp,
        flip_budget_gp=flip_gp,
        investment_pct=inv_pct,
        flip_pct=flip_pct,
        profile_id=profile_id,
    )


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
    # Historical wealth snapshots (30d -> now).
    create_wealth_snapshot(
        path,
        bank_gp=320_000_000,
        equipped_gp=110_000_000,
        inventory_gp=5_000_000,
        ge_assets_gp=15_000_000,
        cash_gp=140_000_000,
        tracked_investments_gp=28_000_000,
        tracked_flips_gp=4_000_000,
        recorded_at=NOW - 28 * 86400,
        now=NOW - 28 * 86400,
        notes="Monthly baseline",
    )
    create_wealth_snapshot(
        path,
        bank_gp=345_000_000,
        equipped_gp=115_000_000,
        inventory_gp=6_000_000,
        ge_assets_gp=18_000_000,
        cash_gp=155_000_000,
        tracked_investments_gp=30_500_000,
        tracked_flips_gp=5_000_000,
        recorded_at=NOW - 14 * 86400,
        now=NOW - 14 * 86400,
        notes="Mid-month check-in",
    )
    create_wealth_snapshot(
        path,
        bank_gp=368_000_000,
        equipped_gp=120_000_000,
        inventory_gp=4_000_000,
        ge_assets_gp=20_000_000,
        cash_gp=165_000_000,
        tracked_investments_gp=32_000_000,
        tracked_flips_gp=3_500_000,
        recorded_at=NOW - 6 * 86400,
        now=NOW - 6 * 86400,
        notes="After weekend bossing",
    )
    create_wealth_snapshot(
        path,
        bank_gp=380_000_000,
        equipped_gp=122_000_000,
        inventory_gp=5_000_000,
        ge_assets_gp=18_000_000,
        cash_gp=175_000_000,
        tracked_investments_gp=33_100_000,
        tracked_flips_gp=2_100_000,
        recorded_at=NOW - 3600,
        now=NOW - 3600,
        notes="Current RuneLite check",
    )
    # Wealth events (rare drop gain, gear purchase conversion, milestone).
    create_wealth_event(
        path,
        title="Dexterous prayer scroll split",
        event_type="rare_drop",
        occurred_at=NOW - 8 * 86400,
        now=NOW - 8 * 86400,
        value_gp=18_500_000,
        wealth_impact="gain",
        notes="Chambers of Xeric trio",
    )
    create_wealth_event(
        path,
        title="Upgraded melee boots & ring",
        event_type="gear_acquisition",
        occurred_at=NOW - 5 * 86400,
        now=NOW - 5 * 86400,
        value_gp=12_000_000,
        wealth_impact="conversion",
        notes="Converted cash into permanent gear",
    )
    create_wealth_event(
        path,
        title="Crossed 500M total wealth",
        event_type="milestone",
        occurred_at=NOW - 3 * 86400,
        now=NOW - 3 * 86400,
        value_gp=500_000_000,
        wealth_impact="neutral",
    )
    # Default GP/% capital allocation (reconciled to latest 175M cash stack).
    upsert_capital_allocation(
        path,
        now=NOW - 3600,
        mode="gp",
        reference_cash_gp=175_000_000,
        cash_reconciled_at=NOW - 3600,
        trading_budget_gp=60_000_000,
        investment_budget_gp=45_000_000,
        flip_budget_gp=15_000_000,
        investment_pct=25.71,
        flip_pct=8.57,
    )
