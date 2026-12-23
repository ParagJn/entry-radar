"""Hourly swing for the latest NSE session, built from Yahoo 15-minute bars. Blocking yfinance runs in worker threads
with a deadline; one symbol failing never fails the others."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import timedelta

import pandas as pd

IST = "Asia/Kolkata"
PER_SYMBOL_TIMEOUT_S = 20.0
BAR = timedelta(minutes=15)
# (label, minutes after midnight). The last point is the close: the 15:15 bar ends at 15:30.
MARKS = [("10 am", 10 * 60), ("11 am", 11 * 60), ("12 pm", 12 * 60), ("1 pm", 13 * 60), ("2 pm", 14 * 60), ("Close", 15 * 60 + 30)]
OPEN_MIN = 9 * 60 + 15


def fetch_bars(symbol: str) -> pd.DataFrame:
    """Blocking. 15-minute bars for the last few sessions. Raises on any problem."""
    import yfinance as yf

    df = yf.Ticker(symbol).history(period="5d", interval="15m", auto_adjust=False, actions=False)
    if df is None or len(df) == 0 or "Close" not in df.columns:
        raise LookupError(f"Yahoo had no intraday prices for {symbol}.")
    return df


def build_hourly(df: pd.DataFrame) -> dict:
    """Pure. {session, open, points:[{label, price|None}], change_pct}. Uses the latest session in the bars.
    The price at an hour mark is the close of the last bar that ended on or before it, so a mark the market has not
    reached yet (or a stock that has not traded by then) is None."""
    d = df.dropna(subset=["Close"])
    if len(d) == 0:
        raise LookupError("No intraday prices came back.")
    idx = d.index
    idx = idx.tz_localize(IST) if idx.tz is None else idx.tz_convert(IST)
    d = d.set_axis(idx)
    session = idx[-1].date()
    day = d[[t.date() == session for t in idx]]
    starts = day.index
    mins = [t.hour * 60 + t.minute for t in starts]
    ends = [m + 15 for m in mins]
    last_end = ends[-1]
    first_open = float(day["Open"].iloc[0]) if "Open" in day.columns and not math.isnan(float(day["Open"].iloc[0])) else float(day["Close"].iloc[0])
    points = []
    for label, mark in MARKS:
        price = None
        if last_end >= mark:
            for e, c in zip(ends, day["Close"]):
                if e <= mark:
                    price = float(c)
        points.append({"label": label, "price": None if price is None or not math.isfinite(price) else round(price, 2)})
    reached = [p["price"] for p in points if p["price"] is not None]
    now = reached[-1] if reached else float(day["Close"].iloc[-1])
    return {
        "session": session,
        "open": round(first_open, 2),
        "points": points,
        "change_pct": round((now - first_open) / first_open * 100, 2) if first_open > 0 else None,
        "complete": last_end >= MARKS[-1][1],
    }


def hourly(symbols: list[str], fetcher=None, timeout: float = PER_SYMBOL_TIMEOUT_S) -> list[dict]:
    """[{symbol, ok, message, data}] in the order given. Never raises for a single symbol."""
    fetch = fetcher or fetch_bars
    if not symbols:
        return []
    out: dict[str, dict] = {}
    pool = ThreadPoolExecutor(max_workers=min(8, len(symbols)), thread_name_prefix="intraday")
    try:
        futures = {s: pool.submit(fetch, s) for s in symbols}
        deadline = time.monotonic() + timeout
        for s, fut in futures.items():
            try:
                out[s] = {"symbol": s, "ok": True, "message": "", "data": build_hourly(fut.result(timeout=max(0.05, deadline - time.monotonic())))}
            except FutureTimeout:
                out[s] = _fail(s, "Yahoo Finance did not answer in time.")
            except LookupError as exc:
                out[s] = _fail(s, str(exc))
            except Exception:
                out[s] = _fail(s, f"Could not get hourly prices for {s} from Yahoo Finance.")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return [out[s] for s in symbols]


def _fail(symbol: str, message: str) -> dict:
    return {"symbol": symbol, "ok": False, "message": message, "data": None}
