"""The deterministic worked example: pretend money, a third of it, shares, loss at the stop, gain at the target."""
from __future__ import annotations

from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from .safe import clean_symbol, code, currency_for, fnum

BUDGET = 30000
FRACTION = 3
FRACTION_LABEL = "1/3"
PER_TRADE = BUDGET // FRACTION
PRETEND_STOP_PCT = 5
NOTE = "Pretend money, for learning only."
RULE_IDS = ("E1", "E2", "E3", "E4")


def _d(x) -> Decimal:
    return Decimal(str(x))


def _q(x: Decimal, nd: int) -> float:
    return float(x.quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))


def _usable(e) -> bool:
    if not isinstance(e, dict):
        return False
    trig, stop = fnum(e.get("trigger_price")), fnum(e.get("stop"))
    return trig is not None and stop is not None and 0 < stop < trig


def compute(entry_price: float, stop_price: float | None, target_price: float | None) -> dict:
    """Pure arithmetic (Decimal, half-up). Fields that cannot be computed are None."""
    entry = _d(entry_price)
    shares = int((_d(PER_TRADE) / entry).to_integral_value(rounding=ROUND_FLOOR)) if entry > 0 else 0
    out: dict = {"entry_price": _q(entry, 2), "shares": shares, "cost": _q(entry * shares, 2),
                 "stop_price": None, "loss_if_stop": None, "loss_pct_of_budget": None,
                 "target_price": None, "gain_if_target": None, "gain_pct_of_budget": None, "reward_to_risk": None}
    risk_ps = reward_ps = None
    if stop_price is not None and 0 < stop_price < entry_price:
        stop = _d(stop_price)
        risk_ps = entry - stop
        out["stop_price"] = _q(stop, 2)
        if shares:
            loss = risk_ps * shares
            out["loss_if_stop"] = _q(loss, 2)
            out["loss_pct_of_budget"] = _q(loss / BUDGET * 100, 1)
    if target_price is not None and target_price > entry_price:
        tgt = _d(target_price)
        reward_ps = tgt - entry
        out["target_price"] = _q(tgt, 2)
        if shares:
            gain = reward_ps * shares
            out["gain_if_target"] = _q(gain, 2)
            out["gain_pct_of_budget"] = _q(gain / BUDGET * 100, 1)
    if risk_ps and reward_ps:
        out["reward_to_risk"] = _q(reward_ps / risk_ps, 1)
    return out


def worked_example(analysis: dict) -> dict | None:
    """Choose the rule (first live entry with a stop, else first waiting one, else last close with a 5% pretend
    stop and no target) and compute the example. Returns None only when there is no usable price at all."""
    if not isinstance(analysis, dict):
        return None
    plan = analysis.get("plan") if isinstance(analysis.get("plan"), dict) else {}
    cur = analysis.get("current") if isinstance(analysis.get("current"), dict) else {}
    meta = analysis.get("meta") if isinstance(analysis.get("meta"), dict) else {}
    currency = currency_for(clean_symbol(meta.get("symbol")))
    entries = plan.get("entries") if isinstance(plan.get("entries"), list) else []

    chosen = None
    for status in ("live", "waiting"):
        for e in entries:
            if _usable(e) and e.get("status") == status:
                chosen = e
                break
        if chosen:
            break

    if chosen is not None:
        entry, stop = fnum(chosen["trigger_price"]), fnum(chosen["stop"])
        rule_id = code(chosen.get("id"), RULE_IDS)
        target = None
        for x in plan.get("exits") if isinstance(plan.get("exits"), list) else []:
            if not isinstance(x, dict):
                continue
            for t in x.get("targets") if isinstance(x.get("targets"), list) else []:
                t = fnum(t)
                if t is not None and t > entry:
                    target = t
                    break
            if target is not None:
                break
    else:
        close = fnum(cur.get("close"))
        if close is None:
            series = analysis.get("series") if isinstance(analysis.get("series"), list) else []
            for row in reversed(series):
                close = fnum(row.get("close")) if isinstance(row, dict) else None
                if close is not None:
                    break
        if close is None or close <= 0:
            return None
        entry = close
        stop = _q(_d(entry) * (1 - Decimal(PRETEND_STOP_PCT) / 100), 2)
        target, rule_id = None, None

    res = compute(entry, stop, target)
    return {"currency": currency, "budget": BUDGET, "fraction_label": FRACTION_LABEL, "per_trade": PER_TRADE,
            "rule_id": rule_id, **res, "note": NOTE}
