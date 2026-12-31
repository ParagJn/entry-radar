"""Turn the FIFO result into the JSON shapes of the Live API (holdings, bets, realized, summary).

Pure: no database, no clock (callers pass `today`). Money leaves here as rupees (float with at most 2 decimals) computed
from exact integer paise.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .fifo import LedgerError, LedgerResult, Lot, Piece, simulate
from .money import add_months, fy_label, fy_of, paise_to_rupees as R, pct, unit_rupees
from .tax import TaxSettings

NEAR_STOP_PCT = 3  # "near the stop" = price within 3% above it


def simulate_all(txns: list[dict], holding_months: int) -> dict[str, LedgerResult]:
    """One FIFO replay per symbol. Raises LedgerError (with the symbol in the sentence) if saved data is inconsistent."""
    by_symbol: dict[str, list[dict]] = defaultdict(list)
    for t in txns:
        by_symbol[t["symbol"]].append(t)
    return {sym: simulate(rows, holding_months) for sym, rows in sorted(by_symbol.items())}


def all_pieces(results: dict[str, LedgerResult]) -> list[Piece]:
    return [p for r in results.values() for p in r.pieces]


# --- holdings ---------------------------------------------------------------------------------------
def plan_status(price_paise: int | None, stop: int | None, target: int | None) -> str:
    """none | below_stop | near_stop | above_target | ok. Information only. `none` = no plan or no price to compare."""
    if price_paise is None or (stop is None and target is None):
        return "none"
    if stop is not None and price_paise < stop:
        return "below_stop"
    if target is not None and price_paise >= target:
        return "above_target"
    if stop is not None and price_paise * 100 <= stop * (100 + NEAR_STOP_PCT):
        return "near_stop"
    return "ok"


def _lot_json(lot: Lot, price: int | None, settings: TaxSettings, today: date) -> dict:
    t = lot.txn
    long_on = add_months(t["txn_date"], settings.holding_months) + timedelta(days=1)
    rem_cost = lot.remaining_cost_paise
    stop, target = t.get("stop_paise"), t.get("target_paise")
    return {
        "txn_id": t["id"], "buy_date": t["txn_date"], "buy_price": R(t["price_paise"]),
        "qty_bought": lot.qty_total, "qty_remaining": lot.qty_remaining, "quantity": lot.qty_remaining,
        "unit_cost": unit_rupees(rem_cost, lot.qty_remaining), "remaining_cost": R(rem_cost),
        "days_held": max(0, (today - t["txn_date"]).days), "long_term_on": long_on,
        "is_long_term_now": today >= long_on, "days_to_long_term": max(0, (long_on - today).days),
        "rule_id": t.get("rule_id"), "stop": R(stop), "target": R(target), "stop_price": R(stop), "target_price": R(target),
        "plan_status": plan_status(price, stop, target),
    }


def _day_change(q: dict | None, qty: int) -> dict | None:
    """What a holding gained or lost in the latest session: shares x (latest close - the close before it).

    None unless the price came from Yahoo and Yahoo also gave the close of an EARLIER trading day. A price you typed in has no
    yesterday, so no day change is claimed for it. Shares are today's holding, so this is the day's move on what you hold now."""
    if not q or q.get("source") != "yahoo":
        return None
    prev, price = q.get("prev_price_paise"), q.get("price_paise")
    prev_as_of, as_of = q.get("prev_as_of"), q.get("as_of")
    if not prev or prev <= 0 or not price or price <= 0 or prev_as_of is None or as_of is None or prev_as_of >= as_of:
        return None
    return {"paise": qty * (price - prev), "prev_value_paise": qty * prev, "prev_paise": prev, "prev_as_of": prev_as_of, "pct": pct(price - prev, prev)}


def build_holdings(results: dict[str, LedgerResult], quotes: dict[str, dict], settings: TaxSettings, today: date) -> dict:
    holdings = []
    tot_invested = tot_value = 0
    tot_day = tot_prev_value = 0
    all_known = True
    day_known = True
    for sym, res in results.items():
        lots = res.open_lots
        if not lots:
            continue
        q = quotes.get(sym)
        price = q["price_paise"] if q else None
        qty = sum(l.qty_remaining for l in lots)
        invested = sum(l.remaining_cost_paise for l in lots)
        value = qty * price if price is not None else None
        day = _day_change(q, qty)
        unreal = value - invested if value is not None else None
        short = long_ = None
        if price is not None:
            short = long_ = 0
            for l in lots:
                u = l.qty_remaining * price - l.remaining_cost_paise
                if today >= add_months(l.txn["txn_date"], settings.holding_months) + timedelta(days=1):
                    long_ += u
                else:
                    short += u
        tot_invested += invested
        if value is None:
            all_known = False
        else:
            tot_value += value
        if day is None:
            day_known = False
        else:
            tot_day += day["paise"]
            tot_prev_value += day["prev_value_paise"]
        holdings.append({
            "symbol": sym, "quantity": qty, "avg_cost": unit_rupees(invested, qty), "invested": R(invested),
            "price": R(price), "price_as_of": q["as_of"] if q else None, "price_source": q["source"] if q else None,
            "value": R(value), "unrealized": R(unreal), "unrealized_pct": pct(unreal, invested) if unreal is not None else None,
            "day_change": R(day["paise"]) if day else None, "day_change_pct": day["pct"] if day else None,
            "prev_close": R(day["prev_paise"]) if day else None, "prev_close_as_of": day["prev_as_of"] if day else None,
            "unrealized_short": R(short), "unrealized_long": R(long_),
            "oldest_buy_date": min(l.txn["txn_date"] for l in lots),
            "lots": [_lot_json(l, price, settings, today) for l in lots],
        })
    totals = {
        "invested": R(tot_invested),
        "value": R(tot_value) if all_known else None,
        "unrealized": R(tot_value - tot_invested) if all_known else None,
        "unrealized_pct": pct(tot_value - tot_invested, tot_invested) if all_known else None,
        "value_known": all_known,
        # the latest session's gain or loss over every holding. Only given when EVERY holding has a previous close from the same pair of days.
        "day_change": R(tot_day) if day_known and holdings else None,
        "day_change_pct": pct(tot_day, tot_prev_value) if day_known and holdings else None,
        "day_known": bool(day_known and holdings),
    }
    return {"as_of": today, "holdings": holdings, "totals": totals,
            "_paise": {"invested": tot_invested, "value": tot_value if all_known else None}}


# --- bets -------------------------------------------------------------------------------------------
def build_bets(results: dict[str, LedgerResult], quotes: dict[str, dict], today: date) -> list[dict]:
    bets: list[dict] = []
    for sym, res in results.items():
        by_buy: dict[str, list[Piece]] = defaultdict(list)
        for p in res.pieces:
            by_buy[p.buy_txn_id].append(p)
        q = quotes.get(sym)
        price = q["price_paise"] if q else None
        for lot in res.lots:
            t = lot.txn
            pieces = by_buy.get(t["id"], [])
            sold = sum(p.qty for p in pieces)
            remaining = lot.qty_remaining
            realized = sum(p.gain_paise for p in pieces)
            if remaining == 0:
                unreal: int | None = 0
            elif price is not None:
                unreal = remaining * price - lot.remaining_cost_paise
            else:
                unreal = None
            total = realized + unreal if unreal is not None else None
            status = "closed" if remaining == 0 else ("open" if sold == 0 else "partly_sold")
            end = max(p.sell_date for p in pieces) if status == "closed" else today
            label = "unknown" if total is None else ("winning" if total > 0 else "losing" if total < 0 else "flat")
            bets.append({
                "txn_id": t["id"], "symbol": sym, "buy_date": t["txn_date"], "buy_price": R(t["price_paise"]),
                "qty_bought": lot.qty_total, "qty_remaining": remaining, "qty_sold": sold, "status": status,
                "rule_id": t.get("rule_id"),
                "plan": {"stop": R(t.get("stop_paise")), "target": R(t.get("target_paise"))},
                "realized_gain": R(realized), "unrealized_gain": R(unreal), "total_gain": R(total),
                "total_return_pct": pct(total, lot.total_cost_paise) if total is not None else None,
                "days_held": max(0, (end - t["txn_date"]).days), "outcome_label": label,
                "_last_sale": max((p.sell_date for p in pieces), default=None),
            })
    bets.sort(key=lambda b: (b["status"] == "closed",
                             -(b["_last_sale"] or b["buy_date"]).toordinal() if b["status"] == "closed" else -b["buy_date"].toordinal(),
                             b["txn_id"]))
    for b in bets:
        b.pop("_last_sale")
    return bets


# --- realized ---------------------------------------------------------------------------------------
def piece_json(p: Piece) -> dict:
    return {
        "sell_txn_id": p.sell_txn_id, "buy_txn_id": p.buy_txn_id, "symbol": p.symbol, "qty": p.qty,
        "buy_date": p.buy_date, "buy_price": R(p.buy_price_paise), "sell_date": p.sell_date,
        "sell_price": R(p.sell_price_paise), "days_held": p.days_held, "class": p.holding_class,
        "cost": R(p.cost_paise), "proceeds": R(p.proceeds_paise), "gain": R(p.gain_paise),
        "net_cash_pnl": R(p.net_cash_paise),
    }


def realized_totals_paise(pieces: list[Piece]) -> dict:
    """gross_gain counts every piece (including same-day trades); the tax view is what leaves same-day trades out."""
    short = sum(p.gain_paise for p in pieces if p.holding_class == "short")
    long_ = sum(p.gain_paise for p in pieces if p.holding_class == "long")
    intra = sum(p.gain_paise for p in pieces if p.holding_class == "intraday")
    return {
        "short_gain": short, "long_gain": long_, "intraday_gain": intra, "gross_gain": short + long_ + intra,
        "fees_paid": sum(p.fees_paise for p in pieces), "stt_paid": sum(p.stt_paise for p in pieces),
        "net_cash_pnl": sum(p.net_cash_paise for p in pieces),
    }


def build_realized(results: dict[str, LedgerResult], fy: int) -> dict:
    pieces = sorted((p for p in all_pieces(results) if fy_of(p.sell_date) == fy),
                    key=lambda p: (p.sell_date, p.symbol, p.buy_date, p.buy_txn_id))
    tot = realized_totals_paise(pieces)
    return {"fy": fy, "fy_label": fy_label(fy), "pieces": [piece_json(p) for p in pieces],
            "totals": {k: R(v) for k, v in tot.items()}, "_totals_paise": tot, "_pieces": pieces}
