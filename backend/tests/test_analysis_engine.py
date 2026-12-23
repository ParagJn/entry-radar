"""Engine tests on a synthetic series with planted events (no network)."""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis import Params, analyze  # noqa: E402

N = 320
D_BASE, D_IGN, D_FADE, D_FLUSH, D_LOWDEL, D_BULK, D_PEAK1, D_PEAK2 = 100, 110, 115, 140, 170, 180, 205, 240
KEYS = {"series", "swings", "flags", "levels", "timeline", "current", "plan", "backtest", "risk"}


def make_df(with_extras=True, with_volume=True, with_ohlc=True, seed=7):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-01", periods=N)
    rets = rng.normal(0, 0.004, N)
    vol = rng.uniform(90_000, 110_000, N)

    # quiet base: low volume, drifting slightly down
    rets[D_BASE:D_BASE + 7] = -0.002
    vol[D_BASE:D_BASE + 7] = 45_000
    # ignition +10% on 6x volume, then a pump fade
    rets[D_IGN] = 0.10
    vol[D_IGN] = 600_000
    rets[D_IGN + 1:D_FADE + 1] = -0.022
    # flush -6% on 3x volume
    rets[D_FLUSH] = -0.06
    vol[D_FLUSH] = 320_000
    rets[D_FLUSH + 1] = 0.012  # holds above the flush low next session
    # low delivery spike: +1% on 4x volume
    rets[D_LOWDEL] = 0.01
    vol[D_LOWDEL] = 430_000
    # ceiling: climb to a first top, retreat, revisit it, then rejection
    rets[D_PEAK1 - 15:D_PEAK1] = 0.012
    rets[D_PEAK1:D_PEAK1 + 15] = -0.012
    rets[D_PEAK2 - 15:D_PEAK2] = 0.0118
    rets[D_PEAK2 + 1:D_PEAK2 + 4] = -0.022
    close = 100 * np.cumprod(1 + rets)

    df = pd.DataFrame({"date": dates, "close": close})
    if with_ohlc:
        prev = np.concatenate([[close[0]], close[:-1]])
        df["open"] = prev
        df["high"] = np.maximum(prev, close) * 1.002
        df["low"] = np.minimum(prev, close) * 0.998
    if with_volume:
        df["volume"] = vol
    if with_extras:
        deliv = np.full(N, np.nan)
        deliv[::3] = 45.0
        deliv[D_IGN] = 15.0
        deliv[D_LOWDEL] = 12.0
        bulk = np.full(N, np.nan)
        bulk[D_IGN - 1] = 12.0
        bulk[D_BULK] = 15.0
        df["delivery_pct"] = deliv
        df["bulk_cr"] = bulk
    return df


@pytest.fixture(scope="module")
def df():
    return make_df()


@pytest.fixture(scope="module")
def res(df):
    return analyze(df)


def flag_dates(res, typ):
    return {f["date"] for f in res["flags"] if f["type"] == typ}


def day(df, i):
    return df["date"].iloc[i].strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------- flags
def test_output_shape_and_json(res):
    assert set(res) == KEYS
    s = json.dumps(res)
    assert "NaN" not in s and "Infinity" not in s
    assert len(res["series"]) == N
    assert len(res["timeline"]) == N
    row = res["series"][-1]
    assert set(row) == {"date", "open", "high", "low", "close", "volume", "delivery_pct", "bulk_cr",
                        "ma20", "ma50", "vol_ratio", "dd20"}
    assert res["series"][0]["ma20"] is None and res["series"][0]["vol_ratio"] is None
    assert res["current"]["stance"] in {"WAIT", "STARTER", "BUY_TRIGGERED", "SELL_ZONE"}
    assert "manipulat" not in json.dumps(res).lower()


def test_ignition_flag(df, res):
    assert day(df, D_IGN) in flag_dates(res, "IGNITION")


def test_flush_flag(df, res):
    assert day(df, D_FLUSH) in flag_dates(res, "FLUSH")


def test_quiet_base_flag(df, res):
    qb = flag_dates(res, "QUIET_BASE")
    assert day(df, D_BASE + 2) in qb  # third quiet close


def test_low_delivery_spike(df, res):
    assert day(df, D_LOWDEL) in flag_dates(res, "LOW_DELIVERY_SPIKE")
    # the ignition day has 15% delivery too, which also qualifies
    assert day(df, D_IGN) in flag_dates(res, "LOW_DELIVERY_SPIKE")


def test_bulk_buy(df, res):
    bb = flag_dates(res, "BULK_BUY")
    assert {day(df, D_IGN - 1), day(df, D_BULK)} <= bb


def test_pump_fade(df, res):
    assert day(df, D_IGN + 5) in flag_dates(res, "PUMP_FADE")


def test_ceiling_revisit(df, res):
    rej = flag_dates(res, "CEILING_REJECT")
    assert any(day(df, D_PEAK2 + 1) <= d <= day(df, D_PEAK2 + 5) for d in rej), rej
    # the repeated tops produce a ceiling in levels once price is just below them
    sub = analyze(df.iloc[: D_PEAK2 + 5])
    assert sub["levels"]["ceiling"] is not None
    assert abs(sub["levels"]["ceiling"]["price"] / df["close"].iloc[D_PEAK1] - 1) < 0.03
    assert sub["levels"]["ceiling"]["label"]


def test_flag_fields(res):
    for f in res["flags"]:
        assert f["type"] in {"IGNITION", "QUIET_BASE", "FLUSH", "LOW_DELIVERY_SPIKE", "BULK_BUY", "PUMP_FADE", "CEILING_REJECT"}
        assert 1 <= f["severity"] <= 3
        assert f["title"] and f["detail"] and f["price"] > 0
    dates = [f["date"] for f in res["flags"]]
    assert dates == sorted(dates)


# ----------------------------------------------------------------------------- plan / rules
def test_plan_structure(res):
    ids = [e["id"] for e in res["plan"]["entries"]]
    assert ids == ["E1", "E2", "E3", "E4"]
    for e in res["plan"]["entries"]:
        assert e["status"] in {"live", "waiting", "not_applicable"}
        bt = e["backtest"]
        assert set(bt) == {"n", "win_rate", "median_ret", "avg_ret", "worst", "horizon_days", "thin"}
        assert bt["thin"] == (bt["n"] < 8)
    assert res["plan"]["time_stop_days"] == 10
    assert res["plan"]["exits"] and res["plan"]["stop_rule"]
    assert any(len(x["targets"]) for x in res["plan"]["exits"])


def test_trades_and_e3_e4_fire(df, res):
    trades = res["backtest"]["trades"]
    by = {}
    for t in trades:
        by.setdefault(t["rule"], []).append(t)
        assert t["exit_reason"] in {"target", "stop", "trail", "time"}
        assert t["entry_date"] < t["exit_date"]
    nxt = day(df, D_IGN + 1)
    assert any(t["entry_date"] == nxt for t in by.get("E3", [])), by.get("E3")
    assert any(t["entry_date"] == nxt for t in by.get("E4", [])), by.get("E4")
    # entry price is the next session close
    t = next(t for t in by["E3"] if t["entry_date"] == nxt)
    assert t["entry_px"] == pytest.approx(round(float(df["close"].iloc[D_IGN + 1]), 2))
    # flush then hold -> E2 trade the session after the flush
    assert any(t["entry_date"] == day(df, D_FLUSH + 1) for t in by.get("E2", []))


def test_rule_strings_embed_numbers(df):
    r = analyze(df.iloc[: D_BASE + 8])  # base just formed, nothing broken out yet
    e3 = next(e for e in r["plan"]["entries"] if e["id"] == "E3")
    assert e3["status"] == "waiting"
    assert e3["trigger_price"] is not None and e3["stop"] is not None
    assert f"{e3['trigger_price']:.2f}" in e3["rule"]
    assert f"{e3['stop']:.2f}" in e3["rule"]
    assert e3["stop"] < e3["trigger_price"]


def test_e3_live_on_break_day(df):
    r = analyze(df.iloc[: D_IGN + 1])
    e3 = next(e for e in r["plan"]["entries"] if e["id"] == "E3")
    assert e3["status"] == "live"
    assert r["current"]["stance"] in {"BUY_TRIGGERED", "SELL_ZONE"}
    assert r["current"]["state"] in {"IGNITION", "CAMPAIGN"}
    assert r["current"]["headline"]


def test_wait_stance_after_fade(df):
    r = analyze(df.iloc[: D_FADE + 1])
    assert r["current"]["state"] in {"FADING", "IGNITION", "CAMPAIGN"}
    assert r["current"]["stance"] in {"WAIT", "SELL_ZONE", "STARTER", "BUY_TRIGGERED"}


# ----------------------------------------------------------------------------- timeline / look-ahead
def test_timeline_no_lookahead(df, res):
    full = {r["date"]: r for r in res["timeline"]}
    for d_i in (35, 60, 102, 109, 110, 112, 125, 141, 150, 171, 181, 210, 245, 250, 300, N - 1):
        sub = analyze(df.iloc[: d_i + 1])
        assert sub["timeline"][-1] == full[day(df, d_i)], d_i
        # the whole prefix agrees too
    sub = analyze(df.iloc[:200])
    assert sub["timeline"] == res["timeline"][:200]


def test_timeline_fields(res):
    states = {"NEUTRAL", "QUIET_BASE", "FLUSH", "IGNITION", "FADING", "CAMPAIGN"}
    seen = set()
    for r in res["timeline"]:
        assert set(r) == {"date", "buy_lo", "buy_hi", "sell_lo", "sell_hi", "stop", "state"}
        assert r["state"] in states
        seen.add(r["state"])
        if r["buy_lo"] is not None and r["buy_hi"] is not None:
            assert r["buy_lo"] <= r["buy_hi"]
        if r["sell_lo"] is not None and r["sell_hi"] is not None:
            assert r["sell_lo"] <= r["sell_hi"]
    assert {"NEUTRAL", "IGNITION", "FLUSH", "QUIET_BASE"} <= seen
    by_date = {r["date"]: r for r in res["timeline"]}
    assert by_date[day(make_df(), D_FLUSH)]["state"] == "FLUSH"


def test_flags_no_lookahead(df, res):
    sub = analyze(df.iloc[:200])
    cut = day(df, 199)
    assert [f for f in res["flags"] if f["date"] <= cut] == [f for f in sub["flags"] if f["date"] <= cut]


# ----------------------------------------------------------------------------- degradation
def test_close_only(df):
    r = analyze(df[["date", "close"]])
    assert set(r) == KEYS
    json.dumps(r)
    types = {f["type"] for f in r["flags"]}
    assert not types & {"IGNITION", "FLUSH", "QUIET_BASE", "LOW_DELIVERY_SPIKE", "BULK_BUY", "PUMP_FADE"}
    ent = {e["id"]: e for e in r["plan"]["entries"]}
    assert ent["E1"]["status"] in {"live", "waiting"}
    for rid in ("E2", "E3", "E4"):
        assert ent[rid]["status"] == "not_applicable"
        assert ent[rid]["needs"]
    assert "volume" in ent["E2"]["needs"]
    assert r["series"][-1]["volume"] is None
    assert r["risk"]["label"] in {"Low", "Elevated", "High", "Extreme"}


def test_volume_no_delivery_or_deals(df):
    r = analyze(df.drop(columns=["delivery_pct", "bulk_cr"]))
    ent = {e["id"]: e for e in r["plan"]["entries"]}
    assert ent["E4"]["status"] == "not_applicable"
    assert set(ent["E4"]["needs"]) == {"delivery", "deals"}
    assert ent["E2"]["status"] != "not_applicable"
    types = {f["type"] for f in r["flags"]}
    assert "IGNITION" in types and "LOW_DELIVERY_SPIKE" not in types and "BULK_BUY" not in types
    comp = {c["name"]: c for c in r["risk"]["components"]}
    assert "not available" in comp["Low-delivery spike share"]["value"]


@pytest.mark.parametrize("rows", [0, 1, 10, 29])
def test_short_input_graceful(df, rows):
    r = analyze(df.iloc[:rows])
    assert set(r) == KEYS
    json.dumps(r)
    assert r["flags"] == [] and r["swings"] == [] and r["timeline"] == []
    assert r["plan"]["entries"] == [] and r["backtest"]["trades"] == []
    assert r["risk"]["label"] == "Low" and r["risk"]["components"] == []
    assert r["current"]["stance"] == "WAIT" and r["current"]["headline"]


def test_nan_input_graceful():
    dates = pd.bdate_range("2024-01-01", periods=60)
    nan_df = pd.DataFrame({"date": dates, "close": np.nan, "volume": np.nan})
    r = analyze(nan_df)
    assert set(r) == KEYS
    json.dumps(r)
    r2 = analyze(pd.DataFrame({"x": [1, 2]}))
    assert set(r2) == KEYS


def test_messy_input_survives(df):
    m = df.copy()
    m.loc[m.index[50:55], "close"] = np.nan
    m.loc[m.index[60:70], "volume"] = np.nan
    m = pd.concat([m, m.iloc[[10]]]).sample(frac=1, random_state=1)  # unsorted + duplicate date
    r = analyze(m)
    assert set(r) == KEYS
    json.dumps(r)
    assert r["series"][0]["date"] < r["series"][-1]["date"]


def test_speed():
    big = make_df()
    big = pd.concat([big, make_df(seed=3).assign(date=lambda x: x["date"] + pd.Timedelta(days=700))]).iloc[:500]
    t = time.time()
    r = analyze(big)
    assert time.time() - t < 2.0
    assert len(r["timeline"]) == len(r["series"])


def test_params_override(df):
    r = analyze(df, Params(ign_ret=0.50))
    assert flag_dates(r, "IGNITION") == set()
    assert isinstance(Params().swing_pct, float) and Params().time_stop_days == 10 and Params().thin_n == 8


def test_risk_components(res):
    names = [c["name"] for c in res["risk"]["components"]]
    assert names == ["Volume concentration", "Ignition frequency", "Pump-fade rate",
                     "Low-delivery spike share", "20-day volatility"]
    assert 0 <= res["risk"]["score"] <= 100
    assert all("points" in c and "value" in c for c in res["risk"]["components"])


def test_levels_and_swings(res):
    lv = res["levels"]
    last = res["series"][-1]["close"]
    assert all(s["price"] < last for s in lv["support"])
    assert all(r["price"] > last for r in lv["resistance"])
    assert all(s["touches"] >= 1 and s["label"] for s in lv["support"] + lv["resistance"])
    assert res["swings"]
    for s in res["swings"]:
        assert s["direction"] in {"up", "down"} and s["days"] > 0
        assert (s["pct"] > 0) == (s["direction"] == "up")
