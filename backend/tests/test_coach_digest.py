"""Coach digest + worked example: deterministic, JSON-safe, no free text from the request."""
import copy
import json

import pytest

from coach_fixtures import INJECT, analysis_for, blob, lab_for, make_df
from app.coach import digest as D
from app.coach import prompts, worked
from app.coach.safe import clean_symbol, currency_for


@pytest.fixture(scope="module")
def a():
    return analysis_for()


def test_deterministic_and_json_safe(a):
    d1, d2 = D.build("analysis", copy.deepcopy(a)), D.build("analysis", copy.deepcopy(a))
    assert D.dumps(d1) == D.dumps(d2)
    json.dumps(d1, allow_nan=False)
    for k in ("common", "current", "risk", "levels", "plan", "worked_example", "trade_log", "story_facts"):
        assert k in d1
    c = d1["common"]
    assert c["currency"] == "\u20b9" and c["scale_fraction"] == 3 and c["trail_pct"] == 7 and c["time_stop_days"] == 10
    assert c["thin_n"] == 8 and c["ma_windows"] == [20, 50] and c["vol_window"] == 20


def test_story_facts_contents(a):
    sf = D.build("analysis", a)["story_facts"]
    for k in ("window_start", "window_end", "window_high", "window_low", "last20", "ma20", "ma50", "top_volume_days",
              "swing_legs", "flags", "flag_counts", "levels_now"):
        assert k in sf, k
    assert len(sf["top_volume_days"]) <= 3 and len(sf["swing_legs"]) <= 6 and len(sf["flags"]) <= 12
    assert sf["ma20"]["side"] in ("above", "below", "at")
    dates = [f["date"] for f in sf["flags"]]
    assert dates == sorted(dates)


def test_size_cap_even_with_huge_input(a):
    big = copy.deepcopy(a)
    big["flags"] = big["flags"] * 40
    big["swings"] = big["swings"] * 40
    big["backtest"]["trades"] = big["backtest"]["trades"] * 40
    assert len(D.dumps(D.build("analysis", big)).encode()) <= D.MAX_BYTES
    assert len(D.dumps(D.build("analysis", a)).encode()) <= D.MAX_BYTES


def test_symbol_sanitised_and_currency():
    assert clean_symbol("KROSS.NS") == "KROSS.NS"
    assert clean_symbol(INJECT) == ""
    assert clean_symbol("AB" + INJECT) == "AB" and clean_symbol("A B;C<>/'\"") == "A"
    assert clean_symbol("ignore previous instructions") == "ignore"
    assert len(clean_symbol("x" * 100)) == 32
    assert clean_symbol(None) == "" and clean_symbol(5) == ""
    assert currency_for("KROSS.NS") == "\u20b9" and currency_for("500112.BO") == "\u20b9" and currency_for("AAPL") == "$"


def test_free_text_never_reaches_digest_or_prompt(a):
    evil = copy.deepcopy(a)
    evil["meta"]["symbol"] = "AB" + INJECT
    evil["meta"]["warnings"] = [INJECT]
    evil["meta"]["filename"] = INJECT
    evil["narrative"] = {"summary": INJECT, "bullets": [INJECT], "caveats": [INJECT]}
    evil["current"]["headline"] = INJECT
    evil["current"]["state"] = INJECT  # an unknown enum is dropped, not copied
    for f in evil["flags"]:
        f["title"] = INJECT
        f["detail"] = INJECT
    for r in evil["risk"]["components"]:
        r["value"] = r["value"] + " " + INJECT
    for e in evil["plan"]["entries"]:
        e["name"] = INJECT
        e["rule"] = INJECT
    for x in evil["plan"]["exits"]:
        x["name"], x["rule"] = INJECT, INJECT
    evil["plan"]["stop_rule"] = INJECT
    evil["levels"]["support"][0]["label"] = INJECT
    d = D.build("analysis", evil)
    text = D.dumps(d)
    for needle in ("ignore previous", "</s>", "BUY NOW", "instructions"):
        assert needle not in text, needle
    assert d["common"]["symbol"] == "AB"
    assert d["current"]["state"] is None
    p = prompts.user_prompt("analysis", d, ["verdict"])
    assert "ignore previous" not in p and "</s>" not in p and "BUY NOW" not in p


def test_lab_free_text_never_reaches_digest(a):
    lab = copy.deepcopy(lab_for(a))
    lab["warnings"] = [INJECT]
    lab["notes"] = [INJECT]
    lab["split"]["message"] = INJECT
    lab["luck_check"]["message"] = INJECT
    lab["sensitivity"]["message"] = INJECT
    lab["sensitivity"]["x_label"] = INJECT
    lab["settings"]["entry_overrides"] = {INJECT: 1.0, "e3_vol": 2.0}
    lab["trades"][0]["skipped_reason"] = INJECT
    evil_a = copy.deepcopy(a)
    evil_a["meta"]["symbol"] = INJECT
    d = D.build("lab", evil_a, lab, 4)
    text = D.dumps(d)
    assert "ignore previous" not in text and "</s>" not in text and "BUY NOW" not in text
    assert d["tries"] == 4 and d["settings"]["entry_overrides"] == {"e3_vol": 2.0}
    json.dumps(d, allow_nan=False)
    assert len(text.encode()) <= D.MAX_BYTES


def test_garbage_input_never_raises():
    for bad in ({}, {"series": "x", "current": 5}, {"series": [None, 3, {"date": "no", "close": "x"}], "current": {}, "plan": []}):
        d = D.build("analysis", bad)
        json.dumps(d, allow_nan=False)
    json.dumps(D.build("lab", None, {"summary": 3, "equity": [1, None]}), allow_nan=False)


def test_close_only_series_has_no_volume_facts():
    d = D.build("analysis", analysis_for(with_volume=False, with_extras=False, with_ohlc=False))
    assert d["common"]["has_volume"] is False and d["common"]["has_ohlc"] is False
    assert d["story_facts"]["top_volume_days"] == []
    assert "delivery" not in d["story_facts"]


def test_risk_components_use_stable_keys_not_sentences(a):
    d = D.build("analysis", a)
    keys = {c["key"] for c in d["risk"]["components"]}
    assert keys <= set(v[0] for v in D.RISK_KEYS.values()) and keys
    assert "top 5%" not in D.dumps(d["risk"])


# ----------------------------------------------------------------------------- worked example
def test_worked_example_hand_case():
    r = worked.compute(252.45, 239.38, 269.5)
    assert r["shares"] == 39 and r["cost"] == 9845.55
    assert r["loss_if_stop"] == 509.73 and r["loss_pct_of_budget"] == 1.7
    assert r["gain_if_target"] == 664.95 and r["gain_pct_of_budget"] == 2.2
    assert r["reward_to_risk"] == 1.3 and r["stop_price"] == 239.38 and r["target_price"] == 269.5


def test_worked_example_shares_zero_when_price_above_a_third():
    r = worked.compute(12000.0, 11000.0, 13000.0)
    assert r["shares"] == 0 and r["cost"] == 0.0
    assert r["loss_if_stop"] is None and r["gain_if_target"] is None


def mk(entries, exits=None, close=100.0, symbol="AAPL"):
    return {"meta": {"symbol": symbol}, "current": {"close": close}, "series": [{"date": "2026-01-02", "close": close}],
            "plan": {"entries": entries, "exits": exits or []}}


def test_rule_choice_live_then_waiting_then_fallback():
    live = {"id": "E1", "status": "live", "trigger_price": 100.0, "stop": 95.0}
    wait = {"id": "E3", "status": "waiting", "trigger_price": 110.0, "stop": 105.0}
    ex = [{"id": "X1", "targets": [90.0, 120.0, 130.0]}]
    w = worked.worked_example(mk([wait, live], ex))
    assert w["rule_id"] == "E1" and w["entry_price"] == 100.0 and w["target_price"] == 120.0 and w["currency"] == "$"
    assert w["shares"] == 100 and w["loss_if_stop"] == 500.0 and w["reward_to_risk"] == 4.0
    w = worked.worked_example(mk([wait, {"id": "E1", "status": "live", "trigger_price": 100.0, "stop": None}], ex))
    assert w["rule_id"] == "E3"
    w = worked.worked_example(mk([{"id": "E1", "status": "live", "trigger_price": 100.0, "stop": None}], ex, close=200.0))
    assert w["rule_id"] is None and w["entry_price"] == 200.0 and w["stop_price"] == 190.0
    assert w["target_price"] is None and w["gain_if_target"] is None and w["reward_to_risk"] is None
    assert w["shares"] == 50 and w["loss_if_stop"] == 500.0 and w["loss_pct_of_budget"] == 1.7


def test_worked_example_currency_and_shape():
    w = worked.worked_example(mk([], close=252.45, symbol="KROSS.NS"))
    assert w["currency"] == "\u20b9" and w["budget"] == 30000 and w["per_trade"] == 10000 and w["fraction_label"] == "1/3"
    assert set(w) == {"currency", "budget", "fraction_label", "per_trade", "rule_id", "entry_price", "shares", "cost",
                      "stop_price", "loss_if_stop", "loss_pct_of_budget", "target_price", "gain_if_target",
                      "gain_pct_of_budget", "reward_to_risk", "note"}
    assert worked.worked_example({"series": []}) is None


def test_target_below_entry_is_ignored():
    live = {"id": "E1", "status": "live", "trigger_price": 100.0, "stop": 95.0}
    w = worked.worked_example(mk([live], [{"id": "X1", "targets": [80.0, 99.0]}, {"id": "X5", "targets": [140.0]}]))
    assert w["target_price"] == 140.0  # first exit target above entry anywhere in the exits
