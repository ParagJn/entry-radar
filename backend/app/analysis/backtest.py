"""Walk-forward trade simulation and statistics (closing-price basis)."""
from __future__ import annotations

import numpy as np

from .params import Params

EPS = 1e-9


def build_targets(entry: float, resistances: list[float], p: Params) -> list[float]:
    """First three resistance levels above entry; gaps filled with fixed-percentage steps."""
    ups = sorted({round(r, 4) for r in resistances if r > entry * 1.005})[:3]
    k = len(ups)
    for step in p.fallback_steps:
        if len(ups) >= 3:
            break
        cand = entry * (1 + step)
        if not ups or cand > ups[-1] * 1.01:
            ups.append(round(cand, 4))
    return ups[:3]


def simulate_trade(close, i0: int, stop: float | None, targets: list[float], ceiling: float | None,
                   bulk_flags, p: Params, trace: bool = False) -> dict | None:
    """Enter at close[i0]. Returns None if the trade has not resolved by the end of data.

    Per session after entry, in order: stop (close below stop), 7% trailing stop off the highest
    close, ceiling zone exit, scale-out of 1/3 at each target (and on each bulk-buy day for
    campaign trades), then the time stop. Every fill is at that session's close.
    `p.trail_pct <= 0` switches the trailing stop off. `trace=True` adds a `path` key: the value of the
    position per 1.0 of entry money at each close from entry to exit (used by the Backtest Lab equity curve).
    """
    n = len(close)
    entry = float(close[i0])
    remaining, proceeds = 1.0, 0.0
    hi = entry
    ti = 0
    path = [1.0] if trace else None
    last = min(n - 1, i0 + p.time_stop_days)
    for j in range(i0 + 1, last + 1):
        c = float(close[j])
        hi = max(hi, c)
        reason = None
        if stop is not None and c < stop:
            reason = "stop"
        elif p.trail_pct > 0 and c <= hi * (1 - p.trail_pct):
            reason = "trail"
        elif ceiling is not None and c >= ceiling * p.ceiling_exit:
            reason = "target"
        if reason is None:
            while ti < len(targets) and c >= targets[ti] and remaining > EPS:
                f = min(remaining, p.scale_frac)
                proceeds += f * c
                remaining -= f
                ti += 1
            if bulk_flags is not None and bulk_flags[j] and remaining > EPS:
                f = min(remaining, p.scale_frac)
                proceeds += f * c
                remaining -= f
            if remaining <= EPS:
                reason = "target"
            elif j == i0 + p.time_stop_days:
                reason = "time"
        if reason is not None:
            proceeds += remaining * c
            ret = proceeds / entry - 1.0
            out = {"entry_idx": i0, "exit_idx": j, "entry_px": entry, "exit_px": entry * (1 + ret),
                   "ret_pct": ret * 100.0, "exit_reason": reason}
            if trace:
                path.append(1.0 + ret)
                out["path"] = path
            return out
        if trace:
            path.append((proceeds + remaining * c) / entry)
    return None


def simulate_at(close, i0: int, stop: float | None, state: dict, bulk_flags, p: Params, *, stop_mode: str = "rule",
                fixed_stop_pct: float | None = None, fixed_targets_pct=None, trace: bool = False) -> dict | None:
    """One trade entered at close[i0], using the level state of that day for targets and the ceiling.

    Defaults (stop_mode="rule", no fixed targets) are exactly what the Entry rules table uses.
    stop_mode: "rule" keeps `stop`, "fixed" uses entry * (1 - fixed_stop_pct/100), "none" has no stop.
    fixed_targets_pct: percentage steps above entry that replace the resistance targets.
    """
    entry = float(close[i0])
    if fixed_targets_pct is not None:
        targets = [entry * (1 + s / 100.0) for s in fixed_targets_pct]
    else:
        targets = build_targets(entry, [r["price"] for r in state["resistances"]], p)
    if stop_mode == "fixed":
        stop = entry * (1 - float(fixed_stop_pct) / 100.0)
    elif stop_mode == "none":
        stop = None
    ceil = state["ceiling"]["price"] if state["ceiling"] else None
    tr = simulate_trade(close, i0, stop, targets, ceil, bulk_flags, p, trace=trace)
    if tr is not None and trace:
        tr["stop"] = stop
    return tr


def run_rule(close, candidates: list[dict], level_states: list[dict], bulk_flags, campaign: bool,
             p: Params, *, stop_mode: str = "rule", fixed_stop_pct: float | None = None, fixed_targets_pct=None,
             trace: bool = False, unresolved: list | None = None) -> list[dict]:
    """candidates: [{entry_idx, stop}] sorted by entry_idx. One open position per rule.

    The keyword options are used by the Backtest Lab only; `unresolved` (a list) collects the entry
    indexes of trades that had not resolved by the end of the data."""
    trades: list[dict] = []
    free_from = -1
    for cand in sorted(candidates, key=lambda c: c["entry_idx"]):
        i0 = cand["entry_idx"]
        if i0 <= free_from or i0 >= len(close) - 1:
            continue
        tr = simulate_at(close, i0, cand.get("stop"), level_states[i0], bulk_flags if campaign else None, p,
                         stop_mode=stop_mode, fixed_stop_pct=fixed_stop_pct, fixed_targets_pct=fixed_targets_pct,
                         trace=trace)
        if tr is None:
            if unresolved is not None:
                unresolved.append(i0)
            continue
        free_from = tr["exit_idx"]
        trades.append(tr)
    return trades


def stats(rets: list[float], p: Params) -> dict:
    n = len(rets)
    base = {"n": n, "win_rate": None, "median_ret": None, "avg_ret": None, "worst": None,
            "horizon_days": p.time_stop_days, "thin": n < p.thin_n}
    if n == 0:
        return base
    a = np.asarray(rets, float)
    base.update(win_rate=round(float((a > 0).mean()), 3), median_ret=round(float(np.median(a)), 2),
                avg_ret=round(float(a.mean()), 2), worst=round(float(a.min()), 2))
    return base
