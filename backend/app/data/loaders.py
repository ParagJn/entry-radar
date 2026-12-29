"""Price-history loaders: tolerant CSV parser, Yahoo fetch, and date-range filter."""
from __future__ import annotations

import asyncio
import csv
import io
import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

COLUMNS = ["date", "close", "open", "high", "low", "volume", "delivery_pct", "bulk_cr"]
MIN_ROWS = 20
DEFAULT_RANGE_DAYS = 730
YAHOO_TIMEOUT_S = 25.0


class DataNotFound(Exception):
    """No data for the symbol / range (HTTP 404)."""


class DataSourceError(Exception):
    """The data source could not be reached (HTTP 502)."""


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower().lstrip("\ufeff")).strip("_")


ALIASES: dict[str, str] = {}
for _canon, _names in {
    "date": ["date", "datetime", "day", "timestamp", "trade_date", "trading_date"],
    "close": ["close", "close_price", "closing_price", "closing", "ltp", "last_price", "price"],
    "open": ["open", "open_price", "opening_price"],
    "high": ["high", "high_price", "day_high"],
    "low": ["low", "low_price", "day_low"],
    "volume": ["volume", "vol", "total_traded_quantity", "traded_quantity", "ttl_trd_qnty", "shares_traded"],
    "delivery_pct": [
        "delivery_pct", "delivery", "delivery_percent", "delivery_percentage", "deliv_per",
        "del_pct", "delivery_qty_pct", "pct_delivery", "deliverable_pct",
    ],
    "bulk_cr": [
        "bulk_cr", "bulk_block_bought_cr", "bulk_block_cr", "bulk_deal_cr", "bulk_deals_cr",
        "bulk_bought_cr", "deal_cr", "deals_cr", "bulk_block_deal_cr",
    ],
}.items():
    for _n in _names:
        ALIASES[_n] = _canon

_ISO_RE = re.compile(r"^\s*\d{4}[-/.]\d{1,2}[-/.]\d{1,2}")


def _parse_dates(series: pd.Series) -> pd.Series:
    """ISO dates parsed as-is; anything else parsed day-first (dd-mm-yyyy, dd/mm/yyyy, 12 May 2026)."""
    out = []
    for raw in series.astype(str):
        text = raw.strip()
        if not text or text.lower() in ("nan", "nat", "none"):
            out.append(pd.NaT)
            continue
        try:
            ts = pd.to_datetime(text, dayfirst=not _ISO_RE.match(text))
        except (ValueError, TypeError, OverflowError):
            ts = pd.NaT
        out.append(ts)
    dates = pd.Series(pd.to_datetime(out, errors="coerce"), index=series.index)
    if getattr(dates.dt, "tz", None) is not None:
        dates = dates.dt.tz_localize(None)
    return dates.dt.normalize()


def _to_number(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return series.astype(float)
    cleaned = (
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("%", "", regex=False)
        .str.replace(r"[^\d.\-eE+]", "", regex=True)
        .replace({"": np.nan, "-": np.nan, "nan": np.nan, "None": np.nan})
    )
    return pd.to_numeric(cleaned, errors="coerce")


def _finish(df: pd.DataFrame) -> pd.DataFrame:
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = np.nan
    df = df[COLUMNS].copy()
    df = df.dropna(subset=["date", "close"])
    df = df[df["close"] > 0]
    df = df.sort_values("date").drop_duplicates(subset="date", keep="last").reset_index(drop=True)
    return df


def load_csv(data: bytes) -> pd.DataFrame:
    """Parse an uploaded CSV into the canonical frame. Raises ValueError with a human message."""
    if not data or not data.strip():
        raise ValueError("The CSV file is empty.")
    text = None
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            continue
    if text is None:  # pragma: no cover - latin-1 never fails
        raise ValueError("Could not read the CSV file: unknown text encoding.")
    try:
        raw = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=str, skip_blank_lines=True)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError, csv.Error) as exc:
        raise ValueError(f"Could not read the CSV file ({type(exc).__name__}). Check it is comma-separated with a header row.") from None

    renamed: dict[str, str] = {}
    seen: set[str] = set()
    for col in raw.columns:
        canon = ALIASES.get(_norm(col))
        if canon and canon not in seen:
            renamed[col] = canon
            seen.add(canon)
    df = raw.rename(columns=renamed)[[c for c in renamed.values()]]

    missing = [c for c in ("date", "close") if c not in df.columns]
    if missing:
        found = ", ".join(str(c) for c in raw.columns) or "none"
        hint = ""
        if "close" in missing and any(_norm(c) in ("adj_close", "adjusted_close") for c in raw.columns):
            hint = " 'Adj Close' is not accepted; add a plain 'Close' column."
        raise ValueError(f"The CSV is missing the required column(s): {', '.join(missing)}. Columns found: {found}.{hint}")

    df = df.copy()
    df["date"] = _parse_dates(df["date"])
    for col in [c for c in df.columns if c != "date"]:
        df[col] = _to_number(df[col])
    bad_dates = int(df["date"].isna().sum())
    df = _finish(df)
    if len(df) < MIN_ROWS:
        extra = f" ({bad_dates} rows had unreadable dates)" if bad_dates else ""
        raise ValueError(
            f"Only {len(df)} usable rows found{extra}; at least {MIN_ROWS} rows with a date and a close price are needed."
        )
    return df


# ---------------------------------------------------------------- Yahoo

def _download(symbol: str, start: date, end: date) -> pd.DataFrame:
    """Blocking yfinance call. `end` is inclusive."""
    import yfinance as yf

    try:
        hist = yf.Ticker(symbol).history(
            start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(), auto_adjust=False, actions=False
        )
    except Exception as exc:  # yfinance raises many types
        raise DataSourceError(f"Could not reach Yahoo Finance ({type(exc).__name__}). Try again in a moment.") from None
    return hist


def _from_history(hist: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if hist is None or len(hist) == 0:
        raise DataNotFound(
            f"No price data found for '{symbol}'. Check the symbol (Indian stocks need .NS or .BO, e.g. KROSS.NS) and the date range."
        )
    if isinstance(hist.columns, pd.MultiIndex):
        hist.columns = hist.columns.get_level_values(0)
    hist = hist.reset_index()
    hist.columns = [_norm(c) for c in hist.columns]
    first = hist.columns[0]
    hist = hist.rename(columns={first: "date"})
    if "close" not in hist.columns:
        raise DataNotFound(f"Yahoo returned no close prices for '{symbol}'.")
    hist["date"] = pd.to_datetime(hist["date"], errors="coerce")
    if getattr(hist["date"].dt, "tz", None) is not None:
        hist["date"] = hist["date"].dt.tz_localize(None)
    hist["date"] = hist["date"].dt.normalize()
    for col in ("close", "open", "high", "low", "volume"):
        if col in hist.columns:
            hist[col] = pd.to_numeric(hist[col], errors="coerce")
    df = _finish(hist)
    if df.empty:
        raise DataNotFound(f"No usable price rows for '{symbol}' in this range.")
    return df


async def fetch_yahoo(symbol: str, start: date, end: date) -> pd.DataFrame:
    """Download daily bars (unadjusted) for a Yahoo symbol, off the event loop, with a timeout."""
    try:
        hist = await asyncio.wait_for(asyncio.to_thread(_download, symbol, start, end), YAHOO_TIMEOUT_S)
    except asyncio.TimeoutError:
        raise DataSourceError("Yahoo Finance did not answer in time. Try again in a moment.") from None
    return _from_history(hist, symbol)


# ---------------------------------------------------------------- range

def _as_date(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, pd.Timestamp):
        return value.date()
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValueError(f"'{value}' is not a valid date; use YYYY-MM-DD.") from None


def resolve_range(start=None, end=None, today: date | None = None) -> tuple[date, date]:
    """Default end = today, default start = end - 730 days. Validates ordering."""
    today = today or date.today()
    e = _as_date(end) or today
    s = _as_date(start) or (e - timedelta(days=DEFAULT_RANGE_DAYS))
    if s > e:
        raise ValueError("The start date is after the end date.")
    return s, e


def apply_range(df: pd.DataFrame, start=None, end=None, today: date | None = None) -> pd.DataFrame:
    s, e = resolve_range(start, end, today)
    mask = (df["date"] >= pd.Timestamp(s)) & (df["date"] <= pd.Timestamp(e))
    return df.loc[mask].reset_index(drop=True)
