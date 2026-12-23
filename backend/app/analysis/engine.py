"""Entry Radar analysis engine: a coordinator over small specialists.

features -> swings -> flags -> levels -> rules / back-test -> timeline -> risk -> plan / current.
Pure pandas/numpy, no network. Output is JSON-serialisable (plain floats/ints/str, NaN -> None).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import backtest as bt
from . import flags as flags_mod
from . import levels as levels_mod
from . import risk as risk_mod
from . import rules as rules_mod
from . import swings as swings_mod
from . import timeline as tl_mod
from .features import prepare
from .params import Params

__all__ = ["analyze", "Params"]

STATE_WORDS = {
    "NEUTRAL": "no special pattern",
    "QUIET_BASE": "a quiet low-volume base",
    "FLUSH": "a recent heavy-volume flush",
    "IGNITION": "a recent ignition day",
    "FADING": "a fading spike",
    "CAMPAIGN": "a possible campaign pattern",
}


# ----------------------------------------------------------------------------- helpers
def _num(x, nd=2):
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, nd)


def _sanitize(o):
    """Recursively convert numpy types to plain Python and NaN/inf to None."""
    if isinstance(o, dict):
        return {str(k): _sanitize(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_sanitize(v) for v in o]
    if isinstance(o, (np.bool_, bool)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        v = float(o)
        return None if (math.isnan(v) or math.isinf(v)) else v
    if isinstance(o, (pd.Timestamp,)):
        return o.strftime("%Y-%m-%d")
    return o


def _px(x) -> str:
    return f"{x:,.2f}" if x < 1000 else f"{x:,.0f}"


def _series(d: pd.DataFrame) -> list[dict]:
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()
    cols = {c: d[c].to_numpy(float) for c in
            ("open", "high", "low", "close", "volume", "delivery_pct", "bulk_cr", "ma20", "ma50", "vol_ratio", "dd20")}
    out = []
    for i, dt in enumerate(dates):
        row = {"date": dt}
        for c, arr in cols.items():
            v = arr[i]
            if np.isnan(v):
                row[c] = None
            elif c == "volume":
                row[c] = int(round(v))
            else:
                row[c] = round(float(v), 4 if c in ("vol_ratio",) else 2)
        out.append(row)
    return out


def _empty(d: pd.DataFrame | None, p: Params, reason: str) -> dict:
    series = _series(_pad(d)) if d is not None and len(d) else []
    last = series[-1] if series else {}
    return {
        "series": series, "swings": [], "flags": [],
        "levels": {"support": [], "resistance": [], "ceiling": None},
        "timeline": [],
        "current": {"date": last.get("date"), "close": last.get("close"), "dd20": last.get("dd20"),
                    "vol_ratio": last.get("vol_ratio"), "state": "NEUTRAL", "stance": "WAIT", "headline": reason},
        "plan": {"entries": [], "exits": [], "stop_rule": "", "time_stop_days": p.time_stop_days},
        "backtest": {"trades": []},
        "risk": {"score": 0, "label": "Low", "components": []},
    }


def _pad(d: pd.DataFrame) -> pd.DataFrame:
    for c in ("ma20", "ma50", "vol_ratio", "dd20"):
        if c not in d.columns:
            d = d.assign(**{c: np.nan})
    return d


# ----------------------------------------------------------------------------- plan
def _e1_live(st: dict, close: float, dd20: float, p: Params) -> tuple[bool, float | None]:
    sup = rules_mod.e1_support(st, close, p)
    return (sup is not None and not np.isnan(dd20) and dd20 <= p.e1_dd), sup


def _build_plan(d, fl, lvl_states, cands, trades_by_rule, avail, p, zones_last, state_last):
    n = len(d)
    i = n - 1
    close = d["close"].to_numpy(float)
    low_f = d["low_f"].to_numpy(float)
    vr = d["vol_ratio"].to_numpy(float)
    dd20 = d["dd20"].to_numpy(float)
    c = float(close[i])
    st = lvl_states[i]
    prev_close = float(close[i - 1]) if i > 0 else c
    lo20 = float(d["lo20"].iloc[i])
    base = fl["base_at"][i]

    def stats_for(rid):
        return bt.stats([t["ret_pct"] for t in trades_by_rule.get(rid, [])], p)

    entries = []

    # E1 -------------------------------------------------------------------------
    live1, sup_live = _e1_live(st, c, float(dd20[i]), p)
    sup_show = sup_live if sup_live is not None else rules_mod.e1_nearest_support(st, c, p)
    if sup_show is not None:
        e1_stop = sup_show * (1 - p.e1_stop)
        rule = (f"Buy a starter (1/3 size) when the close is within {p.e1_near*100:.1f}% of support {_px(sup_show)} "
                f"and the stock is at least {abs(p.e1_dd):.0f}% below its 20-day high; stop {_px(e1_stop)} "
                f"({p.e1_stop*100:.0f}% under support).")
    else:
        e1_stop = None
        rule = ("Buy a starter (1/3 size) when the close is within "
                f"{p.e1_near*100:.1f}% of a support level and the stock is {abs(p.e1_dd):.0f}%+ below its 20-day high. "
                "No support level is available yet.")
    entries.append({"id": "E1", "name": rules_mod.RULES["E1"]["name"], "rule": rule,
                    "trigger_price": _num(sup_show), "stop": _num(e1_stop), "size": "1/3",
                    "status": "live" if live1 else "waiting", "needs": [], "backtest": stats_for("E1")})

    # E2 -------------------------------------------------------------------------
    need2 = rules_mod.na_reason("E2", avail)
    if need2:
        entries.append({"id": "E2", "name": rules_mod.RULES["E2"]["name"],
                        "rule": "Needs volume data: buy the session after a heavy-volume flush if the close holds above the flush low.",
                        "trigger_price": None, "stop": None, "size": "1/3", "status": "not_applicable",
                        "needs": need2, "backtest": stats_for("E2")})
    else:
        cl = [x for x in cands["E2"] if x["entry_idx"] >= i]
        flush_today = bool(fl["flush"][i])
        if cl:
            x = cl[-1]
            s_i = x["signal_idx"]
            fl_low = min(low_f[s_i], close[s_i])
            rule = (f"Flush on {d['date'].iloc[s_i].strftime('%Y-%m-%d')} and the close held above the flush low {_px(fl_low)}: "
                    f"buy next session (1/3 size); stop {_px(x['stop'])}.")
            e2 = {"trigger_price": _num(fl_low), "stop": _num(x["stop"]), "status": "live"}
        elif flush_today:
            fl_low = min(low_f[i], close[i])
            rule = (f"Flush today. If the next close stays above the flush low {_px(fl_low)}, buy (1/3 size); "
                    f"stop {_px(fl_low * (1 - p.e2_stop))}.")
            e2 = {"trigger_price": _num(fl_low), "stop": _num(fl_low * (1 - p.e2_stop)), "status": "live"}
        else:
            trig = prev_close * (1 + p.flush_ret)
            rule = (f"If a close falls below {_px(trig)} ({abs(p.flush_ret)*100:.0f}%+ drop) on at least {p.flush_vol:.1f}x normal volume, "
                    "wait one session and buy (1/3 size) only if the close holds above that day's low; stop 1% under the flush low.")
            e2 = {"trigger_price": _num(trig), "stop": None, "status": "waiting"}
        entries.append({"id": "E2", "name": rules_mod.RULES["E2"]["name"], "rule": rule, "size": "1/3",
                        "needs": [], "backtest": stats_for("E2"), **e2})

    # E3 -------------------------------------------------------------------------
    need3 = rules_mod.na_reason("E3", avail)
    if need3:
        entries.append({"id": "E3", "name": rules_mod.RULES["E3"]["name"],
                        "rule": "Needs volume data: buy a close above a quiet base high on rising volume.",
                        "trigger_price": None, "stop": None, "size": "1/3", "status": "not_applicable",
                        "needs": need3, "backtest": stats_for("E3")})
    else:
        base_ok = base is not None and (base["active"] or i - base["end"] <= p.e3_window)
        if base_ok:
            trig = base["hi"] * (1 + p.e3_break)
            stop = base["lo"] * (1 - p.e3_stop)
            rule = (f"Buy a close above {_px(trig)} on at least {p.e3_vol:.1f}x volume; stop {_px(stop)} "
                    f"(base range {_px(base['lo'])} to {_px(base['hi'])}).")
            live = bool(cands["E3"] and cands["E3"][-1]["signal_idx"] == i)
            entries.append({"id": "E3", "name": rules_mod.RULES["E3"]["name"], "rule": rule,
                            "trigger_price": _num(trig), "stop": _num(stop), "size": "1/3",
                            "status": "live" if live else "waiting", "needs": [], "backtest": stats_for("E3")})
        else:
            rule = (f"Wait for {p.base_min_days}+ closes on under {p.base_vol:.1f}x volume within {p.base_near_low*100:.0f}% of the "
                    f"20-day low ({_px(lo20)}); then buy a close {p.e3_break*100:.0f}% above the base high on at least "
                    f"{p.e3_vol:.1f}x volume, stop 1% under the base low.")
            entries.append({"id": "E3", "name": rules_mod.RULES["E3"]["name"], "rule": rule, "trigger_price": None,
                            "stop": None, "size": "1/3", "status": "waiting", "needs": [], "backtest": stats_for("E3")})

    # E4 -------------------------------------------------------------------------
    need4 = rules_mod.na_reason("E4", avail)
    if need4:
        entries.append({"id": "E4", "name": rules_mod.RULES["E4"]["name"],
                        "rule": ("Needs delivery % and/or bulk-deal data (upload a CSV that has them): buy the session after an "
                                 f"ignition day backed by a bulk buy or delivery under {p.low_deliv_pct:.0f}%."),
                        "trigger_price": None, "stop": None, "size": "1/3", "status": "not_applicable",
                        "needs": need4, "backtest": stats_for("E4")})
    else:
        trig = prev_close * (1 + p.ign_ret)
        cl = [x for x in cands["E4"] if x["entry_idx"] >= i]
        if cl:
            x = cl[-1]
            s_i = x["signal_idx"]
            rule = (f"Ignition on {d['date'].iloc[s_i].strftime('%Y-%m-%d')} with bulk buying or low delivery: buy next session "
                    f"(1/3 size) if it opens within {p.e4_open_max*100:.0f}% of {_px(close[s_i])}; stop {_px(x['stop'])}.")
            e4 = {"trigger_price": _num(close[s_i]), "stop": _num(x["stop"]), "status": "live"}
        else:
            rule = (f"Buy the session after an ignition day (close above {_px(trig)} on at least {p.ign_vol:.0f}x volume) that is backed "
                    f"by a bulk buy of {p.bulk_cr:.0f} Cr+ or delivery under {p.low_deliv_pct:.0f}%, if it opens within "
                    f"{p.e4_open_max*100:.0f}% of the spike close; stop 2% under the pre-spike close.")
            e4 = {"trigger_price": _num(trig), "stop": None, "status": "waiting"}
        entries.append({"id": "E4", "name": rules_mod.RULES["E4"]["name"], "rule": rule, "size": "1/3",
                        "needs": [], "backtest": stats_for("E4"), **e4})

    # exits ------------------------------------------------------------------------
    targets = bt.build_targets(c, [r["price"] for r in st["resistances"]], p)
    ceil = st["ceiling"]["price"] if st["ceiling"] else None
    exits = [{
        "id": "X1", "name": "Scale out at resistance",
        "rule": ("Sell 1/3 at each of the first three resistance levels above entry: "
                 + ", ".join(_px(t) for t in targets) + ".") if targets else "No resistance level above the price yet.",
        "targets": [_num(t) for t in targets],
    }, {
        "id": "X2", "name": "Campaign bulk-buy exit",
        "rule": ("On campaign-pattern trades, sell 1/3 on each further bulk-buy day (the buyer's activity is the signal)."
                 if avail["has_deals"] else "Bulk-deal data not available for this source; this exit applies only when a CSV supplies it."),
        "targets": [],
    }, {
        "id": "X3", "name": "Trailing stop",
        "rule": f"Sell everything if the close falls {p.trail_pct*100:.0f}% below the highest close since entry.",
        "targets": [],
    }, {
        "id": "X4", "name": "Time stop",
        "rule": f"Exit after {p.time_stop_days} sessions whatever the result; these patterns are short-lived.",
        "targets": [],
    }, {
        "id": "X5", "name": "Ceiling zone",
        "rule": (f"Never hold through the ceiling: exit by {_px(ceil * p.ceiling_exit)} to {_px(ceil)} (repeated tops near {_px(ceil)})."
                 if ceil else "No repeated ceiling detected; use the resistance targets."),
        "targets": [_num(ceil)] if ceil else [],
    }]

    # stop rule ------------------------------------------------------------------
    stop_px = zones_last["stop"]
    if stop_px is None:
        sup = st["supports"][0]["price"] if st["supports"] else None
        stop_px = sup * (1 - p.e1_stop) if sup else None
    stop_rule = (f"Exit on a close below {_px(stop_px)}." if stop_px else "Exit on a close below the entry rule's stop.")
    return {"entries": entries, "exits": exits, "stop_rule": stop_rule, "time_stop_days": p.time_stop_days}


# ----------------------------------------------------------------------------- current / stance
def _build_current(d, fl, lvl_states, plan, state_last, zones_last, p):
    i = len(d) - 1
    c = float(d["close"].iloc[i])
    dd = d["dd20"].iloc[i]
    vr = d["vol_ratio"].iloc[i]
    sell_lo, sell_hi = zones_last["sell_lo"], zones_last["sell_hi"]
    by_id = {e["id"]: e for e in plan["entries"]}
    live = [e for e in plan["entries"] if e["status"] == "live"]
    live_nonsup = [e for e in live if e["id"] != "E1"]

    in_sell = sell_lo is not None and c >= sell_lo
    ceil_today = bool(fl["reject"][i])
    dd_txt = f"{abs(dd):.1f}% below its 20-day high" if not np.isnan(dd) and dd < -0.05 else "at its 20-day high"

    if in_sell or ceil_today:
        stance = "SELL_ZONE"
        if ceil_today:
            headline = f"SELL zone: price was just rejected from a ceiling near {_px(sell_hi or c)}; avoid fresh buying here."
        else:
            headline = (f"SELL zone: close {_px(c)} is inside the resistance/ceiling band {_px(sell_lo)} to {_px(sell_hi)}; "
                        "take profits on existing positions rather than adding.")
    elif live_nonsup:
        stance = "BUY_TRIGGERED"
        e = live_nonsup[0]
        headline = f"BUY trigger: {e['name']} ({e['id']}) conditions are met. {e['rule']}"
    elif by_id.get("E1", {}).get("status") == "live":
        stance = "STARTER"
        e = by_id["E1"]
        headline = (f"STARTER: close {_px(c)} is near support {_px(e['trigger_price'])} and the stock is {dd_txt}. "
                    f"A small 1/3 starter fits the plan, stop {_px(e['stop'])}.")
    else:
        stance = "WAIT"
        why = []
        if state_last == "FADING":
            why.append("a recent spike is fading, which is a classic pump-fade pattern")
        elif state_last == "IGNITION":
            why.append("an ignition day just printed and chasing it is the highest-risk entry")
        elif state_last == "CAMPAIGN":
            why.append("repeated spikes or bulk buying suggest a campaign pattern; wait for a pullback")
        elif state_last == "QUIET_BASE":
            b = fl["base_at"][i]
            why.append(f"a quiet base is forming; wait for a close above {_px(b['hi'] * (1 + p.e3_break))} on volume")
        elif state_last == "FLUSH":
            why.append("a flush just happened; wait one session to see whether the flush low holds")
        sup = rules_mod.e1_nearest_support(lvl_states[i], c, p)
        if sup is not None and not why:
            why.append(f"price is {abs((c / sup - 1) * 100):.1f}% from support {_px(sup)} and {dd_txt}, no entry rule is met")
        if not why:
            why.append(f"price is {dd_txt} and no entry rule is met")
        headline = f"WAIT: close {_px(c)}; " + why[0] + "."
    return {"date": d["date"].iloc[i].strftime("%Y-%m-%d"), "close": _num(c), "dd20": _num(dd),
            "vol_ratio": _num(vr, 2), "state": state_last, "stance": stance, "headline": headline}


# ----------------------------------------------------------------------------- main
def analyze(df: pd.DataFrame, params: Params | None = None) -> dict:
    p = params or Params()
    try:
        d, avail = prepare(df, p)
    except ValueError:
        return _sanitize(_empty(None, p, "Not enough data: the input needs `date` and `close` columns."))
    n = len(d)
    if n < p.min_rows:
        return _sanitize(_empty(d, p, f"Not enough data: {n} usable rows, at least {p.min_rows} are needed for pattern analysis."))

    close = d["close"].to_numpy(float)
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()

    # specialists
    piv_main, fin_main = swings_mod.zigzag(close, p.swing_pct)
    swings = swings_mod.swing_legs(close, dates, piv_main, fin_main, p.swing_pct)
    piv_lvl, _ = swings_mod.zigzag(close, p.level_swing_pct)
    fl = flags_mod.compute_flags(d, p, avail, piv_lvl)
    lvl_states = levels_mod.level_state(close, d["hi60"].to_numpy(float), d["lo60"].to_numpy(float), piv_lvl, p)
    levels = levels_mod.output_levels(d, lvl_states[-1], close, p)
    cands = rules_mod.detect(d, fl, lvl_states, avail, p)

    trades_by_rule: dict[str, list[dict]] = {}
    trades_out: list[dict] = []
    for rid, cl in cands.items():
        tr = bt.run_rule(close, cl, lvl_states, fl["bulk"], rid == "E4", p)
        trades_by_rule[rid] = tr
        for t in tr:
            trades_out.append({"rule": rid, "entry_date": dates[t["entry_idx"]], "entry_px": _num(t["entry_px"]),
                               "exit_date": dates[t["exit_idx"]], "exit_px": _num(t["exit_px"]),
                               "ret_pct": _num(t["ret_pct"]), "exit_reason": t["exit_reason"]})
    trades_out.sort(key=lambda t: (t["entry_date"], t["rule"]))

    rows, states = tl_mod.states_and_zones(d, fl, lvl_states, p)
    timeline = tl_mod.public_rows(rows)
    plan = _build_plan(d, fl, lvl_states, cands, trades_by_rule, avail, p, rows[-1], states[-1])
    current = _build_current(d, fl, lvl_states, plan, states[-1], rows[-1], p)
    risk = risk_mod.compute_risk(d, fl, avail, p)
    risk["components"] = [{"name": c["name"], "value": c["value"], "points": c["points"]} for c in risk["components"]]

    return _sanitize({
        "series": _series(d),
        "swings": swings,
        "flags": fl["flags"],
        "levels": levels,
        "timeline": timeline,
        "current": current,
        "plan": plan,
        "backtest": {"trades": trades_out},
        "risk": risk,
    })
