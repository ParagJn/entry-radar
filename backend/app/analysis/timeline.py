"""Walk-forward per-day state and buy/sell/stop levels (drives the replay animation)."""
from __future__ import annotations

import numpy as np

from .params import Params
from .rules import e1_nearest_support


def _r(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 2)


def day_zones(i: int, d_arrays: dict, fl: dict, st: dict, state: str, ign_last: int, flush_last: int, p: Params) -> dict:
    """Buy zone, sell zone and stop for day i given the state. Uses data up to i only."""
    close = d_arrays["close"]
    low_f = d_arrays["low_f"]
    c = float(close[i])
    buy_lo = buy_hi = stop = None
    kind = None
    if state == "FLUSH" and flush_last >= 0:
        fl_low = min(low_f[flush_last], close[flush_last])
        buy_lo, buy_hi = fl_low, fl_low * (1 + p.flush_zone_up)
        stop = fl_low * (1 - p.e2_stop)
        kind = "flush"
    elif state == "QUIET_BASE":
        b = fl["base_at"][i]
        buy_lo = b["hi"] * (1 + p.e3_break)
        buy_hi = buy_lo * (1 + p.base_zone_up)
        stop = b["lo"] * (1 - p.e3_stop)
        kind = "base"
    elif state in ("IGNITION", "CAMPAIGN") and ign_last >= 0:
        pre = close[ign_last - 1] if ign_last > 0 else close[ign_last]
        stop = pre * (1 - p.e4_stop)
        kind = "ignition"
    elif state == "NEUTRAL":
        sup = e1_nearest_support(st, c, p)
        if sup is not None:
            buy_lo, buy_hi = sup * (1 - p.support_band), sup * (1 + p.support_band)
            stop = sup * (1 - p.e1_stop)
            kind = "support"

    sell_lo = sell_hi = None
    res = st["resistances"]
    ceil = st["ceiling"]["price"] if st["ceiling"] else None
    r1 = res[0]["price"] if res else None
    if ceil is not None and (r1 is None or ceil <= r1 * 1.02):
        sell_lo, sell_hi = ceil * p.ceiling_exit, ceil
    elif r1 is not None:
        sell_lo, sell_hi = r1 * (1 - p.sell_band), r1 * (1 + p.sell_band)
    return {"buy_lo": buy_lo, "buy_hi": buy_hi, "sell_lo": sell_lo, "sell_hi": sell_hi, "stop": stop, "kind": kind}


def states_and_zones(d, fl: dict, level_states: list[dict], p: Params) -> tuple[list[dict], list[str]]:
    n = len(d)
    arrays = {"close": d["close"].to_numpy(float), "low_f": d["low_f"].to_numpy(float)}
    close = arrays["close"]
    ign = fl["ign"]
    flush = fl["flush"]
    bulk = fl["bulk"]
    w = p.campaign_days
    cs_ign = np.concatenate([[0], np.cumsum(ign)])
    cs_bulk = np.concatenate([[0], np.cumsum(bulk)])
    rows, states = [], []
    ign_last = flush_last = -1
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()
    for i in range(n):
        if ign[i]:
            ign_last = i
        if flush[i]:
            flush_last = i
        lo = max(0, i - w + 1)
        ign_cnt = int(cs_ign[i + 1] - cs_ign[lo])
        bulk_cnt = int(cs_bulk[i + 1] - cs_bulk[lo])
        a = i - ign_last if ign_last >= 0 else None
        fade_now = a is not None and 2 <= a <= p.fading_days and close[i] < close[ign_last]
        b = fl["base_at"][i]
        if a is not None and a <= p.campaign_days and (bulk_cnt >= 2 or ign_cnt >= 2) and not fade_now:
            state = "CAMPAIGN"
        elif a is not None and a <= p.ignition_state_days:
            state = "FADING" if fade_now else "IGNITION"
        elif flush_last >= 0 and i - flush_last <= p.flush_state_days:
            state = "FLUSH"
        elif b is not None and (b["active"] or i - b["end"] <= 5) and close[i] < b["hi"] * (1 + p.e3_break):
            state = "QUIET_BASE"
        else:
            state = "NEUTRAL"
        z = day_zones(i, arrays, fl, level_states[i], state, ign_last, flush_last, p)
        z.update(date=dates[i], state=state)
        rows.append(z)
        states.append(state)
    return rows, states


def public_rows(rows: list[dict]) -> list[dict]:
    return [{"date": r["date"], "buy_lo": _r(r["buy_lo"]), "buy_hi": _r(r["buy_hi"]),
             "sell_lo": _r(r["sell_lo"]), "sell_hi": _r(r["sell_hi"]), "stop": _r(r["stop"]),
             "state": r["state"]} for r in rows]
