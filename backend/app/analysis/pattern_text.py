"""Plain-English text for chart patterns: the guide, and commentary on whatever the latest data shows.

Everything here DESCRIBES a chart. Nothing recommends a trade or predicts a move. Numbers in the commentary come straight
from the detected geometry, so the optional AI rewrite can be checked against them.
"""
from __future__ import annotations

import numpy as np

# lean: how the pattern is traditionally read ("up", "down" or "either"). It is a convention, not a forecast.
GUIDE: dict[str, dict] = {
    "ascending_triangle": {
        "headline": "Higher lows pressing into a flat ceiling",
        "shape": "Price keeps stalling at about the same top, but every dip bottoms out higher than the one before.",
        "reading": "Buyers step in earlier on each dip while sellers defend one price. It is traditionally read as pressure building toward the ceiling.",
        "change": "A close above the ceiling completes it. A close below the rising line weakens it.",
        "lean": "up",
    },
    "descending_triangle": {
        "headline": "Lower highs pressing down on a flat floor",
        "shape": "Price keeps landing on about the same bottom, but every bounce tops out lower than the one before.",
        "reading": "Sellers show up earlier on each bounce while buyers defend one price. It is traditionally read as pressure building toward the floor.",
        "change": "A close below the floor completes it. A close above the falling line weakens it.",
        "lean": "down",
    },
    "symmetrical_triangle": {
        "headline": "Highs and lows squeezing toward each other",
        "shape": "Each bounce is lower and each dip is higher, so the swings get smaller and the price is squeezed into a point.",
        "reading": "Neither side is winning. A squeeze like this usually ends with a push out of one side, but the pattern itself does not say which.",
        "change": "A close beyond either line ends the squeeze.",
        "lean": "either",
    },
    "rising_wedge": {
        "headline": "Rising, but the gains are shrinking",
        "shape": "Both the highs and the lows are climbing, but the lows climb faster, so the two lines close in.",
        "reading": "Price is going up with less and less room to move. It is traditionally read as a rise that is running out of steam.",
        "change": "A close below the lower line weakens the rise. A close above the upper line cancels the idea.",
        "lean": "down",
    },
    "falling_wedge": {
        "headline": "Falling, but the drops are shrinking",
        "shape": "Both the highs and the lows are sinking, but the highs sink faster, so the two lines close in.",
        "reading": "Price is going down with less and less room to move. It is traditionally read as a fall that is running out of steam.",
        "change": "A close above the upper line weakens the fall. A close below the lower line cancels the idea.",
        "lean": "up",
    },
    "rising_channel": {
        "headline": "Steady climb between two rising lines",
        "shape": "Highs and lows both step up, staying between two roughly parallel lines.",
        "reading": "An orderly uptrend. Dips to the lower line are the normal rhythm of the climb.",
        "change": "A close below the lower line suggests the climb is losing its rhythm.",
        "lean": "up",
    },
    "falling_channel": {
        "headline": "Steady slide between two falling lines",
        "shape": "Highs and lows both step down, staying between two roughly parallel lines.",
        "reading": "An orderly downtrend. Bounces to the upper line are the normal rhythm of the slide.",
        "change": "A close above the upper line suggests the slide is losing its rhythm.",
        "lean": "down",
    },
    "sideways_range": {
        "headline": "Stuck between a floor and a ceiling",
        "shape": "Price bounces between two roughly flat lines without going anywhere.",
        "reading": "Buyers and sellers are balanced. Ranges end when price closes outside one side, but the range does not say which.",
        "change": "A close beyond either line ends the range.",
        "lean": "either",
    },
    "double_top": {
        "headline": "Two peaks at about the same price",
        "shape": "Price rallies, falls back, then rallies to roughly the same peak and stalls again.",
        "reading": "The second failure at the same price suggests buyers ran out of energy there. It is traditionally read as a possible top.",
        "change": "A close below the dip between the two peaks (the neckline) confirms it. A close above both peaks cancels it.",
        "lean": "down",
    },
    "double_bottom": {
        "headline": "Two lows at about the same price",
        "shape": "Price falls, bounces, then falls to roughly the same low and holds again.",
        "reading": "The second hold at the same price suggests sellers ran out of energy there. It is traditionally read as a possible bottom.",
        "change": "A close above the bounce between the two lows (the neckline) confirms it. A close below both lows cancels it.",
        "lean": "up",
    },
    "head_and_shoulders": {
        "headline": "Three peaks with the middle one highest",
        "shape": "A peak (left shoulder), a higher peak (head), then a lower peak about level with the first (right shoulder).",
        "reading": "Each rally reaches less far after the head. It is traditionally read as a rise that is fading.",
        "change": "A close below the neckline (the line through the two dips) confirms it. A close above the head cancels it.",
        "lean": "down",
    },
    "inverse_head_and_shoulders": {
        "headline": "Three lows with the middle one lowest",
        "shape": "A low (left shoulder), a deeper low (head), then a shallower low about level with the first (right shoulder).",
        "reading": "Each drop reaches less far after the head. It is traditionally read as a fall that is fading.",
        "change": "A close above the neckline (the line through the two bounces) confirms it. A close below the head cancels it.",
        "lean": "up",
    },
}

LEAN_LABEL = {"up": "Traditionally leans up", "down": "Traditionally leans down", "either": "Could break either way"}
LIMITS = ("Lines are fitted to closing prices, so a candle's wick can poke through them. "
          "A pattern describes the past and often fails. It is not a prediction or a recommendation.")
BANNED = ("guaranteed", "guarantee", "sure profit", "will rise", "will fall", "will surge", "will crash", "risk-free",
          "you should buy", "you should sell", "buy now", "sell now", "is manipulated")


def guide_list() -> list[dict]:
    return [{"id": k, "lean": v["lean"], "lean_label": LEAN_LABEL[v["lean"]], **{x: v[x] for x in ("headline", "shape", "reading", "change")}}
            for k, v in GUIDE.items()]


def _a(name: str) -> str:
    return ("an " if name[:1].lower() in "aeiou" else "a ") + name


def _n(x) -> str:
    return f"{x:,.2f}" if abs(x) < 1000 else f"{x:,.0f}"


def market_context(dates: list[str], close) -> dict:
    """A few plain facts about the latest data, used when no pattern shows and as AI context."""
    c = np.asarray(close, float)
    last = float(c[-1])
    w60 = c[-60:]
    hi, lo = float(w60.max()), float(w60.min())
    chg20 = (last / float(c[-21]) - 1.0) * 100.0 if len(c) > 20 else None
    return {
        "last_close": round(last, 2), "as_of": dates[-1], "sessions": int(len(c)),
        "high_60": round(hi, 2), "low_60": round(lo, 2),
        "change_20d_pct": round(chg20, 1) if chg20 is not None else None,
        "from_high_60_pct": round((last / hi - 1.0) * 100.0, 1) if hi > 0 else None,
    }


def _where(p: dict, last: float) -> str:
    lv = p["levels"]
    if p["family"] == "trend":
        up, lo = lv["upper_now"], lv["lower_now"]
        if last > up:
            return f"The latest close of {_n(last)} is above the top line, which sits near {_n(up)}."
        if last < lo:
            return f"The latest close of {_n(last)} is below the bottom line, which sits near {_n(lo)}."
        return f"The top line sits near {_n(up)} and the bottom line near {_n(lo)}. The latest close is {_n(last)}, between them."
    return f"The neckline sits near {_n(lv['neckline'])}. The latest close is {_n(last)}."


def _watch(p: dict) -> list[str]:
    lv, g = p["levels"], GUIDE[p["id"]]
    if p["family"] == "trend":
        if p["status"] == "forming":
            return [f"A daily close above {_n(lv['upper_now'])} would break the top line.",
                    f"A daily close below {_n(lv['lower_now'])} would break the bottom line."]
        side = "above the top" if p["status"] == "broke_up" else "below the bottom"
        edge = lv["upper_now"] if p["status"] == "broke_up" else lv["lower_now"]
        return [f"Price has closed {side} line (near {_n(edge)}). A close back inside the lines would mean the break did not hold."]
    nk = _n(lv["neckline"])
    if p["status"] == "confirmed":
        return [f"Price has already closed beyond the neckline near {nk}. A close back across it would mean the pattern failed."]
    top = p["id"] in ("double_top", "head_and_shoulders")
    cross = "below" if top else "above"
    out = [f"A daily close {cross} {nk} would complete the pattern."]
    cancel = lv["breakout"] if top else lv["breakdown"]
    out.append(f"A daily close {'above' if top else 'below'} {_n(cancel)} would cancel the idea.")
    return out


def _ago(n: int) -> str:
    return "today" if n <= 0 else "1 session ago" if n == 1 else f"{n} sessions ago"


def _break_commentary(rb: dict, ctx: dict) -> dict:
    g = GUIDE[rb["id"]]
    up = rb["direction"] == "up"
    side = "above the top" if up else "below the bottom"
    if rb["family"] != "trend":
        side = "above the neckline" if up else "below the neckline"
    head = f"{rb['name']} broke {'upward' if up else 'downward'}"
    if rb["back_inside"]:
        head = f"{rb['name']} broke {'up' if up else 'down'}, then slipped back"
    body = (f"{_ago(rb['sessions_ago']).capitalize()}, the price closed at {_n(rb['close_at_break'])}, {side} of a {rb['name'].lower()} "
            f"that had been forming for {rb['pattern_sessions']} sessions. The line it crossed was near {_n(rb['level'])} that day. "
            f"Since that close the price has moved {rb['move_since_pct']:+.1f}%, and the latest close is {_n(ctx['last_close'])}. ")
    if rb["back_inside"]:
        body += f"It has since closed back inside the old pattern, so the break has not held so far. That line would sit near {_n(rb['level_now'])} today. "
    else:
        body += f"It is still outside the old pattern, which would put that line near {_n(rb['level_now'])} today. "
    body += "Breaks like this often fail, and one that holds is not a promise of more. " + g["change"]
    inside = "below" if up else "above"
    outside = "above" if up else "below"
    watch = [f"A daily close {inside} {_n(rb['level_now'])} would put the price back inside the old pattern.",
             f"Staying {outside} {_n(rb['level_now'])} keeps the break intact."]
    return {"headline": head, "body": body, "watch": watch, "caveat": LIMITS}


def template_commentary(patterns: list[dict], ctx: dict, rb: dict | None = None) -> dict:
    """Deterministic commentary for the latest data. Works with no AI and no network."""
    last = ctx["last_close"]
    if not patterns and rb:
        return _break_commentary(rb, ctx)
    if not patterns:
        bits = []
        if ctx.get("change_20d_pct") is not None:
            bits.append(f"The stock is {'up' if ctx['change_20d_pct'] >= 0 else 'down'} {abs(ctx['change_20d_pct']):.1f}% over the last 20 sessions")
        bits.append(f"closed at {_n(last)}, against a 60-session range of {_n(ctx['low_60'])} to {_n(ctx['high_60'])}")
        return {
            "headline": "No clear chart pattern right now",
            "body": ("Straight lines through the recent highs and lows do not fit the price path well enough to name a pattern. "
                     "That is common: most of the time a chart is just moving, not drawing a textbook shape. "
                     + "; ".join(bits).rstrip(".") + "."),
            "watch": ["Check again after the next analysis. Patterns take weeks to build, so this view changes slowly."],
            "caveat": LIMITS,
        }
    p = patterns[0]
    g = GUIDE[p["id"]]
    if p["status"] == "broke_up":
        headline = f"{p['name']} broken upward"
    elif p["status"] == "broke_down":
        headline = f"{p['name']} broken downward"
    elif p["status"] == "confirmed":
        headline = f"{p['name']} confirmed"
    else:
        headline = g["headline"]
    swings = "turning points" if p["family"] == "trend" else "swings"
    intro = f"Over the last {p['sessions']} sessions, {p['touches']} {swings} line up into {_a(p['name'].lower())}. {g['shape']} {g['reading']}"
    body = f"{intro} {_where(p, last)}"
    if len(patterns) > 1:
        others = ", ".join(f"{q['name'].lower()} ({q['status_label'].lower()})" for q in patterns[1:])
        body += f" The chart also shows: {others}."
    if rb:
        body += (f" Separately, a {rb['name'].lower()} broke {'up' if rb['direction'] == 'up' else 'down'} {_ago(rb['sessions_ago'])}"
                 f" (the line it crossed was near {_n(rb['level'])}).")
    return {"headline": headline, "body": body, "watch": _watch(p), "caveat": LIMITS}


def ai_digest(patterns: list[dict], ctx: dict, symbol: str | None, rb: dict | None = None) -> dict:
    """The only numbers the AI may quote."""
    return {
        "symbol": symbol, **ctx,
        "recent_break": None if not rb else {k: rb[k] for k in ("name", "direction", "sessions_ago", "close_at_break", "level", "level_now", "move_since_pct", "back_inside", "pattern_sessions")},
        "patterns": [{"name": p["name"], "status": p["status_label"], "sessions": p["sessions"], "touches": p["touches"],
                      "family": p["family"], "levels": p["levels"]} for p in patterns],
        "guide": {p["id"]: {k: GUIDE[p["id"]][k] for k in ("shape", "reading", "change")} for p in patterns},
    }


AI_SYSTEM = (
    "You explain chart patterns to a complete beginner who is learning stock market vocabulary. You are given a JSON digest of "
    "a stock's latest chart: a few facts and the patterns that were detected by fixed rules. Rules:\n"
    "1. Use ONLY numbers that appear in the digest. Never invent, estimate, add, subtract or convert numbers. Quote them as given.\n"
    "2. Describe what the chart looks like and what would change it. Never predict, never tell the reader to buy or sell, and never "
    "say a pattern 'will' play out. Say 'is traditionally read as' or 'often'.\n"
    "3. Plain English, short sentences, no jargon without a quick explanation.\n"
    "4. If no pattern was detected, say honestly that nothing clear shows. If recent_break is given, describe that break: when it happened, the level it crossed, and whether price is back inside (back_inside true) or still outside. A break is not a promise of more.\n"
    'Reply with JSON only: {"headline": "under 9 words", "body": "3 to 5 sentences", "watch": ["1 to 3 short points naming levels from the digest"]}.'
)


def coerce_ai(data: dict) -> dict:
    head, body, watch = data.get("headline"), data.get("body"), data.get("watch")
    if not isinstance(head, str) or not head.strip() or not isinstance(body, str) or not body.strip():
        raise ValueError("the AI reply had no headline or body")
    if not isinstance(watch, list):
        watch = []
    return {"headline": head.strip(), "body": body.strip(),
            "watch": [str(w).strip() for w in watch if isinstance(w, (str, int, float)) and str(w).strip()][:3]}
