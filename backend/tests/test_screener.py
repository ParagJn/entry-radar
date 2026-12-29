"""Screener: metrics, rule validation, filtering, the Yahoo data layer and the endpoints. No network."""
import json

import httpx
import numpy as np
import pandas as pd
import sqlalchemy as sa
import pytest
from fastapi.testclient import TestClient

from app import main
from app.analysis import screener as S
from app.analysis import screener_text as T
from app.data import nse_lists, universe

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
    assert s["universe"] == {"kind": "index", "index": "nifty500"} and s["conditions"] == [] and s["limit"] == 100
    assert s["sort"] == {"metric": "market_cap_cr", "dir": "desc"}      # no price rule, so it does not need (or wait for) prices
    assert S.clean_spec({"conditions": [{"metric": "rsi14", "op": "gt", "value": 50}]})["sort"]["metric"] == "rs_score"
    s = S.clean_spec({"universe": {"size": 7}, "limit": 9999, "sort": {"metric": "stage", "dir": "asc"},
                      "conditions": [{"metric": "rsi14", "op": "between", "value": [70, 50]}, {"metric": "stage", "op": "in", "value": ["markup", "Markup"]}]})
    assert s["universe"] == {"kind": "top", "size": 250} and s["limit"] == 100 and s["sort"]["metric"] == "rs_score" and s["sort"]["dir"] == "asc"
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
NSE_CSV = (
    "Company Name,Industry,Symbol,Series,ISIN Code\n"
    "Tata Consultancy Services Ltd.,Information Technology,TCS,EQ,INE467B01029\n"
    "Infosys Ltd.,Information Technology,INFY,EQ,INE009A01021\n"
    "HDFC Bank Ltd.,Financial Services,HDFCBANK,EQ,INE040A01034\n"
    "Bajaj Finance Ltd.,Financial Services,BAJFINANCE,EQ,INE296A01032\n"
    "Mahindra & Mahindra Ltd.,Automobile and Auto Components,M&M,EQ,INE101A01026\n"
    "Bajaj Auto Ltd.,Automobile and Auto Components,BAJAJ-AUTO,EQ,INE917I01010\n"
    "Sun Pharmaceutical Industries Ltd.,Healthcare,SUNPHARMA,EQ,INE044A01036\n"
    "Tiny Chem Ltd.,Chemicals,TINYCHEM,EQ,INE000000011\n"
    "No Cap Ltd.,Capital Goods,NOCAP,EQ,INE000000012\n"
    "Reliance Industries Ltd.,Oil Gas & Consumable Fuels,RELIANCE,EQ,INE002A01018\n"
    "Axis Bank Ltd.,Financial Services,AXISBANK,EQ,INE238A01034\n"
)
CAPS = {"TCS": 893921.0, "INFY": 440914.0, "HDFCBANK": 1313255.0, "BAJFINANCE": 560000.0, "M&M": 415128.0, "BAJAJ-AUTO": 286577.0,
        "SUNPHARMA": 400000.0, "TINYCHEM": 900.0, "RELIANCE": 1652323.0, "AXISBANK": 380000.0}   # NOCAP has none
BANKS = {"HDFCBANK", "AXISBANK"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    universe.clear_cache()
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "CACHE_DIR", tmp_path / "nse")
    monkeypatch.setattr(nse_lists, "_download", lambda file: NSE_CSV)
    monkeypatch.setattr(universe, "_yahoo_caps", lambda: dict(CAPS))
    monkeypatch.setattr(universe, "_yahoo_banks", lambda: set(BANKS))
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    yield
    universe.clear_cache()
    nse_lists.clear_cache()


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
    from app import db
    db.upgrade()          # the app does this at start-up; a bare TestClient does not run start-up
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


# ================================================================================================
# TradingView watchlists: NSE lists, sectors, market cap, symbol naming and the export file
# ================================================================================================
# ---- TradingView names ----------------------------------------------------------------------
@pytest.mark.parametrize("code,expected", [
    ("TCS", "NSE:TCS"), ("tcs", "NSE:TCS"), ("M&M", "NSE:M_M"), ("BAJAJ-AUTO", "NSE:BAJAJ_AUTO"), ("360ONE", "NSE:360ONE"),
    ("J&KBANK", "NSE:J_KBANK"), ("NAM-INDIA", "NSE:NAM_INDIA"),
])
def test_tradingview_names_match_what_tradingview_uses(code, expected):
    assert S.tv_symbol(code) == expected


@pytest.mark.parametrize("bad", ["", " ", "BAD SYM", "A,B", "NSE:TCS", "TCS.NS", "x" * 30, "=cmd", "A\nB", None])
def test_tradingview_names_reject_anything_that_is_not_an_nse_code(bad):
    assert S.tv_symbol(bad) is None


def test_tradingview_text_is_one_symbol_per_line_deduped_with_a_final_newline():
    t = S.tradingview_text(["NSE:A", "NSE:B", "NSE:A", "", "NSE:C"])
    assert t == "NSE:A\nNSE:B\nNSE:C\n" and "\r" not in t
    assert S.tradingview_text([]) == ""


# ---- the official NSE list loader -----------------------------------------------------------
def test_parse_reads_symbol_name_and_sector_and_drops_bad_rows():
    rows = nse_lists.parse(NSE_CSV + "Dup,Chemicals,TCS,EQ,X\nBad Row,Chemicals,bad sym!,EQ,X\n,Chemicals,,EQ,X\n")
    codes = [r["symbol"] for r in rows]
    assert codes[:3] == ["TCS", "INFY", "HDFCBANK"] and "M&M" in codes and "BAJAJ-AUTO" in codes
    assert codes.count("TCS") == 1 and "BAD SYM!" not in codes and "" not in codes
    assert rows[0] == {"symbol": "TCS", "name": "Tata Consultancy Services Ltd.", "industry": "Information Technology"}


def test_parse_refuses_a_file_with_the_wrong_columns():
    with pytest.raises(ValueError):
        nse_lists.parse("a,b,c\n1,2,3\n")
    assert nse_lists.parse("Company Name,Industry,Symbol\n") == []


def test_load_returns_a_labelled_dated_sourced_list_and_saves_a_copy():
    lst = nse_lists.load("nifty500")
    assert lst["label"] == "NIFTY 500" and lst["source"] and lst["stale"] is False and len(lst["members"]) == 11
    assert len(lst["fetched_on"]) == 10 and (nse_lists.CACHE_DIR / "nifty500.csv").exists()


def test_load_falls_back_to_the_saved_copy_and_says_so(monkeypatch):
    nse_lists.load("nifty500")
    nse_lists.clear_cache()

    def down(_):
        raise LookupError("NSE answered 503")

    monkeypatch.setattr(nse_lists, "_download", down)
    lst = nse_lists.load("nifty500")
    assert lst["stale"] is True and len(lst["members"]) == 11


def test_load_with_no_network_and_no_saved_copy_fails_plainly(monkeypatch):
    monkeypatch.setattr(nse_lists, "_download", lambda _: (_ for _ in ()).throw(LookupError("down")))
    with pytest.raises(LookupError) as e:
        nse_lists.load("nifty200")
    assert "could not get the official NSE stock list" in str(e.value) and "Traceback" not in str(e.value)


def test_load_does_not_trust_a_tiny_or_garbled_download(monkeypatch):
    nse_lists.load("nifty500")
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "_download", lambda _: "Company Name,Industry,Symbol\nA,B,TCS\n")   # valid shape, but far too few rows
    assert nse_lists.load("nifty500")["stale"] is True                                                   # kept the good saved copy
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "_download", lambda _: "<html>blocked</html>")
    assert nse_lists.load("nifty500")["stale"] is True


def test_load_only_knows_the_named_indexes():
    with pytest.raises(LookupError):
        nse_lists.load("../../etc/passwd")
    with pytest.raises(LookupError):
        nse_lists.load("nifty9000")


# ---- sector and market-cap rules --------------------------------------------------------------
def test_sector_names_are_matched_loosely_but_must_be_real():
    c = S.clean_condition({"metric": "sector", "op": "in", "value": ["information technology", "BANKS", "Banks"]})
    assert c == {"metric": "sector", "op": "in", "value": ["Information Technology", "Banks"]}
    assert S.clean_condition({"metric": "sector", "op": "eq", "value": "healthcare"})["value"] == "Healthcare"
    for bad in ("Cryptocurrency", "", "Tech"):
        with pytest.raises(S.SpecError) as e:
            S.clean_condition({"metric": "sector", "op": "eq", "value": bad})
        assert "Sectors are NSE's own" in str(e.value)
    with pytest.raises(S.SpecError):
        S.clean_condition({"metric": "sector", "op": "gt", "value": "Healthcare"})


def test_an_index_universe_is_validated_against_the_known_list():
    assert S.clean_spec({"universe": {"index": "midcap150"}})["universe"] == {"kind": "index", "index": "midcap150"}
    assert S.clean_spec({"universe": {"index": "made-up"}})["universe"] == {"kind": "index", "index": "nifty500"}
    assert S.clean_spec({"universe": {"index": "../x"}})["universe"]["index"] == "nifty500"


def test_a_screen_without_price_rules_skips_the_price_download():
    assert S.needs_prices(S.clean_spec({"conditions": [{"metric": "market_cap_cr", "op": "gt", "value": 5000}, {"metric": "sector", "op": "eq", "value": "Healthcare"}]})) is False
    assert S.needs_prices(S.clean_spec({"conditions": [{"metric": "rsi14", "op": "gt", "value": 50}]})) is True
    assert S.needs_prices(S.clean_spec({"sort": {"metric": "change_5d_pct", "dir": "desc"}})) is True


def tv_run(client, conds, **kw):
    spec = {"universe": {"index": "nifty500"}, "conditions": conds, "sort": {"metric": "market_cap_cr", "dir": "desc"}, "limit": 100, **kw}
    return spec, client.post("/api/screener/run", json={"spec": spec})


@pytest.fixture
def no_prices(monkeypatch):
    def boom(_):
        raise AssertionError("a market-cap / sector screen must not download prices")

    monkeypatch.setattr(universe, "_yahoo_history", boom)


def test_it_and_banks_over_5000_crore_returns_exactly_the_right_companies(client, no_prices):
    spec, r = tv_run(client, [{"metric": "sector", "op": "in", "value": ["Information Technology", "Banks"]}, {"metric": "market_cap_cr", "op": "gt", "value": 5000}])
    j = r.json()
    assert r.status_code == 200 and j["prices_used"] is False
    assert [x["symbol"] for x in j["rows"]] == ["HDFCBANK.NS", "TCS.NS", "INFY.NS", "AXISBANK.NS"]       # by market cap, high to low
    assert [x["tv_symbol"] for x in j["rows"]] == ["NSE:HDFCBANK", "NSE:TCS", "NSE:INFY", "NSE:AXISBANK"]
    assert "BAJFINANCE.NS" not in {x["symbol"] for x in j["rows"]}      # Financial Services, but not a bank
    assert j["universe_note"]["label"] == "NIFTY 500" and j["universe_note"]["source"] and j["universe_note"]["fetched_on"]


def test_banks_means_banks_not_all_financial_services(client, no_prices):
    _, r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Banks"}])
    assert {x["symbol"] for x in r.json()["rows"]} == {"HDFCBANK.NS", "AXISBANK.NS"}
    _, r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Financial Services"}])
    assert {x["symbol"] for x in r.json()["rows"]} == {"HDFCBANK.NS", "AXISBANK.NS", "BAJFINANCE.NS"}


def test_a_missing_market_cap_is_never_treated_as_a_match(client, no_prices):
    _, r = tv_run(client, [{"metric": "market_cap_cr", "op": "lt", "value": 1_000_000}, {"metric": "sector", "op": "eq", "value": "Capital Goods"}])
    j = r.json()
    assert j["matched"] == 0 and j["rows"] == []                                  # NOCAP has no figure: "under 10 lakh crore" must not include it
    assert any("had no market cap figure" in n for n in j["notes"])               # and the page is told, not left to wonder
    _, r = tv_run(client, [{"metric": "market_cap_cr", "op": "lt", "value": 1000}])
    assert [x["symbol"] for x in r.json()["rows"]] == ["TINYCHEM.NS"]


def test_symbols_with_ampersands_and_hyphens_get_tradingview_names(client, no_prices):
    _, r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Automobile and Auto Components"}])
    assert {x["tv_symbol"] for x in r.json()["rows"]} == {"NSE:M_M", "NSE:BAJAJ_AUTO"}


def test_a_price_rule_still_works_on_an_index_universe(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_history", fake_hist)
    _, r = tv_run(client, [{"metric": "stage", "op": "eq", "value": "Markup"}, {"metric": "sector", "op": "eq", "value": "Information Technology"}])
    j = r.json()
    assert r.status_code == 200 and j["prices_used"] is True and {x["symbol"] for x in j["rows"]} == {"TCS.NS", "INFY.NS"} and j["rows"][0]["rs_score"]


def test_the_page_is_told_when_nse_could_not_be_reached(client, no_prices, monkeypatch):
    client.post("/api/screener/run", json={"spec": {"universe": {"index": "nifty500"}, "conditions": []}})
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "_download", lambda _: (_ for _ in ()).throw(LookupError("down")))
    j = client.post("/api/screener/run", json={"spec": {"universe": {"index": "nifty500"}, "conditions": []}}).json()
    assert j["universe_note"]["stale"] is True and any("saved copy" in n for n in j["notes"])


def test_a_bank_rule_fails_plainly_when_yahoo_cannot_tell_us_who_the_banks_are(client, no_prices, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_banks", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    _, r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Banks"}])
    assert r.status_code == 502 and "bank list" in r.json()["detail"]
    _, ok = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Information Technology"}])    # other sectors do not need that list
    assert ok.status_code == 200


def test_a_market_cap_rule_fails_plainly_when_yahoo_has_no_caps(client, no_prices, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_caps", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    _, r = tv_run(client, [{"metric": "market_cap_cr", "op": "gt", "value": 5000}])
    assert r.status_code == 502 and "market cap" in r.json()["detail"]


# ---- the export file --------------------------------------------------------------------------
def export(client, conds, name="IT and banks", **kw):
    spec = {"universe": {"index": "nifty500"}, "conditions": conds, "sort": {"metric": "market_cap_cr", "dir": "desc"}, "limit": 100, **kw}
    return client.post("/api/screener/tradingview", json={"spec": spec, "name": name})


def test_the_export_is_a_plain_text_file_tradingview_accepts(client, no_prices):
    r = export(client, [{"metric": "sector", "op": "in", "value": ["Information Technology", "Banks"]}, {"metric": "market_cap_cr", "op": "gt", "value": 5000}])
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert r.text == "NSE:HDFCBANK\nNSE:TCS\nNSE:INFY\nNSE:AXISBANK\n"
    assert r.headers["x-symbol-count"] == "4" and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"].startswith('attachment; filename="it-and-banks-') and r.headers["content-disposition"].endswith('.txt"')


def test_the_export_holds_every_match_not_just_the_rows_shown_on_the_page(client, no_prices):
    r = export(client, [], limit=2)
    shown = tv_run(client, [], limit=2)[1].json()
    assert len(shown["rows"]) == 2 and shown["matched"] == 11
    assert len(r.text.splitlines()) == 11


def test_an_empty_result_is_an_explained_error_not_an_empty_file(client, no_prices):
    r = export(client, [{"metric": "market_cap_cr", "op": "gt", "value": 99_999_999}])
    assert r.status_code == 422 and "nothing to export" in r.json()["detail"]


def test_the_export_drops_any_ticker_that_is_not_on_nses_official_list(client, no_prices):
    spec = {"universe": {"symbols": ["TCS.NS", "FAKECO.NS", "NSE:INFY", "SCAM", "AAPL"]}, "conditions": [], "sort": {"metric": "market_cap_cr", "dir": "desc"}, "limit": 100}
    r = client.post("/api/screener/tradingview", json={"spec": spec, "name": "x"})
    assert r.status_code == 200 and r.text == "NSE:TCS\nNSE:INFY\n"          # only the two real NSE stocks, in market-cap order


def test_an_export_of_only_made_up_tickers_is_refused_not_written(client, no_prices):
    spec = {"universe": {"symbols": ["FAKECO.NS", "SCAM.NS"]}, "conditions": []}
    r = client.post("/api/screener/tradingview", json={"spec": spec})
    assert r.status_code == 422 and "official" in r.json()["detail"]


def test_extra_fields_in_the_request_cannot_add_symbols(client, no_prices):
    spec = {"universe": {"index": "nifty500"}, "conditions": [], "symbols": ["NSE:EVIL"], "extra": "NSE:EVIL", "sort": {"metric": "market_cap_cr", "dir": "desc"}, "limit": 100}
    lines = client.post("/api/screener/tradingview", json={"spec": spec, "name": "x"}).text.splitlines()
    assert "NSE:EVIL" not in lines and len(lines) == 11 and all(x.startswith("NSE:") for x in lines)


def test_the_export_refuses_a_universe_that_is_not_an_official_list(client, no_prices):
    r = client.post("/api/screener/tradingview", json={"spec": {"universe": {"size": 100}, "conditions": []}})
    assert r.status_code == 422 and "official" in r.json()["detail"]


def test_the_export_validates_its_rules_like_everything_else(client, no_prices):
    r = export(client, [{"metric": "pe", "op": "gt", "value": 5}])
    assert r.status_code == 422 and "pe" in r.json()["detail"]
    assert client.post("/api/screener/tradingview", json={}).status_code == 422


@pytest.mark.parametrize("name", ["../../etc/passwd", 'a"b\r\nSet-Cookie: x=1', "<script>", "", "日本語", "x" * 60])
def test_the_file_name_can_never_carry_anything_but_letters_digits_and_dashes(client, no_prices, name):
    r = export(client, [], name=name)
    cd = r.headers["content-disposition"]
    assert r.status_code == 200 and "\r" not in cd and "\n" not in cd and "/" not in cd and ".." not in cd
    assert __import__("re").fullmatch(r'attachment; filename="[a-z0-9-]+\.txt"', cd)


def test_a_very_long_name_is_rejected_not_truncated_silently(client, no_prices):
    assert client.post("/api/screener/tradingview", json={"spec": {"conditions": []}, "name": "x" * 61}).status_code == 422


# ---- asking in plain language for a list ----------------------------------------------------------
IT_BANKS = {"title": "IT and banking, over 5,000 crore", "universe": {"index": "nifty500"},
            "conditions": [{"metric": "sector", "op": "in", "value": ["Information Technology", "Banks"]}, {"metric": "market_cap_cr", "op": "gt", "value": 5000}],
            "sort": {"metric": "market_cap_cr", "dir": "desc"}, "limit": 100, "unsupported": []}


def test_the_ai_is_told_about_sectors_indexes_crore_and_not_to_name_stocks(client, configured):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content)["messages"][0]["content"])
        return httpx.Response(200, json=reply(IT_BANKS))

    j = gateway(client, handler).post("/api/screener/ask", json={"question": "Nifty 500 stocks in IT and banking, market cap above Rs 5,000 crore"}).json()
    sysmsg = seen[0]
    assert "Information Technology" in sysmsg and "nifty500" in sysmsg and "CRORE" in sysmsg and "never name individual stocks" in sysmsg.lower().replace("you ", "")
    assert [x["symbol"] for x in j["rows"]] == ["HDFCBANK.NS", "TCS.NS", "INFY.NS", "AXISBANK.NS"] and j["summary"].startswith("Stocks among the NIFTY 500 stocks")


def test_an_ai_that_invents_a_sector_or_an_index_is_corrected_or_stopped(client, configured):
    bad = {**IT_BANKS, "conditions": [{"metric": "sector", "op": "eq", "value": "Cryptocurrency"}]}
    replies, prompts = [bad, IT_BANKS], []

    def handler(req):
        prompts.append(json.loads(req.content)["messages"][1]["content"])
        return httpx.Response(200, json=reply(replies[len(prompts) - 1]))

    j = gateway(client, handler).post("/api/screener/ask", json={"question": "IT and banks"}).json()
    assert len(prompts) == 2 and "Cryptocurrency" in prompts[1] and j["source"] == "ai" and j["rows"]
    j = gateway(client, lambda req: httpx.Response(200, json=reply({**IT_BANKS, "universe": {"index": "nifty9000"}}))).post("/api/screener/ask", json={"question": "IT and banks"}).json()
    assert j["spec"]["universe"] == {"kind": "index", "index": "nifty500"}        # an unknown index becomes the default, never a made-up list


def test_symbols_the_ai_volunteers_are_ignored_entirely(client, configured):
    sneaky = {**IT_BANKS, "symbols": ["NSE:FAKE"], "universe": {"index": "nifty500", "symbols": ["FAKE.NS"]}, "watchlist": ["NSE:SCAM"]}
    j = gateway(client, lambda req: httpx.Response(200, json=reply(sneaky))).post("/api/screener/ask", json={"question": "IT and banks"}).json()
    assert j["spec"]["universe"] == {"kind": "index", "index": "nifty500"}
    assert "FAKE" not in json.dumps(j) and "SCAM" not in json.dumps(j)
    assert [x["symbol"] for x in j["rows"]] == ["HDFCBANK.NS", "TCS.NS", "INFY.NS", "AXISBANK.NS"]
    only_fake = {**IT_BANKS, "universe": {"symbols": ["FAKE.NS"]}}
    k = gateway(client, lambda req: httpx.Response(200, json=reply(only_fake))).post("/api/screener/interpret", json={"question": "IT and banks"}).json()
    assert k["spec"]["universe"] == {"kind": "index", "index": "nifty500"}      # no index chosen: the default official list, never the AI's names


def test_a_request_where_everything_was_left_out_is_refused_not_turned_into_the_whole_list(client, configured, no_prices):
    only_names = {**IT_BANKS, "conditions": [], "unsupported": ["specific company names (Reliance, TCS, Infosys)"]}
    for path in ("/api/screener/interpret", "/api/screener/ask"):
        r = gateway(client, lambda req: httpx.Response(200, json=reply(only_names))).post(path, json={"question": "give me reliance, tcs and infosys"})
        assert r.status_code == 422 and "Reliance" in r.json()["detail"] and "rows" not in r.json()
    whole = {**IT_BANKS, "conditions": [], "unsupported": []}          # "give me the Nifty 500" really is the whole list
    j = gateway(client, lambda req: httpx.Response(200, json=reply(whole))).post("/api/screener/ask", json={"question": "the whole nifty 500"}).json()
    assert j["matched"] == 11
    partly = {**IT_BANKS, "unsupported": ["dividend yield"]}           # some rules survived: run them and say what was left out
    j = gateway(client, lambda req: httpx.Response(200, json=reply(partly))).post("/api/screener/ask", json={"question": "IT and banks with good dividends"}).json()
    assert j["unsupported"] == ["dividend yield"] and j["rows"]


# ================================================================================================
# Saved screens: the question, the response and the matched symbols are stored in the database
# ================================================================================================
from app import db as _db
from app.db import screen_repo


def saved(client):
    return client.get("/api/screener/history").json()["items"]


def test_an_asked_screen_is_saved_with_its_prompt_response_and_every_matched_symbol(client, configured, no_prices):
    q = "Nifty 500 stocks in IT and banking, market cap above Rs 5,000 crore"
    j = gateway(client, lambda req: httpx.Response(200, json=reply(IT_BANKS))).post("/api/screener/ask", json={"question": q}).json()
    assert j["run_id"] and "all_matches" not in j                                 # the page gets an id, never the raw symbol list
    (item,) = saved(client)
    assert item["id"] == j["run_id"] and item["prompt"] == q and item["title"] == IT_BANKS["title"] and item["source"] == "ai"
    assert item["universe_label"] == "NIFTY 500" and item["matched"] == 4 and item["n_symbols"] == 4 and item["prices_used"] is False
    full = client.get(f"/api/screener/history/{j['run_id']}").json()
    assert full["response"]["rows"] == j["rows"] and full["response"]["spec"] == j["spec"] and full["response"]["summary"] == j["summary"]
    assert full["response"]["run_id"] == j["run_id"] and full["prompt"] == q


def test_a_hand_edited_screen_is_saved_too_with_its_own_prompt(client, no_prices):
    spec, r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Healthcare"}])
    j = r.json()
    assert j["run_id"] and saved(client)[0]["source"] == "manual" and saved(client)[0]["prompt"] is None
    again = client.post("/api/screener/run", json={"spec": spec, "prompt": "pharma stocks"}).json()
    assert [x["prompt"] for x in saved(client)][:2] == ["pharma stocks", None]
    assert again["run_id"] != j["run_id"]


def test_a_saved_screen_can_be_turned_off_per_request(client, no_prices):
    j = client.post("/api/screener/run", json={"spec": {"universe": {"index": "nifty500"}, "conditions": []}, "save": False}).json()
    assert j["run_id"] is None and saved(client) == []


def test_the_saved_response_is_stored_as_it_was_shown_so_it_opens_without_any_network(client, monkeypatch, configured, no_prices):
    j = gateway(client, lambda req: httpx.Response(200, json=reply(IT_BANKS))).post("/api/screener/ask", json={"question": "IT and banks"}).json()
    for target in (nse_lists, universe):                                            # nothing may be fetched when opening or re-downloading
        for name in ("_download", "_yahoo_caps", "_yahoo_banks", "_yahoo_history", "_yahoo_top"):
            if hasattr(target, name):
                monkeypatch.setattr(target, name, lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not fetch")))
    full = client.get(f"/api/screener/history/{j['run_id']}")
    f = client.get(f"/api/screener/history/{j['run_id']}/tradingview")
    assert full.status_code == 200 and full.json()["response"]["rows"] == j["rows"]
    assert f.status_code == 200 and f.text == "NSE:HDFCBANK\nNSE:TCS\nNSE:INFY\nNSE:AXISBANK\n" and f.headers["x-symbol-count"] == "4"


def test_a_saved_file_holds_every_match_even_when_the_page_showed_fewer(client, no_prices):
    j = tv_run(client, [], limit=2)[1].json()
    assert len(j["rows"]) == 2 and j["matched"] == 11
    assert saved(client)[0]["n_symbols"] == 11
    assert len(client.get(f"/api/screener/history/{j['run_id']}/tradingview").text.splitlines()) == 11


def test_history_lists_newest_first_and_can_be_limited(client, no_prices):
    ids = [tv_run(client, [{"metric": "market_cap_cr", "op": "gt", "value": n}])[1].json()["run_id"] for n in (1, 2, 3)]
    assert [x["id"] for x in saved(client)] == ids[::-1]
    assert len(client.get("/api/screener/history?limit=2").json()["items"]) == 2
    assert client.get("/api/screener/history?limit=0").status_code == 422 and client.get("/api/screener/history?limit=101").status_code == 422


def test_old_saved_screens_are_pruned_to_the_limit(client, no_prices, monkeypatch):
    monkeypatch.setenv("SCREEN_HISTORY_LIMIT", "3")
    ids = [tv_run(client, [{"metric": "market_cap_cr", "op": "gt", "value": n}])[1].json()["run_id"] for n in range(1, 6)]
    kept = [x["id"] for x in saved(client)]
    assert kept == ids[:1:-1] and len(kept) == 3
    with _db.connection() as conn:                                                  # their payload rows went with them
        n = conn.execute(sa.text("SELECT COUNT(*) FROM screen_run_payloads")).scalar()
    assert n == 3


def test_a_bad_screen_limit_setting_falls_back_to_the_default(monkeypatch):
    from app import config
    monkeypatch.setenv("SCREEN_HISTORY_LIMIT", "lots")
    assert config.screen_history_limit() == 50
    monkeypatch.setenv("SCREEN_HISTORY_LIMIT", "0")
    assert config.screen_history_limit() == 1


def test_delete_removes_the_screen_and_its_data(client, no_prices):
    j = tv_run(client, [])[1].json()
    assert client.delete(f"/api/screener/history/{j['run_id']}").status_code == 204
    assert saved(client) == [] and client.get(f"/api/screener/history/{j['run_id']}").status_code == 404
    assert client.delete(f"/api/screener/history/{j['run_id']}").status_code == 404
    with _db.connection() as conn:
        assert conn.execute(sa.text("SELECT COUNT(*) FROM screen_run_payloads")).scalar() == 0


def test_a_screen_cannot_be_read_or_removed_by_another_owner(client, no_prices):
    j = tv_run(client, [])[1].json()
    with _db.connection() as conn:
        assert screen_repo.get_run(conn, "someone-else", j["run_id"]) is None
        assert screen_repo.list_runs(conn, "someone-else") == []
        assert screen_repo.delete_run(conn, "someone-else", j["run_id"]) is False
        assert screen_repo.get_run(conn, "local", j["run_id"]) is not None


def test_unknown_or_hostile_ids_are_a_plain_404(client, no_prices):
    for rid in ("nope", "../../etc/passwd", "1' OR '1'='1", "x" * 200):
        for suffix in ("", "/tradingview"):
            r = client.get(f"/api/screener/history/{rid}{suffix}")
            assert r.status_code in (404, 405) and "Traceback" not in r.text


def test_a_database_failure_never_loses_the_screen_result(client, no_prices, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr(screen_repo, "save_run", boom)
    r = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Healthcare"}])[1]
    j = r.json()
    assert r.status_code == 200 and j["run_id"] is None and [x["symbol"] for x in j["rows"]] == ["SUNPHARMA.NS"]
    assert any("could not be saved" in n for n in j["notes"])


def test_a_screen_that_found_nothing_is_still_saved_but_has_nothing_to_export(client, no_prices):
    j = tv_run(client, [{"metric": "market_cap_cr", "op": "gt", "value": 99_999_999}])[1].json()
    assert j["matched"] == 0 and saved(client)[0]["n_symbols"] == 0
    r = client.get(f"/api/screener/history/{j['run_id']}/tradingview")
    assert r.status_code == 422 and "no symbols" in r.json()["detail"]


def test_a_failed_screen_is_not_saved(client, no_prices, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_caps", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert tv_run(client, [{"metric": "market_cap_cr", "op": "gt", "value": 1}])[1].status_code == 502
    assert client.post("/api/screener/run", json={"spec": {"conditions": [{"metric": "pe", "op": "gt", "value": 1}]}}).status_code == 422
    assert saved(client) == []


def test_a_saved_screen_with_a_tampered_symbol_list_never_writes_a_bad_line(client, no_prices):
    j = tv_run(client, [])[1].json()
    with _db.connection() as conn:                                                  # simulate a damaged or edited row
        from app.db.schema import screen_run_payloads as pay
        conn.execute(pay.update().where(pay.c.run_id == j["run_id"]).values(tv_symbols=["NSE:TCS", "NSE:A\nNSE:EVIL", "=cmd|calc", 5, None, "NSE:INFY"]))
    assert client.get(f"/api/screener/history/{j['run_id']}/tradingview").text == "NSE:TCS\nNSE:INFY\n"


def test_a_prompt_is_stored_trimmed_and_capped(client, no_prices):
    long = "  " + "x" * 600 + "  "
    assert client.post("/api/screener/run", json={"spec": {"conditions": []}, "prompt": long}).status_code == 422       # too long is refused, not cut silently
    j = client.post("/api/screener/run", json={"spec": {"conditions": []}, "prompt": "   pharma   "}).json()
    assert saved(client)[0]["prompt"] == "pharma" and j["run_id"]
    client.post("/api/screener/run", json={"spec": {"conditions": []}, "prompt": "   "})
    assert saved(client)[0]["prompt"] is None


def test_repeating_a_saved_screen_from_its_stored_rules_gives_a_fresh_run(client, no_prices):
    first = tv_run(client, [{"metric": "sector", "op": "eq", "value": "Healthcare"}])[1].json()
    stored = client.get(f"/api/screener/history/{first['run_id']}").json()["response"]["spec"]
    again = client.post("/api/screener/run", json={"spec": stored}).json()
    assert again["run_id"] != first["run_id"] and again["rows"] == first["rows"] and len(saved(client)) == 2


def test_a_screen_run_from_the_interpreted_rules_keeps_its_ai_title_and_source(client, no_prices):
    spec = {"universe": {"index": "nifty500"}, "conditions": [{"metric": "sector", "op": "eq", "value": "Healthcare"}]}
    j = client.post("/api/screener/run", json={"spec": spec, "prompt": "pharma stocks", "title": "Healthcare stocks", "source": "ai"}).json()
    assert j["title"] == "Healthcare stocks" and j["source"] == "ai"
    (item,) = saved(client)
    assert item["title"] == "Healthcare stocks" and item["source"] == "ai" and item["prompt"] == "pharma stocks"
    assert client.get(f"/api/screener/history/{j['run_id']}").json()["response"]["title"] == "Healthcare stocks"
    k = client.post("/api/screener/run", json={"spec": spec}).json()                  # nothing passed: a plain hand-built screen
    assert k["title"] == "Your screen" and k["source"] == "manual"


@pytest.mark.parametrize("title,expected", [
    ("  Healthcare \n\t stocks  ", "Healthcare stocks"), ("Buy now: sure profit", "Your screen"), ("", "Your screen"), ("\x00\x07", "Your screen"),
    ("x" * 120, "x" * 80), ("<script>alert(1)</script>", "<script>alert(1)</script>"),
])
def test_a_title_sent_back_by_the_page_is_cleaned(client, no_prices, title, expected):
    j = client.post("/api/screener/run", json={"spec": {"conditions": []}, "title": title}).json()
    assert j["title"] == expected                       # shown as plain text by the page; never run as markup


def test_an_unknown_source_label_is_refused(client, no_prices):
    assert client.post("/api/screener/run", json={"spec": {"conditions": []}, "source": "admin"}).status_code == 422
