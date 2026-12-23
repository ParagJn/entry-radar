"""Support / resistance / ceiling from confirmed swing pivots (causal)."""
from __future__ import annotations

import numpy as np

from .params import Params

LOOKBACK = 300


def cluster(prices: list[float], tol: float) -> list[tuple[float, int, list[int]]]:
    """Chain-cluster sorted prices; returns [(mean_price, count, member_indexes)]."""
    order = sorted(range(len(prices)), key=lambda k: prices[k])
    out: list[tuple[float, int, list[int]]] = []
    cur: list[int] = []
    total = 0.0
    for k in order:
        px = prices[k]
        if cur and abs(px / (total / len(cur)) - 1.0) <= tol:
            cur.append(k)
            total += px
        else:
            if cur:
                out.append((total / len(cur), len(cur), cur))
            cur, total = [k], px
    if cur:
        out.append((total / len(cur), len(cur), cur))
    return out


def level_state(close: np.ndarray, hi60: np.ndarray, lo60: np.ndarray, pivots: list[dict], p: Params) -> list[dict]:
    """For each day i: supports (descending, nearest first), resistances (ascending), ceiling price/None.
    Uses only pivots confirmed on or before i."""
    n = len(close)
    piv = sorted(pivots, key=lambda x: x["conf"])
    out: list[dict] = []
    pi = 0
    known: list[dict] = []
    for i in range(n):
        while pi < len(piv) and piv[pi]["conf"] <= i:
            known.append(piv[pi])
            pi += 1
        c = float(close[i])
        pts = [pv for pv in known if pv["idx"] >= i - LOOKBACK]
        supports: list[dict] = []
        resistances: list[dict] = []
        if pts:
            for mean, cnt, members in cluster([pv["px"] for pv in pts], p.level_tol):
                latest = max((pts[m] for m in members), key=lambda x: x["idx"])
                item = {"price": mean, "pivots": cnt, "last_idx": latest["idx"], "last_kind": latest["kind"]}
                if mean < c * 0.999:
                    supports.append(item)
                elif mean > c * 1.001:
                    resistances.append(item)
        if not supports and not np.isnan(lo60[i]) and lo60[i] < c * 0.999:
            supports.append({"price": float(lo60[i]), "pivots": 1, "last_idx": None, "last_kind": "low"})
        if not resistances and not np.isnan(hi60[i]) and hi60[i] > c * 1.001:
            resistances.append({"price": float(hi60[i]), "pivots": 1, "last_idx": None, "last_kind": "high"})
        supports.sort(key=lambda x: -x["price"])
        resistances.sort(key=lambda x: x["price"])
        # ceiling: repeated swing tops within ceil_tol, still at/above (98% of) the close
        ceiling = None
        highs = [pv["px"] for pv in pts if pv["kind"] == "high"]
        if len(highs) >= 2:
            cands = [(m, cnt) for m, cnt, _ in cluster(highs, p.ceil_tol) if cnt >= 2 and m >= c * 0.98]
            if cands:
                m, cnt = min(cands, key=lambda x: x[0])
                ceiling = {"price": m, "tops": cnt}
        out.append({"supports": supports, "resistances": resistances, "ceiling": ceiling})
    return out


def _fmt_day(ts) -> str:
    return f"{ts.strftime('%b')} {ts.day}"


def output_levels(d, state: dict, close: np.ndarray, p: Params) -> dict:
    """Public `levels` block for the latest day, with touch counts from closes."""
    n = len(close)
    dates = d["date"]

    def touches(price: float, pivot_cnt: int) -> int:
        near = np.abs(close / price - 1.0) <= p.level_tol / 2
        events = 0
        last = -10**9
        for i in np.flatnonzero(near):
            if i - last >= 3:
                events += 1
            last = i
        return max(pivot_cnt, events)

    def label(item: dict, side: str) -> str:
        if item["last_idx"] is None:
            return f"60-day {'low' if side == 'support' else 'high'}"
        base = f"{_fmt_day(dates.iloc[item['last_idx']])} {item['last_kind']}"
        return base if item["pivots"] <= 1 else f"{base} (+{item['pivots']-1} nearby)"

    sup = [{"price": round(s["price"], 2), "touches": int(touches(s["price"], s["pivots"])), "label": label(s, "support")}
           for s in state["supports"][: p.max_levels]]
    res = [{"price": round(r["price"], 2), "touches": int(touches(r["price"], r["pivots"])), "label": label(r, "resistance")}
           for r in state["resistances"][: p.max_levels]]
    ceil = state["ceiling"]
    ceiling = None
    if ceil:
        ceiling = {"price": round(ceil["price"], 2), "label": f"{ceil['tops']} tops near {ceil['price']:.0f}"}
    return {"support": sup, "resistance": res, "ceiling": ceiling}
