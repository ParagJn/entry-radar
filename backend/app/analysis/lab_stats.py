"""Statistics and honesty checks for the Backtest Lab: stats block, earlier-vs-later split,
random-entry "luck" check and the sensitivity grid. Pure numpy/pandas, no I/O.

All returns are PERCENT. Everything here describes the past; nothing predicts.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from . import backtest as bt
from .params import Params

THIN_N = 8
LUCK_RUNS = 300
LUCK_SEED = 20260101  # fixed: the luck check must give the same answer every time
SENS_X = [4.0, 5.5, 7.0, 9.0, 12.0]  # trailing stop %
SENS_Y = [5, 7, 10, 15, 20]          # time stop days


def _r(x, nd=2):
    return None if x is None else round(float(x), nd) + 0.0  # + 0.0 turns -0.0 into 0.0


def trade_stats(rets: list[float], thin_n: int = THIN_N) -> dict:
    """The Stats block for a list of net returns (percent). Portfolio fields are filled in by the caller."""
    n = len(rets)
    out = {"n": n, "wins": 0, "win_rate": None, "median_ret": None, "avg_ret": None, "best": None, "worst": None,
           "avg_win": None, "avg_loss": None, "expectancy": None, "profit_factor": None,
           "max_drawdown_pct": None, "time_in_market_pct": None, "total_return_pct": None, "thin": n < thin_n}
    if n == 0:
        return out
    a = np.asarray(rets, float)
    wins, losses = a[a > 0], a[a < 0]
    out.update(
        wins=int((a > 0).sum()), win_rate=round(float((a > 0).mean()), 3),
        median_ret=_r(np.median(a)), avg_ret=_r(a.mean()), best=_r(a.max()), worst=_r(a.min()),
        avg_win=_r(wins.mean()) if len(wins) else None, avg_loss=_r(losses.mean()) if len(losses) else None,
        expectancy=_r(a.mean()),
        profit_factor=_r(wins.sum() / abs(losses.sum())) if len(losses) and losses.sum() != 0 else None,
    )
    return out


# ----------------------------------------------------------------------------- split
def split_check(taken: list[dict]) -> dict:
    """Earlier (first 70%) vs later (rest) halves of the taken trades, ordered by entry date.
    Each trade needs `entry_date`, `entry_idx` (for stable ordering) and `ret_pct`."""
    if len(taken) < 10:
        return {"boundary_date": None, "earlier": None, "later": None, "verdict": "too_few",
                "message": "Too few trades to compare the earlier and later halves."}
    order = sorted(taken, key=lambda t: (t["entry_date"], t.get("entry_idx", 0), t.get("rule", "")))
    k = max(1, min(len(order) - 1, int(len(order) * 0.7 + 1e-9)))
    earlier, later = order[:k], order[k:]
    se = trade_stats([t["ret_pct"] for t in earlier])
    sl = trade_stats([t["ret_pct"] for t in later])
    if sl["median_ret"] < se["median_ret"] - 1.0 and sl["win_rate"] < se["win_rate"] - 0.15:
        verdict = "weaker_later"
        msg = "The rule did noticeably worse in the later part, a common sign it was fitted to the past."
    elif sl["median_ret"] > se["median_ret"] + 1.0 and sl["win_rate"] > se["win_rate"] + 0.15:
        verdict = "stronger_later"
        msg = ("The rule did noticeably better in the later part. That is encouraging, "
               "but it could also be a lucky stretch.")
    else:
        verdict = "similar"
        msg = "The earlier and later parts look similar, which is a good sign the result is not one lucky stretch."
    return {"boundary_date": later[0]["entry_date"], "earlier": se, "later": sl, "verdict": verdict, "message": msg}


# ----------------------------------------------------------------------------- luck check
def luck_message(percentile: float) -> str:
    if percentile >= 90:
        return "Better than 9 out of 10 random-entry runs: not proof, but it beats plain luck on this stock."
    if percentile >= 60:
        return "Somewhat better than random, not convincing."
    return "Not clearly better than picking days at random."


def luck_check(close, level_states: list[dict], real: list[dict], p: Params, *, stop_mode: str = "rule",
               fixed_stop_pct: float | None = None, fixed_targets_pct=None, cost_pct: float = 0.0,
               runs: int = LUCK_RUNS, seed: int = LUCK_SEED) -> dict | None:
    """Compare the real mean net return with `runs` sets of randomly chosen, non-overlapping entry days.

    `real` = taken trades (need entry_idx, entry_px, stop, ret_pct). Random trades use the same exit
    settings; with stop_mode="rule" the stop sits the median real stop distance below entry."""
    k = len(real)
    if k < 3:
        return None
    n = len(close)
    real_mean = float(np.mean([t["ret_pct"] for t in real]))
    dists = [(t.get("entry_px_raw", t["entry_px"]) - t["stop"]) / t.get("entry_px_raw", t["entry_px"]) * 100.0
             for t in real if t.get("stop") is not None]
    med_dist = max(0.1, float(np.median(dists))) if dists else None

    cache: dict[int, dict | None] = {}

    def sim(i: int):
        if i not in cache:
            stop = None
            if stop_mode == "rule" and med_dist is not None:
                stop = float(close[i]) * (1 - med_dist / 100.0)
            cache[i] = bt.simulate_at(close, i, stop, level_states[i], None, p, stop_mode=stop_mode,
                                      fixed_stop_pct=fixed_stop_pct, fixed_targets_pct=fixed_targets_pct)
        return cache[i]

    lo = min(t["entry_idx"] for t in real)
    pool = np.array([i for i in range(lo, n - 1) if sim(i) is not None], dtype=int)
    if len(pool) == 0:
        return None
    rng = np.random.default_rng(seed)
    means: list[float] = []
    for _ in range(runs):
        taken: list[tuple[int, int]] = []
        rets: list[float] = []
        for i in rng.permutation(pool):
            tr = sim(int(i))
            e0, e1 = tr["entry_idx"], tr["exit_idx"]
            if any(e0 <= b and a <= e1 for a, b in taken):
                continue
            taken.append((e0, e1))
            rets.append(tr["ret_pct"] - cost_pct)
            if len(rets) == k:
                break
        if rets:
            means.append(float(np.mean(rets)))
    if not means:
        return None
    arr = np.asarray(means)
    pct = round(float((arr < real_mean).mean() * 100.0), 1)
    return {"runs": len(means), "rule_mean_ret": _r(real_mean), "random_median_mean_ret": _r(np.median(arr)),
            "percentile": pct, "message": luck_message(pct)}


# ----------------------------------------------------------------------------- sensitivity
def judge_stability(cells: list[dict]) -> tuple[bool, str]:
    """`stable` = >= 60% of cells with n >= 3 have a positive median AND the best median is not a lone spike
    (not more than 3x the median of the cell medians)."""
    ok = [c for c in cells if c["n"] >= 3 and c["median_ret"] is not None]
    if not ok:
        return False, "Too few trades in each setting to judge how fragile the result is."
    meds = [c["median_ret"] for c in ok]
    share_pos = sum(m > 0 for m in meds) / len(meds)
    mid = float(np.median(meds))
    spike = max(meds) > 3 * mid if mid > 0 else max(meds) > 0
    if share_pos >= 0.6 and not spike:
        return True, "Nearby settings give similar results."
    return False, "The result changes a lot when the settings move a little: be suspicious."


def sensitivity(close, cands: dict[str, list[dict]], level_states: list[dict], bulk, p: Params, *, trail_on: bool,
                stop_mode: str = "rule", fixed_stop_pct: float | None = None, fixed_targets_pct=None,
                cost_pct: float = 0.0) -> dict:
    """Grid of trailing stop % x time stop days. Candidates are reused: exits never change them."""
    xs = SENS_X if trail_on else [0.0]
    cells: list[dict] = []
    for x in xs:
        for y in SENS_Y:
            pp = replace(p, trail_pct=x / 100.0, time_stop_days=int(y))
            rets: list[float] = []
            for rid, cl in cands.items():
                tr = bt.run_rule(close, cl, level_states, bulk, rid == "E4", pp, stop_mode=stop_mode,
                                 fixed_stop_pct=fixed_stop_pct, fixed_targets_pct=fixed_targets_pct)
                rets.extend(t["ret_pct"] - cost_pct for t in tr)
            a = np.asarray(rets, float)
            cells.append({"x": x, "y": y, "n": len(rets),
                          "median_ret": _r(np.median(a)) if len(a) else None,
                          "win_rate": round(float((a > 0).mean()), 3) if len(a) else None})
    stable, msg = judge_stability(cells)
    return {"x_label": "Trailing stop %", "x_values": xs, "y_label": "Time stop (days)", "y_values": SENS_Y,
            "cells": cells, "stable": stable, "message": msg}
