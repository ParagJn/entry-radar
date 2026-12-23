import asyncio
from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.data import loaders


def _csv(header, rows):
    return ("\n".join([header] + rows) + "\n").encode()


def _rows(n, fmt="%Y-%m-%d", start="2026-01-01"):
    days = pd.bdate_range(start, periods=n)
    return [f"{d.strftime(fmt)},{100 + i}" for i, d in enumerate(days)], days


def test_basic_iso_close_only():
    rows, _ = _rows(25)
    df = loaders.load_csv(_csv("date,close", rows))
    assert list(df.columns) == loaders.COLUMNS
    assert len(df) == 25
    assert df["volume"].isna().all()
    assert df["close"].iloc[0] == 100


def test_aliases_and_dmy_dates_and_thousands():
    days = pd.bdate_range("2026-02-02", periods=22)
    rows = [f'{d.strftime("%d-%m-%Y")},"1,0{i:02d}.50",5,4,6,"1,200,000",{30 + i}%,{"12.5" if i == 3 else ""}' for i, d in enumerate(days)]
    df = loaders.load_csv(_csv("Date,Close,High,Low,Open,Volume,Delivery %,bulk_block_bought_cr", rows))
    assert len(df) == 22
    assert df["date"].iloc[0] == pd.Timestamp("2026-02-02")
    assert df["close"].iloc[0] == 1000.5
    assert df["volume"].iloc[0] == 1_200_000
    assert df["delivery_pct"].iloc[1] == 31
    assert df["bulk_cr"].iloc[3] == 12.5
    assert df["bulk_cr"].isna().sum() == 21
    assert df["high"].iloc[0] == 5 and df["low"].iloc[0] == 4 and df["open"].iloc[0] == 6


def test_header_case_and_bom_and_delivery_alias():
    rows, _ = _rows(21)
    rows = [r + ",40" for r in rows]
    data = "\ufeff".encode("utf-8") + _csv("DATE,CLOSE,delivery_pct", rows)
    df = loaders.load_csv(data)
    assert df["delivery_pct"].notna().all()


def test_blank_cells_become_nan_and_dups_unsorted_dropped():
    rows, _ = _rows(25)
    rows = rows[::-1]  # unsorted
    rows.append(rows[0])  # duplicate date
    rows = [r + ",," for r in rows]
    df = loaders.load_csv(_csv("date,close,volume,delivery_pct", [r.rsplit(",", 1)[0] for r in rows]))
    assert df["date"].is_monotonic_increasing
    assert df["date"].is_unique
    assert len(df) == 25
    assert df["volume"].isna().all()


def test_adj_close_is_not_close():
    rows, _ = _rows(25)
    with pytest.raises(ValueError, match="missing the required column.*close.*Adj Close"):
        loaders.load_csv(_csv("date,Adj Close", rows))


def test_missing_date_column_message_lists_found():
    with pytest.raises(ValueError, match=r"missing the required column\(s\): date.*Columns found: when, close"):
        loaders.load_csv(_csv("when,close", [f"{i},{i}" for i in range(1, 30)]))


def test_too_few_rows():
    rows, _ = _rows(10)
    with pytest.raises(ValueError, match="Only 10 usable rows"):
        loaders.load_csv(_csv("date,close", rows))


def test_empty_and_garbage():
    with pytest.raises(ValueError):
        loaders.load_csv(b"")
    with pytest.raises(ValueError):
        loaders.load_csv(b"\x00\x01 not a csv at all")


def test_unreadable_dates_dropped():
    rows, _ = _rows(30)
    rows[3] = "garbage," + rows[3].split(",")[1]
    df = loaders.load_csv(_csv("date,close", rows))
    assert len(df) == 29


def test_real_shape_sparse_csv_is_rejected_gracefully():
    # the delivery-only KROSS export has ~70 rows; shape check
    rows = [f"2026-0{1 + i // 28 % 9}-{1 + i % 28:02d},{100 + i},{10000 + i},{40 + i % 5}," for i in range(30)]
    df = loaders.load_csv(_csv("date,close,volume,delivery_pct,bulk_block_bought_cr", rows))
    assert df["bulk_cr"].isna().all()


# ---- date range

def test_resolve_range_defaults():
    today = date(2026, 12, 21)
    s, e = loaders.resolve_range(None, None, today)
    assert e == today
    assert (e - s).days == 730
    assert s == date(2024, 12, 21)


def test_resolve_range_custom_and_errors():
    s, e = loaders.resolve_range("2025-01-01", "2025-06-30")
    assert (s, e) == (date(2025, 1, 1), date(2025, 6, 30))
    s, e = loaders.resolve_range("2025-01-01", None, date(2026, 1, 1))
    assert e == date(2026, 1, 1)
    with pytest.raises(ValueError):
        loaders.resolve_range("2025-06-30", "2025-01-01")
    with pytest.raises(ValueError):
        loaders.resolve_range("not-a-date", None)


def test_apply_range():
    days = pd.bdate_range("2024-01-01", "2026-12-18")
    df = pd.DataFrame({"date": days, "close": 100.0})
    out = loaders.apply_range(df, None, None, today=date(2026, 12, 21))
    assert out["date"].min() >= pd.Timestamp("2024-12-21")
    out2 = loaders.apply_range(df, "2025-03-01", "2025-03-31")
    assert out2["date"].min() >= pd.Timestamp("2025-03-01") and out2["date"].max() <= pd.Timestamp("2025-03-31")


# ---- yahoo (mocked)

def _hist(n=30):
    idx = pd.DatetimeIndex(pd.bdate_range("2026-01-01", periods=n), tz="Asia/Kolkata", name="Date")
    return pd.DataFrame(
        {"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": np.linspace(10, 20, n), "Adj Close": 9.0, "Volume": 1000},
        index=idx,
    )


def test_fetch_yahoo_ok(monkeypatch):
    monkeypatch.setattr(loaders, "_download", lambda sym, s, e: _hist())
    df = asyncio.run(loaders.fetch_yahoo("KROSS.NS", date(2026, 1, 1), date(2026, 3, 1)))
    assert list(df.columns) == loaders.COLUMNS
    assert df["date"].dt.tz is None
    assert df["close"].iloc[0] == 10 and df["volume"].iloc[0] == 1000
    assert df["delivery_pct"].isna().all()


def test_fetch_yahoo_empty(monkeypatch):
    monkeypatch.setattr(loaders, "_download", lambda sym, s, e: pd.DataFrame())
    with pytest.raises(loaders.DataNotFound, match="ZZZZ"):
        asyncio.run(loaders.fetch_yahoo("ZZZZ", date(2026, 1, 1), date(2026, 3, 1)))


def test_fetch_yahoo_timeout(monkeypatch):
    import time

    monkeypatch.setattr(loaders, "YAHOO_TIMEOUT_S", 0.05)
    monkeypatch.setattr(loaders, "_download", lambda sym, s, e: time.sleep(0.3))
    with pytest.raises(loaders.DataSourceError, match="did not answer"):
        asyncio.run(loaders.fetch_yahoo("AAPL", date(2026, 1, 1), date(2026, 3, 1)))
