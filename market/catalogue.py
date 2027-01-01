import math
from typing import Any
from urllib.parse import urlsplit, urlunsplit

# Fixed UTC simulation clock so examples stay reproducible across restarts.
NOW = 1800000000
COLLECTED = NOW - 30
STALE_AFTER = 900
TAX_RATE_NUM = 2
TAX_RATE_DEN = 100
TAX_CAP = 5_000_000
# Verified 2026-12-29: 2% GE tax (since 2025-05-28), 5M cap at 250M GP.
# Old School bond (13190) is explicitly tax-exempt; low-value (<50 GP) items floor to 0.
TAX_EXEMPT_IDS = frozenset({13190})
INTERVAL_SECONDS = {"5m": 300, "1h": 3600, "6h": 21600, "24h": 86400}
VALID_EVENT_STAGES = ("proposal", "poll", "release", "update")
OFFICIAL_EVENT_HOSTS = frozenset(
    {
        "oldschool.runescape.com",
        "secure.runescape.com",
        "oldschool.runescape.wiki",
    }
)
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
# Simulated 24h averages and volumes: avg high, high vol, avg low, low vol.
DAILY_24H: dict[int, tuple[int | None, int | None, int | None, int | None]] = {
    4151: (1510000, 420, 1470000, 380),
    11840: (165000, 850, 159000, 710),
    560: (185, 1250000, 180, 1100000),
    385: (900, 50000, 870, 45000),
    11802: (11200000, 35, 11150000, 28),
    1515: (264, 0, 258, 0),
    12926: (3150000, 110, None, None),
}
# Simulated 4-hour Grand Exchange buy limits.
BUY_LIMITS: dict[int, int] = {
    4151: 70,
    11840: 70,
    560: 25000,
    385: 13000,
    11802: 8,
    1515: 12000,
    554: 50000,
    12926: 8,
}
# Simulated offline Game Updates for --offline demonstration and testing.
OFFLINE_GAME_UPDATES: dict[int, list[dict[str, Any]]] = {
    12926: [
        {
            "title": "Equipment Rebalancing: Ranged Meta",
            "source_url": "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalancing",
            "stage": "update",
            "published_at": NOW - 7200,
            "summary": "Ranged attack and strength bonuses adjusted for the toxic blowpipe.",
            "source_label": "Simulated",
        },
        {
            "title": "Game Jam: Charges QoL",
            "source_url": "https://oldschool.runescape.wiki/w/Update:Game_Jam:_Charges_QoL",
            "stage": "update",
            "published_at": NOW - 21600,
            "summary": "Added a bank item option for managing Zulrah scale charges.",
            "source_label": "Simulated",
        },
    ],
    11840: [
        {
            "title": "Equipment Rebalance Tier Changes",
            "source_url": "https://oldschool.runescape.wiki/w/Update:Equipment_Rebalance_Tier_Changes",
            "stage": "update",
            "published_at": NOW - 14400,
            "summary": "Reviewed mid-tier melee boot progression and defence requirements.",
            "source_label": "Simulated",
        },
    ],
    4151: [
        {
            "title": "Combat Rebalance",
            "source_url": "https://oldschool.runescape.wiki/w/Update:Combat_Rebalance",
            "stage": "update",
            "published_at": NOW - 10800,
            "summary": "General melee weapon accuracy and special attack review.",
            "source_label": "Simulated",
        },
    ],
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


def daily_metrics(
    high: dict[str, Any],
    low: dict[str, Any],
    avg_high: int | None,
    high_vol: int | None,
    avg_low: int | None,
    low_vol: int | None,
) -> dict[str, Any]:
    volume = None if high_vol is None and low_vol is None else (high_vol or 0) + (low_vol or 0)
    high_ok = (
        high["status"] == "Recent"
        and high["gp"] is not None
        and high["gp"] > 0
        and avg_high is not None
        and avg_high > 0
    )
    low_ok = (
        low["status"] == "Recent"
        and low["gp"] is not None
        and low["gp"] > 0
        and avg_low is not None
        and avg_low > 0
    )
    change_pct: float | None = None
    basis: str | None = None
    if high_ok and low_ok:
        assert avg_high is not None and avg_low is not None
        latest_mid = (high["gp"] + low["gp"]) / 2
        avg_mid = (avg_high + avg_low) / 2
        change_pct = round(((latest_mid - avg_mid) / avg_mid) * 100, 2)
        basis = "mid"
    elif high_ok:
        assert avg_high is not None
        change_pct = round(((high["gp"] - avg_high) / avg_high) * 100, 2)
        basis = "high"
    elif low_ok:
        assert avg_low is not None
        change_pct = round(((low["gp"] - avg_low) / avg_low) * 100, 2)
        basis = "low"
    return dict(
        volume=volume,
        high_volume=high_vol,
        low_volume=low_vol,
        avg_high=avg_high,
        avg_low=avg_low,
        change_pct=change_pct,
        basis=basis,
    )


def evaluate_alert(alert: dict[str, Any], item: dict[str, Any] | None) -> dict[str, Any]:
    item_name = item["name"] if item is not None else None
    side_quote = item.get(alert["side"]) if item is not None else None
    if side_quote is None:
        return dict(
            **alert,
            item_name=item_name,
            current_gp=None,
            triggered=False,
            status="Paused",
            reason="Unavailable",
        )
    current_gp = side_quote.get("gp")
    quote_status = side_quote.get("status")
    if quote_status != "Recent" or current_gp is None:
        return dict(
            **alert,
            item_name=item_name,
            current_gp=current_gp,
            triggered=False,
            status="Paused",
            reason=quote_status or "Unavailable",
        )
    threshold_gp = alert["threshold_gp"]
    triggered = (
        current_gp >= threshold_gp if alert["direction"] == "above" else current_gp <= threshold_gp
    )
    return dict(
        **alert,
        item_name=item_name,
        current_gp=current_gp,
        triggered=triggered,
        status="Triggered" if triggered else "Watching",
        reason=None,
    )


def validate_event_url(raw_url: str) -> str:
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ValueError("Event URL must be a non-empty string")
    parts = urlsplit(raw_url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme.lower() != "https" or host not in OFFICIAL_EVENT_HOSTS:
        raise ValueError("Event URL must use https on an official OSRS host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Event URL must not contain credentials")
    if parts.port is not None and parts.port != 443:
        raise ValueError("Event URL must use standard HTTPS port")
    return urlunsplit(("https", host, parts.path or "/", parts.query, ""))


def ge_tax(sell_gp: int, item_id: int | None = None) -> int:
    if sell_gp <= 0 or (item_id is not None and item_id in TAX_EXEMPT_IDS):
        return 0
    return min((sell_gp * TAX_RATE_NUM) // TAX_RATE_DEN, TAX_CAP)


def margin_metrics(
    high_gp: int | None,
    low_gp: int | None,
    buy_limit: int | None,
    item_id: int | None = None,
) -> dict[str, Any]:
    tax_exempt = item_id is not None and item_id in TAX_EXEMPT_IDS
    tax = ge_tax(high_gp, item_id) if high_gp is not None else None
    tax_capped = tax is not None and not tax_exempt and tax >= TAX_CAP
    if high_gp is None or low_gp is None or low_gp <= 0 or tax is None:
        return dict(
            tax=tax,
            tax_exempt=tax_exempt,
            tax_capped=tax_capped,
            margin=None,
            roi_pct=None,
            max_profit=None,
        )
    margin = high_gp - low_gp - tax
    roi_pct = round((margin * 100) / low_gp, 2)
    max_profit = margin * buy_limit if buy_limit is not None else None
    return dict(
        tax=tax,
        tax_exempt=tax_exempt,
        tax_capped=tax_capped,
        margin=margin,
        roi_pct=roi_pct,
        max_profit=max_profit,
    )


def catalogue() -> dict[str, Any]:
    items = []
    for key, (name, high, ht, low, lt) in ITEMS.items():
        high_q = quote(high, ht, NOW, STALE_AFTER)
        low_q = quote(low, lt, NOW, STALE_AFTER)
        avg_h, vol_h, avg_l, vol_l = DAILY_24H.get(key, (None, None, None, None))
        buy_limit = BUY_LIMITS.get(key)
        items.append(
            dict(
                id=key,
                name=name,
                buy_limit=buy_limit,
                high=high_q,
                low=low_q,
                daily=daily_metrics(high_q, low_q, avg_h, vol_h, avg_l, vol_l),
                metrics=margin_metrics(high, low, buy_limit, key),
            )
        )
    return dict(
        source="Simulated",
        collected=COLLECTED,
        daily_collected=COLLECTED,
        now=NOW,
        threshold=STALE_AFTER,
        items=items,
    )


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
