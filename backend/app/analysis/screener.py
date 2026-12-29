"""Stock screener: a fixed menu of metrics, a validator for rules, and the filter itself. Pure functions, no network.

The AI never picks stocks and never computes a number. It only translates a sentence into rules built from this menu, and every
rule is checked here before anything runs. Everything a stock is judged on is computed from its own daily prices.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_BARS = 60            # fewer daily bars than this and a stock is skipped
STAGES = ("Markup", "Accumulation", "Distribution", "Markdown")
UNIVERSE_SIZES = (50, 100, 250, 500)
DEFAULT_INDEX = "nifty500"
MAX_CONDITIONS = 8
MAX_LIMIT = 500
DEFAULT_LIMIT = 100
MAX_TV_SYMBOLS = 1000

#: NSE's own industry names (the Industry column of its index files), plus "Banks", which NSE files under Financial Services
#: and Yahoo tags separately.
SECTORS = (
    "Automobile and Auto Components", "Capital Goods", "Chemicals", "Construction", "Construction Materials", "Consumer Durables",
    "Consumer Services", "Diversified", "Fast Moving Consumer Goods", "Financial Services", "Forest Materials", "Healthcare",
    "Information Technology", "Media Entertainment & Publication", "Metals & Mining", "Oil Gas & Consumable Fuels", "Power", "Realty",
    "Services", "Telecommunication", "Textiles", "Utilities", "Banks",
)
_SECTOR_BY_LOWER = {x.lower(): x for x in SECTORS}


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    kind: str            # "number" or "stage"
    unit: str            # "%", "x", "Rs", "", "Cr"
    meaning: str
    lo: float = -1e9     # sanity range a rule value must fall in
    hi: float = 1e9


METRICS: dict[str, Metric] = {m.id: m for m in [
    Metric("price", "Price", "number", "Rs", "Last close in rupees.", 0, 1e7),
    Metric("change_1d_pct", "1-day change", "number", "%", "Change in the last close versus the close before it.", -100, 1000),
    Metric("change_5d_pct", "5-day change", "number", "%", "Change over the last 5 sessions.", -100, 1000),
    Metric("change_1m_pct", "1-month change", "number", "%", "Change over the last 21 sessions.", -100, 1000),
    Metric("change_3m_pct", "3-month change", "number", "%", "Change over the last 63 sessions.", -100, 2000),
    Metric("change_6m_pct", "6-month change", "number", "%", "Change over the last 126 sessions.", -100, 3000),
    Metric("rsi14", "RSI (14 sessions)", "number", "", "Relative Strength Index, 0 to 100. Above 70 is often called overbought, below 30 oversold.", 0, 100),
    Metric("from_52w_high_pct", "From 52-week high", "number", "%", "How far the last close is below the 52-week high. 0 means at the high; -10 means 10% below it.", -100, 0),
    Metric("from_52w_low_pct", "From 52-week low", "number", "%", "How far the last close is above the 52-week low. 0 means at the low; 50 means 50% above it.", 0, 10000),
    Metric("vol_ratio", "Volume vs average", "number", "x", "Today's volume divided by the average of the previous 20 sessions. 2 means twice as busy as usual.", 0, 1000),
    Metric("vs_ma50_pct", "Vs 50-day average", "number", "%", "How far the close is above (+) or below (-) its 50-day average price.", -100, 1000),
    Metric("vs_ma200_pct", "Vs 200-day average", "number", "%", "How far the close is above (+) or below (-) its 200-day average price.", -100, 1000),
    Metric("rs_score", "Relative strength", "number", "", "Where the stock's 3-month gain ranks among the stocks screened, 1 to 100. 100 = strongest of the group.", 0, 100),
    Metric("market_cap_cr", "Market cap", "number", "Cr", "Company value in crore rupees (1 lakh crore = 100000).", 0, 1e8),
    Metric("sector", "Sector", "sector", "", "NSE's industry for the company, for example Information Technology or Healthcare. 'Banks' picks out banks, "
           "which NSE files under Financial Services.", 0, 0),
    Metric("stage", "Market stage", "stage", "", "Markup: price above its 50-day and 200-day averages, with the 50 above the 200. Markdown: the reverse. "
           "Accumulation: price back above the 50-day but the 50 is still under the 200. Distribution: price dipped under the 50-day while the 50 is still above the 200. "
           "A simplified rule of thumb, not an official definition.", 0, 0),
]}

#: Everything except these needs daily prices. A screen that only uses these can skip the price download.
NO_PRICE_METRICS = frozenset({"market_cap_cr", "sector"})
NUMBER_OPS = ("gt", "gte", "lt", "lte", "between")
STAGE_OPS = ("eq", "in")
OP_WORDS = {"gt": "above", "gte": "at least", "lt": "below", "lte": "at most", "between": "between", "eq": "is", "in": "is one of"}


class SpecError(ValueError):
    """A rule the screener cannot run. The message is plain English and safe to show."""


# ----------------------------------------------------------------------------- metrics
def rsi(close: pd.Series, n: int = 14) -> float | None:
    d = close.diff().dropna()
    if len(d) < n + 1:
        return None
    up, dn = d.clip(lower=0), (-d).clip(lower=0)
    au = up.ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    ad = dn.ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    if ad == 0:
        return 100.0 if au > 0 else 50.0
    return float(100 - 100 / (1 + au / ad))


def _pct(a: float, b: float) -> float | None:
    return (a / b - 1.0) * 100.0 if b and math.isfinite(a) and math.isfinite(b) and b > 0 else None


def stage_of(close: float, ma50: float | None, ma200: float | None) -> str | None:
    if ma50 is None or ma200 is None:
        return None
    if close > ma50 > ma200:
        return "Markup"
    if close < ma50 < ma200:
        return "Markdown"
    if close >= ma50:
        return "Accumulation"
    return "Distribution"


def compute_metrics(df: pd.DataFrame) -> dict | None:
    """Metrics from one stock's daily bars (columns Close, optionally High, Low, Volume). None if there is too little history."""
    if df is None or "Close" not in df.columns:
        return None
    d = df.dropna(subset=["Close"])
    d = d[d["Close"] > 0]
    if len(d) < MIN_BARS:
        return None
    c = d["Close"].astype(float)
    last = float(c.iloc[-1])
    n = len(c)

    def back(k: int) -> float | None:
        return _pct(last, float(c.iloc[-1 - k])) if n > k else None

    hi_src = d["High"] if "High" in d.columns and d["High"].notna().any() else c
    lo_src = d["Low"] if "Low" in d.columns and d["Low"].notna().any() else c
    w = slice(-252, None)
    hi52, lo52 = float(hi_src.iloc[w].max()), float(lo_src.iloc[w].min())
    ma50 = float(c.iloc[-50:].mean()) if n >= 50 else None
    ma200 = float(c.iloc[-200:].mean()) if n >= 200 else None
    vol_ratio = None
    if "Volume" in d.columns:
        v = d["Volume"].astype(float)
        prev = v.iloc[-21:-1]
        if len(prev) >= 10 and prev.mean() > 0 and v.iloc[-1] >= 0 and math.isfinite(float(v.iloc[-1])):
            vol_ratio = float(v.iloc[-1] / prev.mean())
    return {
        "as_of": d.index[-1].strftime("%Y-%m-%d") if hasattr(d.index[-1], "strftime") else str(d.index[-1])[:10],
        "price": round(last, 2),
        "change_1d_pct": back(1), "change_5d_pct": back(5), "change_1m_pct": back(21), "change_3m_pct": back(63), "change_6m_pct": back(126),
        "rsi14": rsi(c),
        "from_52w_high_pct": min(0.0, _pct(last, hi52)) if _pct(last, hi52) is not None else None,
        "from_52w_low_pct": max(0.0, _pct(last, lo52)) if _pct(last, lo52) is not None else None,
        "vol_ratio": vol_ratio,
        "vs_ma50_pct": _pct(last, ma50) if ma50 else None,
        "vs_ma200_pct": _pct(last, ma200) if ma200 else None,
        "stage": stage_of(last, ma50, ma200),
    }


def add_relative_strength(rows: list[dict]) -> None:
    """rs_score: percentile rank (1 to 100) of the 3-month change among the stocks that have one."""
    have = sorted((r["change_3m_pct"], i) for i, r in enumerate(rows) if r.get("change_3m_pct") is not None)
    n = len(have)
    for r in rows:
        r["rs_score"] = None
    for rank, (_v, i) in enumerate(have):
        rows[i]["rs_score"] = max(1, round((rank + 1) / n * 100)) if n > 1 else 50


# ----------------------------------------------------------------------------- spec validation
def _num(v, label: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise SpecError(f"The value for {label} should be a number.")
    return float(v)


def clean_condition(c: object) -> dict:
    if not isinstance(c, dict):
        raise SpecError("A rule was not in a form I can read.")
    mid, op = c.get("metric"), c.get("op")
    m = METRICS.get(mid) if isinstance(mid, str) else None
    if m is None:
        raise SpecError(f"I do not have a metric called '{mid}'.")
    if m.kind == "sector":
        if op not in STAGE_OPS:
            raise SpecError("Sector can only be matched with 'is' or 'is one of'.")
        raw = c.get("value")
        vals = raw if isinstance(raw, list) else [raw]
        canon = [_SECTOR_BY_LOWER.get(str(x).strip().lower()) for x in vals]
        if not vals or any(v is None for v in canon):
            bad = next(str(x) for x, v in zip(vals, canon) if v is None) if vals else ""
            raise SpecError(f"I do not have a sector called '{bad}'. Sectors are NSE's own: " + ", ".join(SECTORS) + ".")
        canon = list(dict.fromkeys(canon))
        return {"metric": mid, "op": "eq" if len(canon) == 1 else "in", "value": canon[0] if len(canon) == 1 else canon}
    if m.kind == "stage":
        if op not in STAGE_OPS:
            raise SpecError("Market stage can only be matched with 'is' or 'is one of'.")
        raw = c.get("value")
        vals = raw if isinstance(raw, list) else [raw]
        vals = [str(x).strip().capitalize() for x in vals]
        if not vals or any(v not in STAGES for v in vals):
            raise SpecError("Market stage should be one of: " + ", ".join(STAGES) + ".")
        vals = list(dict.fromkeys(vals))
        return {"metric": mid, "op": "eq" if len(vals) == 1 else "in", "value": vals[0] if len(vals) == 1 else vals}
    if op not in NUMBER_OPS:
        raise SpecError(f"{m.label} can be compared with above, below, at least, at most or between.")
    if op == "between":
        raw = c.get("value")
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            raise SpecError(f"'between' for {m.label} needs a low and a high number.")
        lo, hi = _num(raw[0], m.label), _num(raw[1], m.label)
        if lo > hi:
            lo, hi = hi, lo
        val: float | list[float] = [lo, hi]
        check = (lo, hi)
    else:
        val = _num(c.get("value"), m.label)
        check = (val,)
    if any(x < m.lo or x > m.hi for x in check):
        raise SpecError(f"{m.label} must be between {m.lo:g} and {m.hi:g}; that value is outside it.")
    return {"metric": mid, "op": op, "value": val}


def clean_spec(spec: object) -> dict:
    """Validate and normalise a whole screen. Raises SpecError with a plain-English reason."""
    if not isinstance(spec, dict):
        raise SpecError("The screen was not in a form I can read.")
    conds = spec.get("conditions")
    if not isinstance(conds, list):
        conds = []
    if len(conds) > MAX_CONDITIONS:
        raise SpecError(f"Use at most {MAX_CONDITIONS} rules in one screen.")
    out_conds = [clean_condition(c) for c in conds]
    u = spec.get("universe") if isinstance(spec.get("universe"), dict) else {}
    syms = u.get("symbols")
    if syms is not None:
        if not isinstance(syms, list) or not 1 <= len(syms) <= 500 or not all(isinstance(x, str) for x in syms):
            raise SpecError("A pasted list should have between 1 and 500 tickers.")
        universe: dict = {"kind": "list", "symbols": [x for x in syms]}
    elif u.get("size") is not None and u.get("index") is None:
        size = u.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size not in UNIVERSE_SIZES:
            size = 250
        universe = {"kind": "top", "size": size}
    else:
        from ..data.nse_lists import INDEX_FILES  # local import: keeps this module free of network code

        idx = u.get("index") if u.get("index") in INDEX_FILES else DEFAULT_INDEX
        universe = {"kind": "index", "index": idx}
    needs_prices = any(c["metric"] not in NO_PRICE_METRICS for c in out_conds)
    s_in = spec.get("sort") if isinstance(spec.get("sort"), dict) else {}
    sm = s_in.get("metric")
    if not (sm in METRICS and METRICS[sm].kind == "number"):
        sm = "rs_score" if needs_prices else "market_cap_cr"
    direction = "asc" if s_in.get("dir") == "asc" else "desc"
    limit = spec.get("limit", DEFAULT_LIMIT)
    limit = limit if isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= MAX_LIMIT else DEFAULT_LIMIT
    return {"universe": universe, "conditions": out_conds, "sort": {"metric": sm, "dir": direction}, "limit": limit}


def needs_prices(spec: dict) -> bool:
    """Does this screen need daily prices (RSI, changes, volume, stage...)? If not, the slow price download is skipped."""
    return any(c["metric"] not in NO_PRICE_METRICS for c in spec["conditions"]) or spec["sort"]["metric"] not in NO_PRICE_METRICS


def tv_symbol(code: str) -> str | None:
    """TradingView's name for an NSE stock: NSE: plus the code, with & and - written as _ (M&M -> NSE:M_M). None if not an NSE code."""
    c = (code or "").strip().upper()
    return "NSE:" + re.sub(r"[&-]", "_", c) if re.match(r"^[A-Z0-9][A-Z0-9&-]{0,19}$", c) else None


def tradingview_text(symbols: list[str]) -> str:
    """The import file: one symbol per line, no header, no blank lines, no duplicates, newline at the end."""
    seen: set[str] = set()
    out = [x for x in symbols if x and not (x in seen or seen.add(x))]
    return "".join(x + "\n" for x in out)


def describe_condition(c: dict) -> str:
    m = METRICS[c["metric"]]
    u = "" if m.unit in ("", "Rs", "Cr") else m.unit
    pre = "\u20b9" if m.unit == "Rs" else ""
    post = " Cr" if m.unit == "Cr" else ""

    def f(x: float) -> str:
        return f"{pre}{x:,.2f}".rstrip("0").rstrip(".") + u + post

    if m.kind in ("stage", "sector"):
        v = c["value"]
        return f"{m.label} is " + (v if isinstance(v, str) else " or ".join(v))
    if c["op"] == "between":
        return f"{m.label} between {f(c['value'][0])} and {f(c['value'][1])}"
    return f"{m.label} {OP_WORDS[c['op']]} {f(c['value'])}"


# ----------------------------------------------------------------------------- the filter
def matches(row: dict, c: dict) -> bool:
    if c["metric"] == "sector":
        tags = row.get("sector_tags") or ()
        want = c["value"] if isinstance(c["value"], list) else [c["value"]]
        return any(w in tags for w in want)
    v = row.get(c["metric"])
    if v is None:
        return False
    op, val = c["op"], c["value"]
    if op == "eq":
        return v == val
    if op == "in":
        return v in val
    if op == "gt":
        return v > val
    if op == "gte":
        return v >= val
    if op == "lt":
        return v < val
    if op == "lte":
        return v <= val
    return val[0] <= v <= val[1]


def run_screen(rows: list[dict], spec: dict) -> dict:
    """rows: one dict per stock (symbol, name, plus metrics, rs_score already added). spec: a cleaned spec."""
    conds = spec["conditions"]
    hit = [r for r in rows if all(matches(r, c) for c in conds)]
    sm, rev = spec["sort"]["metric"], spec["sort"]["dir"] == "desc"
    have = [r for r in hit if r.get(sm) is not None]
    missing = [r for r in hit if r.get(sm) is None]
    have.sort(key=lambda r: (r[sm], r["symbol"]), reverse=rev)
    ordered = have + missing
    return {"matched": len(hit), "screened": len(rows), "rows": ordered[: spec["limit"]], "all": ordered}


def row_out(r: dict) -> dict:
    """The JSON-safe, rounded form of a result row."""
    out = {"symbol": r["symbol"], "name": r.get("name") or "", "as_of": r.get("as_of"), "tv_symbol": r.get("tv_symbol"),
           "is_bank": bool(r.get("is_bank"))}
    for mid, m in METRICS.items():
        v = r.get(mid)
        if m.kind == "sector":
            out[mid] = v if isinstance(v, str) else None
        elif m.kind == "stage":
            out[mid] = v
        else:
            out[mid] = None if v is None or not math.isfinite(float(v)) else round(float(v), 2 if mid != "market_cap_cr" else 0)
    return out


def catalogue() -> list[dict]:
    return [{"id": m.id, "label": m.label, "kind": m.kind, "unit": m.unit, "meaning": m.meaning} for m in METRICS.values()]


def missing_counts(rows: list[dict], spec: dict) -> dict[str, int]:
    """For each metric a rule uses: how many screened stocks had no value for it (and so could never match that rule)."""
    out: dict[str, int] = {}
    for mid in dict.fromkeys(c["metric"] for c in spec["conditions"]):
        key = "sector_tags" if mid == "sector" else mid
        n = sum(1 for r in rows if not r.get(key) and r.get(key) != 0)
        if n:
            out[mid] = n
    return out


__all__ = ["METRICS", "STAGES", "SECTORS", "SpecError", "needs_prices", "tv_symbol", "tradingview_text", "missing_counts", "clean_spec", "compute_metrics", "add_relative_strength", "run_screen", "describe_condition",
           "row_out", "catalogue", "rsi", "stage_of", "np"]
