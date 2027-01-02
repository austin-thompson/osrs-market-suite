"""Pure Portfolio calculations, validation and position replay.

No SQLite, FastAPI or HTTP imports (enforced by test_boundaries.py).
"""

from typing import Any

from catalogue import TAX_CAP, TAX_EXEMPT_IDS, TAX_RATE_DEN, TAX_RATE_NUM, ge_tax

VALID_CATEGORIES = ("investment", "flip")
VALID_TX_SIDES = ("buy", "sell")
VALID_SOURCES = ("manual", "import", "runelite")
VALID_WEALTH_EVENT_TYPES = (
    "rare_drop",
    "pvm",
    "skilling",
    "gear_acquisition",
    "gear_upgrade",
    "major_expense",
    "bond",
    "loss",
    "milestone",
    "other",
)
VALID_WEALTH_IMPACTS = ("gain", "loss", "conversion", "neutral")
VALID_ALLOCATION_MODES = ("gp", "pct")
DEFAULT_PROFILE_NAME = "Default"
MAX_TAG_LENGTH = 32


def validate_tag_name(raw: str) -> str:
    if not isinstance(raw, str):
        raise ValueError("Tag name must be a string")
    cleaned = " ".join(raw.strip().split())
    if not cleaned:
        raise ValueError("Tag name must not be empty")
    if len(cleaned) > MAX_TAG_LENGTH:
        raise ValueError(f"Tag name must be at most {MAX_TAG_LENGTH} characters")
    return cleaned


def breakeven_sell_price(avg_cost_gp: int, item_id: int | None = None) -> int:
    """Return the minimum integer sell price whose post-tax proceeds >= avg_cost_gp."""
    if avg_cost_gp <= 0:
        return 0
    if item_id is not None and item_id in TAX_EXEMPT_IDS:
        return avg_cost_gp
    # Above the 250M tax cap threshold, tax is a flat 5M GP.
    cap_threshold = (TAX_CAP * TAX_RATE_DEN) // TAX_RATE_NUM
    if avg_cost_gp >= cap_threshold - TAX_CAP:
        guess = avg_cost_gp + TAX_CAP
    else:
        net_num = TAX_RATE_DEN - TAX_RATE_NUM
        guess = max(avg_cost_gp, (avg_cost_gp * TAX_RATE_DEN) // net_num)
    while guess - ge_tax(guess, item_id) < avg_cost_gp:
        guess += 1
    while guess > avg_cost_gp and (guess - 1) - ge_tax(guess - 1, item_id) >= avg_cost_gp:
        guess -= 1
    return guess


def _valuation_side(
    open_qty: int,
    open_cost_gp: int,
    cost_basis_known: bool,
    item_id: int,
    quote: dict[str, Any] | None,
) -> dict[str, Any]:
    if quote is None:
        return {
            "quote_gp": None,
            "quote_status": "Unavailable",
            "gross_value_gp": None,
            "est_tax_gp": None,
            "net_value_gp": None,
            "unrealized_pnl_gp": None,
            "unrealized_roi_pct": None,
        }
    quote_gp = quote.get("gp")
    quote_status = quote.get("status") or "Unavailable"
    if quote_gp is None or open_qty <= 0:
        return {
            "quote_gp": quote_gp,
            "quote_status": quote_status,
            "gross_value_gp": 0 if open_qty == 0 and quote_gp is not None else None,
            "est_tax_gp": 0 if open_qty == 0 and quote_gp is not None else None,
            "net_value_gp": 0 if open_qty == 0 and quote_gp is not None else None,
            "unrealized_pnl_gp": 0 if open_qty == 0 and cost_basis_known else None,
            "unrealized_roi_pct": None,
        }
    gross = open_qty * quote_gp
    est_tax = open_qty * ge_tax(quote_gp, item_id)
    net_val = gross - est_tax
    unrealized_pnl: int | None = None
    roi_pct: float | None = None
    if cost_basis_known:
        unrealized_pnl = net_val - open_cost_gp
        if open_cost_gp > 0:
            roi_pct = round((unrealized_pnl / open_cost_gp) * 100, 2)
    return {
        "quote_gp": quote_gp,
        "quote_status": quote_status,
        "gross_value_gp": gross,
        "est_tax_gp": est_tax,
        "net_value_gp": net_val,
        "unrealized_pnl_gp": unrealized_pnl,
        "unrealized_roi_pct": roi_pct,
    }


def replay_position(
    position: dict[str, Any],
    transactions: list[dict[str, Any]],
    item: dict[str, Any] | None = None,
    *,
    now: int | None = None,
) -> dict[str, Any]:
    """Deterministically replay a position's transactions in chronological order."""
    ordered = sorted(transactions, key=lambda tx: (tx["occurred_at"], tx["id"]))
    item_id = int(position["item_id"])

    open_qty = 0
    open_cost_gp = 0
    cost_basis_known = True
    total_bought_qty = 0
    total_sold_qty = 0
    total_bought_gp: int | None = 0
    total_proceeds_net_gp = 0
    total_ge_tax_gp = 0
    realized_pnl_gp: int | None = 0
    first_buy_at: int | None = None
    last_tx_at: int | None = None
    closed_at: int | None = None

    enriched_txs: list[dict[str, Any]] = []
    for tx in ordered:
        side = tx["side"]
        qty = int(tx["quantity"])
        unit_price = tx.get("unit_price_gp")
        tx_tax = int(tx.get("ge_tax_gp") or 0)
        occurred_at = int(tx["occurred_at"])

        if qty <= 0:
            raise ValueError("Transaction quantity must be positive")
        if side not in VALID_TX_SIDES:
            raise ValueError(f"Invalid transaction side: {side}")
        if tx_tax < 0:
            raise ValueError("GE tax must be non-negative")

        last_tx_at = occurred_at
        tx_realized: int | None = None
        tx_net_proceeds: int | None = None
        tx_gross: int | None = None

        if side == "buy":
            if first_buy_at is None:
                first_buy_at = occurred_at
            if unit_price is None:
                if total_bought_qty > 0:
                    raise ValueError("Unknown unit price is only allowed on an opening buy")
                cost_basis_known = False
                total_bought_gp = None
                realized_pnl_gp = None
            else:
                if unit_price < 0:
                    raise ValueError("Buy unit price must be non-negative")
                tx_gross = qty * unit_price
                if cost_basis_known:
                    open_cost_gp += tx_gross
                    if total_bought_gp is not None:
                        total_bought_gp += tx_gross
            open_qty += qty
            total_bought_qty += qty
            closed_at = None
        else:
            if unit_price is None or unit_price < 0:
                raise ValueError("Sell unit price must be a non-negative integer")
            if qty > open_qty:
                raise ValueError("Sell quantity exceeds open position quantity")
            tx_gross = qty * unit_price
            tx_net_proceeds = tx_gross - tx_tax
            total_proceeds_net_gp += tx_net_proceeds
            total_ge_tax_gp += tx_tax
            total_sold_qty += qty

            if cost_basis_known:
                if qty == open_qty:
                    cost_removed = open_cost_gp
                else:
                    cost_removed = round((open_cost_gp / open_qty) * qty)
                tx_realized = tx_net_proceeds - cost_removed
                open_cost_gp -= cost_removed
                realized_pnl_gp = (realized_pnl_gp or 0) + tx_realized
            open_qty -= qty
            if open_qty == 0:
                closed_at = occurred_at
                open_cost_gp = 0

        enriched_txs.append(
            {
                **tx,
                "gross_gp": tx_gross,
                "net_proceeds_gp": tx_net_proceeds,
                "realized_pnl_gp": tx_realized,
            }
        )

    status = "open" if open_qty > 0 else "closed"
    avg_cost_gp = round(open_cost_gp / open_qty) if (open_qty > 0 and cost_basis_known) else None
    breakeven_gp = breakeven_sell_price(avg_cost_gp, item_id) if avg_cost_gp is not None else None

    end_ts = closed_at if (status == "closed" and closed_at is not None) else now
    holding_seconds: int | None = None
    if first_buy_at is not None and end_ts is not None:
        holding_seconds = max(0, end_ts - first_buy_at)

    high_quote = item.get("high") if item is not None else None
    low_quote = item.get("low") if item is not None else None
    instant = _valuation_side(open_qty, open_cost_gp, cost_basis_known, item_id, low_quote)
    patient = _valuation_side(open_qty, open_cost_gp, cost_basis_known, item_id, high_quote)

    return {
        "id": position["id"],
        "profile_id": position.get("profile_id", 1),
        "item_id": item_id,
        "item_name": item["name"] if item is not None else f"Item {item_id}",
        "category": position["category"],
        "status": status,
        "target_sell_gp": position.get("target_sell_gp"),
        "notes": position.get("notes", ""),
        "tags": list(position.get("tags", [])),
        "created_at": position["created_at"],
        "updated_at": position["updated_at"],
        "open_qty": open_qty,
        "open_cost_gp": open_cost_gp if cost_basis_known else None,
        "avg_cost_gp": avg_cost_gp,
        "cost_basis_known": cost_basis_known,
        "breakeven_gp": breakeven_gp,
        "total_bought_qty": total_bought_qty,
        "total_sold_qty": total_sold_qty,
        "total_bought_gp": total_bought_gp,
        "total_proceeds_net_gp": total_proceeds_net_gp,
        "total_ge_tax_gp": total_ge_tax_gp,
        "realized_pnl_gp": realized_pnl_gp,
        "first_buy_at": first_buy_at,
        "last_tx_at": last_tx_at,
        "closed_at": closed_at,
        "holding_seconds": holding_seconds,
        "valuation": {"instant": instant, "patient": patient},
        "transactions": enriched_txs,
    }


def summarize_positions(
    positions: list[dict[str, Any]],
    *,
    category: str | None = None,
) -> dict[str, Any]:
    """Aggregate summary metrics across evaluated positions."""
    filtered = [p for p in positions if category is None or p["category"] == category]
    open_positions = [p for p in filtered if p["status"] == "open"]
    closed_positions = [p for p in filtered if p["status"] == "closed"]

    capital_deployed_gp = sum(
        p["open_cost_gp"] for p in open_positions if p["open_cost_gp"] is not None
    )
    unknown_cost_count = sum(1 for p in open_positions if not p["cost_basis_known"])
    realized_pnl_gp = sum(
        p["realized_pnl_gp"] for p in filtered if p["realized_pnl_gp"] is not None
    )
    total_ge_tax_gp = sum(p["total_ge_tax_gp"] for p in filtered)

    def _agg_side(side: str) -> dict[str, Any]:
        net_total = 0
        pnl_total = 0
        cost_for_pnl = 0
        valued_count = 0
        unvalued_count = 0
        for pos in open_positions:
            val = pos["valuation"][side]
            if val["net_value_gp"] is None:
                unvalued_count += 1
                continue
            valued_count += 1
            net_total += val["net_value_gp"]
            if val["unrealized_pnl_gp"] is not None and pos["open_cost_gp"] is not None:
                pnl_total += val["unrealized_pnl_gp"]
                cost_for_pnl += pos["open_cost_gp"]
        roi_pct = round((pnl_total / cost_for_pnl) * 100, 2) if cost_for_pnl > 0 else None
        return {
            "market_value_gp": net_total if valued_count > 0 or not open_positions else None,
            "unrealized_pnl_gp": pnl_total if cost_for_pnl > 0 or not open_positions else None,
            "unrealized_roi_pct": roi_pct,
            "valued_count": valued_count,
            "unvalued_count": unvalued_count,
        }

    return {
        "open_count": len(open_positions),
        "closed_count": len(closed_positions),
        "capital_deployed_gp": capital_deployed_gp,
        "unknown_cost_count": unknown_cost_count,
        "realized_pnl_gp": realized_pnl_gp,
        "total_ge_tax_gp": total_ge_tax_gp,
        "instant": _agg_side("instant"),
        "patient": _agg_side("patient"),
    }


def summarize_wealth(
    snapshots: list[dict[str, Any]],
    positions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Summarize hybrid wealth snapshots, period deltas and non-double-counted breakdown."""
    ordered = sorted(snapshots, key=lambda s: (s["recorded_at"], s["id"]))
    if not ordered:
        return {
            "latest": None,
            "deltas": {"24h": None, "7d": None, "30d": None, "all": None},
            "breakdown": None,
        }

    latest = ordered[-1]
    latest_total = int(latest["total_wealth_gp"])
    latest_ts = int(latest["recorded_at"])

    def _window_delta(window_seconds: int | None) -> dict[str, Any] | None:
        if len(ordered) < 2:
            return None
        if window_seconds is None:
            baseline = ordered[0]
        else:
            cutoff = latest_ts - window_seconds
            candidates = [s for s in ordered[:-1] if int(s["recorded_at"]) <= cutoff]
            baseline = candidates[-1] if candidates else ordered[0]
        if baseline["id"] == latest["id"]:
            return None
        start_gp = int(baseline["total_wealth_gp"])
        delta_gp = latest_total - start_gp
        delta_pct = round((delta_gp / start_gp) * 100, 2) if start_gp > 0 else None
        return {
            "delta_gp": delta_gp,
            "delta_pct": delta_pct,
            "start_gp": start_gp,
            "start_at": int(baseline["recorded_at"]),
        }

    deltas = {
        "24h": _window_delta(86400),
        "7d": _window_delta(7 * 86400),
        "30d": _window_delta(30 * 86400),
        "all": _window_delta(None),
    }

    inv_summary = summarize_positions(positions, category="investment")
    flip_summary = summarize_positions(positions, category="flip")
    inv_gp = (
        int(latest["tracked_investments_gp"])
        if latest.get("tracked_investments_gp") is not None
        else int(inv_summary["instant"]["market_value_gp"] or 0)
    )
    flips_gp = (
        int(latest["tracked_flips_gp"])
        if latest.get("tracked_flips_gp") is not None
        else int(flip_summary["instant"]["market_value_gp"] or 0)
    )
    cash_gp = int(latest["cash_gp"]) if latest.get("cash_gp") is not None else 0
    equipped_gp = int(latest["equipped_gp"])

    known_sum = cash_gp + equipped_gp + inv_gp + flips_gp
    reconciled = known_sum <= latest_total
    other_gp: int | None = (latest_total - known_sum) if reconciled else None

    def _pct(part: int | None) -> float | None:
        if part is None or latest_total <= 0:
            return None
        return round((part / latest_total) * 100, 1)

    segments = [
        {"key": "cash", "label": "Cash", "gp": cash_gp, "pct": _pct(cash_gp)},
        {"key": "equipment", "label": "Equipment", "gp": equipped_gp, "pct": _pct(equipped_gp)},
        {"key": "investments", "label": "Investments", "gp": inv_gp, "pct": _pct(inv_gp)},
        {"key": "flips", "label": "Flips", "gp": flips_gp, "pct": _pct(flips_gp)},
        {"key": "other", "label": "Other assets", "gp": other_gp, "pct": _pct(other_gp)},
    ]

    return {
        "latest": latest,
        "deltas": deltas,
        "breakdown": {
            "total_wealth_gp": latest_total,
            "reconciled": reconciled,
            "overlap_warning": not reconciled,
            "segments": segments,
        },
    }


def compute_allocation(
    allocation: dict[str, Any] | None,
    positions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute GP/% trading budgets, deployed capital, estimated cash and soft warnings."""
    inv_deployed = sum(
        int(p["open_cost_gp"])
        for p in positions
        if p["category"] == "investment" and p["status"] == "open" and p["open_cost_gp"] is not None
    )
    flip_deployed = sum(
        int(p["open_cost_gp"])
        for p in positions
        if p["category"] == "flip" and p["status"] == "open" and p["open_cost_gp"] is not None
    )
    total_deployed = inv_deployed + flip_deployed

    if allocation is None:
        return {
            "configured": False,
            "mode": "gp",
            "reference_cash_gp": None,
            "cash_reconciled_at": None,
            "estimated_cash_gp": None,
            "trading_budget_gp": None,
            "investment_budget_gp": None,
            "flip_budget_gp": None,
            "trading_pct": None,
            "investment_pct": None,
            "flip_pct": None,
            "investment_deployed_gp": inv_deployed,
            "flip_deployed_gp": flip_deployed,
            "total_deployed_gp": total_deployed,
            "investment_available_gp": None,
            "flip_available_gp": None,
            "trading_available_gp": None,
            "unallocated_cash_gp": None,
            "over_budget": {"trading": False, "investment": False, "flip": False},
        }

    ref_cash: int | None = allocation.get("reference_cash_gp")
    reconciled_at: int | None = allocation.get("cash_reconciled_at")
    est_cash: int | None = ref_cash
    if ref_cash is not None and reconciled_at is not None:
        delta = 0
        for pos in positions:
            for tx in pos.get("transactions", []):
                if int(tx["occurred_at"]) <= reconciled_at:
                    continue
                qty = int(tx["quantity"])
                unit_price = tx.get("unit_price_gp")
                if unit_price is None:
                    continue
                if tx["side"] == "buy":
                    delta -= qty * int(unit_price)
                else:
                    delta += qty * int(unit_price) - int(tx.get("ge_tax_gp") or 0)
        est_cash = ref_cash + delta

    inv_budget: int | None = allocation.get("investment_budget_gp")
    flip_budget: int | None = allocation.get("flip_budget_gp")
    trading_budget: int | None = allocation.get("trading_budget_gp")
    if trading_budget is None and (inv_budget is not None or flip_budget is not None):
        trading_budget = (inv_budget or 0) + (flip_budget or 0)

    inv_avail = (inv_budget - inv_deployed) if inv_budget is not None else None
    flip_avail = (flip_budget - flip_deployed) if flip_budget is not None else None
    trading_avail = (trading_budget - total_deployed) if trading_budget is not None else None
    unallocated = (
        (ref_cash - trading_budget)
        if (ref_cash is not None and trading_budget is not None)
        else None
    )

    def _ratio(part: int | None) -> float | None:
        if part is None or ref_cash is None or ref_cash <= 0:
            return None
        return round((part / ref_cash) * 100, 2)

    return {
        "configured": True,
        "mode": allocation.get("mode", "gp"),
        "reference_cash_gp": ref_cash,
        "cash_reconciled_at": reconciled_at,
        "estimated_cash_gp": est_cash,
        "trading_budget_gp": trading_budget,
        "investment_budget_gp": inv_budget,
        "flip_budget_gp": flip_budget,
        "trading_pct": _ratio(trading_budget),
        "investment_pct": allocation.get("investment_pct")
        if allocation.get("investment_pct") is not None
        else _ratio(inv_budget),
        "flip_pct": allocation.get("flip_pct")
        if allocation.get("flip_pct") is not None
        else _ratio(flip_budget),
        "investment_deployed_gp": inv_deployed,
        "flip_deployed_gp": flip_deployed,
        "total_deployed_gp": total_deployed,
        "investment_available_gp": inv_avail,
        "flip_available_gp": flip_avail,
        "trading_available_gp": trading_avail,
        "unallocated_cash_gp": unallocated,
        "over_budget": {
            "trading": trading_avail is not None and trading_avail < 0,
            "investment": inv_avail is not None and inv_avail < 0,
            "flip": flip_avail is not None and flip_avail < 0,
        },
    }


def rebalance_allocation_values(
    reference_cash_gp: int,
    investment_pct: float | None,
    flip_pct: float | None,
) -> tuple[int | None, int | None, int | None]:
    """Recompute (trading_budget_gp, investment_budget_gp, flip_budget_gp) from percentages."""
    if reference_cash_gp < 0:
        raise ValueError("reference_cash_gp must be non-negative")
    inv_gp = (
        round(reference_cash_gp * (investment_pct / 100.0)) if investment_pct is not None else None
    )
    flip_gp = round(reference_cash_gp * (flip_pct / 100.0)) if flip_pct is not None else None
    if inv_gp is None and flip_gp is None:
        return None, None, None
    return (inv_gp or 0) + (flip_gp or 0), inv_gp, flip_gp


def compute_analytics(
    positions: list[dict[str, Any]],
    snapshots: list[dict[str, Any]],
    wealth_events: list[dict[str, Any]],
    *,
    now: int,
) -> dict[str, Any]:
    """Compute flip/investment performance analytics and wealth growth attribution."""
    windows: dict[str, int | None] = {
        "24h": 86400,
        "7d": 7 * 86400,
        "30d": 30 * 86400,
        "all": None,
    }
    realized_by_period: dict[str, dict[str, int]] = {}
    for key, secs in windows.items():
        cutoff = None if secs is None else now - secs
        flip_sum = 0
        inv_sum = 0
        for pos in positions:
            cat = pos["category"]
            for tx in pos.get("transactions", []):
                if tx["side"] != "sell":
                    continue
                pnl = tx.get("realized_pnl_gp")
                if pnl is None:
                    continue
                if cutoff is not None and int(tx["occurred_at"]) < cutoff:
                    continue
                if cat == "flip":
                    flip_sum += int(pnl)
                else:
                    inv_sum += int(pnl)
        realized_by_period[key] = {
            "flips_gp": flip_sum,
            "investments_gp": inv_sum,
            "total_gp": flip_sum + inv_sum,
        }

    closed_flips = [p for p in positions if p["category"] == "flip" and p["status"] == "closed"]
    known_closed_flips = [p for p in closed_flips if p["realized_pnl_gp"] is not None]
    wins = sum(1 for p in known_closed_flips if int(p["realized_pnl_gp"]) > 0)
    win_rate = round((wins / len(known_closed_flips)) * 100, 1) if known_closed_flips else None
    avg_flip_profit = (
        round(sum(int(p["realized_pnl_gp"]) for p in known_closed_flips) / len(known_closed_flips))
        if known_closed_flips
        else None
    )
    holds = [
        int(p["holding_seconds"]) for p in closed_flips if p.get("holding_seconds") is not None
    ]
    avg_hold = round(sum(holds) / len(holds)) if holds else None

    by_item: dict[int, dict[str, Any]] = {}
    for pos in positions:
        iid = int(pos["item_id"])
        for tx in pos.get("transactions", []):
            if tx["side"] != "sell" or tx.get("realized_pnl_gp") is None:
                continue
            entry = by_item.setdefault(
                iid,
                {
                    "item_id": iid,
                    "item_name": pos.get("item_name", f"Item {iid}"),
                    "realized_pnl_gp": 0,
                    "sell_count": 0,
                },
            )
            entry["realized_pnl_gp"] += int(tx["realized_pnl_gp"])
            entry["sell_count"] += 1
    ranked_items = sorted(by_item.values(), key=lambda r: r["realized_pnl_gp"], reverse=True)

    ordered_snaps = sorted(snapshots, key=lambda s: (s["recorded_at"], s["id"]))
    attribution: dict[str, Any] | None = None
    if len(ordered_snaps) >= 2:
        start_s = ordered_snaps[0]
        end_s = ordered_snaps[-1]
        start_ts = int(start_s["recorded_at"])
        end_ts = int(end_s["recorded_at"])
        total_growth = int(end_s["total_wealth_gp"]) - int(start_s["total_wealth_gp"])
        flip_pnl = 0
        inv_pnl = 0
        for pos in positions:
            for tx in pos.get("transactions", []):
                if tx["side"] != "sell" or tx.get("realized_pnl_gp") is None:
                    continue
                ts = int(tx["occurred_at"])
                if start_ts < ts <= end_ts:
                    if pos["category"] == "flip":
                        flip_pnl += int(tx["realized_pnl_gp"])
                    else:
                        inv_pnl += int(tx["realized_pnl_gp"])
        events_net = 0
        for ev in wealth_events:
            ts = int(ev["occurred_at"])
            if not (start_ts < ts <= end_ts):
                continue
            val = ev.get("value_gp")
            if val is None:
                continue
            if ev["wealth_impact"] == "gain":
                events_net += int(val)
            elif ev["wealth_impact"] == "loss":
                events_net -= int(val)
        unattributed = total_growth - flip_pnl - inv_pnl - events_net
        attribution = {
            "start_at": start_ts,
            "end_at": end_ts,
            "start_wealth_gp": int(start_s["total_wealth_gp"]),
            "end_wealth_gp": int(end_s["total_wealth_gp"]),
            "total_growth_gp": total_growth,
            "realized_flip_pnl_gp": flip_pnl,
            "realized_investment_pnl_gp": inv_pnl,
            "wealth_events_net_gp": events_net,
            "unattributed_gp": unattributed,
        }

    return {
        "realized_by_period": realized_by_period,
        "flips": {
            "completed_count": len(closed_flips),
            "winning_count": wins,
            "win_rate_pct": win_rate,
            "avg_profit_gp": avg_flip_profit,
            "avg_hold_seconds": avg_hold,
            "total_ge_tax_gp": sum(
                int(p["total_ge_tax_gp"]) for p in positions if p["category"] == "flip"
            ),
        },
        "top_items": ranked_items[:5],
        "bottom_items": list(reversed(ranked_items[-5:])) if len(ranked_items) > 1 else [],
        "attribution": attribution,
    }
