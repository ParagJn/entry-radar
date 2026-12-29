"""Chart-pattern detection from closing prices. Pure functions, no network.

Method (deliberately simple and explainable):
1. Find swing turning points with the same zig-zag the swing map uses, with a threshold that scales to the stock's volatility.
2. Trend patterns (triangles, wedges, channels, ranges): fit one straight line through the recent swing highs and one through
   the swing lows, keep the fit only if closes stay between the lines, then name it from the two slopes and whether the lines
   converge.
3. Reversal patterns (double top / bottom, head and shoulders and its inverse): look for the shape in the last few turning points.

Lines are fitted to CLOSING prices, so a candle's wick can poke through. Every result is a description of what the chart looks
like. Nothing here predicts what price does next.
"""
from __future__ import annotations

import numpy as np

from .swings import zigzag

MIN_BARS = 40            # below this there is not enough history to see a pattern
LOOKBACK = 300           # only the most recent bars are examined
MAX_PATTERNS = 3
MIN_TOUCHES = 5          # turning points a trend pattern must have touched
MIN_SPAN, MAX_SPAN = 15, 180   # sessions a trend pattern must cover
FLAT = 0.025             # a line that moves less than 2.5% of price over the window counts as flat
CONVERGE = 0.85          # gap at the end under 85% of the gap at the start = lines are closing in
MAX_RATIO = 1.25         # gap growing more than 25% = widening, not a pattern we name
TOUCH_TOL = 0.025        # a swing point must sit within 2.5% of its line
BAND_TOL = 0.02          # closes may stray 2% outside the lines
MIN_GAP = 0.04           # lines at least 4% of price apart at the start (otherwise it is just noise)
STALE_BREAK = 0.10       # price already 10%+ beyond a line: the pattern is long over
BREAK_PCT = 0.01         # a close 1% beyond a line counts as a break
RECENT = 80              # reversal patterns must have finished within this many sessions

NAMES = {
    "ascending_triangle": "Ascending triangle",
    "descending_triangle": "Descending triangle",
    "symmetrical_triangle": "Symmetrical triangle",
    "rising_wedge": "Rising wedge",
    "falling_wedge": "Falling wedge",
    "rising_channel": "Rising channel",
    "falling_channel": "Falling channel",
    "sideways_range": "Sideways range",
    "double_top": "Double top",
    "double_bottom": "Double bottom",
    "head_and_shoulders": "Head and shoulders",
    "inverse_head_and_shoulders": "Inverse head and shoulders",
}
STATUS_LABEL = {"forming": "Forming", "broke_up": "Broke up", "broke_down": "Broke down", "confirmed": "Confirmed"}


def pivot_threshold(close: np.ndarray) -> float:
    """Swing size that counts as a turning point: 3.5x the typical daily move, kept between 3% and 7%."""
    if len(close) < 6:
        return 0.04
    r = np.diff(close[-120:]) / close[-120:-1]
    sd = float(np.nanstd(r))
    return float(min(0.07, max(0.03, 3.5 * sd)))


def pivots(close: np.ndarray, thr: float) -> list[dict]:
    """Confirmed turning points plus the still-running extreme as the last, provisional one."""
    piv, final = zigzag(close, thr)
    out = [dict(p) for p in piv]
    if final is not None:
        direction, ext = final
        if not out or ext > out[-1]["idx"]:
            out.append({"idx": int(ext), "px": float(close[ext]), "kind": "high" if direction == 1 else "low",
                        "conf": len(close) - 1, "provisional": True})
    return out


def _fit(pts: list[dict]) -> tuple[float, float]:
    xs = np.array([p["idx"] for p in pts], float)
    ys = np.array([p["px"] for p in pts], float)
    slope, icpt = np.polyfit(xs, ys, 1)
    return float(slope), float(icpt)


def _state(move: float) -> str:
    return "flat" if abs(move) < FLAT else ("up" if move > 0 else "down")


def _classify(upper: str, lower: str, ratio: float) -> str | None:
    if ratio > MAX_RATIO:
        return None
    closing = ratio < CONVERGE
    if closing:
        return {
            ("flat", "up"): "ascending_triangle",
            ("down", "flat"): "descending_triangle",
            ("down", "up"): "symmetrical_triangle",
            ("up", "up"): "rising_wedge",
            ("down", "down"): "falling_wedge",
        }.get((upper, lower))
    if ratio < 0.8:
        return None
    return {("up", "up"): "rising_channel", ("down", "down"): "falling_channel", ("flat", "flat"): "sideways_range"}.get((upper, lower))


def _trend_candidate(close: np.ndarray, w: list[dict], n: int) -> dict | None:
    highs = [p for p in w if p["kind"] == "high"]
    lows = [p for p in w if p["kind"] == "low"]
    # Two points always make a perfect line, so naming a pattern needs more: 5+ touches, at least 3 on one line.
    if len(highs) < 2 or len(lows) < 2 or len(w) < MIN_TOUCHES or max(len(highs), len(lows)) < 3:
        return None
    x0, xe = w[0]["idx"], w[-1]["idx"]
    if not MIN_SPAN <= xe - x0 <= MAX_SPAN or (n - 1) - xe > 30:
        return None
    us, ui = _fit(highs)
    ls, li = _fit(lows)
    up = lambda x: us * x + ui  # noqa: E731
    lo = lambda x: ls * x + li  # noqa: E731
    for p in highs:
        if abs(p["px"] - up(p["idx"])) / p["px"] > TOUCH_TOL:
            return None
    for p in lows:
        if abs(p["px"] - lo(p["idx"])) / p["px"] > TOUCH_TOL:
            return None
    gap0, gape = up(x0) - lo(x0), up(xe) - lo(xe)
    mean_px = float(np.mean(close[x0 : xe + 1]))
    if gap0 <= 0 or gape <= 0 or gap0 / mean_px < MIN_GAP:
        return None
    xs = np.arange(x0, xe + 1)
    seg = close[x0 : xe + 1]
    inside = (seg <= up(xs) * (1 + BAND_TOL)) & (seg >= lo(xs) * (1 - BAND_TOL))
    if inside.mean() < 0.9:
        return None
    kind = _classify(_state((up(xe) - up(x0)) / mean_px), _state((lo(xe) - lo(x0)) / mean_px), gape / gap0)
    if kind is None:
        return None
    last, up_now, lo_now = float(close[-1]), up(n - 1), lo(n - 1)
    if last > up_now * (1 + STALE_BREAK) or last < lo_now * (1 - STALE_BREAK) or lo_now <= 0:
        return None
    status = "broke_up" if last > up_now * (1 + BREAK_PCT) else "broke_down" if last < lo_now * (1 - BREAK_PCT) else "forming"
    return {"kind": kind, "status": status, "x0": x0, "xe": xe, "touches": len(w), "up": (us, ui), "lo": (ls, li),
            "highs": highs, "lows": lows, "up_now": up_now, "lo_now": lo_now}


def _trend_pattern(close: np.ndarray, piv: list[dict], n: int) -> dict | None:
    best = None
    for m in range(MIN_TOUCHES, min(len(piv), 10) + 1):
        c = _trend_candidate(close, piv[-m:], n)
        if c and (best is None or (c["touches"], c["xe"] - c["x0"]) > (best["touches"], best["xe"] - best["x0"])):
            best = c
    return best


def _prior_move(close: np.ndarray, idx: int, bars: int = 30) -> float:
    base = float(close[max(0, idx - bars)])
    return float(close[idx]) / base - 1.0 if base > 0 else 0.0


def _double(close: np.ndarray, piv: list[dict], n: int, top: bool) -> dict | None:
    kinds = ("high", "low", "high") if top else ("low", "high", "low")
    for k in range(len(piv) - 3, -1, -1):
        a, b, c = piv[k : k + 3]
        if c["idx"] < n - 1 - RECENT:
            return None
        if (a["kind"], b["kind"], c["kind"]) != kinds:
            continue
        mean = (a["px"] + c["px"]) / 2
        if abs(a["px"] - c["px"]) / mean > 0.03 or c["idx"] - a["idx"] < 10:
            continue
        depth = abs(a["px"] - b["px"]) / mean
        if depth < 0.05:
            continue
        prior = _prior_move(close, a["idx"])
        if (top and prior < 0.05) or (not top and prior > -0.05):
            continue
        last, neck = float(close[-1]), b["px"]
        if top:
            if last > max(a["px"], c["px"]) * 1.03:
                continue
            if last < neck * (1 - STALE_BREAK):
                continue
            status = "confirmed" if last < neck * (1 - BREAK_PCT) else "forming"
        else:
            if last < min(a["px"], c["px"]) * 0.97 or last > neck * (1 + STALE_BREAK):
                continue
            status = "confirmed" if last > neck * (1 + BREAK_PCT) else "forming"
        return {"kind": "double_top" if top else "double_bottom", "status": status, "x0": a["idx"], "xe": c["idx"],
                "touches": 3, "pts": (a, b, c), "neck": neck, "mean": mean}
    return None


def _head_shoulders(close: np.ndarray, piv: list[dict], n: int, top: bool) -> dict | None:
    kinds = ("high", "low", "high", "low", "high") if top else ("low", "high", "low", "high", "low")
    for k in range(len(piv) - 5, -1, -1):
        ls, l1, hd, l2, rs = piv[k : k + 5]
        if rs["idx"] < n - 1 - RECENT:
            return None
        if (ls["kind"], l1["kind"], hd["kind"], l2["kind"], rs["kind"]) != kinds:
            continue
        sh = (ls["px"] + rs["px"]) / 2
        if top:
            ok = hd["px"] > max(ls["px"], rs["px"]) * 1.02
        else:
            ok = hd["px"] < min(ls["px"], rs["px"]) * 0.98
        if not ok or abs(ls["px"] - rs["px"]) / sh > 0.07 or abs(l1["px"] - l2["px"]) / sh > 0.06:
            continue
        prior = _prior_move(close, ls["idx"])
        if (top and prior < 0.05) or (not top and prior > -0.05):
            continue
        slope = (l2["px"] - l1["px"]) / (l2["idx"] - l1["idx"])
        neck_now = l2["px"] + slope * (n - 1 - l2["idx"])
        last = float(close[-1])
        if top:
            if last > hd["px"] or last < neck_now * (1 - STALE_BREAK):
                continue
            status = "confirmed" if last < neck_now * (1 - BREAK_PCT) else "forming"
        else:
            if last < hd["px"] or last > neck_now * (1 + STALE_BREAK):
                continue
            status = "confirmed" if last > neck_now * (1 + BREAK_PCT) else "forming"
        return {"kind": "head_and_shoulders" if top else "inverse_head_and_shoulders", "status": status,
                "x0": ls["idx"], "xe": rs["idx"], "touches": 5, "pts": (ls, l1, hd, l2, rs),
                "neck": (l1, l2), "neck_now": neck_now, "head": hd["px"]}
    return None


# ----------------------------------------------------------------------------- output shaping
def _pt(dates: list[str], i: int, px: float) -> dict:
    return {"date": dates[int(i)], "price": round(float(px), 2)}


def _line(dates, role, label, i0, p0, i1, p1) -> dict:
    return {"role": role, "label": label, "start": _pt(dates, i0, p0), "end": _pt(dates, i1, p1)}


def _shape_trend(c: dict, dates: list[str], n: int) -> dict:
    us, ui = c["up"]
    ls, li = c["lo"]
    x0, last = c["x0"], n - 1
    kind = c["kind"]
    up_lbl = "Resistance" if _state(us * (c["xe"] - x0) / max(1.0, float(c["up_now"]))) == "flat" else "Upper line"
    lo_lbl = "Support" if _state(ls * (c["xe"] - x0) / max(1.0, float(c["lo_now"]))) == "flat" else "Support line"
    if kind in ("rising_channel", "falling_channel", "sideways_range"):
        up_lbl, lo_lbl = "Channel top", "Channel bottom"
    touch_pts = [_pt(dates, p["idx"], p["px"]) for p in c["highs"] + c["lows"]]
    touch_pts.sort(key=lambda p: p["date"])
    converging = kind in ("ascending_triangle", "descending_triangle", "symmetrical_triangle", "rising_wedge", "falling_wedge")
    sessions = c["xe"] - x0
    return {
        "id": kind, "name": NAMES[kind], "status": c["status"], "status_label": STATUS_LABEL[c["status"]],
        "family": "trend", "band": True, "converging": converging,
        "start_date": dates[x0], "end_date": dates[last], "sessions": int(sessions), "touches": int(c["touches"]),
        "lines": [
            _line(dates, "upper", up_lbl, x0, us * x0 + ui, last, c["up_now"]),
            _line(dates, "lower", lo_lbl, x0, ls * x0 + li, last, c["lo_now"]),
        ],
        "markers": [], "touch_points": touch_pts,
        "levels": {"upper_now": round(float(c["up_now"]), 2), "lower_now": round(float(c["lo_now"]), 2),
                   "breakout": round(float(c["up_now"]), 2), "breakdown": round(float(c["lo_now"]), 2)},
    }


def _shape_double(c: dict, dates: list[str], n: int) -> dict:
    a, b, cc = c["pts"]
    top = c["kind"] == "double_top"
    last = n - 1
    kind = c["kind"]
    return {
        "id": kind, "name": NAMES[kind], "status": c["status"], "status_label": STATUS_LABEL[c["status"]],
        "family": "reversal", "band": False, "converging": False,
        "start_date": dates[a["idx"]], "end_date": dates[last], "sessions": int(last - a["idx"]), "touches": 3,
        "lines": [_line(dates, "neckline", "Neckline", a["idx"], c["neck"], last, c["neck"])],
        "markers": [
            {**_pt(dates, a["idx"], a["px"]), "label": "Top 1" if top else "Bottom 1", "kind": a["kind"]},
            {**_pt(dates, cc["idx"], cc["px"]), "label": "Top 2" if top else "Bottom 2", "kind": cc["kind"]},
        ],
        "touch_points": [],
        "levels": {"neckline": round(float(c["neck"]), 2), "peak": round(float(c["mean"]), 2),
                   "breakout": round(float(c["neck"] if not top else max(a["px"], cc["px"])), 2),
                   "breakdown": round(float(c["neck"] if top else min(a["px"], cc["px"])), 2)},
    }


def _shape_hs(c: dict, dates: list[str], n: int) -> dict:
    ls, l1, hd, l2, rs = c["pts"]
    top = c["kind"] == "head_and_shoulders"
    last = n - 1
    slope = (l2["px"] - l1["px"]) / (l2["idx"] - l1["idx"])
    n0 = l1["px"] - slope * (l1["idx"] - ls["idx"])
    kind = c["kind"]
    return {
        "id": kind, "name": NAMES[kind], "status": c["status"], "status_label": STATUS_LABEL[c["status"]],
        "family": "reversal", "band": False, "converging": False,
        "start_date": dates[ls["idx"]], "end_date": dates[last], "sessions": int(last - ls["idx"]), "touches": 5,
        "lines": [_line(dates, "neckline", "Neckline", ls["idx"], n0, last, c["neck_now"])],
        "markers": [
            {**_pt(dates, ls["idx"], ls["px"]), "label": "Left shoulder", "kind": ls["kind"]},
            {**_pt(dates, hd["idx"], hd["px"]), "label": "Head", "kind": hd["kind"]},
            {**_pt(dates, rs["idx"], rs["px"]), "label": "Right shoulder", "kind": rs["kind"]},
        ],
        "touch_points": [],
        "levels": {"neckline": round(float(c["neck_now"]), 2), "head": round(float(c["head"]), 2),
                   "breakout": round(float(c["head"] if top else c["neck_now"]), 2),
                   "breakdown": round(float(c["neck_now"] if top else c["head"]), 2)},
    }


def detect(dates: list[str], close, *, max_patterns: int = MAX_PATTERNS) -> list[dict]:
    """Patterns visible in the latest bars, most relevant first. [] when the history is too short or nothing clear shows."""
    arr = np.asarray(close, float)
    if len(arr) != len(dates) or len(arr) < MIN_BARS or not np.all(np.isfinite(arr)) or np.any(arr <= 0):
        return []
    offset = max(0, len(arr) - LOOKBACK)
    arr, dts = arr[offset:], list(dates[offset:])
    n = len(arr)
    piv = pivots(arr, pivot_threshold(arr))
    if len(piv) < 3:
        return []
    # priority: head and shoulders (most specific), then trend patterns, then double tops / bottoms
    found: list[tuple[int, int, int, dict]] = []  # (priority, last swing index, first swing index, shaped pattern)
    for top in (True, False):
        h = _head_shoulders(arr, piv, n, top)
        if h:
            found.append((0, h["xe"], h["x0"], _shape_hs(h, dts, n)))
    t = _trend_pattern(arr, piv, n)
    if t:
        found.append((1, t["xe"], t["x0"], _shape_trend(t, dts, n)))
    for top in (True, False):
        d = _double(arr, piv, n, top)
        if d:
            found.append((2, d["xe"], d["x0"], _shape_double(d, dts, n)))
    found.sort(key=lambda f: (f[0], -f[1]))
    chosen: list[tuple[int, int, dict]] = []
    for _prio, xe, x0, shaped in found:
        # Two descriptions of the same stretch of chart would contradict each other, so keep only the first.
        if any(min(xe, c1) - max(x0, c0) > 0.5 * min(xe - x0, c1 - c0) for c0, c1, _ in chosen):
            continue
        chosen.append((x0, xe, shaped))
    return [c[2] for c in sorted(chosen, key=lambda c: c[1], reverse=True)[:max_patterns]]


# ----------------------------------------------------------------------------- patterns that just ended in a break
RECENT_BREAK_DAYS = 30   # how far back to look for a pattern that has since broken
_TOPS = ("double_top", "head_and_shoulders")


def _line_at(line: dict, idx: dict[str, int], j: int) -> float:
    """Value of a drawn line at bar j, extended past its end."""
    i0, i1 = idx[line["start"]["date"]], idx[line["end"]["date"]]
    p0, p1 = line["start"]["price"], line["end"]["price"]
    return float(p1) if i1 == i0 else float(p0 + (p1 - p0) * (j - i0) / (i1 - i0))


def _first_break(p: dict, idx: dict[str, int], arr: np.ndarray, m: int) -> tuple[int, str, dict] | None:
    """First close after bar m-1 that finishes beyond one of the pattern's lines: (bar, 'up'|'down', the line it crossed)."""
    n = len(arr)
    if p["family"] == "trend":
        up = next((l for l in p["lines"] if l["role"] == "upper"), None)
        lo = next((l for l in p["lines"] if l["role"] == "lower"), None)
        if up is None or lo is None:
            return None
        for j in range(m, n):
            if arr[j] > _line_at(up, idx, j) * (1 + BREAK_PCT):
                return j, "up", up
            if arr[j] < _line_at(lo, idx, j) * (1 - BREAK_PCT):
                return j, "down", lo
        return None
    neck = p["lines"][0] if p["lines"] else None
    if neck is None:
        return None
    top = p["id"] in _TOPS
    for j in range(m, n):
        v = _line_at(neck, idx, j)
        if top and arr[j] < v * (1 - BREAK_PCT):
            return j, "down", neck
        if not top and arr[j] > v * (1 + BREAK_PCT):
            return j, "up", neck
    return None


def _overlaps(c: dict, start: str, end: str) -> bool:
    """Does the current pattern `c` cover most of the stretch start..end? (ISO dates compare as text.)"""
    lo, hi = max(c["start_date"], start), min(c["end_date"], end)
    if hi <= lo:
        return False
    # sessions are not known from dates alone, so compare calendar spans
    from datetime import date as _d
    span = (_d.fromisoformat(end) - _d.fromisoformat(start)).days or 1
    return (_d.fromisoformat(hi) - _d.fromisoformat(lo)).days > 0.5 * span


def recent_break(dates: list[str], close, *, days: int = RECENT_BREAK_DAYS) -> dict | None:
    """A pattern that was still forming within the last `days` sessions and has since closed beyond one of its lines.

    Found by re-running the detector on the history as it stood on each recent day (so each step only uses data up to that
    day), taking the latest day a pattern was still forming, then looking forward for the first close beyond a line."""
    arr = np.asarray(close, float)
    n = len(arr)
    if len(dates) != n or n < MIN_BARS + 1 or not np.all(np.isfinite(arr)) or np.any(arr <= 0):
        return None
    idx = {d: i for i, d in enumerate(dates)}
    if len(idx) != n:
        return None
    current = detect(dates, arr)
    for k in range(1, days + 1):
        m = n - k
        if m < MIN_BARS:
            break
        for p in detect(dates[:m], arr[:m]):
            if p["status"] != "forming":
                continue
            hit = _first_break(p, idx, arr, m)
            if hit is None:
                continue
            jb, direction, line = hit
            # A dip through a line of a pattern that is still on the chart today is not a break, it is just a wobble.
            if any(c["id"] == p["id"] or _overlaps(c, p["start_date"], dates[jb]) for c in current):
                continue
            level_at = _line_at(line, idx, jb)
            level_now = _line_at(line, idx, n - 1)
            back_inside = bool(arr[-1] < level_now) if direction == "up" else bool(arr[-1] > level_now)
            shaped = {**p, "status": "broke_up" if direction == "up" else "broke_down",
                      "status_label": STATUS_LABEL["broke_up" if direction == "up" else "broke_down"]}
            shaped["lines"] = [
                {**l, "end": {"date": dates[n - 1], "price": round(_line_at(l, idx, n - 1), 2)}} for l in p["lines"]
            ]
            shaped["markers"] = [*p["markers"], {"date": dates[jb], "price": round(float(arr[jb]), 2), "label": "Break",
                                                 "kind": "high" if direction == "up" else "low"}]
            # the lines are drawn out to today, so the quoted levels must be today's values too
            today = {l["role"]: next(x for x in shaped["lines"] if x["role"] == l["role"])["end"]["price"] for l in p["lines"]}
            lv = {**p["levels"], "break_level": round(level_at, 2)}
            if "upper" in today and "lower" in today:
                lv.update(upper_now=today["upper"], lower_now=today["lower"], breakout=today["upper"], breakdown=today["lower"])
            elif "neckline" in today:
                lv["neckline"] = today["neckline"]
            shaped["levels"] = lv
            return {
                "id": p["id"], "name": p["name"], "family": p["family"], "direction": direction,
                "break_date": dates[jb], "level": round(level_at, 2), "level_now": round(level_now, 2),
                "close_at_break": round(float(arr[jb]), 2), "sessions_ago": int(n - 1 - jb),
                "move_since_pct": round((float(arr[-1]) / float(arr[jb]) - 1.0) * 100.0, 1),
                "back_inside": back_inside, "pattern_sessions": int(p["sessions"]), "pattern": shaped,
            }
    return None
