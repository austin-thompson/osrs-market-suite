"""Pure Portfolio calculations, validation and position replay.

No SQLite, FastAPI or HTTP imports (enforced by test_boundaries.py).
"""

from typing import Any

from catalogue import TAX_CAP, TAX_EXEMPT_IDS, TAX_RATE_DEN, TAX_RATE_NUM, ge_tax

VALID_CATEGORIES = ("investment", "flip")
VALID_TX_SIDES = ("buy", "sell")
VALID_SOURCES = ("manual", "import", "runelite")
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
