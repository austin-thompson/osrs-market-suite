import math
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

# Fixed UTC simulation clock so examples stay reproducible across restarts.
NOW = 1800000000
COLLECTED = NOW - 30
STALE_AFTER = 900
INTERVAL_SECONDS = {"5m": 300, "1h": 3600, "6h": 21600, "24h": 86400}
# Name, high GP, high trade time, low GP, low trade time.
ITEMS: dict[int, tuple[str, int | None, int | None, int | None, int | None]] = {
    4151: ("Abyssal whip", 1538400, NOW - 120, 1495200, NOW - 360),
    11840: ("Dragon boots", 162300, NOW - 180, 157430, NOW - 4200),
    560: ("Death rune", 179, NOW - 45, 174, NOW - 60),
    385: ("Shark", 904, None, 887, NOW - 240),
    11802: ("Armadyl godsword", 11230800, NOW - 7200, 11090000, NOW - 300),
    1515: ("Yew logs", 264, NOW - 150, 258, NOW - 90),
    554: ("Fire rune", 5, NOW - 40, 4, NOW - 60),
    12926: ("Toxic blowpipe", 3200000, NOW - 600, None, None),
}


def quote(price: int | None, traded: int | None, now: int, threshold: int) -> dict[str, Any]:
    age = None
    if price is None:
        status = "Unavailable"
    elif traded is None or traded > now:
        status = "Age unknown"
    else:
        age = now - traded
        status = "Stale" if age > threshold else "Recent"
    return dict(gp=price, traded=traded, seconds=age, status=status)


def catalogue() -> dict[str, Any]:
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


def pins(path: Path, item_id: int | None = None, pinned: bool = False) -> list[int]:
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


def simulated_history(
    item_id: int, interval: str = "1h", start: int | None = None, end: int | None = None
) -> dict[str, Any]:
    if item_id not in ITEMS or interval not in INTERVAL_SECONDS:
        raise ValueError("Unknown item or interval")
    _, high, _, low, _ = ITEMS[item_id]
    step = INTERVAL_SECONDS[interval]
    anchor = NOW - (NOW % step)
    count = 36
    buckets: list[dict[str, Any]] = []
    for offset in range(count - 1, -1, -1):
        ts = anchor - offset * step
        if start is not None and ts < start:
            continue
        if end is not None and ts > end:
            continue
        wave = 1.0 + math.sin((item_id + offset) * 0.45) * 0.015
        avg_high = max(1, round(high * wave)) if high is not None else None
        avg_low = max(1, round(low * (wave - 0.004))) if low is not None else None
        base_vol = 20 + (item_id % 90)
        high_vol = max(0, round(base_vol * (1.0 + abs(math.sin(offset * 0.8 + item_id)))))
        low_vol = (
            max(0, round(base_vol * 0.8 * (1.0 + abs(math.cos(offset * 0.7)))))
            if low is not None
            else None
        )
        buckets.append(
            dict(
                timestamp=ts,
                avg_high=avg_high,
                avg_low=avg_low,
                high_volume=high_vol,
                low_volume=low_vol,
            )
        )
    high_vols = [b["high_volume"] for b in buckets if b["high_volume"] is not None]
    low_vols = [b["low_volume"] for b in buckets if b["low_volume"] is not None]
    return dict(
        source="Simulated",
        mode="offline",
        item_id=item_id,
        interval=interval,
        start=start,
        end=end,
        collected=COLLECTED,
        error=None,
        total_high_volume=sum(high_vols) if high_vols else None,
        total_low_volume=sum(low_vols) if low_vols else None,
        buckets=buckets,
    )
