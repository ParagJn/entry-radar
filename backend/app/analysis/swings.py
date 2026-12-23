"""Zig-zag swing detection. Pivots carry the session on which they became known (`conf`)."""
from __future__ import annotations

import numpy as np


def zigzag(close: np.ndarray, thr: float):
    """Causal zig-zag on closes.

    Returns (pivots, final) where pivots is a list of dicts
    {idx, px, kind: 'high'|'low', conf} appended in order of `conf` (the first
    session on which a reversal of `thr` proved the pivot), and final is
    (direction, ext_idx) describing the still-unconfirmed leg (or None).
    """
    n = len(close)
    pivots: list[dict] = []
    if n < 2:
        return pivots, None
    hi_i = lo_i = 0
    direction = 0
    ext = 0
    for i in range(1, n):
        px = close[i]
        if direction == 0:
            if px > close[hi_i]:
                hi_i = i
            if px < close[lo_i]:
                lo_i = i
            if px >= close[lo_i] * (1 + thr):
                pivots.append({"idx": lo_i, "px": float(close[lo_i]), "kind": "low", "conf": i})
                direction, ext = 1, i
            elif px <= close[hi_i] * (1 - thr):
                pivots.append({"idx": hi_i, "px": float(close[hi_i]), "kind": "high", "conf": i})
                direction, ext = -1, i
        elif direction == 1:
            if px > close[ext]:
                ext = i
            elif px <= close[ext] * (1 - thr):
                pivots.append({"idx": ext, "px": float(close[ext]), "kind": "high", "conf": i})
                direction, ext = -1, i
        else:
            if px < close[ext]:
                ext = i
            elif px >= close[ext] * (1 + thr):
                pivots.append({"idx": ext, "px": float(close[ext]), "kind": "low", "conf": i})
                direction, ext = 1, i
    final = (direction, ext) if direction != 0 else None
    return pivots, final


def swing_legs(close: np.ndarray, dates: list[str], pivots: list[dict], final, thr: float) -> list[dict]:
    """Turn pivots (+ the running unconfirmed extreme) into a list of legs."""
    pts = [(pv["idx"], float(pv["px"])) for pv in pivots]
    if final is not None and (not pts or final[1] > pts[-1][0]):
        pts.append((final[1], float(close[final[1]])))
    if pts and pts[0][0] > 0:
        first_move = abs(pts[0][1] / float(close[0]) - 1.0)
        if first_move >= thr:
            pts.insert(0, (0, float(close[0])))
    legs = []
    for k in range(1, len(pts)):
        (i0, p0), (i1, p1) = pts[k - 1], pts[k]
        if i1 <= i0 or p0 <= 0:
            continue
        pct = (p1 / p0 - 1.0) * 100.0
        is_last = k == len(pts) - 1 and final is not None and i1 == final[1]
        if is_last and abs(pct) < thr * 50.0:  # provisional leg: show only once it is meaningful
            continue
        legs.append({
            "direction": "up" if p1 > p0 else "down",
            "start_date": dates[i0], "start_px": round(p0, 2),
            "end_date": dates[i1], "end_px": round(p1, 2),
            "pct": round(pct, 2), "days": int(i1 - i0),
        })
    return legs
