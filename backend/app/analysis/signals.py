"""Signals: turn a finished analysis into entry signals, size them, and follow them afterwards. Pure functions, no network.

A signal is a rule from the analysis (E1, E2, E3) that is LIVE on the latest close, with its stop and its sell targets.
It describes what the rules say today. It is not a forecast and not an order: the person decides and places any order.

Following a signal afterwards uses exactly the back-test's exit rules (stop, 7% trailing stop, ceiling, sell targets, 10-session
time stop) and, like the back-test, treats the entry as the close of the first session AFTER the signal day."""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np

from . import backtest as bt
from .params import Params
from .rules import RULES

LIVE_RULES = ("E1", "E2", "E3")          # E4 needs delivery and bulk-deal data, which Yahoo does not have
DEDUPE_DAYS = 14                          # a rule that fired for a stock is not recorded again for this long (unless still open)
MIN_CLOSED_TO_JUDGE = 20                  # fewer finished signals than this is too few to say anything about how they do
REASONS = {"stop": "Stop hit", "trail": "Trailing stop", "target": "Target reached", "time": "Time stop"}


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def extract_signals(result: dict, symbol: str, name: str = "") -> list[dict]:
    """Live entry rules in a finished analysis, as ledger rows. [] when nothing is live or the data is unusable."""
    cur = result.get("current") or {}
    plan = result.get("plan") or {}
    as_of = cur.get("date")
    ref = _num(cur.get("close"))
    if not as_of or ref is None or ref <= 0:
        return []
    x1 = next((x for x in plan.get("exits") or [] if x.get("id") == "X1"), {})
    targets = [t for t in (_num(t) for t in x1.get("targets") or []) if t is not None and t > ref]
    ceil = (result.get("levels") or {}).get("ceiling")
    ceiling = _num(ceil.get("price")) if isinstance(ceil, dict) else None
    out = []
    for e in plan.get("entries") or []:
        if e.get("id") not in LIVE_RULES or e.get("status") != "live":
            continue
        stop = _num(e.get("stop"))
        if stop is not None and not 0 < stop < ref:
            continue                                  # price is already through the stop: the setup is not usable
        b = e.get("backtest") or {}
        out.append({
            "symbol": symbol, "name": (name or "")[:120] or None, "rule_id": e["id"], "rule_name": RULES[e["id"]]["name"],
            "signal_date": as_of, "ref_price": round(ref, 2), "stop": round(stop, 2) if stop is not None else None,
            "targets": [round(t, 2) for t in targets], "ceiling": round(ceiling, 2) if ceiling else None,
            "bt_n": int(b.get("n") or 0), "bt_win_rate": _num(b.get("win_rate")), "bt_thin": bool(b.get("thin", True)),
        })
    return out


def position(amount: float, price: float, stop: float | None) -> dict:
    """How many whole shares a fixed rupee amount buys at `price`, what that costs, and what is lost if the stop is hit."""
    if not (isinstance(amount, (int, float)) and math.isfinite(amount) and amount > 0 and price and price > 0):
        return {"qty": 0, "cost": 0.0, "risk_at_stop": None, "risk_pct": None}
    qty = int(amount // price)
    cost = qty * price
    risk = qty * (price - stop) if stop is not None and stop < price else None
    return {"qty": qty, "cost": round(cost, 2), "risk_at_stop": round(risk, 2) if risk is not None else None,
            "risk_pct": round((price - stop) / price * 100, 1) if stop is not None and stop < price else None}


def track(sig: dict, dates: list[str], close, p: Params | None = None) -> dict:
    """Where a signal stands, given daily bars up to now. Returns the fields to store.

    pending: no session after the signal day has closed yet.  open: entered, not exited.  closed: an exit rule fired."""
    p = p or Params()
    c = np.asarray(close, float)
    n = len(c)
    if n == 0 or len(dates) != n:
        return {}
    last = {"last_close": round(float(c[-1]), 2), "last_date": dates[-1]}
    i0 = next((i for i, d in enumerate(dates) if d > sig["signal_date"]), None)
    if i0 is None:
        return {"status": "pending", "entry_date": None, "entry_price": None, "exit_date": None, "exit_price": None,
                "exit_reason": None, "ret_pct": None, **last}
    entry = float(c[i0])
    base = {"entry_date": dates[i0], "entry_price": round(entry, 2), **last}
    tr = bt.simulate_trade(c, i0, sig.get("stop"), list(sig.get("targets") or []), sig.get("ceiling"), None, p)
    if tr is not None:
        return {**base, "status": "closed", "exit_date": dates[tr["exit_idx"]], "exit_price": round(float(tr["exit_px"]), 2),
                "exit_reason": tr["exit_reason"], "ret_pct": round(float(tr["ret_pct"]), 2)}
    return {**base, "status": "open", "exit_date": None, "exit_price": None, "exit_reason": None,
            "ret_pct": round((float(c[-1]) / entry - 1.0) * 100.0, 2)}


def summarize(closed_returns: list[float]) -> dict:
    """Plain statistics for finished signals. `enough` is false until there are enough of them to mean anything."""
    n = len(closed_returns)
    out = {"n": n, "wins": 0, "win_rate": None, "avg_ret": None, "median_ret": None, "worst": None, "best": None,
           "enough": n >= MIN_CLOSED_TO_JUDGE, "needed": MIN_CLOSED_TO_JUDGE}
    if n:
        a = np.asarray(closed_returns, float)
        out.update(wins=int((a > 0).sum()), win_rate=round(float((a > 0).mean()), 3), avg_ret=round(float(a.mean()), 2),
                   median_ret=round(float(np.median(a)), 2), worst=round(float(a.min()), 2), best=round(float(a.max()), 2))
    return out


def recent_cutoff(today: date, days: int = DEDUPE_DAYS) -> str:
    return (today - timedelta(days=days)).isoformat()
