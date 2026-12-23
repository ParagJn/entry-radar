"""The Coach digest: numbers, ISO dates, enum codes and one sanitised symbol. Nothing else.

No free text from the request (headlines, flag titles, risk sentences, rule sentences, file names, notes) is ever
copied in: where a number is only available inside an engine sentence it is parsed out as a number, and the words
are dropped. The model therefore writes its own words from codes, which blocks prompt injection through uploads.
"""
from __future__ import annotations

import json
import math
from datetime import date

from ..analysis.params import Params
from ..llm import narrator
from . import worked
from .safe import clean_symbol, code, currency_for, fnum, inum, iso

MAX_BYTES = 12_000

STATES = {"NEUTRAL", "QUIET_BASE", "FLUSH", "IGNITION", "FADING", "CAMPAIGN"}
STANCES = {"WAIT", "STARTER", "BUY_TRIGGERED", "SELL_ZONE"}
STATUSES = {"live", "waiting", "not_applicable"}
FLAG_TYPES = ["IGNITION", "FLUSH", "QUIET_BASE", "LOW_DELIVERY_SPIKE", "BULK_BUY", "PUMP_FADE", "CEILING_REJECT"]
RISK_LABELS = {"Low", "Elevated", "High", "Extreme"}
EXIT_REASONS = ["target", "stop", "trail", "time"]
NEEDS = {"volume", "delivery", "deals"}
RULES = ["E1", "E2", "E3", "E4"]

# Stable keys for the engine's risk component names, with the maximum points and how many numbers the engine
# sentence carries (so a sentence with fewer numbers is treated as "not measured").
RISK_KEYS = {
    "Volume concentration": ("volume_concentration", 25, 2),
    "Ignition frequency": ("ignition_frequency", 20, 2),
    "Pump-fade rate": ("pump_fade_rate", 20, 3),
    "Low-delivery spike share": ("low_delivery_share", 15, 3),
    "20-day volatility": ("volatility", 20, 1),
}
RISK_TOP_DAYS_PCT = 5


class DigestError(ValueError):
    pass


def _lst(v) -> list:
    return v if isinstance(v, list) else []


def _dct(v) -> dict:
    return v if isinstance(v, dict) else {}


def _r(x, nd=1):
    x = fnum(x)
    return None if x is None else round(x, nd) + 0.0


def _pct_change(a, b):
    if a is None or b is None or a == 0:
        return None
    return _r((b / a - 1.0) * 100.0, 1)


def _days_between(a: str | None, b: str | None) -> int | None:
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ constants
def teaching_constants() -> dict:
    p = Params()
    return {
        "scale_fraction": 3, "trail_pct": round(p.trail_pct * 100), "time_stop_days": p.time_stop_days,
        "thin_n": p.thin_n, "ma_windows": [20, 50], "vol_window": p.vol_window,
        "budget": worked.BUDGET, "per_trade": worked.PER_TRADE, "pretend_stop_pct": worked.PRETEND_STOP_PCT,
        "swing_pct": round(p.swing_pct * 100), "fade_days": p.fade_days,
        "ign_ret_pct": round(p.ign_ret * 100), "ign_vol": p.ign_vol,
        "flush_ret_pct": round(p.flush_ret * 100), "flush_vol": p.flush_vol, "quiet_vol": p.base_vol,
        "base_min_days": p.base_min_days, "e1_near_pct": round(p.e1_near * 100, 1), "e1_dd_pct": p.e1_dd,
        "e1_stop_pct": round(p.e1_stop * 100), "e2_stop_pct": round(p.e2_stop * 100),
        "e3_break_pct": round(p.e3_break * 100), "e3_vol": p.e3_vol, "e3_stop_pct": round(p.e3_stop * 100),
        "e4_open_max_pct": round(p.e4_open_max * 100), "e4_stop_pct": round(p.e4_stop * 100),
        "low_deliv_pct": round(p.low_deliv_pct), "bulk_cr": round(p.bulk_cr),
        "ceiling_exit_pct": round(p.ceiling_exit * 100), "risk_top_days_pct": RISK_TOP_DAYS_PCT,
        "target_levels": 3, "risk_band_edges": [25, 50, 75], "risk_max": 100, "luck_runs": 300, "reject_drop_pct": 5, "base_near_low_pct": 8,
    }


# ------------------------------------------------------------------ series facts
def _rows(series) -> list[dict]:
    out = []
    for r in _lst(series):
        if not isinstance(r, dict):
            continue
        d, c = iso(r.get("date")), fnum(r.get("close"))
        if d is None or c is None or c <= 0:
            continue
        out.append({"date": d, "close": c, "open": fnum(r.get("open")), "high": fnum(r.get("high")),
                    "low": fnum(r.get("low")), "volume": fnum(r.get("volume")), "ma20": fnum(r.get("ma20")),
                    "ma50": fnum(r.get("ma50")), "vol_ratio": fnum(r.get("vol_ratio")),
                    "delivery_pct": fnum(r.get("delivery_pct")), "bulk_cr": fnum(r.get("bulk_cr"))})
    return out


def _has(rows, key) -> bool:
    return any(r[key] is not None for r in rows)


def _point(r):
    return {"date": r["date"], "close": _r(r["close"], 2)}


def _mean(vals):
    return sum(vals) / len(vals) if vals else None


def _leg(s) -> dict | None:
    s = _dct(s)
    d = code(s.get("direction"), {"up", "down"})
    a, b, pct = iso(s.get("start_date")), iso(s.get("end_date")), fnum(s.get("pct"))
    if not (d and a and b and pct is not None):
        return None
    return {"direction": d, "start_date": a, "start_px": _r(s.get("start_px"), 2), "end_date": b,
            "end_px": _r(s.get("end_px"), 2), "pct": _r(pct, 1), "days": inum(s.get("days"))}


def _state_runs(timeline) -> list[dict]:
    runs: list[dict] = []
    for row in _lst(timeline):
        row = _dct(row)
        d, st = iso(row.get("date")), code(row.get("state"), STATES)
        if d is None or st is None:
            continue
        if runs and runs[-1]["state"] == st:
            runs[-1]["end"] = d
            runs[-1]["days"] += 1
        else:
            runs.append({"state": st, "start": d, "end": d, "days": 1})
    return [r for r in runs if r["state"] != "NEUTRAL"][-6:]


def story_facts(analysis: dict, rows: list[dict]) -> dict:
    n = len(rows)
    facts: dict = {"n_rows": n}
    if n == 0:
        return facts
    first, last = rows[0], rows[-1]
    hi = max(rows, key=lambda r: r["close"])
    lo = min(rows, key=lambda r: r["close"])
    facts.update(
        window_start=_point(first), window_end=_point(last),
        window_change_pct=_pct_change(first["close"], last["close"]),
        window_high=_point(hi), window_low=_point(lo),
        from_window_high_pct=_pct_change(hi["close"], last["close"]),
        from_window_low_pct=_pct_change(lo["close"], last["close"]),
    )
    if n > 20:
        b = rows[-21]
        facts["last20"] = {"start_date": b["date"], "start_close": _r(b["close"], 2),
                           "change_pct": _pct_change(b["close"], last["close"])}
    ma20 = last["ma20"] if last["ma20"] is not None else (_mean([r["close"] for r in rows[-20:]]) if n >= 20 else None)
    ma50 = last["ma50"] if last["ma50"] is not None else (_mean([r["close"] for r in rows[-50:]]) if n >= 50 else None)

    def vs(close, ma):
        if ma is None or ma <= 0:
            return None
        diff = _pct_change(ma, close)
        return {"value": _r(ma, 2), "diff_pct": diff, "side": "above" if close > ma else ("below" if close < ma else "at")}

    facts["ma20"], facts["ma50"] = vs(last["close"], ma20), vs(last["close"], ma50)
    if ma20 is not None and ma50 is not None:
        facts["ma20_vs_ma50"] = "above" if ma20 > ma50 else ("below" if ma20 < ma50 else "at")

    vol_days = []
    for i, r in enumerate(rows):
        if r["vol_ratio"] is not None and r["vol_ratio"] > 0:
            ret = _pct_change(rows[i - 1]["close"], r["close"]) if i > 0 else None
            vol_days.append({"date": r["date"], "vol_ratio": _r(r["vol_ratio"], 2), "day_ret_pct": ret})
    vol_days.sort(key=lambda v: (-v["vol_ratio"], v["date"]))
    facts["top_volume_days"] = sorted(vol_days[:3], key=lambda v: v["date"])

    legs = [x for x in (_leg(s) for s in _lst(analysis.get("swings"))) if x]
    facts["swing_legs"] = legs[-6:]
    ups = [x for x in legs if x["direction"] == "up"]
    downs = [x for x in legs if x["direction"] == "down"]
    facts["swing_summary"] = {
        "n_legs": len(legs), "n_up": len(ups), "n_down": len(downs),
        "biggest_up": max(ups, key=lambda x: x["pct"]) if ups else None,
        "biggest_down": min(downs, key=lambda x: x["pct"]) if downs else None,
        "avg_abs_pct": _r(_mean([abs(x["pct"]) for x in legs]), 1) if legs else None,
    }

    flags = []
    for f in _lst(analysis.get("flags")):
        f = _dct(f)
        t, d = code(f.get("type"), set(FLAG_TYPES)), iso(f.get("date"))
        if t and d:
            sev = inum(f.get("severity"))
            flags.append({"type": t, "date": d, "price": _r(f.get("price"), 2),
                          "severity": sev if sev in (1, 2, 3) else 1})
    flags.sort(key=lambda f: (f["date"], f["type"]))
    counts = {t: sum(1 for f in flags if f["type"] == t) for t in FLAG_TYPES}
    facts["flag_counts"] = {t: c for t, c in counts.items() if c}
    facts["flags"] = flags[-12:]
    facts["n_flags"] = len(flags)

    facts["state_runs"] = _state_runs(analysis.get("timeline"))
    tl = [r for r in _lst(analysis.get("timeline")) if isinstance(r, dict) and iso(r.get("date"))]
    if tl:
        t = tl[-1]
        facts["levels_now"] = {"date": iso(t.get("date")), "buy_lo": _r(t.get("buy_lo"), 2), "buy_hi": _r(t.get("buy_hi"), 2),
                               "sell_lo": _r(t.get("sell_lo"), 2), "sell_hi": _r(t.get("sell_hi"), 2),
                               "stop": _r(t.get("stop"), 2)}
    if n >= 8:
        facts["checkpoints"] = [_point(rows[round(k * (n - 1) / 5)]) for k in range(1, 5)]

    dl = [r["delivery_pct"] for r in rows if r["delivery_pct"] is not None]
    if dl:
        latest = next(r for r in reversed(rows) if r["delivery_pct"] is not None)
        facts["delivery"] = {"latest_pct": _r(latest["delivery_pct"], 1), "latest_date": latest["date"],
                             "avg_pct": _r(_mean(dl), 1), "n_days": len(dl),
                             "n_low_days": sum(1 for v in dl if v < Params().low_deliv_pct)}
    bk = [r for r in rows if r["bulk_cr"] is not None and r["bulk_cr"] > 0]
    if bk:
        big = max(bk, key=lambda r: r["bulk_cr"])
        facts["deals"] = {"n_days": len(bk), "total_cr": _r(sum(r["bulk_cr"] for r in bk), 1),
                          "biggest_cr": _r(big["bulk_cr"], 1), "biggest_date": big["date"]}
    return facts


# ------------------------------------------------------------------ analysis digest
def _risk(analysis: dict) -> dict:
    risk = _dct(analysis.get("risk"))
    comps = []
    for c in _lst(risk.get("components")):
        c = _dct(c)
        name = c.get("name")
        spec = RISK_KEYS.get(name) if isinstance(name, str) else None
        if spec is None:
            continue
        key, mx, need = spec
        text = c.get("value") if isinstance(c.get("value"), str) else ""
        nums = [v for _t, v, _d in narrator.extract_numbers(text)][:4]
        entry = {"key": key, "points": _r(c.get("points"), 1), "max": mx, "measured": len(nums) >= need}
        if entry["measured"]:
            if key == "volume_concentration":
                entry["share_pct"] = _r(nums[-1], 0)
            elif key == "ignition_frequency":
                entry["n_ignitions"], entry["n_sessions"] = inum(nums[0]), inum(nums[1])
            elif key == "pump_fade_rate":
                entry["n_faded"], entry["n_settled"] = inum(nums[0]), inum(nums[1])
            elif key == "low_delivery_share":
                entry["n_low"], entry["n_heavy"] = inum(nums[0]), inum(nums[1])
            elif key == "volatility":
                entry["annualised_pct"] = _r(nums[0], 0)
        comps.append(entry)
    return {"score": inum(risk.get("score")), "label": code(risk.get("label"), RISK_LABELS), "components": comps}


def _bt(bt) -> dict | None:
    bt = _dct(bt)
    if not bt:
        return None
    n = inum(bt.get("n"))
    wr = fnum(bt.get("win_rate"))
    thin = bt.get("thin") if isinstance(bt.get("thin"), bool) else (n is not None and n < Params().thin_n)
    return {"n": n, "win_rate_pct": _r(wr * 100, 1) if wr is not None else None,
            "median_ret_pct": _r(bt.get("median_ret"), 1), "avg_ret_pct": _r(bt.get("avg_ret"), 1),
            "worst_pct": _r(bt.get("worst"), 1), "horizon_days": inum(bt.get("horizon_days")), "thin": bool(thin)}


def _plan(analysis: dict, close, facts: dict) -> dict:
    plan = _dct(analysis.get("plan"))
    entries = []
    for e in _lst(plan.get("entries")):
        e = _dct(e)
        rid = code(e.get("id"), set(RULES))
        if rid is None:
            continue
        trig, stop = _r(e.get("trigger_price"), 2), _r(e.get("stop"), 2)
        entries.append({
            "id": rid, "status": code(e.get("status"), STATUSES) or "waiting", "trigger_price": trig, "stop": stop,
            "size": "1/3" if e.get("size") == "1/3" else None,
            "needs": [x for x in _lst(e.get("needs")) if x in NEEDS],
            "dist_to_trigger_pct": _pct_change(trig, close) if (trig and close) else None,
            "stop_dist_pct": _pct_change(trig, stop) if (trig and stop) else None,
            "backtest": _bt(e.get("backtest")),
        })
    exits = []
    for x in _lst(plan.get("exits")):
        x = _dct(x)
        xid = code(x.get("id"), {"X1", "X2", "X3", "X4", "X5"})
        if xid:
            exits.append({"id": xid, "targets": [t for t in (_r(v, 2) for v in _lst(x.get("targets"))) if t is not None][:3]})
    ceil = next((x["targets"][0] for x in exits if x["id"] == "X5" and x["targets"]), None)
    counts = {s: sum(1 for e in entries if e["status"] == s) for s in ("live", "waiting", "not_applicable")}
    counts["n_rules"] = len(entries)
    counts["n_thin"] = sum(1 for e in entries if (e["backtest"] or {}).get("thin") and (e["backtest"] or {}).get("n"))
    counts["n_no_trades"] = sum(1 for e in entries if e["status"] != "not_applicable" and not (e["backtest"] or {}).get("n"))
    return {
        "entries": entries, "exits": exits, "status_counts": counts,
        "stop_level": _dct(facts.get("levels_now")).get("stop"),
        "time_stop_days": inum(plan.get("time_stop_days")) or Params().time_stop_days,
        "ceiling_exit_price": _r(ceil * Params().ceiling_exit, 2) if ceil else None,
    }


def _trade_log(analysis: dict) -> dict:
    trades = []
    for t in _lst(_dct(analysis.get("backtest")).get("trades")):
        t = _dct(t)
        rid, ed, xd = code(t.get("rule"), set(RULES)), iso(t.get("entry_date")), iso(t.get("exit_date"))
        reason, ret = code(t.get("exit_reason"), set(EXIT_REASONS)), fnum(t.get("ret_pct"))
        epx, xpx = fnum(t.get("entry_px")), fnum(t.get("exit_px"))
        if rid and ed and xd and reason and ret is not None and epx is not None and xpx is not None:
            trades.append({"rule": rid, "entry_date": ed, "entry_px": _r(epx, 2), "exit_date": xd, "exit_px": _r(xpx, 2),
                           "exit_reason": reason, "ret_pct": _r(ret, 1), "calendar_days": _days_between(ed, xd)})
    trades.sort(key=lambda t: (t["entry_date"], t["rule"]))
    out: dict = {"n": len(trades), "n_wins": sum(1 for t in trades if t["ret_pct"] > 0),
                 "by_reason": {r: sum(1 for t in trades if t["exit_reason"] == r) for r in EXIT_REASONS},
                 "by_rule": {r: sum(1 for t in trades if t["rule"] == r) for r in RULES},
                 "avg_ret_pct": _r(_mean([t["ret_pct"] for t in trades]), 1) if trades else None, "examples": []}
    if trades:
        picks = [trades[-1], max(trades, key=lambda t: t["ret_pct"]), min(trades, key=lambda t: t["ret_pct"])]
        seen, ex = set(), []
        for t in picks:
            k = (t["rule"], t["entry_date"])
            if k not in seen:
                seen.add(k)
                ex.append(t)
        out["examples"] = sorted(ex, key=lambda t: (t["entry_date"], t["rule"]))[:3]
    return out


def _common(symbol: str, as_of, n_days, start, end) -> dict:
    return {"currency": currency_for(symbol), "symbol": symbol, "as_of": as_of, "n_days": n_days,
            "window_start": start, "window_end": end, **teaching_constants()}


def build_analysis_digest(analysis: dict) -> dict:
    if not isinstance(analysis, dict):
        raise DigestError("The analysis should be a JSON object.")
    meta = _dct(analysis.get("meta"))
    cur = _dct(analysis.get("current"))
    rows = _rows(analysis.get("series"))
    symbol = clean_symbol(meta.get("symbol"))
    as_of = iso(cur.get("date")) or (rows[-1]["date"] if rows else None) or iso(meta.get("end"))
    n_days = inum(meta.get("n_days")) or len(rows) or None
    close = fnum(cur.get("close"))
    if close is None and rows:
        close = rows[-1]["close"]
    facts = story_facts(analysis, rows)
    common = _common(symbol, as_of, n_days, rows[0]["date"] if rows else iso(meta.get("start")),
                     rows[-1]["date"] if rows else iso(meta.get("end")))
    for k, src in (("has_ohlc", None), ("has_volume", "volume"), ("has_delivery", "delivery_pct"), ("has_deals", "bulk_cr")):
        if isinstance(meta.get(k), bool):
            common[k] = meta[k]
        elif k == "has_ohlc":
            common[k] = bool(rows) and _has(rows, "open") and _has(rows, "high") and _has(rows, "low")
        else:
            common[k] = bool(rows) and _has(rows, src)
    digest = {
        "kind": "analysis",
        "common": common,
        "current": {"date": iso(cur.get("date")), "close": _r(close, 2), "dd20_pct": _r(cur.get("dd20"), 1),
                    "vol_ratio": _r(cur.get("vol_ratio"), 2), "state": code(cur.get("state"), STATES),
                    "stance": code(cur.get("stance"), STANCES)},
        "risk": _risk(analysis),
        "levels": {
            "support": [{"price": _r(s.get("price"), 2), "touches": inum(s.get("touches"))}
                        for s in (_dct(x) for x in _lst(_dct(analysis.get("levels")).get("support"))) if fnum(s.get("price")) is not None][:4],
            "resistance": [{"price": _r(s.get("price"), 2), "touches": inum(s.get("touches"))}
                           for s in (_dct(x) for x in _lst(_dct(analysis.get("levels")).get("resistance"))) if fnum(s.get("price")) is not None][:4],
            "ceiling": _r(_dct(_dct(analysis.get("levels")).get("ceiling")).get("price"), 2),
        },
        "plan": _plan(analysis, close, facts),
        "worked_example": worked.worked_example(analysis),
        "trade_log": _trade_log(analysis),
        "story_facts": facts,
    }
    return fit(digest)


# ------------------------------------------------------------------ lab digest
def _stats(s) -> dict | None:
    s = _dct(s)
    if not s:
        return None
    wr = fnum(s.get("win_rate"))
    n = inum(s.get("n"))
    return {"n": n, "wins": inum(s.get("wins")), "win_rate_pct": _r(wr * 100, 1) if wr is not None else None,
            "median_ret_pct": _r(s.get("median_ret"), 1), "avg_ret_pct": _r(s.get("avg_ret"), 1),
            "best_pct": _r(s.get("best"), 1), "worst_pct": _r(s.get("worst"), 1),
            "avg_win_pct": _r(s.get("avg_win"), 1), "avg_loss_pct": _r(s.get("avg_loss"), 1),
            "profit_factor": _r(s.get("profit_factor"), 2), "max_drawdown_pct": _r(s.get("max_drawdown_pct"), 1),
            "time_in_market_pct": _r(s.get("time_in_market_pct"), 1), "total_return_pct": _r(s.get("total_return_pct"), 1),
            "thin": bool(s["thin"]) if isinstance(s.get("thin"), bool) else (n is not None and n < Params().thin_n)}


def _lab_equity(lab: dict) -> dict:
    rows = []
    for r in _lst(lab.get("equity")):
        r = _dct(r)
        d, s, b = iso(r.get("date")), fnum(r.get("strategy")), fnum(r.get("buy_hold"))
        if d and s is not None and b is not None:
            rows.append({"date": d, "s": s, "b": b, "dd": fnum(r.get("drawdown_pct")) or 0.0})
    if not rows:
        return {}
    peak = max(rows, key=lambda r: r["s"])
    trough = min(rows, key=lambda r: r["dd"])
    bpeak, bdd = rows[0]["b"], 0.0
    for r in rows:
        bpeak = max(bpeak, r["b"])
        bdd = min(bdd, (r["b"] / bpeak - 1) * 100)
    n = len(rows)
    return {
        "start_value": _r(rows[0]["s"], 1), "strategy_end": _r(rows[-1]["s"], 1), "buy_hold_end": _r(rows[-1]["b"], 1),
        "strategy_peak": {"date": peak["date"], "value": _r(peak["s"], 1)},
        "max_drop": {"date": trough["date"], "pct": _r(trough["dd"], 1)},
        "final_drop_pct": _r(rows[-1]["dd"], 1), "buy_hold_max_drop_pct": _r(bdd, 1),
        "buy_hold_return_pct": _r(rows[-1]["b"] - 100.0, 1),
        "checkpoints": ([{"date": rows[k]["date"], "strategy": _r(rows[k]["s"], 1), "buy_hold": _r(rows[k]["b"], 1)}
                         for k in (round(j * (n - 1) / 5) for j in range(1, 5))] if n >= 8 else []),
    }


def _lab_trades(lab: dict) -> dict:
    trades = []
    for t in _lst(lab.get("trades")):
        t = _dct(t)
        rid, ed, xd = code(t.get("rule"), set(RULES)), iso(t.get("entry_date")), iso(t.get("exit_date"))
        reason, net = code(t.get("exit_reason"), set(EXIT_REASONS)), fnum(t.get("ret_pct"))
        if rid and ed and xd and reason and net is not None:
            trades.append({"rule": rid, "entry_date": ed, "entry_px": _r(t.get("entry_px"), 2), "exit_date": xd,
                           "exit_px": _r(t.get("exit_px"), 2), "gross_ret_pct": _r(t.get("gross_ret_pct"), 1),
                           "cost_pct": _r(t.get("cost_pct"), 1), "ret_pct": _r(net, 1), "exit_reason": reason,
                           "days_held": inum(t.get("days_held")), "taken": t.get("taken") is not False})
    taken = [t for t in trades if t["taken"]]
    out: dict = {"n_total": len(trades), "n_taken": len(taken), "n_skipped": len(trades) - len(taken),
                 "by_reason": {r: sum(1 for t in taken if t["exit_reason"] == r) for r in EXIT_REASONS},
                 "avg_gross_ret_pct": None, "avg_net_ret_pct": None, "avg_cost_pct": None, "avg_days_held": None,
                 "first_entry_date": None, "last_exit_date": None, "best": None, "worst": None}
    if taken:
        gross = [t["gross_ret_pct"] for t in taken if t["gross_ret_pct"] is not None]
        cost = [t["cost_pct"] for t in taken if t["cost_pct"] is not None]
        days = [t["days_held"] for t in taken if t["days_held"] is not None]
        out.update(
            avg_gross_ret_pct=_r(_mean(gross), 1) if gross else None,
            avg_net_ret_pct=_r(_mean([t["ret_pct"] for t in taken]), 1),
            avg_cost_pct=_r(_mean(cost), 1) if cost else None,
            avg_days_held=_r(_mean(days), 1) if days else None,
            first_entry_date=min(t["entry_date"] for t in taken), last_exit_date=max(t["exit_date"] for t in taken),
            best=max(taken, key=lambda t: (t["ret_pct"], t["entry_date"])),
            worst=min(taken, key=lambda t: (t["ret_pct"], t["entry_date"])),
        )
    return out


def _lab_settings(lab: dict) -> dict:
    s = _dct(lab.get("settings"))
    ex, co = _dct(s.get("exits")), _dct(s.get("costs"))
    b, sl = fnum(co.get("brokerage_pct")), fnum(co.get("slippage_pct"))
    pf = fnum(s.get("position_frac"))
    from ..analysis.lab import OVERRIDES  # whitelist of tunable names (numbers only are copied)

    ov = {k: _r(v, 4) for k, v in _dct(s.get("entry_overrides")).items() if k in OVERRIDES and fnum(v) is not None}
    return {
        "rules": [r for r in _lst(s.get("rules")) if r in RULES],
        "stop_mode": code(ex.get("stop_mode"), {"rule", "fixed", "none"}),
        "fixed_stop_pct": _r(ex.get("fixed_stop_pct"), 1), "trail_pct": _r(ex.get("trail_pct"), 1),
        "time_stop_days": inum(ex.get("time_stop_days")),
        "targets_mode": code(ex.get("targets_mode"), {"resistance", "fixed"}),
        "target_steps_pct": [v for v in (_r(x, 1) for x in _lst(ex.get("target_steps_pct"))) if v is not None][:3],
        "brokerage_pct": _r(b, 2), "slippage_pct": _r(sl, 2),
        "round_trip_cost_pct": _r(2 * (b + sl), 2) if b is not None and sl is not None else None,
        "position_pct": _r(pf * 100, 0) if pf is not None else None,
        "entry_overrides": ov, "n_overrides": len(ov),
    }


def _lab_real(lab: dict) -> dict:
    sp = _dct(lab.get("split"))
    split = None
    if sp:
        split = {"verdict": code(sp.get("verdict"), {"similar", "weaker_later", "stronger_later", "too_few"}),
                 "boundary_date": iso(sp.get("boundary_date")),
                 "earlier": _stats(sp.get("earlier")), "later": _stats(sp.get("later"))}
    lk = _dct(lab.get("luck_check"))
    luck = None
    if lk:
        pctl = fnum(lk.get("percentile"))
        luck = {"runs": inum(lk.get("runs")), "rule_mean_ret_pct": _r(lk.get("rule_mean_ret"), 1),
                "random_median_mean_ret_pct": _r(lk.get("random_median_mean_ret"), 1), "percentile": _r(pctl, 0),
                "band": None if pctl is None else ("strong" if pctl >= 90 else ("some" if pctl >= 60 else "weak"))}
    se = _dct(lab.get("sensitivity"))
    sens = None
    if se:
        cells = [_dct(c) for c in _lst(se.get("cells"))]
        enough = [c for c in cells if (inum(c.get("n")) or 0) >= 3 and fnum(c.get("median_ret")) is not None]
        meds = [fnum(c["median_ret"]) for c in enough]
        sens = {"stable": bool(se.get("stable")) if isinstance(se.get("stable"), bool) else None,
                "n_cells": len(cells), "n_cells_with_trades": len(enough),
                "best_median_pct": _r(max(meds), 1) if meds else None, "worst_median_pct": _r(min(meds), 1) if meds else None,
                "share_positive_pct": _r(sum(1 for m in meds if m > 0) / len(meds) * 100, 0) if meds else None}
    return {"split": split, "luck": luck, "sensitivity": sens}


def build_lab_digest(lab: dict, analysis: dict | None = None, tries=None) -> dict:
    if not isinstance(lab, dict):
        raise DigestError("The lab result should be a JSON object.")
    analysis = analysis if isinstance(analysis, dict) else {}
    meta = _dct(analysis.get("meta"))
    win = _dct(lab.get("window"))
    symbol = clean_symbol(meta.get("symbol"))
    end = iso(win.get("end")) or iso(_dct(analysis.get("current")).get("date")) or iso(meta.get("end"))
    common = _common(symbol, end, inum(win.get("n_days")), iso(win.get("start")), end)
    common.update(lab_default_position_pct=33)
    summary = _stats(lab.get("summary"))
    by_rule = {}
    for rid, s in _dct(lab.get("by_rule")).items():
        if rid in RULES and _stats(s):
            by_rule[rid] = _stats(s)
    unavailable = []
    for u in _lst(lab.get("unavailable")):
        u = _dct(u)
        rid = code(u.get("rule"), set(RULES))
        if rid:
            unavailable.append({"rule": rid, "needs": [x for x in _lst(u.get("needs")) if x in NEEDS]})
    digest = {
        "kind": "lab", "common": common, "settings": _lab_settings(lab),
        "is_default": bool(lab.get("is_default")) if isinstance(lab.get("is_default"), bool) else None,
        "unavailable": unavailable, "summary": summary, "by_rule": by_rule,
        "equity": _lab_equity(lab), "trades": _lab_trades(lab), "real": _lab_real(lab),
        "warnings_count": len(_lst(lab.get("warnings"))),
        "tries": tries if isinstance(tries, int) and not isinstance(tries, bool) and 0 <= tries <= 100000 else None,
    }
    return fit(digest)


# ------------------------------------------------------------------ size cap, helpers
def dumps(digest: dict) -> str:
    return json.dumps(digest, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False)


def _trim_steps(d: dict):
    sf = d.get("story_facts")
    if isinstance(sf, dict):
        yield lambda: sf.update(flags=sf.get("flags", [])[-8:])
        yield lambda: sf.update(swing_legs=sf.get("swing_legs", [])[-4:])
        yield lambda: sf.update(flags=sf.get("flags", [])[-5:], state_runs=sf.get("state_runs", [])[-3:])
        yield lambda: d["trade_log"].update(examples=d["trade_log"].get("examples", [])[:2])
        yield lambda: sf.update(flags=sf.get("flags", [])[-3:], top_volume_days=sf.get("top_volume_days", [])[:1])
    yield lambda: d.get("real", {}).update(sensitivity=None)
    yield lambda: d.get("settings", {}).update(entry_overrides={})


def fit(digest: dict) -> dict:
    """Make the digest JSON-safe and keep it under MAX_BYTES by trimming the long lists."""
    digest = json.loads(dumps(_scrub(digest)))
    for step in _trim_steps(digest):
        if len(dumps(digest).encode()) <= MAX_BYTES:
            break
        step()
    return digest


def _scrub(o):
    """NaN/inf -> None and tuples -> lists, so allow_nan=False can never raise."""
    if isinstance(o, dict):
        return {str(k): _scrub(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_scrub(v) for v in o]
    if isinstance(o, float) and not math.isfinite(o):
        return None
    return o


def build(kind: str, analysis=None, lab=None, tries=None) -> dict:
    return build_analysis_digest(analysis) if kind == "analysis" else build_lab_digest(lab, analysis, tries)


def digest_dates(digest: dict) -> set[str]:
    out: set[str] = set()

    def walk(o):
        if isinstance(o, str):
            if iso(o) == o:
                out.add(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(digest)
    return out
