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

CAPS_TTL_S = 6 * 3600
BANK_INDUSTRIES = ("Banks\u2014Regional", "Banks\u2014Diversified")   # Yahoo's own industry names (with an em dash)

_universe_cache: dict[int, tuple[float, list[dict]]] = {}
_prices_cache: dict[str, tuple[float, pd.DataFrame]] = {}
_caps_cache: list = []        # [(time, {NSE code: market cap in crore})]
_banks_cache: list = []       # [(time, {NSE code})]


def clear_cache() -> None:
    _daily_cache.clear()
    _universe_cache.clear()
    _prices_cache.clear()
    _caps_cache.clear()
    _banks_cache.clear()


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


def _slice(df: pd.DataFrame, sym: str, single: bool = False) -> pd.DataFrame | None:
    """One stock's bars out of a Yahoo download. With group_by="ticker" Yahoo puts the symbol on top even for a batch of ONE,
    so the symbol is always looked up when the columns are two-level. A plain one-level table (a single stock from a CSV or
    a test) is taken as it is."""
    if isinstance(df.columns, pd.MultiIndex):
        try:
            part = df[sym]
        except KeyError:
            return None
    else:
        part = df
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


def _screen_codes(extra: list, want_caps: bool) -> dict[str, float | None]:
    """Every NSE-listed stock Yahoo returns for the query, paged. {NSE code: market cap in crore or None}. Blocking."""
    import yfinance as yf
    from yfinance import EquityQuery

    out: dict[str, float | None] = {}
    off = 0
    while off < 5000:
        q = EquityQuery("and", [EquityQuery("eq", ["region", "in"]), EquityQuery("eq", ["exchange", "NSI"]), *extra])
        r = yf.screen(q, sortField="intradaymarketcap", sortAsc=False, size=250, offset=off)
        quotes = r.get("quotes") or []
        for x in quotes:
            sym = x.get("symbol")
            if isinstance(sym, str) and sym.endswith(".NS"):
                cap = x.get("marketCap")
                out[sym[:-3]] = (cap / 1e7) if want_caps and isinstance(cap, (int, float)) and cap > 0 else None
        off += len(quotes)
        if len(quotes) < 250:
            break
    return out


def _yahoo_caps() -> dict[str, float]:
    from yfinance import EquityQuery

    got = _screen_codes([EquityQuery("gt", ["intradaymarketcap", 0])], True)
    caps = {k: v for k, v in got.items() if v}
    if not caps:
        raise LookupError("Yahoo did not return market caps just now.")
    return caps


def market_caps(fetcher: Callable[[], dict[str, float]] | None = None) -> dict[str, float]:
    """{NSE code: market cap in crore rupees} from Yahoo. A stock Yahoo has no figure for is simply absent."""
    if _caps_cache and time.monotonic() - _caps_cache[0][0] < CAPS_TTL_S:
        return _caps_cache[0][1]
    caps = (fetcher or _yahoo_caps)()
    _caps_cache[:] = [(time.monotonic(), caps)]
    return caps


def _yahoo_banks() -> set[str]:
    from yfinance import EquityQuery

    out: set[str] = set()
    for ind in BANK_INDUSTRIES:
        out |= set(_screen_codes([EquityQuery("eq", ["industry", ind])], False))
    return out


def bank_symbols(fetcher: Callable[[], set[str]] | None = None) -> set[str]:
    """NSE codes Yahoo files under banks. NSE's own sectors have no 'Banks' (they sit inside Financial Services)."""
    if _banks_cache and time.monotonic() - _banks_cache[0][0] < CAPS_TTL_S:
        return _banks_cache[0][1]
    banks = (fetcher or _yahoo_banks)()
    _banks_cache[:] = [(time.monotonic(), banks)]
    return banks


# ---- two years of daily bars, for the signal scan (the engine's default window) ---------------------------------------
DAILY_TTL_S = 15 * 60
_daily_cache: dict[str, tuple[float, pd.DataFrame]] = {}


def _yahoo_daily(symbols: list[str]) -> pd.DataFrame:
    import yfinance as yf

    return yf.download(symbols, period="2y", interval="1d", auto_adjust=False, group_by="ticker", threads=True, progress=False)


def clear_daily_cache() -> None:
    _daily_cache.clear()


def daily_histories(symbols: list[str], fetcher: Callable[[list[str]], pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
    """{symbol: two years of daily bars}. A symbol Yahoo could not supply is simply missing; one bad batch never fails the rest."""
    out: dict[str, pd.DataFrame] = {}
    need: list[str] = []
    now = time.monotonic()
    for s in symbols:
        hit = _daily_cache.get(s)
        if hit and now - hit[0] < DAILY_TTL_S:
            out[s] = hit[1]
        else:
            need.append(s)
    for i in range(0, len(need), BATCH):
        chunk = need[i : i + BATCH]
        try:
            df = (fetcher or _yahoo_daily)(chunk)
        except Exception:
            continue
        if df is None or len(df) == 0:
            continue
        for s in chunk:
            part = _slice(df, s, single=len(chunk) == 1)
            if part is not None:
                _daily_cache[s] = (time.monotonic(), part)
                out[s] = part
    return out
