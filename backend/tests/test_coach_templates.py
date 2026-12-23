"""Templates: every section id, no placeholders, pass their own verifier, sensible on thin / close-only / empty data."""
import copy
import re

import pytest

from coach_fixtures import analysis_for, lab_for, make_df
from app.coach import ANALYSIS_IDS, LAB_IDS, GLOSSARY_TERMS, STORY_IDS
from app.coach import digest as D
from app.coach import templates as T
from app.coach import verify as V

PLACEHOLDER = re.compile(r"\b(None|NaN|nan|undefined|null|inf|Infinity)\b")


def all_text(n: dict) -> str:
    return V._all_text(n)


def check(kind, digest):
    notes = T.build_all(kind, digest)
    ids = ANALYSIS_IDS if kind == "analysis" else LAB_IDS
    assert list(notes) == ids
    dates = D.digest_dates(digest)
    for nid, n in notes.items():
        assert n["id"] == nid and n["origin"] == "template"
        text = all_text(n)
        assert not PLACEHOLDER.search(text), (nid, PLACEHOLDER.search(text).group(0))
        assert V.verify_note(n, digest, dates) == [], (nid, V.verify_note(n, digest, dates), text)
        assert 1 <= len(n["headline"]) <= 90 and n["body"].strip() and n["takeaway"].strip()
        assert len(n["numbers"]) <= 6
        for it in n["numbers"]:
            assert it["label"] and it["value"] and it["meaning"]
        assert set(n["terms"]) <= set(GLOSSARY_TERMS)
        if nid in STORY_IDS:
            assert n["story"] == [] or 3 <= len(n["story"]) <= 8
            assert [c["date"] for c in n["story"]] == sorted(c["date"] for c in n["story"])
            assert all(c["date"] in dates for c in n["story"])
        else:
            assert n["story"] == []
        # the same note is acceptable to the AI-note schema check (so a template can stand in for one)
        V.coerce_note({k: n[k] for k in ("headline", "body", "numbers", "story", "takeaway", "quiz", "terms")}, nid,
                      strict_story_count=False)
    return notes


@pytest.fixture(scope="module")
def a():
    return analysis_for()


def test_full_analysis_all_ids(a):
    notes = check("analysis", D.build("analysis", a))
    assert len(notes["chart_story"]["story"]) >= 3
    assert len(notes["chart_story"]["numbers"]) >= 3
    ps = notes["position_size"]
    assert "1/3" in ps["headline"] and "pretend" in ps["body"].lower() and "stop" in ps["body"].lower()
    assert "target" in ps["body"].lower() and "entry" in ps["body"].lower()
    assert any(n["label"] == "Reward vs risk" for n in ps["numbers"])
    for k in ("entry_E1", "entry_E2", "entry_E3", "entry_E4"):
        assert notes[k]["headline"].startswith(k.split("_")[1])


def test_teaching_voice_never_advises(a):
    notes = T.build_all("analysis", D.build("analysis", a))
    for n in notes.values():
        low = all_text(n).lower()
        for bad in ("you should buy", "you should sell", "will rise", "guaranteed"):
            assert bad not in low
    assert any("trader following" in all_text(n) for n in notes.values())
    assert "Journal" in all_text(notes["position_size"])


def test_close_only_series(a):
    d = D.build("analysis", analysis_for(with_volume=False, with_extras=False, with_ohlc=False))
    notes = check("analysis", d)
    assert "line" in notes["chart_reading"]["body"].lower()
    assert "not available" in notes["delivery_deals"]["headline"].lower() or "not available" in notes["delivery_deals"]["body"].lower()
    e4 = notes["entry_E4"]
    assert "not applicable" in e4["body"].lower() and "volume" in e4["body"].lower()
    assert any(n["value"] == "not applicable" for n in e4["numbers"])


def test_no_volume_with_candles_and_no_extras():
    notes = check("analysis", D.build("analysis", analysis_for(with_extras=False)))
    assert "delivery" in notes["delivery_deals"]["body"].lower()


def test_thin_and_no_trades(a):
    d = D.build("analysis", a)
    d2 = copy.deepcopy(d)
    d2["trade_log"] = {"n": 0, "n_wins": 0, "by_reason": {}, "by_rule": {}, "avg_ret_pct": None, "examples": []}
    for e in d2["plan"]["entries"]:
        e["backtest"] = {"n": 0, "win_rate_pct": None, "median_ret_pct": None, "avg_ret_pct": None, "worst_pct": None,
                         "horizon_days": 10, "thin": True}
    notes = check("analysis", d2)
    assert "no trades" in notes["trade_log"]["body"].lower()
    assert "no trades" in notes["entry_E1"]["body"].lower()
    thin = check("analysis", d)
    assert "thin sample" in thin["entry_E1"]["body"].lower()


def test_tiny_and_empty_analysis():
    check("analysis", D.build("analysis", analysis_for(df=make_df().iloc[:40])))
    notes = check("analysis", D.build("analysis", {"series": [], "current": {}}))
    assert notes["chart_story"]["story"] == []
    assert notes["position_size"]["numbers"] == [] or notes["position_size"]["body"]


def test_dollar_symbol_for_non_indian_ticker():
    d = D.build("analysis", analysis_for(symbol="AAPL"))
    notes = check("analysis", d)
    assert "$" in notes["position_size"]["body"] and "\u20b9" not in notes["position_size"]["body"]


def test_shares_zero_case_text():
    d = D.build("analysis", analysis_for())
    d["worked_example"] = {"currency": "\u20b9", "budget": 30000, "fraction_label": "1/3", "per_trade": 10000, "rule_id": "E1",
                           "entry_price": 12000.0, "shares": 0, "cost": 0.0, "stop_price": 11000.0, "loss_if_stop": None,
                           "loss_pct_of_budget": None, "target_price": None, "gain_if_target": None, "gain_pct_of_budget": None,
                           "reward_to_risk": None, "note": "Pretend money, for learning only."}
    d["common"]["x"] = 12000.0
    body = T.build_all("analysis", d)["position_size"]["body"]
    assert "bigger than one third" in body and "None" not in body


def test_lab_all_ids(a):
    lab = lab_for(a)
    notes = check("lab", D.build("lab", a, lab, 4))
    assert len(notes["lab_equity"]["story"]) >= 3
    assert "4 settings" in notes["lab_real"]["body"]
    assert any(n["label"] == "Settings tried" for n in notes["lab_real"]["numbers"])


def test_lab_close_only_thin_and_empty(a):
    co = analysis_for(with_volume=False, with_extras=False, with_ohlc=False)
    check("lab", D.build("lab", co, lab_for(co, rules=["E1"], include_sensitivity=False), None))
    short = analysis_for(df=make_df().iloc[:40])
    check("lab", D.build("lab", short, lab_for(short, rules=["E1"], include_luck_check=False), 0))
    notes = check("lab", D.build("lab", None, {"summary": {}, "equity": []}))
    assert notes["lab_equity"]["story"] == []
    assert "no trades" in notes["lab_numbers"]["body"].lower()


def test_rupee_grouping():
    from app.coach.fmt import money
    assert money("\u20b9", 1234567.891, 2) == "\u20b912,34,567.89"
    assert money("$", 1234567.891, 2) == "$1,234,567.89"
    assert money("\u20b9", 30000, 0) == "\u20b930,000"
