"""Backtest Lab engine: parity with the Entry rules table, exit/cost settings, equity, validation."""
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.analysis import analyze, lab  # noqa: E402
from app.analysis import backtest as bt  # noqa: E402
from app.analysis.params import Params  # noqa: E402
from test_analysis_engine import make_df  # noqa: E402

P = Params()


def rows_of(df: pd.DataFrame) -> list[dict]:
    out = []
    for r in df.to_dict("records"):
        row = {}
        for k, v in r.items():
            if k == "date":
                row[k] = pd.Timestamp(v).strftime("%Y-%m-%d")
            else:
                row[k] = None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v)
        out.append(row)
    return out


def body(df, **kw):
    b = {"series": rows_of(df), "rules": ["E1", "E2", "E3", "E4"], "include_luck_check": False}
    b.update(kw)
    return b


def no_cost(**kw):
    return {"costs": {"brokerage_pct": 0, "slippage_pct": 0}, **kw}


# ----------------------------------------------------------------------------- parity
@pytest.mark.parametrize("kw", [{}, dict(with_volume=False, with_extras=False, with_ohlc=False)])
def test_parity_with_entry_rules_table(kw):
    df = make_df(**kw)
    engine = analyze(df)["backtest"]["trades"]
    mine = lab.raw_trades(df)
    assert len(engine) >= 2
    assert len(mine) == len(engine)
    for a, b in zip(engine, mine):
        assert (a["rule"], a["entry_date"], a["exit_date"], a["exit_reason"]) == (b["rule"], b["entry_date"], b["exit_date"], b["exit_reason"])
        assert a["ret_pct"] == pytest.approx(b["ret_pct"], abs=0.005)


def test_parity_through_run_lab_with_zero_costs():
    df = make_df()
    res = lab.run_lab_body(body(df, **no_cost()))
    eng = analyze(df)["backtest"]["trades"]
    assert res["is_default"] is True
    got = [t for t in res["trades"]]
    assert [(t["rule"], t["entry_date"], t["exit_date"], t["exit_reason"]) for t in got] == \
           [(t["rule"], t["entry_date"], t["exit_date"], t["exit_reason"]) for t in eng]
    for a, b in zip(eng, got):
        assert a["ret_pct"] == pytest.approx(b["ret_pct"], abs=0.005)
        assert b["gross_ret_pct"] == b["ret_pct"] and b["cost_pct"] == 0


def test_default_simulate_trade_unchanged_by_trace():
    close = np.array([100, 104, 110, 102, 100], float)
    a = bt.simulate_trade(close, 0, 80.0, [150, 160, 170], None, None, P)
    b = bt.simulate_trade(close, 0, 80.0, [150, 160, 170], None, None, P, trace=True)
    assert {k: v for k, v in b.items() if k != "path"} == a
    assert b["path"][0] == 1.0 and b["path"][-1] == pytest.approx(1 + a["ret_pct"] / 100)


# ----------------------------------------------------------------------------- settings change behaviour
def state(res=None, ceil=None):
    return {"resistances": [{"price": r} for r in (res or [])], "ceiling": {"price": ceil} if ceil else None}


def one(close, stop=None, **kw):
    close = np.asarray(close, float)
    p = kw.pop("p", P)
    return bt.simulate_at(close, 0, stop, state(kw.pop("res", [])), None, p, **kw)


def test_stop_modes():
    path = [100, 97, 93, 90, 95, 99] + [100] * 12
    rule = one(path, stop=96.0, stop_mode="rule", p=Params(trail_pct=0.0))
    assert rule["exit_reason"] == "stop" and rule["exit_idx"] == 2
    fixed = one(path, stop=96.0, stop_mode="fixed", fixed_stop_pct=8.0, p=Params(trail_pct=0.0))  # stop at 92 -> trips at 90 (idx 3)
    assert fixed["exit_reason"] == "stop" and fixed["exit_idx"] == 3
    none = one(path, stop=96.0, stop_mode="none", p=Params(trail_pct=0.0))
    assert none["exit_reason"] == "time"
    # the rule's stop would have fired, "none" means it never does
    assert none["ret_pct"] == pytest.approx(0.0) and rule["ret_pct"] == pytest.approx(-7.0)


def test_trail_off_vs_on():
    path = [100, 104, 110, 102, 101, 108, 109] + [109] * 8
    on = one(path, stop_mode="none")
    assert on["exit_reason"] == "trail" and on["exit_idx"] == 3
    off = one(path, stop_mode="none", p=Params(trail_pct=0.0))
    assert off["exit_reason"] == "time"


def test_time_stop_days():
    path = [100] * 5 + [101] * 30
    p3 = Params(time_stop_days=3, trail_pct=0.0)
    assert one(path, stop_mode="none", p=p3)["exit_idx"] == 3
    p12 = Params(time_stop_days=12, trail_pct=0.0)
    assert one(path, stop_mode="none", p=p12)["exit_idx"] == 12


def test_fixed_targets_vs_resistance():
    path = [100, 104, 107, 113, 121, 122] + [122] * 10
    fx = one(path, stop_mode="none", fixed_targets_pct=[5, 10, 20], p=Params(trail_pct=0.0))
    assert fx["exit_reason"] == "target" and fx["exit_idx"] == 4
    assert fx["ret_pct"] == pytest.approx(((107 + 113 + 121) / 3 - 100))
    rs = one(path, stop_mode="none", res=[103.0, 105.0, 106.0], p=Params(trail_pct=0.0))
    assert rs["exit_idx"] == 2 and rs["ret_pct"] == pytest.approx(((104 + 107 + 107) / 3 - 100), abs=1.0)


def test_costs_reduce_every_return_by_exactly_two_sides():
    df = make_df()
    free = lab.run_lab_body(body(df, **no_cost()))
    paid = lab.run_lab_body(body(df, costs={"brokerage_pct": 0.15, "slippage_pct": 0.35}))
    assert paid["is_default"] is False
    assert len(free["trades"]) == len(paid["trades"])
    for a, b in zip(free["trades"], paid["trades"]):
        assert b["cost_pct"] == pytest.approx(1.0)
        assert b["gross_ret_pct"] == a["gross_ret_pct"]
        assert b["ret_pct"] == pytest.approx(a["ret_pct"] - 1.0, abs=0.0051)


# ----------------------------------------------------------------------------- equity and allocation
def trade(entry_idx, exit_idx, ret_pct, cost_pct=0.0, rule="E1"):
    closes = np.linspace(1.0, 1 + ret_pct / 100, exit_idx - entry_idx + 1)
    return {"entry_idx": entry_idx, "exit_idx": exit_idx, "cost_pct": cost_pct, "path": list(closes), "rule": rule}


def test_allocate_starts_at_100_and_compounds():
    ts = [trade(2, 5, 10.0), trade(8, 10, -5.0)]
    eq, taken, tim = lab.allocate(12, ts, 0.5)
    assert eq[0] == 100.0 and eq[1] == 100.0
    assert taken == [True, True]
    assert eq[-1] == pytest.approx(100 * (1 + 0.5 * 0.10) * (1 + 0.5 * -0.05))
    assert tim == pytest.approx(100 * (4 + 3) / 12)


def test_allocate_costs_total_exactly_trade_cost():
    eq, _, _ = lab.allocate(8, [trade(1, 4, 0.0, cost_pct=2.0)], 1.0)
    assert eq[-1] == pytest.approx(98.0)  # 2% of the position
    assert eq[1] == pytest.approx(99.0)   # half paid on the entry day


def test_allocate_skips_when_exposure_over_100():
    ts = [trade(1, 6, 0.0), trade(2, 6, 0.0), trade(3, 6, 0.0), trade(4, 6, 0.0)]
    _, taken, _ = lab.allocate(9, ts, 0.33)
    assert taken == [True, True, True, False]
    ts = [trade(1, 6, 0.0), trade(2, 6, 0.0), trade(3, 6, 0.0)]
    assert lab.allocate(9, ts, 0.5)[1] == [True, True, False]


def test_drawdown_hand_case():
    assert lab._drawdowns([100, 110, 99, 105]) == pytest.approx([0, 0, -10, -4.5454545], abs=1e-4)


def test_run_lab_equity_shape_and_buy_hold():
    df = make_df()
    res = lab.run_lab_body(body(df, **no_cost(), position_frac=0.5, rules=["E1", "E2"]))  # these two never overlap
    eq = res["equity"]
    assert len(eq) == 320 and eq[0]["date"] == "2024-01-01"
    assert eq[0]["strategy"] == 100 and eq[0]["buy_hold"] == 100
    closes = df["close"].to_numpy()
    assert eq[-1]["buy_hold"] == pytest.approx(closes[-1] / closes[0] * 100, abs=0.01)
    taken = [t for t in res["trades"] if t["taken"]]
    comp = 100.0
    for t in taken:
        comp *= 1 + 0.5 * t["ret_pct"] / 100
    assert eq[-1]["strategy"] == pytest.approx(comp, abs=0.05)
    assert res["summary"]["total_return_pct"] == pytest.approx(eq[-1]["strategy"] - 100, abs=0.01)
    assert res["summary"]["max_drawdown_pct"] == pytest.approx(min(r["drawdown_pct"] for r in eq), abs=0.01)


def test_skipped_trades_stay_in_list_with_reason():
    df = make_df()
    res = lab.run_lab_body(body(df, **no_cost(), position_frac=1.0))
    skipped = [t for t in res["trades"] if not t["taken"]]
    assert skipped, "E3 and E4 enter on the same day, so one must be skipped at 100%"
    assert all(t["skipped_reason"] == "Not enough free money: other trades were already using it" for t in skipped)
    assert res["summary"]["n"] == len([t for t in res["trades"] if t["taken"]])
    assert any("skipped" in w for w in res["warnings"])


# ----------------------------------------------------------------------------- endpoint and response
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_endpoint_full_response_and_json_safe():
    df = make_df()
    r = client().post("/api/backtest/lab", json=body(df, include_luck_check=True, include_sensitivity=True))
    assert r.status_code == 200
    j = r.json()
    json.dumps(j, allow_nan=False)
    for k in ("settings", "is_default", "window", "unavailable", "summary", "by_rule", "trades", "equity", "split",
              "luck_check", "sensitivity", "warnings", "notes"):
        assert k in j
    assert j["window"] == {"start": "2024-01-01", "end": "2025-03-21", "n_days": 320}
    assert j["notes"] == lab.NOTES and len(j["notes"]) == 4
    assert j["luck_check"]["runs"] == 300
    assert len(j["sensitivity"]["cells"]) == 25
    s = j["summary"]
    assert 0 <= s["win_rate"] <= 1 and s["thin"] is True
    assert set(j["trades"][0]) == {"rule", "entry_date", "entry_px", "exit_date", "exit_px", "gross_ret_pct", "cost_pct",
                                   "ret_pct", "exit_reason", "days_held", "taken", "skipped_reason"}
    assert any("differ from the defaults" in w or "thin sample" in w for w in j["warnings"])


def test_without_volume_rules_are_unavailable():
    df = make_df(with_volume=False, with_extras=False, with_ohlc=False)
    j = client().post("/api/backtest/lab", json=body(df)).json()
    un = {u["rule"]: u["needs"] for u in j["unavailable"]}
    assert set(un) == {"E2", "E3", "E4"}
    assert un["E2"] == ["volume"] and un["E4"] == ["volume", "delivery", "deals"]
    assert set(j["by_rule"]) == {"E1"}
    assert any("left out" in w for w in j["warnings"])


def test_speed_600_rows():
    rng = np.random.default_rng(3)
    n = 600
    c = 100 * np.cumprod(1 + rng.normal(0, 0.02, n))
    df = pd.DataFrame({"date": pd.bdate_range("2022-01-03", periods=n), "close": c, "volume": rng.uniform(5e4, 2e5, n)})
    t = time.time()
    lab.run_lab_body(body(df, include_luck_check=True))
    assert time.time() - t < 1.0
    t = time.time()
    lab.run_lab_body(body(df, include_luck_check=True, include_sensitivity=True))
    assert time.time() - t < 3.0


def test_overrides_change_candidates():
    df = make_df()
    base = lab.run_lab_body(body(df, **no_cost(), rules=["E3"]))
    strict = lab.run_lab_body(body(df, **no_cost(), rules=["E3"], entry_overrides={"e3_vol": 6.0}))
    assert strict["is_default"] is False
    assert len(strict["trades"]) <= len(base["trades"])
    same = lab.run_lab_body(body(df, **no_cost(), entry_overrides={"e3_vol": 1.5}))
    assert same["is_default"] is True


# ----------------------------------------------------------------------------- validation
def post(b):
    r = client().post("/api/backtest/lab", json=b)
    return r


@pytest.mark.parametrize("patch,needle", [
    ({"entry_overrides": {"nonsense": 1}}, "nonsense"),
    ({"entry_overrides": {"e3_vol": 99}}, "between"),
    ({"entry_overrides": {"base_min_days": 2.5}}, "whole number"),
    ({"exits": {"stop_mode": "wild"}}, "stop"),
    ({"exits": {"trail_pct": 0.5}}, "trailing"),
    ({"exits": {"time_stop_days": 0}}, "time stop"),
    ({"exits": {"targets_mode": "fixed", "target_steps_pct": [10, 5]}}, "bigger"),
    ({"exits": {"targets_mode": "fixed", "target_steps_pct": []}}, "target steps"),
    ({"costs": {"brokerage_pct": 9}}, "Brokerage"),
    ({"position_frac": 2}, "money per trade"),
    ({"rules": []}, "at least one"),
    ({"rules": ["E9"]}, "E9"),
    ({"include_luck_check": "yes"}, "true or false"),
])
def test_validation_messages(patch, needle):
    r = post({**body(make_df()), **patch})
    assert r.status_code == 422
    d = r.json()["detail"]
    assert isinstance(d, str) and needle in d and d.endswith(".")


def test_validation_series_problems():
    df = make_df()
    r = post({**body(df), "series": rows_of(df)[:10]})
    assert r.status_code == 422 and "at least 30" in r.json()["detail"]
    rows = rows_of(df)
    rows[5]["close"] = float("nan")
    r = client().post("/api/backtest/lab", content=json.dumps({**body(df), "series": rows}), headers={"content-type": "application/json"})
    assert r.status_code == 422 and "row 6" in r.json()["detail"]
    rows = rows_of(df)
    rows[7]["close"] = -3.0
    r = post({**body(df), "series": rows})
    assert r.status_code == 422 and "negative" in r.json()["detail"]
    rows = rows_of(df)
    rows[3]["close"] = None
    assert "no closing price" in post({**body(df), "series": rows}).json()["detail"]
    assert post({**body(df), "series": "x"}).status_code == 422
    assert post({**body(df), "series": rows_of(make_df())[:1] * 5001}).status_code == 422
    r = client().post("/api/backtest/lab", content="not json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["detail"] == "That request was not valid JSON."


def test_duplicate_rules_tested_once_and_extra_fields_ignored():
    df = make_df()
    rows = rows_of(df)
    for r in rows:
        r["ma20"] = 1.0
    j = post({**body(df), "series": rows, "rules": ["E1", "E1"]}).json()
    assert j["settings"]["rules"] == ["E1"]
