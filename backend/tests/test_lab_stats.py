"""Backtest Lab honesty checks: stats, split, luck check, sensitivity."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis import lab_stats as ls  # noqa: E402
from app.analysis.params import Params  # noqa: E402


def T(i, ret):
    return {"entry_date": f"2024-01-{i + 1:02d}", "entry_idx": i, "rule": "E1", "ret_pct": ret}


def test_stats_block():
    s = ls.trade_stats([10, -5, 4, -1])
    assert s["n"] == 4 and s["wins"] == 2 and s["win_rate"] == 0.5
    assert s["median_ret"] == 1.5 and s["avg_ret"] == 2.0 and s["expectancy"] == 2.0
    assert s["best"] == 10 and s["worst"] == -5 and s["avg_win"] == 7 and s["avg_loss"] == -3
    assert s["profit_factor"] == pytest.approx(14 / 6, abs=0.01)
    assert s["thin"] is True
    assert s["max_drawdown_pct"] is None and s["time_in_market_pct"] is None and s["total_return_pct"] is None


def test_stats_empty_and_no_losses():
    e = ls.trade_stats([])
    assert e["n"] == 0 and e["win_rate"] is None and e["profit_factor"] is None
    w = ls.trade_stats([1, 2, 3])
    assert w["profit_factor"] is None and w["avg_loss"] is None
    assert ls.trade_stats([1] * 8)["thin"] is False


def test_split_too_few():
    r = ls.split_check([T(i, 1) for i in range(9)])
    assert r["verdict"] == "too_few" and r["earlier"] is None and r["later"] is None
    assert r["message"] == "Too few trades to compare the earlier and later halves."


def test_split_similar_weaker_stronger():
    same = [T(i, 2 if i % 2 else -1) for i in range(20)]
    r = ls.split_check(same)
    assert r["verdict"] == "similar" and r["boundary_date"] == "2024-01-15"
    assert r["earlier"]["n"] == 14 and r["later"]["n"] == 6
    weak = [T(i, 3.0) for i in range(14)] + [T(i, -4.0) for i in range(14, 20)]
    assert ls.split_check(weak)["verdict"] == "weaker_later"
    assert "worse in the later part" in ls.split_check(weak)["message"]
    strong = [T(i, -3.0) for i in range(14)] + [T(i, 4.0) for i in range(14, 20)]
    assert ls.split_check(strong)["verdict"] == "stronger_later"


# ----------------------------------------------------------------------------- luck check
def walk(n, drift, seed):
    rng = np.random.default_rng(seed)
    return 100 * np.cumprod(1 + rng.normal(drift, 0.01, n))


def states(n):
    return [{"supports": [], "resistances": [], "ceiling": None} for _ in range(n)]


def real_from(close, p, picks, stop_mode="none"):
    from app.analysis import backtest as bt
    out = []
    for i in picks:
        t = bt.simulate_at(close, i, None, states(len(close))[i], None, p, stop_mode=stop_mode)
        if t:
            out.append({"entry_idx": i, "entry_px": t["entry_px"], "stop": None, "ret_pct": t["ret_pct"]})
    return out


def test_luck_deterministic():
    close = walk(400, 0.0, 1)
    p = Params(trail_pct=0.0)
    real = real_from(close, p, [20, 60, 100, 140, 180, 220])
    a = ls.luck_check(close, states(400), real, p, stop_mode="none")
    b = ls.luck_check(close, states(400), real, p, stop_mode="none")
    assert a == b and a["runs"] == 300


def test_luck_always_winning_rule_scores_high_and_coin_flip_does_not():
    close = walk(500, 0.0, 5)
    p = Params(trail_pct=0.0)
    from app.analysis import backtest as bt
    rets = {i: bt.simulate_at(close, i, None, states(500)[i], None, p, stop_mode="none") for i in range(5, 489)}
    rets = {i: t["ret_pct"] for i, t in rets.items() if t}
    order = sorted(rets, key=rets.get)
    best = [i for i in order[-80:]]
    # pick 6 well-spaced of the best entries (an "oracle" rule that always wins)
    picks, last = [], -99
    for i in sorted(best):
        if i - last > 12 and len(picks) < 6:
            picks.append(i)
            last = i
    win = real_from(close, p, picks)
    r = ls.luck_check(close, states(500), win, p, stop_mode="none")
    assert r["percentile"] >= 90 and r["message"].startswith("Better than 9 out of 10")
    mid = sorted(rets, key=lambda i: abs(rets[i] - np.median(list(rets.values()))))[:60]
    picks, last = [], -99
    for i in sorted(mid):
        if i - last > 12 and len(picks) < 6:
            picks.append(i)
            last = i
    coin = real_from(close, p, picks)
    r2 = ls.luck_check(close, states(500), coin, p, stop_mode="none")
    assert r2["percentile"] < 90


def test_luck_needs_three_trades_and_messages():
    close = walk(200, 0, 2)
    assert ls.luck_check(close, states(200), [{"entry_idx": 5, "entry_px": 100, "stop": None, "ret_pct": 1}] * 2, Params()) is None
    assert ls.luck_message(95).startswith("Better than 9")
    assert ls.luck_message(75) == "Somewhat better than random, not convincing."
    assert ls.luck_message(10) == "Not clearly better than picking days at random."


def test_luck_rule_stop_uses_median_distance():
    close = walk(300, 0.0, 9)
    p = Params(trail_pct=0.0)
    real = [{"entry_idx": i, "entry_px": float(close[i]), "stop": float(close[i]) * 0.95, "ret_pct": 1.0} for i in (20, 80, 140, 200)]
    r = ls.luck_check(close, states(300), real, p, stop_mode="rule")
    assert r is not None and 0 <= r["percentile"] <= 100


# ----------------------------------------------------------------------------- sensitivity
def cells(meds, n=5):
    return [{"x": 0, "y": k, "n": n, "median_ret": m, "win_rate": 0.5} for k, m in enumerate(meds)]


def test_stability_judgement():
    ok, msg = ls.judge_stability(cells([1.0, 1.2, 0.9, 1.1, 1.3]))
    assert ok and msg == "Nearby settings give similar results."
    ok, msg = ls.judge_stability(cells([-1, -2, 0.5, -1.5, 9.0]))
    assert not ok and "be suspicious" in msg
    ok, _ = ls.judge_stability(cells([0.2, 0.2, 0.2, 0.2, 9.0]))  # lone spike: best > 3x median
    assert not ok
    ok, msg = ls.judge_stability(cells([1, 1, 1], n=2))
    assert not ok and "Too few" in msg


def test_sensitivity_shape_and_reuse():
    close = walk(300, 0.001, 4)
    st = states(300)
    cands = {"E1": [{"entry_idx": i, "stop": float(close[i]) * 0.9} for i in range(20, 280, 25)]}
    s = ls.sensitivity(close, cands, st, None, Params(), trail_on=True)
    assert s["x_values"] == [4.0, 5.5, 7.0, 9.0, 12.0] and s["y_values"] == [5, 7, 10, 15, 20]
    assert len(s["cells"]) == 25 and {"x", "y", "n", "median_ret", "win_rate"} == set(s["cells"][0])
    assert s["x_label"] == "Trailing stop %" and s["y_label"] == "Time stop (days)"
    off = ls.sensitivity(close, cands, st, None, Params(), trail_on=False)
    assert off["x_values"] == [0.0] and len(off["cells"]) == 5
