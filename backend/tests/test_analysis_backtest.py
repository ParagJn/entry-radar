"""Back-test arithmetic on hand-made cases."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis import Params  # noqa: E402
from app.analysis import backtest as bt  # noqa: E402
from app.analysis.swings import zigzag  # noqa: E402

P = Params()


def test_scale_out_all_targets():
    close = np.array([100, 102, 105, 108, 110, 112, 115, 116], float)
    tr = bt.simulate_trade(close, 0, None, [105, 110, 115], None, None, P)
    assert tr["exit_reason"] == "target" and tr["exit_idx"] == 6
    assert tr["ret_pct"] == pytest.approx(10.0)  # (105 + 110 + 115) / 3 = 110


def test_stop():
    close = np.array([100, 99, 94, 90], float)
    tr = bt.simulate_trade(close, 0, 95.0, [105, 110, 115], None, None, P)
    assert tr["exit_reason"] == "stop" and tr["exit_idx"] == 2
    assert tr["ret_pct"] == pytest.approx(-6.0)


def test_trailing_stop():
    close = np.array([100, 104, 110, 102, 100], float)  # 110 * 0.93 = 102.3 -> 102 trips it
    tr = bt.simulate_trade(close, 0, 80.0, [150, 160, 170], None, None, P)
    assert tr["exit_reason"] == "trail" and tr["exit_idx"] == 3
    assert tr["ret_pct"] == pytest.approx(2.0)


def test_time_stop_and_unresolved():
    close = np.full(15, 100.0)
    close[10] = 103.0
    tr = bt.simulate_trade(close, 0, 90.0, [150, 160, 170], None, None, P)
    assert tr["exit_reason"] == "time" and tr["exit_idx"] == 10 and tr["ret_pct"] == pytest.approx(3.0)
    # data ends before the trade resolves: not counted
    assert bt.simulate_trade(close[:6], 0, 90.0, [150, 160, 170], None, None, P) is None


def test_partial_target_then_time():
    close = np.array([100, 105, 104, 104, 104, 104, 104, 104, 104, 104, 104], float)
    tr = bt.simulate_trade(close, 0, 90.0, [105, 120, 130], None, None, P)
    assert tr["exit_reason"] == "time"
    assert tr["ret_pct"] == pytest.approx(((105 + 104 + 104) / 3 - 100))


def test_bulk_buy_scaleout_on_campaign():
    close = np.array([100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111], float)
    bulk = np.zeros(12, bool)
    bulk[2] = bulk[3] = bulk[4] = True
    tr = bt.simulate_trade(close, 0, 90.0, [200, 210, 220], None, bulk, P)
    assert tr["exit_reason"] == "target" and tr["exit_idx"] == 4
    assert tr["ret_pct"] == pytest.approx(((102 + 103 + 104) / 3 - 100))


def test_ceiling_exit():
    close = np.array([100, 101, 108, 109], float)
    tr = bt.simulate_trade(close, 0, 90.0, [200, 210, 220], 110.0, None, P)  # 110*0.98 = 107.8
    assert tr["exit_reason"] == "target" and tr["exit_idx"] == 2 and tr["ret_pct"] == pytest.approx(8.0)


def test_one_position_per_rule():
    close = np.array([100, 101, 103, 102, 98, 97, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110] + [110] * 6, float)
    ls = [{"resistances": [{"price": 110.0}], "ceiling": None} for _ in close]
    cands = [{"entry_idx": 0, "stop": 99.0}, {"entry_idx": 1, "stop": 90.0}, {"entry_idx": 8, "stop": 90.0}]
    trades = bt.run_rule(close, cands, ls, None, False, P)
    # first trade: stop (close 98 < 99) at idx 4; candidate at idx 1 is skipped (position open)
    assert trades[0]["entry_idx"] == 0 and trades[0]["exit_idx"] == 4
    assert trades[0]["ret_pct"] == pytest.approx(-2.0)
    assert [t["entry_idx"] for t in trades] == [0, 8]


def test_stats():
    s = bt.stats([10.0, -6.0, 2.0, -2.0], P)
    assert s == {"n": 4, "win_rate": 0.5, "median_ret": 0.0, "avg_ret": 1.0, "worst": -6.0, "horizon_days": 10, "thin": True}
    assert bt.stats([1.0] * 8, P)["thin"] is False
    e = bt.stats([], P)
    assert e["n"] == 0 and e["win_rate"] is None and e["thin"] is True


def test_targets_fallback():
    assert bt.build_targets(100.0, [90, 104, 108, 112, 130], P) == [104, 108, 112]
    t = bt.build_targets(100.0, [], P)
    assert t == pytest.approx([106, 112, 120])


def test_zigzag_confirms_after_reversal():
    close = np.array([100, 105, 111, 104, 99, 105, 112], float)
    piv, final = zigzag(close, 0.10)
    assert [(p["kind"], p["idx"]) for p in piv] == [("low", 0), ("high", 2), ("low", 4)]
    assert piv[1]["conf"] == 4  # high at idx 2 is only known once price is 10% off the top (99 <= 99.9)
    assert piv[0]["conf"] == 2 and piv[2]["conf"] == 6
