"""Cleaning and per-day features. Every feature is trailing (uses data up to that day only)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .params import Params

OPTIONAL = ["open", "high", "low", "volume", "delivery_pct", "bulk_cr"]


def clean(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or "date" not in df.columns or "close" not in df.columns:
        raise ValueError("input needs at least `date` and `close` columns")
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    if getattr(d["date"].dt, "tz", None) is not None:
        d["date"] = d["date"].dt.tz_localize(None)
    d["date"] = d["date"].dt.normalize()
    for c in ["close"] + OPTIONAL:
        d[c] = pd.to_numeric(d[c], errors="coerce") if c in d.columns else np.nan
    d = d.dropna(subset=["date", "close"])
    d = d[d["close"] > 0]
    d = d.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    return d[["date", "close"] + OPTIONAL]


def prepare(df: pd.DataFrame, p: Params) -> tuple[pd.DataFrame, dict]:
    """Return (frame with features, availability dict)."""
    d = clean(df)
    close = d["close"]
    vol = d["volume"]

    has_volume = bool(vol.notna().sum() >= 10 and (vol.fillna(0) > 0).any())
    if not has_volume:
        d["volume"] = np.nan
        vol = d["volume"]
    has_delivery = bool(d["delivery_pct"].notna().any())
    has_deals = bool(d["bulk_cr"].notna().any())
    has_ohlc = bool(len(d) > 0 and all(d[c].notna().mean() >= 0.5 for c in ("open", "high", "low")))

    d["ret"] = close.pct_change()
    d["ma20"] = close.rolling(20, min_periods=20).mean()
    d["ma50"] = close.rolling(50, min_periods=50).mean()
    prev_mean = vol.rolling(p.vol_window, min_periods=max(5, p.vol_window // 2)).mean().shift(1)
    d["vol_ratio"] = (vol / prev_mean).where(prev_mean > 0)
    d["hi20"] = close.rolling(20, min_periods=10).max()
    d["lo20"] = close.rolling(20, min_periods=10).min()
    d["hi60"] = close.rolling(60, min_periods=20).max()
    d["lo60"] = close.rolling(60, min_periods=20).min()
    d["dd20"] = (close / d["hi20"] - 1.0) * 100.0
    d["low_f"] = d["low"].fillna(close)

    avail = {
        "has_ohlc": has_ohlc,
        "has_volume": has_volume,
        "has_delivery": has_delivery,
        "has_deals": has_deals,
    }
    return d, avail
