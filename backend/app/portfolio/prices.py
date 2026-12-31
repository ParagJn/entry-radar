"""Latest-close lookup from Yahoo Finance (symbols only leave the machine). Blocking yfinance runs in worker threads
with a deadline; one symbol failing never fails the others."""
from __future__ import annotations

import math
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from datetime import date
from decimal import Decimal
from typing import Callable

from .money import round_half_up

PER_SYMBOL_TIMEOUT_S = 15.0
Fetcher = Callable[[str], "tuple[int, date]"]


def fetch_latest_close(symbol: str) -> tuple[int, date]:
    """Blocking. Returns (price in paise, date of the last close returned). Raises on any problem."""
    price, as_of, _prev = fetch_last_two_closes(symbol)
    return price, as_of


def fetch_last_two_closes(symbol: str) -> tuple[int, date, tuple[int, date] | None]:
    """Blocking. (latest close in paise, its date, (the close before it, its date) or None). Raises if there is no usable latest close."""
    import yfinance as yf

    hist = yf.Ticker(symbol).history(period="10d", auto_adjust=False, actions=False)
    if hist is None or len(hist) == 0 or "Close" not in hist.columns:
        raise LookupError(f"Yahoo had no recent price for {symbol}.")
    closes = hist["Close"].dropna()
    if len(closes) == 0:
        raise LookupError(f"Yahoo had no recent price for {symbol}.")

    def one(pos: int) -> tuple[int, date] | None:
        v = float(closes.iloc[pos])
        if not math.isfinite(v) or v <= 0:
            return None
        idx = closes.index[pos]
        return round_half_up(Decimal(str(v)) * 100), (idx.date() if hasattr(idx, "date") else date.fromisoformat(str(idx)[:10]))

    last = one(-1)
    if last is None:
        raise LookupError(f"Yahoo returned an unusable price for {symbol}.")
    prev = one(-2) if len(closes) >= 2 else None
    if prev is not None and prev[1] >= last[1]:
        prev = None                       # two bars on the same day would not be "yesterday"
    return last[0], last[1], prev


def refresh(symbols: list[str], fetcher: Fetcher | None = None, timeout: float = PER_SYMBOL_TIMEOUT_S) -> list[dict]:
    """[{symbol, ok, price_paise, as_of, message}] in the order given. Never raises for a single symbol."""
    fetch = fetcher or fetch_last_two_closes
    if not symbols:
        return []
    out: dict[str, dict] = {}
    pool = ThreadPoolExecutor(max_workers=min(8, len(symbols)), thread_name_prefix="price")
    try:
        futures = {s: pool.submit(fetch, s) for s in symbols}
        deadline = time.monotonic() + timeout
        for s, fut in futures.items():
            try:
                got = fut.result(timeout=max(0.05, deadline - time.monotonic()))
                price, as_of = got[0], got[1]
                prev = got[2] if len(got) > 2 else None
                if not isinstance(price, int) or price <= 0:
                    raise ValueError("bad price")
                if not (isinstance(prev, tuple) and len(prev) == 2 and isinstance(prev[0], int) and prev[0] > 0 and isinstance(prev[1], date) and prev[1] < as_of):
                    prev = None
                out[s] = {"symbol": s, "ok": True, "price_paise": price, "as_of": as_of, "prev_price_paise": prev[0] if prev else None,
                          "prev_as_of": prev[1] if prev else None, "message": "Updated from Yahoo Finance."}
            except FutureTimeout:
                out[s] = _fail(s, "Yahoo Finance did not answer in time. Try again in a moment, or set the price yourself.")
            except LookupError as exc:
                out[s] = _fail(s, str(exc))
            except Exception:  # yfinance raises many types; the reason is not useful to a learner
                out[s] = _fail(s, f"Could not get a price for {s} from Yahoo Finance. Try again, or set the price yourself.")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return [out[s] for s in symbols]


def _fail(symbol: str, message: str) -> dict:
    return {"symbol": symbol, "ok": False, "price_paise": None, "as_of": None, "prev_price_paise": None, "prev_as_of": None, "message": message}
