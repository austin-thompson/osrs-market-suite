import sqlite3
from contextlib import closing
from pathlib import Path

# Fixed UTC simulation clock so examples stay reproducible across restarts.
NOW = 1800000000
COLLECTED = NOW - 30
STALE_AFTER = 900
# Name, high GP, high trade time, low GP, low trade time.
ITEMS = {
    4151: ("Abyssal whip", 1538400, NOW - 120, 1495200, NOW - 360),
    11840: ("Dragon boots", 162300, NOW - 180, 157430, NOW - 4200),
    560: ("Death rune", 179, NOW - 45, 174, NOW - 60),
    385: ("Shark", 904, None, 887, NOW - 240),
    11802: ("Armadyl godsword", 11230800, NOW - 7200, 11090000, NOW - 300),
    1515: ("Yew logs", 264, NOW - 150, 258, NOW - 90),
    554: ("Fire rune", 5, NOW - 40, 4, NOW - 60),
    12926: ("Toxic blowpipe", 3200000, NOW - 600, None, None),
}


def quote(price, traded, now, threshold):
    age = None
    if price is None:
        status = "Unavailable"
    elif traded is None or traded > now:
        status = "Age unknown"
    else:
        age = now - traded
        status = "Stale" if age > threshold else "Recent"
    return dict(gp=price, traded=traded, seconds=age, status=status)


def catalogue():
    return dict(
        source="Simulated",
        collected=COLLECTED,
        now=NOW,
        threshold=STALE_AFTER,
        items=[
            dict(
                id=key,
                name=name,
                high=quote(high, ht, NOW, STALE_AFTER),
                low=quote(low, lt, NOW, STALE_AFTER),
            )
            for key, (name, high, ht, low, lt) in ITEMS.items()
        ],
    )


def pins(path: Path, item_id=None, pinned=False):
    if item_id is None and not path.exists():
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS pins (item_id INTEGER PRIMARY KEY)")
        if item_id is not None:
            sql = (
                "INSERT OR IGNORE INTO pins VALUES (?)"
                if pinned
                else ("DELETE FROM pins WHERE item_id = ?")
            )
            db.execute(sql, (item_id,))
        return [row[0] for row in db.execute("SELECT item_id FROM pins ORDER BY item_id")]
