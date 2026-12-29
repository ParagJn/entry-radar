"""Where a screen gets its stocks and prices: Yahoo only (Google Finance has no usable API).

Blocking yfinance calls run in worker threads. Results are cached in memory for a short time so a second question about the same
group of stocks is fast. One stock failing never fails the screen."""
from __future__ import annotations

import time
from typing import Callable

import pandas as pd

UNIVERSE_TTL_S = 6 * 3600
PRICES_TTL_S = 15 * 60
MIN_CAP_RS = 5_000_000_000      # Rs 500 Cr: below this, Yahoo's data is thin and the stock is hard to trade
BATCH = 100

_universe_cache: dict[int, tuple[float, list[dict]]] = {}
_prices_cache: dict[str, tuple[float, pd.DataFrame]] = {}


def clear_cache() -> None:
    _universe_cache.clear()
    _prices_cache.clear()


def _yahoo_top(size: int) -> list[dict]:
    """The `size` largest NSE-listed stocks by market cap. Blocking."""
    import yfinance as yf
    from yfinance import EquityQuery

    out: list[dict] = []
    off = 0
    while len(out) < size:
        q = EquityQuery("and", [EquityQuery("eq", ["region", "in"]), EquityQuery("eq", ["exchange", "NSI"]),
                                EquityQuery("gt", ["intradaymarketcap", MIN_CAP_RS])])
        r = yf.screen(q, sortField="intradaymarketcap", sortAsc=False, size=min(250, size - len(out)), offset=off)
        quotes = r.get("quotes") or []
        for x in quotes:
            sym = x.get("symbol")
            if isinstance(sym, str) and sym.endswith(".NS"):
                out.append({"symbol": sym, "name": x.get("longName") or x.get("shortName") or "", "market_cap_cr": (x.get("marketCap") or 0) / 1e7 or None})
        off += len(quotes)
        if len(quotes) < 1:
            break
    if not out:
        raise LookupError("Yahoo did not return a list of stocks just now.")
    return out[:size]


def top_universe(size: int, fetcher: Callable[[int], list[dict]] | None = None) -> list[dict]:
    hit = _universe_cache.get(size)
    if hit and time.monotonic() - hit[0] < UNIVERSE_TTL_S:
        return hit[1]
    rows = (fetcher or _yahoo_top)(size)
    _universe_cache[size] = (time.monotonic(), rows)
    return rows


def _yahoo_history(symbols: list[str]) -> pd.DataFrame:
    import yfinance as yf

    return yf.download(symbols, period="1y", interval="1d", auto_adjust=False, group_by="ticker", threads=True, progress=False)


def _slice(df: pd.DataFrame, sym: str, single: bool) -> pd.DataFrame | None:
    try:
        part = df if single else df[sym]
    except KeyError:
        return None
    part = part.dropna(how="all")
    return part if len(part) else None


def histories(symbols: list[str], fetcher: Callable[[list[str]], pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
    """{symbol: daily bars}. Symbols Yahoo could not supply are simply missing."""
    out: dict[str, pd.DataFrame] = {}
    need: list[str] = []
    now = time.monotonic()
    for s in symbols:
        hit = _prices_cache.get(s)
        if hit and now - hit[0] < PRICES_TTL_S:
            out[s] = hit[1]
        else:
            need.append(s)
    for i in range(0, len(need), BATCH):
        chunk = need[i : i + BATCH]
        try:
            df = (fetcher or _yahoo_history)(chunk)
        except Exception:
            continue  # this chunk is skipped; the screen reports how many stocks it could read
        if df is None or len(df) == 0:
            continue
        for s in chunk:
            part = _slice(df, s, single=len(chunk) == 1)
            if part is not None:
                _prices_cache[s] = (time.monotonic(), part)
                out[s] = part
    return out
