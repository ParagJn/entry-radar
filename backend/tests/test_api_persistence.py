"""History, watchlist and practice-journal endpoints, and /api/analyze saving."""
import io
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main
from app.db import repo
from test_api_analyze import csv_bytes, stub_engine


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    monkeypatch.setattr(main, "run_engine", stub_engine)
    with TestClient(main.app) as c:
        yield c


def analyze(client, **form):
    return client.post("/api/analyze", files={"file": ("kross.csv", io.BytesIO(csv_bytes(40)), "text/csv")}, data=form)


def trade_body(**over):
    body = {"symbol": "NSE:KROSS", "entry_date": "2026-06-01", "entry_price": 100, "stop_price": 90, "target_price": 120,
            "quantity": 10, "rule_id": "E1", "setup": {"rule": "buy near support"}}
    body.update(over)
    return body


# --- analyze + history --------------------------------------------------------------------------
def test_analyze_saves_and_history_returns_identical_result(client):
    r = analyze(client)
    assert r.status_code == 200
    j = r.json()
    aid = j["analysis_id"]
    assert aid
    stored = client.get(f"/api/analyses/{aid}")
    assert stored.status_code == 200
    assert stored.json() == j  # exactly what analyze returned, analysis_id included
    items = client.get("/api/analyses").json()["items"]
    assert len(items) == 1
    it = items[0]
    assert it["id"] == aid and it["symbol"] == "kross" and it["source"] == "csv" and it["stance"] == "WAIT"
    assert it["risk_score"] == 40 and it["risk_label"] == "Elevated" and it["n_days"] == 40
    assert it["narrated"] is False and it["has_delivery"] is False
    assert set(it) == {"id", "symbol", "source", "range_start", "range_end", "n_days", "last_close", "stance", "state",
                       "risk_score", "risk_label", "has_delivery", "has_deals", "narrated", "created_at"}


def test_analyze_save_false_does_not_store(client):
    j = analyze(client, save="false").json()
    assert j["analysis_id"] is None
    assert client.get("/api/analyses").json() == {"items": []}
    assert not any("could not be saved" in w for w in j["meta"]["warnings"])


def test_history_filter_limit_and_validation(client):
    for _ in range(3):
        analyze(client)
    assert len(client.get("/api/analyses", params={"limit": 2}).json()["items"]) == 2
    assert len(client.get("/api/analyses", params={"symbol": "kross"}).json()["items"]) == 3
    assert client.get("/api/analyses", params={"symbol": "OTHER"}).json()["items"] == []
    for bad in (0, 101):
        r = client.get("/api/analyses", params={"limit": bad})
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_history_get_and_delete_404(client):
    assert client.get("/api/analyses/nope").status_code == 404
    assert client.delete("/api/analyses/nope").status_code == 404
    aid = analyze(client).json()["analysis_id"]
    assert client.delete(f"/api/analyses/{aid}").status_code == 204
    assert client.get(f"/api/analyses/{aid}").status_code == 404


def test_history_limit_setting_prunes(client, monkeypatch):
    monkeypatch.setenv("HISTORY_LIMIT", "2")
    for _ in range(4):
        analyze(client)
    assert len(client.get("/api/analyses").json()["items"]) == 2


def test_analyze_survives_broken_database(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("database is on fire")

    monkeypatch.setattr(repo, "save_analysis", boom)
    r = analyze(client)
    assert r.status_code == 200
    j = r.json()
    assert j["analysis_id"] is None
    assert any("could not be saved" in w for w in j["meta"]["warnings"])
    assert "on fire" not in r.text
    assert j["current"]["stance"] == "WAIT"


def test_analyze_survives_unreachable_database(client, monkeypatch):
    from app import db

    monkeypatch.setenv("DATABASE_URL", "postgres://nobody:nope@127.0.0.1:1/none")
    db.reset_engine()
    r = analyze(client)
    assert r.status_code == 200 and r.json()["analysis_id"] is None


def test_app_starts_when_migration_fails(monkeypatch):
    from app import db

    def bad():
        raise RuntimeError("cannot migrate")

    monkeypatch.setattr(db, "init_db", bad)
    monkeypatch.setattr(main, "run_engine", stub_engine)
    with TestClient(main.app) as c:
        assert c.get("/api/health").status_code == 200


def test_auto_migrate_off_leaves_database_empty(monkeypatch, tmp_path):
    from app import db

    monkeypatch.setenv("DB_AUTO_MIGRATE", "false")
    with TestClient(main.app) as c:
        assert c.get("/api/health").status_code == 200
    assert db.current_revision() is None


# --- watchlist ----------------------------------------------------------------------------------------
def test_watchlist_crud_and_idempotent_add(client):
    r = client.post("/api/watchlist", json={"symbol": "nse:kross", "note": " keep an eye "})
    assert r.status_code == 201
    item = r.json()
    assert item["symbol"] == "KROSS.NS" and item["note"] == "keep an eye" and item["latest"] is None
    again = client.post("/api/watchlist", json={"symbol": "KROSS.NS"})
    assert again.status_code == 200 and again.json()["id"] == item["id"]
    assert len(client.get("/api/watchlist").json()) == 1
    p = client.patch(f"/api/watchlist/{item['id']}", json={"note": "new note"})
    assert p.status_code == 200 and p.json()["note"] == "new note"
    assert client.patch(f"/api/watchlist/{item['id']}", json={"note": ""}).json()["note"] is None
    assert client.delete(f"/api/watchlist/{item['id']}").status_code == 204
    assert client.delete(f"/api/watchlist/{item['id']}").status_code == 404
    assert client.patch("/api/watchlist/nope", json={"note": "x"}).status_code == 404
    assert client.get("/api/watchlist").json() == []


def test_watchlist_bad_symbol_and_latest_snapshot(client):
    r = client.post("/api/watchlist", json={"symbol": "FOO:BAR"})
    assert r.status_code == 422 and "ticker" in r.json()["detail"]
    assert client.post("/api/watchlist", json={}).status_code == 422
    assert client.post("/api/watchlist", json={"symbol": "kross"}).status_code == 201
    analyze(client)  # saved under the symbol "kross" (CSV label), which resolves to KROSS
    # watchlist symbols are Yahoo style, so a CSV analysis labelled "kross" is not matched unless the label equals it
    assert client.get("/api/watchlist").json()[0]["latest"] is None


def test_watchlist_latest_matches_saved_analysis(client, monkeypatch):
    def with_symbol(df):
        out = stub_engine(df)
        return out

    from app.data import loaders
    import numpy as np
    import pandas as pd

    idx = pd.DatetimeIndex(pd.bdate_range("2026-06-01", periods=80), tz="Asia/Kolkata", name="Date")
    hist = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": np.linspace(10, 20, 80), "Volume": 1000}, index=idx)
    monkeypatch.setattr(loaders, "_download", lambda s, a, b: hist)
    client.post("/api/watchlist", json={"symbol": "NSE:KROSS"})
    j = client.post("/api/analyze", data={"symbol": "NSE:KROSS", "start": "2026-01-01", "end": "2026-12-21"}).json()
    (w,) = client.get("/api/watchlist").json()
    latest = w["latest"]
    assert latest["analysis_id"] == j["analysis_id"] and latest["stance"] == "WAIT"
    assert set(latest) == {"analysis_id", "as_of", "last_close", "stance", "state", "risk_score", "risk_label", "analyzed_at"}
    assert latest["as_of"] == j["meta"]["end"]


# --- practice journal -----------------------------------------------------------------------------------
def test_trade_create_list_summary(client):
    r = client.post("/api/trades", json=trade_body())
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["symbol"] == "KROSS.NS" and t["status"] == "open" and t["analysis_id"] is None
    assert t["setup"] == {"rule": "buy near support"} and t["ret_pct"] is None and t["pnl"] is None
    assert t["last_close"] is None and t["held_days"] > 0
    assert set(t) == {"id", "symbol", "analysis_id", "rule_id", "setup", "entry_date", "entry_price", "stop_price",
                      "target_price", "quantity", "status", "exit_date", "exit_price", "exit_reason", "notes",
                      "created_at", "updated_at", "ret_pct", "pnl", "last_close", "last_close_as_of", "held_days"}
    assert client.get("/api/trades").json()[0]["id"] == t["id"]
    assert client.get("/api/trades", params={"status": "closed"}).json() == []
    assert client.get("/api/trades", params={"status": "weird"}).status_code == 422
    s = client.get("/api/trades/summary").json()
    assert s == {"open_n": 1, "closed_n": 0, "wins": 0, "win_rate": None, "median_ret": None, "avg_ret": None, "worst": None}


@pytest.mark.parametrize("over,needle", [
    ({"entry_price": 0}, "entry price must be more than 0"),
    ({"entry_price": -5}, "entry price must be more than 0"),
    ({"stop_price": 0}, "stop price must be more than 0"),
    ({"target_price": -1}, "target price must be more than 0"),
    ({"quantity": 0}, "quantity must be more than 0"),
    ({"stop_price": 100}, "stop price must be lower"),
    ({"stop_price": 150}, "stop price must be lower"),
    ({"target_price": 100}, "target price must be higher"),
    ({"target_price": 80}, "target price must be higher"),
    ({"entry_date": (date.today() + timedelta(days=5)).isoformat()}, "cannot be in the future"),
    ({"entry_date": "yesterday"}, "should be a date"),
    ({"entry_price": "abc"}, "should be a number"),
    ({"symbol": "FOO:BAR"}, "not a ticker"),
])
def test_trade_validation_messages(client, over, needle):
    r = client.post("/api/trades", json=trade_body(**over))
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert isinstance(detail, str) and needle in detail


def test_trade_missing_field_message(client):
    body = trade_body()
    del body["entry_price"]
    r = client.post("/api/trades", json=body)
    assert r.status_code == 422 and "entry price" in r.json()["detail"]


def test_trade_optional_levels_can_be_omitted(client):
    r = client.post("/api/trades", json={"symbol": "AAPL", "entry_date": "2026-06-01", "entry_price": 10})
    assert r.status_code == 201 and r.json()["stop_price"] is None and r.json()["rule_id"] is None


def test_trade_keeps_own_analysis_and_drops_unknown(client):
    aid = analyze(client).json()["analysis_id"]
    assert client.post("/api/trades", json=trade_body(analysis_id=aid)).json()["analysis_id"] == aid
    assert client.post("/api/trades", json=trade_body(analysis_id="not-real")).json()["analysis_id"] is None


def test_trade_close_flow_and_summary(client):
    t = client.post("/api/trades", json=trade_body()).json()
    tid = t["id"]
    assert client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-05-01", "exit_price": 110,
                                                         "exit_reason": "target"}).status_code == 422
    r = client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-06-11", "exit_price": 0, "exit_reason": "target"})
    assert r.status_code == 422 and "exit price" in r.json()["detail"]
    r = client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-06-11", "exit_price": 110, "exit_reason": "luck"})
    assert r.status_code == 422
    r = client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-06-11", "exit_price": 110,
                                                      "exit_reason": "target", "notes": "nice"})
    assert r.status_code == 200
    c = r.json()
    assert c["status"] == "closed" and c["ret_pct"] == 10.0 and c["pnl"] == 100.0 and c["held_days"] == 10
    assert c["exit_reason"] == "target" and c["notes"] == "nice"
    again = client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-06-12", "exit_price": 111, "exit_reason": "manual"})
    assert again.status_code == 409 and "already closed" in again.json()["detail"]
    assert client.post("/api/trades/nope/close", json={"exit_date": "2026-06-12", "exit_price": 1,
                                                       "exit_reason": "manual"}).status_code == 404
    assert client.get("/api/trades", params={"status": "open"}).json() == []
    s = client.get("/api/trades/summary").json()
    assert s == {"open_n": 0, "closed_n": 1, "wins": 1, "win_rate": 1.0, "median_ret": 10.0, "avg_ret": 10.0, "worst": 10.0}


def test_trade_open_return_uses_last_saved_close(client, monkeypatch):
    import numpy as np
    import pandas as pd
    from app.data import loaders

    idx = pd.DatetimeIndex(pd.bdate_range("2026-06-01", periods=80), tz="Asia/Kolkata", name="Date")
    hist = pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": np.linspace(10, 20, 80), "Volume": 1000}, index=idx)
    monkeypatch.setattr(loaders, "_download", lambda s, a, b: hist)
    j = client.post("/api/analyze", data={"symbol": "NSE:KROSS", "start": "2026-01-01", "end": "2026-12-21"}).json()
    last = j["current"]["close"]
    t = client.post("/api/trades", json=trade_body(entry_price=10, stop_price=9, target_price=30, quantity=2,
                                                   analysis_id=j["analysis_id"])).json()
    assert t["last_close"] == last and t["last_close_as_of"] == j["meta"]["end"]
    assert t["ret_pct"] == round((last / 10 - 1) * 100, 2) and t["pnl"] == round((last - 10) * 2, 2)


def test_trade_patch_rules(client):
    tid = client.post("/api/trades", json=trade_body()).json()["id"]
    r = client.patch(f"/api/trades/{tid}", json={"stop_price": 95, "notes": "moved up"})
    assert r.status_code == 200 and r.json()["stop_price"] == 95 and r.json()["notes"] == "moved up"
    assert r.json()["target_price"] == 120
    assert client.patch(f"/api/trades/{tid}", json={"stop_price": 105}).status_code == 422
    assert client.patch(f"/api/trades/{tid}", json={"target_price": 99}).status_code == 422
    assert client.patch(f"/api/trades/{tid}", json={"target_price": None}).json()["target_price"] is None
    assert client.patch(f"/api/trades/{tid}", json={}).status_code == 200
    client.post(f"/api/trades/{tid}/close", json={"exit_date": "2026-06-11", "exit_price": 110, "exit_reason": "manual"})
    assert client.patch(f"/api/trades/{tid}", json={"notes": "late"}).status_code == 409
    assert client.patch("/api/trades/nope", json={"notes": "x"}).status_code == 404


def test_trade_delete(client):
    tid = client.post("/api/trades", json=trade_body()).json()["id"]
    assert client.delete(f"/api/trades/{tid}").status_code == 204
    assert client.delete(f"/api/trades/{tid}").status_code == 404
    assert client.get("/api/trades").json() == []


def test_deleting_analysis_keeps_trade_with_snapshot(client):
    aid = analyze(client).json()["analysis_id"]
    tid = client.post("/api/trades", json=trade_body(analysis_id=aid)).json()["id"]
    assert client.delete(f"/api/analyses/{aid}").status_code == 204
    (t,) = client.get("/api/trades").json()
    assert t["id"] == tid and t["analysis_id"] is None and t["setup"] == {"rule": "buy near support"}


def test_pruning_via_api_keeps_open_trade_analysis(client, monkeypatch):
    monkeypatch.setenv("HISTORY_LIMIT", "2")
    first = analyze(client).json()["analysis_id"]
    client.post("/api/trades", json=trade_body(analysis_id=first))
    for _ in range(4):
        analyze(client)
    ids = {i["id"] for i in client.get("/api/analyses", params={"limit": 100}).json()["items"]}
    assert first in ids and len(ids) == 3
    assert client.get(f"/api/analyses/{first}").status_code == 200


def test_errors_are_plain_detail_strings(client):
    for r in (client.get("/api/analyses/x"), client.post("/api/trades", json={}), client.patch("/api/trades/x", json={})):
        assert set(r.json()) == {"detail"} and isinstance(r.json()["detail"], str)


def test_watchlist_refresh_all_uses_latest_close_and_survives_one_failure(client, monkeypatch):
    from datetime import date
    from app.portfolio import prices

    for s in ("AAA.NS", "BBB.NS"):
        client.post("/api/watchlist", json={"symbol": s})

    def fake(sym):
        if sym == "BBB.NS":
            raise RuntimeError("yahoo down")
        return 12345, date(2026, 12, 22), None

    monkeypatch.setattr(prices, "fetch_last_two_closes", fake)
    r = client.post("/api/watchlist/refresh")
    assert r.status_code == 200
    body = r.json()
    by = {x["symbol"]: x for x in body["results"]}
    assert by["AAA.NS"]["ok"] and not by["BBB.NS"]["ok"]
    items = {i["symbol"]: i for i in body["items"]}
    assert items["AAA.NS"]["quote"]["price"] == 123.45 and items["AAA.NS"]["quote"]["as_of"] == "2026-12-22"
    assert items["BBB.NS"]["quote"] is None
    assert {i["symbol"]: i["quote"] for i in client.get("/api/watchlist").json()}["AAA.NS"]["price"] == 123.45


def test_watchlist_refresh_all_empty_list(client):
    r = client.post("/api/watchlist/refresh")
    assert r.status_code == 200 and r.json() == {"results": [], "items": []}


def _bars(day, last_start="15:15", gap=False):
    import pandas as pd

    idx = pd.date_range(f"{day} 09:15", f"{day} {last_start}", freq="15min", tz="Asia/Kolkata", name="Datetime")
    close = [100.0 + i for i in range(len(idx))]
    return pd.DataFrame({"Open": [c - 0.5 for c in close], "High": close, "Low": close, "Close": close, "Volume": 1}, index=idx)


def test_build_hourly_full_session_and_partial_session():
    from app.portfolio import intraday

    full = intraday.build_hourly(_bars("2026-12-22"))
    assert [p["label"] for p in full["points"]] == ["10 am", "11 am", "12 pm", "1 pm", "2 pm", "Close"]
    # the 10:00 mark is the close of the 09:45 bar (index 2); the close is the 15:15 bar (index 24)
    assert [p["price"] for p in full["points"]] == [102.0, 106.0, 110.0, 114.0, 118.0, 124.0]
    assert full["open"] == 99.5 and full["complete"] and str(full["session"]) == "2026-12-22"
    part = intraday.build_hourly(_bars("2026-12-22", last_start="12:30"))  # last bar ends 12:45
    assert [p["price"] is None for p in part["points"]] == [False, False, False, True, True, True] and not part["complete"]
    # only the latest session is used
    two = _bars("2026-12-19"); import pandas as pd
    assert intraday.build_hourly(pd.concat([two, _bars("2026-12-22")]))["points"][0]["price"] == 102.0


def test_watchlist_intraday_endpoint_survives_one_failure(client, monkeypatch):
    from app.portfolio import intraday

    for s in ("AAA.NS", "BBB.NS"):
        client.post("/api/watchlist", json={"symbol": s})

    def fake(sym):
        if sym == "BBB.NS":
            raise RuntimeError("down")
        return _bars("2026-12-22")

    monkeypatch.setattr(intraday, "fetch_bars", fake)
    res = {r["symbol"]: r for r in client.get("/api/watchlist/intraday").json()["results"]}
    assert res["AAA.NS"]["ok"] and res["AAA.NS"]["data"]["points"][5]["price"] == 124.0
    assert not res["BBB.NS"]["ok"] and res["BBB.NS"]["data"] is None
