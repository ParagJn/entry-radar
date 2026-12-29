"""Screener: metrics, rule validation, filtering, the Yahoo data layer and the endpoints. No network."""
import json

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import main
from app.analysis import screener as S
from app.analysis import screener_text as T
from app.data import universe

SECRET = "sk-test-SECRET-KEY-123"


def bars(closes, volume=1000, start="2025-01-01"):
    idx = pd.bdate_range(start, periods=len(closes))
    c = np.asarray(closes, float)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": float(volume)}, index=idx)


def trend(n=260, start=100.0, daily=0.003):
    return start * np.cumprod(np.full(n, 1 + daily))


# ---- metrics --------------------------------------------------------------------------------------------
def test_rsi_extremes_and_midrange():
    up = pd.Series(np.arange(1, 60, dtype=float))
    assert S.rsi(up) == 100.0
    dn = pd.Series(np.arange(60, 1, -1, dtype=float))
    assert S.rsi(dn) < 1
    zig = pd.Series([100 + (3 if i % 2 else 0) for i in range(80)], dtype=float)
    assert 35 < S.rsi(zig) < 65
    assert S.rsi(pd.Series([1.0, 2.0])) is None


def test_stage_rules():
    assert S.stage_of(110, 100, 90) == "Markup"
    assert S.stage_of(80, 90, 100) == "Markdown"
    assert S.stage_of(105, 100, 110) == "Accumulation"   # back above the 50-day, 50 still under the 200
    assert S.stage_of(95, 100, 90) == "Distribution"     # dipped under the 50-day, 50 still above the 200
    assert S.stage_of(100, None, 90) is None


def test_compute_metrics_on_a_steady_uptrend():
    m = S.compute_metrics(bars(trend()))
    assert m["stage"] == "Markup" and m["rsi14"] > 95
    assert m["from_52w_high_pct"] > -2 and m["from_52w_low_pct"] > 50
    assert m["change_5d_pct"] == pytest.approx(((1.003) ** 5 - 1) * 100, rel=1e-3)
    assert m["vol_ratio"] == pytest.approx(1.0)
    assert m["vs_ma50_pct"] > 0 and m["vs_ma200_pct"] > 0
    assert m["as_of"] == bars(trend()).index[-1].strftime("%Y-%m-%d")


def test_compute_metrics_needs_history_and_survives_gaps():
    assert S.compute_metrics(bars(trend(40))) is None
    assert S.compute_metrics(None) is None and S.compute_metrics(pd.DataFrame({"x": [1]})) is None
    short = S.compute_metrics(bars(trend(100)))
    assert short["stage"] is None and short["vs_ma200_pct"] is None and short["change_3m_pct"] is not None and short["change_6m_pct"] is None
    df = bars(trend(120))
    df.loc[df.index[50:60], "Close"] = np.nan
    assert S.compute_metrics(df) is not None
    novol = bars(trend(120)).drop(columns=["Volume"])
    assert S.compute_metrics(novol)["vol_ratio"] is None


def test_relative_strength_is_a_rank_among_the_group():
    rows = [{"change_3m_pct": v} for v in (5, 30, -10, None, 12)]
    S.add_relative_strength(rows)
    assert [r["rs_score"] for r in rows] == [50, 100, 25, None, 75]
    one = [{"change_3m_pct": 3}]
    S.add_relative_strength(one)
    assert one[0]["rs_score"] == 50


# ---- validation -----------------------------------------------------------------------------------------
def test_clean_spec_defaults_and_normalising():
    s = S.clean_spec({})
    assert s["universe"] == {"kind": "top", "size": 250} and s["conditions"] == [] and s["sort"] == {"metric": "rs_score", "dir": "desc"} and s["limit"] == 50
    s = S.clean_spec({"universe": {"size": 7}, "limit": 9999, "sort": {"metric": "stage", "dir": "asc"},
                      "conditions": [{"metric": "rsi14", "op": "between", "value": [70, 50]}, {"metric": "stage", "op": "in", "value": ["markup", "Markup"]}]})
    assert s["universe"]["size"] == 250 and s["limit"] == 50 and s["sort"]["metric"] == "rs_score" and s["sort"]["dir"] == "asc"
    assert s["conditions"][0]["value"] == [50.0, 70.0] and s["conditions"][1] == {"metric": "stage", "op": "eq", "value": "Markup"}


@pytest.mark.parametrize("bad", [
    {"conditions": [{"metric": "pe_ratio", "op": "gt", "value": 5}]},
    {"conditions": [{"metric": "rsi14", "op": "contains", "value": 5}]},
    {"conditions": [{"metric": "rsi14", "op": "gt", "value": "high"}]},
    {"conditions": [{"metric": "rsi14", "op": "gt", "value": True}]},
    {"conditions": [{"metric": "rsi14", "op": "gt", "value": float("nan")}]},
    {"conditions": [{"metric": "rsi14", "op": "gt", "value": 500}]},
    {"conditions": [{"metric": "rsi14", "op": "between", "value": [1]}]},
    {"conditions": [{"metric": "stage", "op": "gt", "value": "Markup"}]},
    {"conditions": [{"metric": "stage", "op": "eq", "value": "Rocketing"}]},
    {"conditions": ["rsi14 > 5"]},
    {"conditions": [{"metric": "price", "op": "gt", "value": 1}] * 9},
    {"universe": {"symbols": []}},
    {"universe": {"symbols": ["A"] * 501}},
    "not a dict",
])
def test_clean_spec_rejects_bad_rules_with_a_plain_message(bad):
    with pytest.raises(S.SpecError) as e:
        S.clean_spec(bad)
    assert str(e.value) and "Traceback" not in str(e.value)


def test_describe_condition_reads_naturally():
    f = lambda **k: S.describe_condition(S.clean_condition(k))  # noqa: E731
    assert f(metric="rsi14", op="between", value=[50, 70]) == "RSI (14 sessions) between 50 and 70"
    assert f(metric="from_52w_high_pct", op="gt", value=-5) == "From 52-week high above -5%"
    assert f(metric="stage", op="in", value=["Markup", "Accumulation"]) == "Market stage is Markup or Accumulation"
    assert "\u20b9" in f(metric="price", op="lt", value=500)


# ---- filtering ------------------------------------------------------------------------------------------
def rows_for_filter():
    return [
        {"symbol": "A.NS", "name": "A", "rsi14": 60, "stage": "Markup", "rs_score": 90, "price": 100, "as_of": "x"},
        {"symbol": "B.NS", "name": "B", "rsi14": 40, "stage": "Markup", "rs_score": 80, "price": 200, "as_of": "x"},
        {"symbol": "C.NS", "name": "C", "rsi14": None, "stage": "Markdown", "rs_score": 70, "price": 50, "as_of": "x"},
        {"symbol": "D.NS", "name": "D", "rsi14": 55, "stage": "Markup", "rs_score": None, "price": 10, "as_of": "x"},
    ]


def test_run_screen_filters_sorts_limits_and_skips_missing_values():
    spec = S.clean_spec({"conditions": [{"metric": "stage", "op": "eq", "value": "Markup"}, {"metric": "rsi14", "op": "between", "value": [50, 70]}]})
    r = S.run_screen(rows_for_filter(), spec)
    assert [x["symbol"] for x in r["rows"]] == ["A.NS", "D.NS"] and r["matched"] == 2 and r["screened"] == 4  # D has no rs_score: last
    none = S.run_screen(rows_for_filter(), S.clean_spec({"conditions": [{"metric": "rsi14", "op": "lt", "value": 100}]}))
    assert "C.NS" not in [x["symbol"] for x in none["rows"]]  # a stock with no RSI never matches an RSI rule
    asc = S.run_screen(rows_for_filter(), S.clean_spec({"sort": {"metric": "price", "dir": "asc"}, "limit": 2}))
    assert [x["symbol"] for x in asc["rows"]] == ["D.NS", "C.NS"] and asc["matched"] == 4


def test_row_out_is_json_safe():
    r = S.row_out({"symbol": "A.NS", "name": None, "price": 12.3456, "rsi14": float("nan"), "stage": "Markup", "rs_score": 90.0})
    json.dumps(r, allow_nan=False)
    assert r["price"] == 12.35 and r["rsi14"] is None and r["name"] == ""


# ---- data layer -----------------------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    universe.clear_cache()
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    yield
    universe.clear_cache()


def fake_hist(symbols):
    parts = {s: bars(trend(260, 100 + i * 10, 0.003 + 0.0005 * i)) for i, s in enumerate(symbols)}
    return pd.concat(parts, axis=1) if len(parts) > 1 else next(iter(parts.values()))


def test_histories_batches_caches_and_skips_failures():
    calls = []

    def fetch(chunk):
        calls.append(list(chunk))
        if "BAD.NS" in chunk and len(chunk) == 1:
            raise RuntimeError("down")
        return fake_hist([s for s in chunk if s != "GONE.NS"])

    syms = [f"S{i}.NS" for i in range(150)] + ["GONE.NS"]
    out = universe.histories(syms, fetcher=fetch)
    assert len(calls) == 2 and len(calls[0]) == 100            # batches of 100
    assert "GONE.NS" not in out and len(out) == 150            # a symbol Yahoo did not supply is just missing
    universe.histories(syms, fetcher=fetch)
    assert len(calls) == 3                                      # only the missing one was asked for again; the rest came from the cache
    assert universe.histories(["BAD.NS"], fetcher=fetch) == {}  # a failing chunk is skipped, not raised


def test_top_universe_is_cached():
    n = []
    f = lambda size: n.append(size) or [{"symbol": "A.NS", "name": "A", "market_cap_cr": 1.0}]  # noqa: E731
    universe.top_universe(50, fetcher=f); universe.top_universe(50, fetcher=f)
    assert n == [50]


# ---- endpoints ------------------------------------------------------------------------------------------
@pytest.fixture
def client(monkeypatch):
    members = [{"symbol": f"S{i}.NS", "name": f"Stock {i}", "market_cap_cr": 1000.0 + i} for i in range(6)]
    monkeypatch.setattr(universe, "_yahoo_top", lambda size: members[:size])
    monkeypatch.setattr(universe, "_yahoo_history", fake_hist)
    return TestClient(main.app)


SPEC = {"universe": {"size": 50}, "conditions": [{"metric": "stage", "op": "eq", "value": "Markup"}, {"metric": "rsi14", "op": "gt", "value": 50}],
        "sort": {"metric": "rs_score", "dir": "desc"}, "limit": 3}


def test_run_endpoint_returns_summary_chips_and_rows(client):
    r = client.post("/api/screener/run", json={"spec": SPEC})
    j = r.json()
    assert r.status_code == 200 and j["source"] == "manual" and j["matched"] == 6 and j["screened"] == 6 and len(j["rows"]) == 3
    assert [c["text"] for c in j["chips"]] == ["Market stage is Markup", "RSI (14 sessions) above 50"]
    assert j["rows"][0]["rs_score"] == 100 and j["rows"][0]["symbol"] == "S5.NS" and j["as_of"]
    assert "Stocks among" in j["summary"] and j["spec"]["limit"] == 3


def test_run_endpoint_with_a_pasted_list_and_unreadable_tickers(client):
    spec = {"universe": {"symbols": ["nse:S1", "S2.NS", "S2.NS", "not a ticker!!"]}, "conditions": []}
    j = client.post("/api/screener/run", json={"spec": spec}).json()
    assert j["requested"] == 2 and {r["symbol"] for r in j["rows"]} == {"S1.NS", "S2.NS"}
    bad = client.post("/api/screener/run", json={"spec": {"universe": {"symbols": ["!!", "??"]}}})
    assert bad.status_code == 502 and "could be read" in bad.json()["detail"]


def test_run_endpoint_rejects_invalid_rules(client):
    r = client.post("/api/screener/run", json={"spec": {"conditions": [{"metric": "pe", "op": "gt", "value": 1}]}})
    assert r.status_code == 422 and "pe" in r.json()["detail"]
    assert client.post("/api/screener/run", json={}).status_code == 422


def test_run_endpoint_when_yahoo_has_nothing(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_history", lambda s: (_ for _ in ()).throw(RuntimeError("down")))
    r = client.post("/api/screener/run", json={"spec": SPEC})
    assert r.status_code == 502 and "usable prices" in r.json()["detail"] and "Traceback" not in r.text


def test_metrics_endpoint(client):
    j = client.get("/api/screener/metrics").json()
    assert {m["id"] for m in j["metrics"]} == set(S.METRICS) and j["examples"] and j["ai"] is False


def reply(content):
    return {"choices": [{"message": {"content": content if isinstance(content, str) else json.dumps(content)}}]}


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setenv("IBM_ICA_MODEL_ID", "claude-sonnet-5-5")


def gateway(client, handler):
    main.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


GOOD = {"title": "Markup stocks with steady momentum", "universe": {"size": 50},
        "conditions": [{"metric": "stage", "op": "eq", "value": "Markup"}, {"metric": "rsi14", "op": "between", "value": [50, 100]}],
        "sort": {"metric": "rs_score", "dir": "desc"}, "limit": 5, "unsupported": ["dividend yield"]}


def test_ask_without_a_key_explains_and_does_not_crash(client):
    r = client.post("/api/screener/ask", json={"question": "stocks in markup"})
    assert r.status_code == 503 and "AI key" in r.json()["detail"]


def test_ask_turns_a_sentence_into_a_validated_screen(client, configured):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json=reply(GOOD))

    j = gateway(client, handler).post("/api/screener/ask", json={"question": "NIFTY 500 stocks in Markup with RSI between 50 and 70"}).json()
    assert j["source"] == "ai" and j["title"] == GOOD["title"] and j["unsupported"] == ["dividend yield"] and j["rows"]
    assert len(seen) == 1 and "rsi14" in seen[0]["messages"][0]["content"]                       # the menu was in the prompt
    assert "price" not in seen[0]["messages"][1]["content"].lower().replace("request", "")      # the AI is given the question only, no market data


def test_ask_retries_once_when_the_ai_invents_a_metric_then_succeeds(client, configured):
    replies = [{**GOOD, "conditions": [{"metric": "pe_ratio", "op": "lt", "value": 20}]}, GOOD]
    prompts = []

    def handler(req):
        prompts.append(json.loads(req.content)["messages"][1]["content"])
        return httpx.Response(200, json=reply(replies[len(prompts) - 1]))

    j = gateway(client, handler).post("/api/screener/ask", json={"question": "cheap stocks"}).json()
    assert j["source"] == "ai" and len(prompts) == 2 and "pe_ratio" in prompts[1]


def test_ask_gives_up_cleanly_after_two_bad_replies(client, configured):
    bad = {**GOOD, "conditions": [{"metric": "pe_ratio", "op": "lt", "value": 20}]}
    r = gateway(client, lambda req: httpx.Response(200, json=reply(bad))).post("/api/screener/ask", json={"question": "cheap stocks"})
    assert r.status_code == 422 and "could not turn that into rules" in r.json()["detail"] and "pe_ratio" not in r.json()["detail"]


def test_ask_survives_gateway_errors_without_leaking_the_key(client, configured):
    r = gateway(client, lambda req: httpx.Response(500, json={"error": {"message": f"boom {SECRET}"}})).post("/api/screener/ask", json={"question": "stocks in markup"})
    assert r.status_code == 502 and SECRET not in r.text


def test_ask_title_never_carries_advice(client, configured):
    j = gateway(client, lambda req: httpx.Response(200, json=reply({**GOOD, "title": "Buy now: sure profit stocks"}))).post("/api/screener/ask", json={"question": "stocks in markup"}).json()
    assert j["title"] == "Your screen"


def test_ask_validates_the_question_length(client, configured):
    assert client.post("/api/screener/ask", json={"question": "hi"}).status_code == 422
    assert client.post("/api/screener/ask", json={"question": "x" * 501}).status_code == 422


def test_interpret_returns_rules_without_fetching_any_prices(client, configured, monkeypatch):
    def boom(_):
        raise AssertionError("interpret must not fetch prices")

    monkeypatch.setattr(universe, "_yahoo_history", boom)
    j = gateway(client, lambda req: httpx.Response(200, json=reply(GOOD))).post("/api/screener/interpret", json={"question": "stocks in markup"}).json()
    assert j["title"] == GOOD["title"] and [c["metric"] for c in j["chips"]] == ["stage", "rsi14"] and "rows" not in j and j["spec"]["universe"]["size"] == 50


def test_interpret_without_a_key(client):
    assert client.post("/api/screener/interpret", json={"question": "stocks in markup"}).status_code == 503
