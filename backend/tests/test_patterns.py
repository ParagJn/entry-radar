"""Chart-pattern detection, commentary and the /api/patterns endpoint. No network."""
import json

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import main
from app.analysis import pattern_text as T
from app.analysis import patterns as P

SECRET = "sk-test-SECRET-KEY-123"


def dates(n):
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-01-01", periods=n)]


def zig(points, per=7, seed=1):
    out = []
    for a, b in zip(points[:-1], points[1:]):
        out += list(np.linspace(a, b, per, endpoint=False))
    out.append(points[-1])
    arr = np.array(out)
    return arr * (1 + np.random.default_rng(seed).normal(0, 0.002, len(arr)))


SHAPES = {
    "Ascending triangle": [60, 70, 100, 80, 100, 85, 100, 90, 100, 94, 99],
    "Descending triangle": [140, 130, 100, 125, 100, 115, 100, 108, 100, 103, 101],
    "Symmetrical triangle": [70, 120, 80, 112, 88, 106, 94, 102, 98, 100],
    "Rising channel": [100, 110, 104, 114, 108, 118, 112, 122, 116, 125],
    "Falling channel": [125, 116, 122, 113, 119, 110, 116, 107, 113, 104],
    "Head and shoulders": [80, 100, 90, 115, 90, 100, 92],
    "Inverse head and shoulders": [120, 100, 110, 85, 110, 100, 108],
}


@pytest.mark.parametrize("name", list(SHAPES))
def test_known_shapes_are_named(name):
    close = zig(SHAPES[name], per=8 if "head" in name.lower() or "channel" in name.lower() else 7)
    res = P.detect(dates(len(close)), close)
    assert res and res[0]["name"] == name


def test_double_top_and_bottom():
    # a cleaner double top: long run-up, two equal peaks, a clear dip, last close just under the peaks
    close = np.concatenate([np.linspace(60, 100, 40), np.linspace(100, 86, 10), np.linspace(86, 100, 10), np.linspace(100, 96, 6)])
    res = P.detect(dates(len(close)), close)
    assert any(p["id"] == "double_top" for p in res)
    close = np.concatenate([np.linspace(140, 100, 40), np.linspace(100, 114, 10), np.linspace(114, 100, 10), np.linspace(100, 102, 6)])
    assert any(p["id"] == "double_bottom" for p in P.detect(dates(len(close)), close))


def test_steady_trend_and_short_history_give_nothing():
    rng = np.random.default_rng(3)
    trend = 100 * np.cumprod(1 + np.full(200, 0.004) + rng.normal(0, 0.003, 200))
    assert P.detect(dates(200), trend) == []
    assert P.detect(dates(20), np.linspace(10, 20, 20)) == []


def test_bad_input_is_ignored_not_raised():
    c = np.linspace(10, 20, 80)
    assert P.detect(dates(80), np.where(np.arange(80) == 5, np.nan, c)) == []
    assert P.detect(dates(80), np.where(np.arange(80) == 5, -1.0, c)) == []
    assert P.detect(dates(79), c) == []  # length mismatch


def test_pattern_shape_has_what_the_chart_needs():
    close = zig(SHAPES["Ascending triangle"])
    p = P.detect(dates(len(close)), close)[0]
    assert {"id", "name", "status", "status_label", "family", "start_date", "end_date", "sessions", "touches", "lines", "levels"} <= set(p)
    assert len(p["lines"]) == 2 and all({"start", "end", "label", "role"} <= set(l) for l in p["lines"])
    assert p["lines"][0]["end"]["date"] == dates(len(close))[-1]
    assert p["levels"]["upper_now"] > p["levels"]["lower_now"]
    json.dumps(p)  # JSON-safe


def test_detection_uses_only_the_given_bars():
    close = zig(SHAPES["Ascending triangle"])
    a = P.detect(dates(len(close)), close)
    b = P.detect(dates(len(close)), close.copy())
    assert a == b


def test_guide_covers_every_pattern_and_never_recommends():
    assert set(T.GUIDE) == set(P.NAMES)
    blob = json.dumps(T.guide_list()).lower()
    for w in T.BANNED:
        assert w not in blob
    for g in T.GUIDE.values():
        assert g["lean"] in ("up", "down", "either")


def test_template_commentary_with_and_without_pattern():
    close = zig(SHAPES["Ascending triangle"])
    d = dates(len(close))
    ctx = T.market_context(d, close)
    c = T.template_commentary(P.detect(d, close), ctx)
    assert "an ascending triangle" in c["body"] and c["watch"] and c["caveat"]
    none = T.template_commentary([], ctx)
    assert "No clear chart pattern" in none["headline"]
    for w in T.BANNED:
        assert w not in (c["body"] + none["body"]).lower()


# ---- endpoint ------------------------------------------------------------------------------------------
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    return TestClient(main.app)


def body_for(close, **kw):
    return {"symbol": "TEST.NS", "series": [{"date": d, "close": float(c)} for d, c in zip(dates(len(close)), close)], "narrate": False, **kw}


def test_endpoint_template_commentary(client):
    r = client.post("/api/patterns", json=body_for(zig(SHAPES["Ascending triangle"])))
    j = r.json()
    assert r.status_code == 200 and j["source"] == "template" and j["patterns"][0]["name"] == "Ascending triangle"
    assert len(j["guide"]) == len(P.NAMES) and j["commentary"]["headline"]


def test_endpoint_short_history_and_bad_body(client):
    j = client.post("/api/patterns", json=body_for(np.linspace(10, 12, 20))).json()
    assert j["patterns"] == [] and "Not enough history" in j["commentary"]["headline"]
    assert client.post("/api/patterns", json={"series": []}).status_code == 422
    assert client.post("/api/patterns", json={"series": [{"date": "2026-01-01", "close": -3}]}).status_code == 422
    assert client.post("/api/patterns", data="nope").status_code == 422


def test_endpoint_dedupes_dates(client):
    close = zig(SHAPES["Ascending triangle"])
    b = body_for(close)
    b["series"] = b["series"] + b["series"][-5:]
    assert client.post("/api/patterns", json=b).status_code == 200


def reply(content):
    return {"choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}}]}


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setenv("IBM_ICA_MODEL_ID", "claude-sonnet-5-5")


def with_gateway(handler):
    class C(TestClient):
        pass
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TestClient(main.app)


def test_endpoint_accepts_a_good_ai_reply(configured):
    good = {"headline": "Higher lows into a flat ceiling", "body": "The top line sits near 100.00 and the latest close is 99.00.", "watch": ["A close above 100.00 breaks the top line."]}
    c = with_gateway(lambda req: httpx.Response(200, json=reply(good)))
    j = c.post("/api/patterns", json=body_for(zig(SHAPES["Ascending triangle"], seed=1), narrate=True)).json()
    assert j["source"] == "ai" and j["commentary"]["headline"] == good["headline"] and j["model"] == "claude-sonnet-5-5"


def test_endpoint_rejects_invented_numbers_and_falls_back(configured):
    bad = {"headline": "Breakout soon", "body": "Price will reach 4321.5 next week.", "watch": []}
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=reply(bad))

    j = with_gateway(handler).post("/api/patterns", json=body_for(zig(SHAPES["Ascending triangle"]), narrate=True)).json()
    assert j["source"] == "template" and j["warnings"] and len(calls) == 2  # one retry, then the template
    assert "4321" not in json.dumps(j["commentary"])


def test_endpoint_survives_gateway_errors(configured):
    j = with_gateway(lambda req: httpx.Response(500, json={"error": {"message": "boom"}})).post(
        "/api/patterns", json=body_for(zig(SHAPES["Ascending triangle"]), narrate=True)).json()
    assert j["source"] == "template" and j["patterns"] and SECRET not in json.dumps(j)


# ---- regressions found on real stocks -------------------------------------------------------------------
def _lvl(p, key):
    return p["levels"][key]


def test_head_and_shoulders_levels_and_watch_text_are_the_right_way_round():
    top = P.detect(dates(49), zig(SHAPES["Head and shoulders"], per=8))[0]
    inv = P.detect(dates(49), zig(SHAPES["Inverse head and shoulders"], per=8))[0]
    # top: the head is above the neckline. Inverse: the head is below it.
    assert _lvl(top, "breakout") == _lvl(top, "head") > _lvl(top, "breakdown") == _lvl(top, "neckline")
    assert _lvl(inv, "breakdown") == _lvl(inv, "head") < _lvl(inv, "breakout") == _lvl(inv, "neckline")
    ctx = T.market_context(dates(49), zig(SHAPES["Inverse head and shoulders"], per=8))
    lines = T.template_commentary([inv], ctx)["watch"]
    head, neck = f"{inv['levels']['head']:,.2f}", f"{inv['levels']['neckline']:,.2f}"
    assert any(f"above {neck}" in w and "complete" in w for w in lines)   # a close above the neckline completes it
    assert any(f"below {head}" in w and "cancel" in w for w in lines)     # a close below the head cancels it
    ctx = T.market_context(dates(49), zig(SHAPES["Head and shoulders"], per=8))
    lines = T.template_commentary([top], ctx)["watch"]
    assert any("below" in w and "complete" in w for w in lines) and any("above" in w and "cancel" in w for w in lines)


def test_a_reversal_pattern_that_price_has_long_left_behind_is_dropped():
    # a clean double bottom, then price runs 25% above the neckline: the pattern is history, not news
    base = np.concatenate([np.linspace(140, 100, 40), np.linspace(100, 114, 10), np.linspace(114, 100, 10), np.linspace(100, 102, 6)])
    assert any(p["id"] == "double_bottom" for p in P.detect(dates(len(base)), base))
    run = np.concatenate([base, np.linspace(102, 142, 12)])
    assert not any(p["id"] == "double_bottom" for p in P.detect(dates(len(run)), run))
    # and the same for a double top that price has since dropped far below
    topb = np.concatenate([np.linspace(60, 100, 40), np.linspace(100, 86, 10), np.linspace(86, 100, 10), np.linspace(100, 96, 6)])
    assert any(p["id"] == "double_top" for p in P.detect(dates(len(topb)), topb))
    fell = np.concatenate([topb, np.linspace(96, 60, 12)])
    assert not any(p["id"] == "double_top" for p in P.detect(dates(len(fell)), fell))


# ---- patterns that just ended in a break ---------------------------------------------------------------
def _then(close, tail):
    return np.concatenate([close, np.asarray(tail, float)])


def _chan():
    return zig(SHAPES["Rising channel"], per=8)     # steady climb, last close about 125


UP = [128, 134, 136, 137, 138, 138.5, 139, 139.5, 140, 140.5, 141, 141.5]      # jumps out of the top and stays out
DOWN = [108, 102, 100, 99, 98.5, 98, 98.5, 98, 97.5, 97, 97.5, 97]            # falls out of the bottom and stays out


def test_a_pattern_that_broke_up_recently_is_reported():
    c = _then(_chan(), UP)
    d = dates(len(c))
    assert P.detect(d, c) == []                                           # nothing current: this is the "no pattern" case
    rb = P.recent_break(d, c)
    assert rb and rb["id"] == "rising_channel" and rb["direction"] == "up" and rb["back_inside"] is False
    assert rb["close_at_break"] > rb["level"] and rb["sessions_ago"] == len(c) - 1 - d.index(rb["break_date"])
    assert rb["move_since_pct"] == pytest.approx((c[-1] / rb["close_at_break"] - 1) * 100, abs=0.06)
    assert rb["pattern"]["status"] == "broke_up" and rb["pattern"]["markers"][-1]["label"] == "Break"
    assert rb["pattern"]["lines"][0]["end"]["date"] == d[-1]                # the lines run on to today
    lv, up = rb["pattern"]["levels"], next(l for l in rb["pattern"]["lines"] if l["role"] == "upper")
    assert lv["upper_now"] == up["end"]["price"] == rb["level_now"]         # the list quotes the same level the chart draws
    json.dumps(rb)


def test_a_break_down_is_reported_as_down():
    c = _then(_chan(), DOWN)
    rb = P.recent_break(dates(len(c)), c)
    assert rb and rb["direction"] == "down" and rb["pattern"]["status"] == "broke_down" and rb["move_since_pct"] < 0


def test_a_break_that_price_has_since_reversed_is_flagged_back_inside():
    c = _then(_chan(), UP)
    d = dates(len(c))
    rb = P.recent_break(d, c)
    # take the same break and judge it against a last close that is back under the line
    back = _then(_chan(), [128, 134, 136, 137, 138, 138.5, 139, 139.5, 140, 140.5, 141, 141.5])
    assert rb["back_inside"] == (back[-1] < rb["level_now"])
    low = T.template_commentary([], T.market_context(d, c), {**rb, "back_inside": True})
    assert "slipped back" in low["headline"] and "not held" in low["body"]


def test_no_break_when_the_pattern_is_still_forming_or_there_never_was_one():
    assert P.recent_break(dates(len(_chan())), _chan()) is None
    asc = zig(SHAPES["Ascending triangle"])
    assert P.recent_break(dates(len(asc)), asc) is None               # a live pattern with a wobble is not a break
    rng = np.random.default_rng(3)
    trend = 100 * np.cumprod(1 + np.full(200, 0.004) + rng.normal(0, 0.003, 200))
    assert P.recent_break(dates(200), trend) is None
    assert P.recent_break(dates(20), np.linspace(10, 20, 20)) is None


def test_an_old_break_is_not_news():
    c = _then(_chan(), UP + [141.5 + 0.05 * i for i in range(60)])
    assert P.recent_break(dates(len(c)), c) is None


def test_recent_break_uses_only_the_given_bars_and_survives_bad_input():
    c = _then(_chan(), UP)
    d = dates(len(c))
    assert P.recent_break(d, c) == P.recent_break(d, c.copy())
    assert P.recent_break(d[:-1], c) is None                           # length mismatch
    assert P.recent_break(d, np.where(np.arange(len(c)) == 5, np.nan, c)) is None
    assert P.recent_break(["2026-01-01"] * len(c), c) is None          # duplicate dates


def test_break_commentary_describes_the_break_and_never_advises():
    c = _then(_chan(), UP)
    d = dates(len(c))
    rb = P.recent_break(d, c)
    out = T.template_commentary([], T.market_context(d, c), rb)
    assert "broke upward" in out["headline"] and "rising channel" in out["body"].lower() and len(out["watch"]) == 2
    assert f"{rb['close_at_break']:,.2f}" in out["body"] or f"{rb['close_at_break']:,.0f}" in out["body"]
    for w in T.BANNED:
        assert w not in (out["body"] + out["headline"]).lower()
    down = T.template_commentary([], T.market_context(d, c), {**rb, "direction": "down"})
    assert "broke downward" in down["headline"] and "below" in down["body"]


def test_endpoint_includes_the_recent_break(client):
    j = client.post("/api/patterns", json=body_for(_then(_chan(), UP))).json()
    assert j["patterns"] == [] and j["recent_break"]["id"] == "rising_channel" and "broke upward" in j["commentary"]["headline"]
    cur = client.post("/api/patterns", json=body_for(zig(SHAPES["Ascending triangle"]))).json()
    assert cur["recent_break"] is None and cur["patterns"][0]["id"] == "ascending_triangle"


def test_ai_may_quote_the_break_numbers_but_not_invent_others(configured):
    c = _then(_chan(), UP)
    rb = P.recent_break(dates(len(c)), c)
    good = {"headline": "Channel broke upward", "body": f"The price closed at {rb['close_at_break']} and has moved {rb['move_since_pct']}% since.",
            "watch": [f"A close below {rb['level_now']} puts it back inside."]}
    ok = with_gateway(lambda req: httpx.Response(200, json=reply(good))).post("/api/patterns", json=body_for(c, narrate=True)).json()
    assert ok["source"] == "ai" and ok["recent_break"]["id"] == "rising_channel"
    bad = {**good, "body": "The price closed at 4321.5 after the break."}
    no = with_gateway(lambda req: httpx.Response(200, json=reply(bad))).post("/api/patterns", json=body_for(c, narrate=True)).json()
    assert no["source"] == "template" and "4321" not in json.dumps(no["commentary"])
