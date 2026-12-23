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
    import yfinance as yf

    hist = yf.Ticker(symbol).history(period="10d", auto_adjust=False, actions=False)
    if hist is None or len(hist) == 0 or "Close" not in hist.columns:
        raise LookupError(f"Yahoo had no recent price for {symbol}.")
    closes = hist["Close"].dropna()
    if len(closes) == 0:
        raise LookupError(f"Yahoo had no recent price for {symbol}.")
    value = float(closes.iloc[-1])
    if not math.isfinite(value) or value <= 0:
        raise LookupError(f"Yahoo returned an unusable price for {symbol}.")
    idx = closes.index[-1]
    as_of = idx.date() if hasattr(idx, "date") else date.fromisoformat(str(idx)[:10])
    return round_half_up(Decimal(str(value)) * 100), as_of


def refresh(symbols: list[str], fetcher: Fetcher | None = None, timeout: float = PER_SYMBOL_TIMEOUT_S) -> list[dict]:
    """[{symbol, ok, price_paise, as_of, message}] in the order given. Never raises for a single symbol."""
    fetch = fetcher or fetch_latest_close
    if not symbols:
        return []
    out: dict[str, dict] = {}
    pool = ThreadPoolExecutor(max_workers=min(8, len(symbols)), thread_name_prefix="price")
    try:
        futures = {s: pool.submit(fetch, s) for s in symbols}
        deadline = time.monotonic() + timeout
        for s, fut in futures.items():
            try:
                price, as_of = fut.result(timeout=max(0.05, deadline - time.monotonic()))
                if not isinstance(price, int) or price <= 0:
                    raise ValueError("bad price")
                out[s] = {"symbol": s, "ok": True, "price_paise": price, "as_of": as_of, "message": "Updated from Yahoo Finance."}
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
    return {"symbol": symbol, "ok": False, "price_paise": None, "as_of": None, "message": message}
