import importlib.util
import io
import json

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import main
from app.data import loaders

SECRET = "sk-test-SECRET-KEY-123"


def stub_engine(df):
    last = df.iloc[-1]
    return {
        "series": [{"date": d.strftime("%Y-%m-%d"), "close": float(c)} for d, c in zip(df["date"], df["close"])],
        "swings": [], "flags": [], "levels": {"support": [], "resistance": [], "ceiling": None}, "timeline": [],
        "current": {"date": last["date"].strftime("%Y-%m-%d"), "close": float(last["close"]), "dd20": np.float64("nan"),
                    "vol_ratio": 0.67, "state": "NEUTRAL", "stance": "WAIT", "headline": "Nothing to do"},
        "plan": {"entries": [], "exits": [], "stop_rule": "none", "time_stop_days": 10},
        "backtest": {"trades": []},
        "risk": {"score": 40, "label": "Elevated", "components": []},
    }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    monkeypatch.setattr(main, "run_engine", stub_engine)
    with TestClient(main.app) as c:
        yield c


def csv_bytes(n=40, extra=""):
    days = pd.bdate_range("2026-01-01", periods=n)
    lines = ["date,close,volume" + (",delivery_pct" if extra else "")]
    for i, d in enumerate(days):
        lines.append(f"{d.strftime('%Y-%m-%d')},{100 + i},{1000 + i}" + (f",{40 + i % 5}" if extra else ""))
    return "\n".join(lines).encode()


def post_csv(client, data, **form):
    return client.post("/api/analyze", files={"file": ("kross.csv", io.BytesIO(data), "text/csv")}, data=form)


def hist(n=80):
    idx = pd.DatetimeIndex(pd.bdate_range("2026-06-01", periods=n), tz="Asia/Kolkata", name="Date")
    return pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": np.linspace(10, 20, n), "Volume": 1000}, index=idx)


def test_health_and_resolve(client):
    r = client.get("/api/health")
    assert r.json() == {"ica_configured": False, "model": "claude-sonnet-5-5"}
    assert client.get("/api/resolve", params={"q": "NSE:KROSS"}).json() == {"input": "NSE:KROSS", "yahoo_symbol": "KROSS.NS"}
    r = client.get("/api/resolve", params={"q": "FOO:BAR"})
    assert r.status_code == 400 and "detail" in r.json()


def test_cors_headers(client):
    r = client.options("/api/health", headers={"Origin": "http://localhost:5310", "Access-Control-Request-Method": "GET"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5310"


def test_analyze_csv(client):
    r = post_csv(client, csv_bytes(40, extra="d"))
    assert r.status_code == 200, r.text
    j = r.json()
    m = j["meta"]
    assert m["source"] == "csv" and m["symbol"] == "kross" and m["n_days"] == 40
    assert m["has_volume"] and m["has_delivery"] and not m["has_deals"] and not m["has_ohlc"]
    assert any("bulk" in w for w in m["warnings"]) and any("candles" in w for w in m["warnings"])
    assert any("only 40 rows" in w.lower() for w in m["warnings"])
    assert j["current"]["dd20"] is None  # NaN scrubbed
    assert j["narrative"]["model"] is None and j["narrative"]["verified"] is True


def test_analyze_narrate_false(client):
    j = post_csv(client, csv_bytes(), narrate="false").json()
    assert j["narrative"] is None


def test_analyze_csv_date_range(client):
    j = post_csv(client, csv_bytes(60), start="2026-02-01", end="2026-02-28").json()
    assert j["meta"]["start"] >= "2026-02-01" and j["meta"]["end"] <= "2026-02-28"


def test_analyze_bad_input(client):
    assert client.post("/api/analyze", data={}).status_code == 400
    r = post_csv(client, csv_bytes(), symbol="AAPL")
    assert r.status_code == 400
    assert client.post("/api/analyze", data={"symbol": "AAPL", "start": "2026-05-01", "end": "2026-01-01"}).status_code == 400
    assert client.post("/api/analyze", data={"symbol": "FOO:BAR"}).status_code == 400
    r = post_csv(client, b"date,close\n2026-01-01,5\n")
    assert r.status_code == 400 and "usable rows" in r.json()["detail"]
    r = post_csv(client, b"a,b\n1,2\n")
    assert r.status_code == 400 and "missing the required" in r.json()["detail"]


def test_csv_range_too_narrow_is_404(client):
    r = post_csv(client, csv_bytes(40), start="2030-01-01", end="2030-02-01")
    assert r.status_code == 404


def test_upload_too_large(client):
    r = post_csv(client, b"date,close\n" + b"2026-01-01,1\n" * 500_000)
    assert r.status_code == 400 and "5 MB" in r.json()["detail"]


def test_yahoo_ok(client, monkeypatch):
    monkeypatch.setattr(loaders, "_download", lambda s, a, b: hist())
    r = client.post("/api/analyze", data={"symbol": "NSE:KROSS", "start": "2026-01-01", "end": "2026-12-21"})
    assert r.status_code == 200, r.text
    m = r.json()["meta"]
    assert m["symbol"] == "KROSS.NS" and m["source"] == "yahoo" and m["has_ohlc"] and m["has_volume"]
    assert not m["has_delivery"] and not m["has_deals"]
    assert any("delivery" in w for w in m["warnings"])


def test_yahoo_errors(client, monkeypatch):
    monkeypatch.setattr(loaders, "_download", lambda s, a, b: pd.DataFrame())
    assert client.post("/api/analyze", data={"symbol": "ZZZZ"}).status_code == 404

    def down(s, a, b):
        raise loaders.DataSourceError("Could not reach Yahoo Finance (ConnectError). Try again in a moment.")

    monkeypatch.setattr(loaders, "_download", down)
    assert client.post("/api/analyze", data={"symbol": "AAPL"}).status_code == 502


def test_yahoo_too_few_rows(client, monkeypatch):
    monkeypatch.setattr(loaders, "_download", lambda s, a, b: hist(5))
    assert client.post("/api/analyze", data={"symbol": "AAPL"}).status_code == 404


def test_engine_value_error_is_400_and_crash_is_500(client, monkeypatch):
    def bad(df):
        raise ValueError("series too short")

    monkeypatch.setattr(main, "run_engine", bad)
    assert post_csv(client, csv_bytes()).status_code == 400

    def crash(df):
        raise RuntimeError(f"internal {SECRET}")

    monkeypatch.setattr(main, "run_engine", crash)
    r = post_csv(client, csv_bytes())
    assert r.status_code == 500 and SECRET not in r.text


def test_ica_401_does_not_fail_analysis_and_key_never_leaks(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setattr(main, "run_engine", stub_engine)
    monkeypatch.setattr(
        main.ica, "make_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": SECRET}}))),
    )
    with TestClient(main.app) as c:
        assert c.get("/api/health").json()["ica_configured"] is True
        r = post_csv(c, csv_bytes())
        assert r.status_code == 200
        j = r.json()
        assert j["narrative"]["model"] is None
        assert any("AI read unavailable" in w for w in j["meta"]["warnings"])
        assert SECRET not in r.text and SECRET not in c.get("/api/health").text


def test_ica_good_reply_flows_through(monkeypatch):
    monkeypatch.setenv("IBM_ICA_API_KEY", SECRET)
    monkeypatch.setenv("IBM_ICA_ENDPOINT", "https://ica.example")
    monkeypatch.setattr(main, "run_engine", stub_engine)
    good = {"summary": "Nothing to do now.", "bullets": ["Stance is WAIT."], "caveats": ["Thin samples limit confidence."]}
    monkeypatch.setattr(
        main.ica, "make_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(good)}}]}))),
    )
    with TestClient(main.app) as c:
        j = post_csv(c, csv_bytes()).json()
    assert j["narrative"]["model"] == "claude-sonnet-5-5" and j["narrative"]["verified"] is True
    assert SECRET not in json.dumps(j)


@pytest.mark.skipif(importlib.util.find_spec("app.analysis.engine") is None, reason="engine not built yet")
def test_integration_real_engine_contract_keys(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    rng = np.random.default_rng(1)
    days = pd.bdate_range("2025-06-01", periods=260)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, len(days))))
    vol = rng.integers(50_000, 150_000, len(days))
    lines = ["date,close,open,high,low,volume"]
    for d, c, v in zip(days, close, vol):
        lines.append(f"{d.strftime('%d-%m-%Y')},{c:.2f},{c:.2f},{c * 1.01:.2f},{c * 0.99:.2f},{v}")
    with TestClient(main.app) as c:
        r = post_csv(c, "\n".join(lines).encode())
    assert r.status_code == 200, r.text
    j = r.json()
    for key in ("meta", "series", "swings", "flags", "levels", "timeline", "current", "plan", "backtest", "risk", "narrative"):
        assert key in j, key
    assert j["meta"]["has_ohlc"] is True
    json.dumps(j)  # strictly serialisable
