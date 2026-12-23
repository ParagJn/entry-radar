"""Entry detectors E1-E4. Each returns candidate entries using only data available at the signal day.

A candidate is {signal_idx, entry_idx, stop}: the signal is known at the close of `signal_idx` and the
position is opened at the close of the NEXT session (`entry_idx`), as PLAN.md requires.
A signal on the latest day has entry_idx == n (pending); the back-test skips it.
"""
from __future__ import annotations

import numpy as np

from .params import Params

RULES = {
    "E1": {"name": "Support starter", "size": "1/3", "needs": []},
    "E2": {"name": "Flush add", "size": "1/3", "needs": ["volume"]},
    "E3": {"name": "Quiet base then spark", "size": "1/3", "needs": ["volume"]},
    "E4": {"name": "Campaign start", "size": "1/3", "needs": ["delivery", "deals"]},
}


def e1_support(st: dict, c: float, p: Params) -> float | None:
    """Nearest support within e1_near of the close (a just-broken support counts too)."""
    cands = [s["price"] for s in st["supports"][:1]]
    for r in st["resistances"][:2]:
        if r["last_kind"] == "low":
            cands.append(r["price"])
    cands = [x for x in cands if abs(c / x - 1.0) <= p.e1_near]
    return min(cands, key=lambda x: abs(c / x - 1.0)) if cands else None


def e1_nearest_support(st: dict, c: float, p: Params) -> float | None:
    """Support to display as the trigger level when E1 is not live (nearest one below, else just above)."""
    live = e1_support(st, c, p)
    if live is not None:
        return live
    return st["supports"][0]["price"] if st["supports"] else None


def na_reason(rule: str, avail: dict) -> list[str]:
    """Which data is missing for the rule ([] means it can run)."""
    if rule == "E1":
        return []
    if not avail["has_volume"]:
        return ["volume"] if rule != "E4" else ["volume", "delivery", "deals"]
    if rule == "E4" and not (avail["has_delivery"] or avail["has_deals"]):
        return ["delivery", "deals"]
    return []


def detect(d, fl: dict, level_states: list[dict], avail: dict, p: Params) -> dict[str, list[dict]]:
    n = len(d)
    close = d["close"].to_numpy(float)
    open_ = d["open"].to_numpy(float)
    low_f = d["low_f"].to_numpy(float)
    vr = d["vol_ratio"].to_numpy(float)
    dd20 = d["dd20"].to_numpy(float)
    deliv = d["delivery_pct"].to_numpy(float)
    out: dict[str, list[dict]] = {"E1": [], "E2": [], "E3": [], "E4": []}

    # E1: rising edge of "within 1.5% of support and dd20 <= -12%"
    prev = False
    for i in range(n):
        sup = e1_support(level_states[i], close[i], p)
        cond = sup is not None and not np.isnan(dd20[i]) and dd20[i] <= p.e1_dd
        if cond and not prev:
            out["E1"].append({"signal_idx": i, "entry_idx": i + 1, "stop": sup * (1 - p.e1_stop)})
        prev = cond

    if avail["has_volume"]:
        # E2: flush day, then the next close must be above the flush low
        for s in np.flatnonzero(fl["flush"]):
            if s + 1 >= n:
                continue
            flush_low = min(low_f[s], close[s])
            if close[s + 1] > flush_low:
                out["E2"].append({"signal_idx": int(s), "entry_idx": int(s) + 1, "stop": flush_low * (1 - p.e2_stop)})

        # E3: first break of a quiet base (once per base)
        fired: set[int] = set()
        for i in range(n):
            b = fl["base_at"][i]
            if b is None or b["id"] in fired or i - b["end"] > p.e3_window or b["end"] >= i:
                continue
            if close[i] > b["hi"] * (1 + p.e3_break) and not np.isnan(vr[i]) and vr[i] >= p.e3_vol:
                fired.add(b["id"])
                out["E3"].append({"signal_idx": i, "entry_idx": i + 1, "stop": b["lo"] * (1 - p.e3_stop)})

        # E4: ignition backed by a bulk buy or by low delivery; buy next session if it does not gap away
        if avail["has_delivery"] or avail["has_deals"]:
            bulk = fl["bulk"]
            for s in np.flatnonzero(fl["ign"]):
                lo = max(0, s - p.e4_bulk_lookback)
                backed = bool(bulk[lo:s + 1].any()) or (not np.isnan(deliv[s]) and deliv[s] < p.low_deliv_pct)
                if not backed:
                    continue
                if s + 1 >= n:  # signal on the latest day: the open is not known yet (pending)
                    nxt_open = close[s]
                else:
                    nxt_open = open_[s + 1] if not np.isnan(open_[s + 1]) else close[s + 1]
                if nxt_open <= close[s] * (1 + p.e4_open_max):
                    pre = close[s - 1] if s > 0 else close[s]
                    out["E4"].append({"signal_idx": int(s), "entry_idx": int(s) + 1, "stop": pre * (1 - p.e4_stop)})
    return out
