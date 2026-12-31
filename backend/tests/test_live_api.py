"""Live mode API: ledger validation, owner isolation, prices, tax, summary, CSV. No network."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import deps, main
from app.db import live_repo, repo
from app.portfolio import prices
from app.portfolio.money import today_ist
from test_api_analyze import stub_engine


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    monkeypatch.setattr(main, "run_engine", stub_engine)

    def boom(*a, **k):
        raise AssertionError("tests must not reach Yahoo")

    monkeypatch.setattr(prices, "fetch_latest_close", boom)
    monkeypatch.setattr(prices, "fetch_last_two_closes", boom)
    with TestClient(main.app) as c:
        yield c
    main.app.dependency_overrides.clear()


def txn(side="buy", d="2026-01-05", qty=100, price=500, symbol="INFY.NS", **extra):
    return {"symbol": symbol, "side": side, "txn_date": d, "quantity": qty, "price": price, **extra}


def post(client, **kw):
    r = client.post("/api/live/txns", json=txn(**kw))
    return r


def ok(client, **kw):
    r = post(client, **kw)
    assert r.status_code == 201, r.text
    return r.json()


# --- scope + validation ---------------------------------------------------------------------------
def test_only_indian_symbols_and_plain_errors(client):
    r = post(client, symbol="AAPL")
    assert r.status_code == 422
    assert r.json()["detail"] == "Live mode supports NSE (.NS) and BSE (.BO) shares for now, because the tax rules built in are Indian."
    assert ok(client, symbol="NSE:INFY")["symbol"] == "INFY.NS"
    assert ok(client, symbol="BOM:500325")["symbol"] == "500325.BO"
    assert post(client, qty=1.5).status_code == 422
    assert "whole number" in post(client, qty=1.5).json()["detail"]
    assert "2 decimal" in post(client, price=252.455).json()["detail"]
    assert "more than 0" in post(client, price=0).json()["detail"]
    assert post(client, fees=-1).status_code == 422
    assert post(client, side="hold").status_code == 422
    future = (date.today() + timedelta(days=5)).isoformat()
    assert "future" in post(client, d=future).json()["detail"]


def test_plan_validation_and_sell_plan_ignored(client):
    assert "stop price must be lower" in post(client, stop_price=500).json()["detail"]
    assert "target price must be higher" in post(client, target_price=400).json()["detail"]
    t = ok(client, stop_price=450, target_price=600, rule_id="E1", setup={"a": 1})
    assert (t["stop_price"], t["target_price"], t["rule_id"], t["setup"]) == (450.0, 600.0, "E1", {"a": 1})
    s = ok(client, side="sell", d="2026-02-01", qty=10, price=520, stop_price=1, target_price=9, rule_id="E1", setup={"x": 1})
    assert (s["stop_price"], s["target_price"], s["rule_id"], s["setup"]) == (None, None, None, None)


def test_analysis_id_kept_only_if_owned(client):
    assert ok(client, analysis_id="does-not-exist")["analysis_id"] is None


def test_txn_shape_and_amount(client):
    t = ok(client, qty=10, price=252.45, fees=12.5, stt=1.25)
    assert t["amount"] == 2524.5 and t["fees"] == 12.5 and t["stt"] == 1.25 and t["price"] == 252.45
    assert set(t) == {"id", "symbol", "side", "txn_date", "quantity", "price", "fees", "stt", "amount", "rule_id",
                      "analysis_id", "stop_price", "target_price", "setup", "notes", "created_at", "updated_at"}


# --- case 14: ledger -----------------------------------------------------------------------------
def test_case14_ledger_errors(client):
    ok(client, d="2026-02-01", qty=40)
    r = post(client, side="sell", d="2026-03-02", qty=100, price=550)
    assert r.status_code == 422
    assert r.json()["detail"] == "You only held 40 shares of INFY.NS on 2026-03-02, so you cannot sell 100."
    assert client.get("/api/live/txns").json().__len__() == 1  # nothing was saved

    sell = ok(client, side="sell", d="2026-03-02", qty=30, price=550)
    buy_id = client.get("/api/live/txns?symbol=INFY.NS").json()[-1]["id"]
    d = client.delete(f"/api/live/txns/{buy_id}")
    assert d.status_code == 409
    assert d.json()["detail"] == "A later sale uses these shares, so this purchase cannot be deleted. Delete or change that sale first."

    # raising the sale above holdings
    r = client.patch(f"/api/live/txns/{sell['id']}", json={"quantity": 41})
    assert r.status_code == 422 and "You only held 40 shares" in r.json()["detail"]
    assert client.patch(f"/api/live/txns/{sell['id']}", json={"quantity": 40}).status_code == 200

    # moving the buy after the sale breaks it; deleting the sale first frees the buy
    r = client.patch(f"/api/live/txns/{buy_id}", json={"txn_date": "2026-03-05"})
    assert r.status_code == 422
    assert client.delete(f"/api/live/txns/{sell['id']}").status_code == 204
    assert client.delete(f"/api/live/txns/{buy_id}").status_code == 204
    assert client.delete(f"/api/live/txns/{buy_id}").status_code == 404


def test_back_dated_buy_makes_an_earlier_sale_valid(client):
    ok(client, d="2026-02-01", qty=10)
    # a sale of 15 on 2026-03-01 is impossible today ...
    assert post(client, side="sell", d="2026-03-01", qty=15, price=520).status_code == 422
    # ... but valid once a buy dated before it exists
    ok(client, d="2026-02-10", qty=10, price=510)
    assert post(client, side="sell", d="2026-03-01", qty=15, price=520).status_code == 201
    # a later buy cannot rescue an earlier sale
    assert post(client, side="sell", d="2026-02-05", qty=11, price=520).status_code == 422


def test_patch_buy_plan_null_clears_and_checks_levels(client):
    t = ok(client, stop_price=450, target_price=600)
    r = client.patch(f"/api/live/txns/{t['id']}", json={"stop_price": None})
    assert r.json()["stop_price"] is None and r.json()["target_price"] == 600.0
    assert client.patch(f"/api/live/txns/{t['id']}", json={"target_price": 400}).status_code == 422
    assert client.patch(f"/api/live/txns/{t['id']}", json={"price": 700}).status_code == 422  # target 600 < new price
    assert client.patch(f"/api/live/txns/{t['id']}", json={"notes": " hi "}).json()["notes"] == "hi"
    assert client.patch("/api/live/txns/nope", json={"notes": "x"}).status_code == 404


def test_patch_sell_ignores_plan_fields(client):
    ok(client)
    s = ok(client, side="sell", d="2026-02-01", qty=10, price=520)
    r = client.patch(f"/api/live/txns/{s['id']}", json={"stop_price": 100})
    assert r.status_code == 200 and r.json()["stop_price"] is None


# --- owner isolation -------------------------------------------------------------------------------
def test_owner_isolation(client):
    t = ok(client)
    ok(client, side="sell", d="2026-02-01", qty=10, price=520)
    client.put("/api/live/tax-settings", json={"stcg_rate_bp": 1500})
    client.put("/api/live/carry-forward/2026", json={"stcl": 100, "ltcl": 0})
    main.app.dependency_overrides[deps.current_owner] = lambda: "someone-else"
    assert client.get("/api/live/txns").json() == []
    assert client.get(f"/api/live/txns/{t['id']}".replace("txns/", "txns?symbol=")).json() == []
    assert client.patch(f"/api/live/txns/{t['id']}", json={"notes": "x"}).status_code == 404
    assert client.delete(f"/api/live/txns/{t['id']}").status_code == 404
    assert client.get("/api/live/holdings").json()["holdings"] == []
    assert client.get("/api/live/bets").json() == []
    assert client.get("/api/live/realized?fy=2025").json()["pieces"] == []
    assert client.get("/api/live/tax-settings").json()["stcg_rate_bp"] == 2000
    assert client.get("/api/live/tax?fy=2026").json()["working"]["opening_stcl"] == 0.0
    # the same symbol can be bought independently by the other owner (no shared lots)
    assert post(client, side="sell", d="2026-03-01", qty=1, price=520).status_code == 422
    main.app.dependency_overrides.clear()
    assert client.get("/api/live/holdings").json()["holdings"][0]["quantity"] == 90


# --- prices -----------------------------------------------------------------------------------------
def test_manual_price_and_upsert(client):
    ok(client)
    r = client.put("/api/live/prices/infy.ns", json={"price": 612.5})
    assert r.status_code == 200 and r.json()["source"] == "manual" and r.json()["price"] == 612.5
    assert r.json()["as_of"] == today_ist().isoformat()
    client.put("/api/live/prices/INFY.NS", json={"price": 620})
    h = client.get("/api/live/holdings").json()["holdings"][0]
    assert (h["price"], h["price_source"]) == (620.0, "manual")
    assert client.put("/api/live/prices/AAPL", json={"price": 1}).status_code == 422
    assert client.put("/api/live/prices/INFY.NS", json={"price": 0}).status_code == 422
    with __import__("app.db", fromlist=["connection"]).connection() as conn:
        assert len(live_repo.get_quotes(conn)) == 1


def test_refresh_with_mocked_yahoo_one_symbol_failing(client, monkeypatch):
    ok(client, symbol="INFY.NS")
    ok(client, symbol="TCS.NS", price=3000)
    ok(client, symbol="BAD.NS", price=10)
    ok(client, symbol="SOLD.NS", price=10)
    ok(client, symbol="SOLD.NS", side="sell", d="2026-02-01", qty=100, price=11)  # fully sold: not refreshed
    seen = []

    def fake(sym):
        seen.append(sym)
        if sym == "BAD.NS":
            raise RuntimeError("yahoo exploded")
        return (1_234_567 if sym == "TCS.NS" else 150_050, date(2026, 12, 19), None)

    monkeypatch.setattr(prices, "fetch_last_two_closes", fake)
    r = client.post("/api/live/prices/refresh")
    assert r.status_code == 200
    res = {x["symbol"]: x for x in r.json()["results"]}
    assert sorted(seen) == ["BAD.NS", "INFY.NS", "TCS.NS"]
    assert res["INFY.NS"] == {"symbol": "INFY.NS", "ok": True, "price": 1500.5, "as_of": "2026-12-19", "message": "Updated from Yahoo Finance."}   # the response shape is unchanged
    assert res["TCS.NS"]["price"] == 12345.67
    assert res["BAD.NS"]["ok"] is False and res["BAD.NS"]["price"] is None and "BAD.NS" in res["BAD.NS"]["message"]
    h = {x["symbol"]: x for x in client.get("/api/live/holdings").json()["holdings"]}
    assert (h["INFY.NS"]["price"], h["INFY.NS"]["price_source"], h["INFY.NS"]["price_as_of"]) == (1500.5, "yahoo", "2026-12-19")
    assert h["BAD.NS"]["price"] is None and h["BAD.NS"]["value"] is None and h["BAD.NS"]["unrealized"] is None
    assert client.get("/api/live/holdings").json()["totals"]["value_known"] is False


def test_refresh_timeout_does_not_fail_the_call():
    import time
    out = prices.refresh(["A.NS", "B.NS"], fetcher=lambda s: (time.sleep(1) or (100, date(2026, 1, 1))), timeout=0.1)
    assert [o["ok"] for o in out] == [False, False] and "in time" in out[0]["message"]
    assert prices.refresh([]) == []


def test_refresh_with_nothing_held(client):
    assert client.post("/api/live/prices/refresh").json() == {"results": []}


# --- holdings / bets / realized / tax / summary: one scenario ----------------------------------------
@pytest.fixture
def scenario(client):
    """Buy twice, sell part, set a price."""
    ok(client, d="2025-01-10", qty=100, price=500, fees=20, stop_price=450, target_price=700, rule_id="E1")
    ok(client, d="2026-03-05", qty=100, price=600, stop_price=560)
    ok(client, side="sell", d="2026-04-10", qty=150, price=700, fees=15, stt=3)
    client.put("/api/live/prices/INFY.NS", json={"price": 650})
    return client


def test_scenario_holdings(scenario):
    j = scenario.get("/api/live/holdings").json()
    (h,) = j["holdings"]
    assert h["quantity"] == 50 and h["invested"] == 30000.0 and h["avg_cost"] == 600.0
    assert h["price"] == 650.0 and h["value"] == 32500.0 and h["unrealized"] == 2500.0 and h["unrealized_pct"] == 8.33
    assert h["oldest_buy_date"] == "2026-03-05"
    (lot,) = h["lots"]
    assert lot["qty_remaining"] == 50 and lot["unit_cost"] == 600.0
    assert lot["long_term_on"] == "2027-03-06"
    assert lot["plan_status"] == "ok" and lot["stop"] == 560.0
    # the price here was typed in, so there is no honest "since yesterday" figure and the day-change fields say so
    assert j["totals"] == {"invested": 30000.0, "value": 32500.0, "unrealized": 2500.0, "unrealized_pct": 8.33, "value_known": True,
                           "day_change": None, "day_change_pct": None, "day_known": False}
    assert (h["unrealized_short"], h["unrealized_long"]) == (2500.0, 0.0)


def test_scenario_bets(scenario):
    bets = scenario.get("/api/live/bets").json()
    assert [b["status"] for b in bets] == ["partly_sold", "closed"]
    open_b, closed_b = bets
    assert open_b["buy_price"] == 600.0 and open_b["qty_remaining"] == 50 and open_b["qty_sold"] == 50
    assert closed_b["qty_remaining"] == 0
    assert scenario.get("/api/live/bets?status=closed").json()[0]["txn_id"] == closed_b["txn_id"]
    assert len(scenario.get("/api/live/bets?status=open").json()) == 1
    assert scenario.get("/api/live/bets?status=weird").status_code == 422


def test_scenario_realized_tax_summary_csv(scenario):
    r = scenario.get("/api/live/realized?fy=2026").json()
    assert r["fy_label"] == "FY 2026-27" and len(r["pieces"]) == 2
    p1, p2 = sorted(r["pieces"], key=lambda p: p["buy_date"])
    assert (p1["qty"], p1["class"], p1["cost"], p1["proceeds"], p1["gain"]) == (100, "long", 50020.0, 69990.0, 19970.0)
    assert (p2["qty"], p2["class"], p2["gain"]) == (50, "short", 5000.0 - 5.0)
    assert r["totals"]["short_gain"] == 4995.0 and r["totals"]["long_gain"] == 19970.0
    assert r["totals"]["fees_paid"] == 35.0 and r["totals"]["stt_paid"] == 3.0
    assert r["totals"]["net_cash_pnl"] == 24965.0 - 3.0
    t = scenario.get("/api/live/tax?fy=2026").json()
    w = t["working"]
    assert (w["stcg"], w["ltcg"], w["net_ltcg"], w["exemption_used"], w["taxable_ltcg"]) == (4995.0, 19970.0, 19970.0, 19970.0, 0.0)
    assert (w["stcg_tax"], w["cess"], w["total_tax"]) == (999.0, 39.96, 1038.96)
    assert t["rates_confirmed"] is False and len(t["not_handled"]) >= 8 and t["closing_carry_forward"] == {"stcl": 0.0, "ltcl": 0.0}
    assert scenario.get("/api/live/tax?fy=2025").json()["working"]["total_tax"] == 0.0
    s = scenario.get("/api/live/summary?fy=2026").json()
    assert s["invested"] == 30000.0 and s["value"] == 32500.0 and s["unrealized"] == 2500.0
    assert s["realized_fy"] == 24962.0 and s["est_tax_fy"] == 1038.96 and s["net_after_tax_fy"] == 24962.0 - 1038.96
    assert (s["open_bets"], s["closed_bets"], s["rates_confirmed"], s["value_known"]) == (1, 1, False, True)
    c = scenario.get("/api/live/export.csv?fy=2026")
    assert c.headers["content-type"].startswith("text/csv")
    assert c.headers["content-disposition"] == 'attachment; filename="entry-radar-realized-FY2026-27.csv"'
    lines = c.text.strip().splitlines()
    assert lines[0].startswith("Symbol,Buy date,Sell date,Quantity")
    assert len(lines) == 3 and "INFY.NS,2025-01-10,2026-04-10,100,500.00,700.00,455,Long-term,50020.00,69990.00,19970.00," in lines[1]


def test_summary_matches_holdings_and_tax(scenario):
    h = scenario.get("/api/live/holdings").json()["totals"]
    s = scenario.get("/api/live/summary").json()
    for k in ("invested", "value", "unrealized", "unrealized_pct", "value_known"):
        assert s[k] == h[k]


def test_summary_without_price_and_empty_state(client):
    s = client.get("/api/live/summary").json()
    assert s["invested"] == 0.0 and s["value_known"] is True and s["realized_fy"] == 0.0 and s["open_bets"] == 0
    ok(client)
    s = client.get("/api/live/summary").json()
    assert s["value"] is None and s["unrealized"] is None and s["value_known"] is False
    b = client.get("/api/live/bets").json()[0]
    assert b["outcome_label"] == "unknown" and b["total_gain"] is None and b["unrealized_gain"] is None


def test_plan_status_and_long_term_countdown(client):
    today = today_ist()
    ok(client, d=(today - timedelta(days=10)).isoformat(), qty=10, price=100, stop_price=90, target_price=120)
    ok(client, d=(today - timedelta(days=20)).isoformat(), qty=10, price=100, symbol="B.NS", stop_price=90, target_price=120)
    ok(client, d=(today - timedelta(days=30)).isoformat(), qty=10, price=100, symbol="C.NS", stop_price=90, target_price=120)
    ok(client, d=(today - timedelta(days=40)).isoformat(), qty=10, price=100, symbol="D.NS", stop_price=90, target_price=120)
    for sym, px in (("INFY.NS", 85), ("B.NS", 92), ("C.NS", 120), ("D.NS", 105)):
        client.put(f"/api/live/prices/{sym}", json={"price": px})
    h = {x["symbol"]: x for x in client.get("/api/live/holdings").json()["holdings"]}
    assert [h[s]["lots"][0]["plan_status"] for s in ("INFY.NS", "B.NS", "C.NS", "D.NS")] == ["below_stop", "near_stop", "above_target", "ok"]
    lot = h["INFY.NS"]["lots"][0]
    assert lot["is_long_term_now"] is False and lot["days_to_long_term"] > 300


def test_case3_long_term_on_via_api(client):
    ok(client, d="2025-01-10", qty=1, price=100)
    lot = client.get("/api/live/holdings").json()["holdings"][0]["lots"][0]
    assert lot["long_term_on"] == "2026-01-11"
    assert lot["is_long_term_now"] == (today_ist() >= date(2026, 1, 11))


# --- tax settings / carry-forward -------------------------------------------------------------------
def test_settings_defaults_validation_and_confirmation(client):
    s = client.get("/api/live/tax-settings").json()
    assert s == {"holding_months": 12, "stcg_rate_bp": 2000, "ltcg_rate_bp": 1250, "ltcg_exemption_paise": 12_500_000,
                 "cess_bp": 400, "surcharge_bp": 0, "confirmed_on": None, "rates_confirmed": False}
    r = client.put("/api/live/tax-settings", json={"confirm": True})
    assert r.json()["confirmed_on"] == today_ist().isoformat() and r.json()["rates_confirmed"] is True
    r = client.put("/api/live/tax-settings", json={"stcg_rate_bp": 2000})  # same value: not an edit
    assert r.json()["rates_confirmed"] is True
    r = client.put("/api/live/tax-settings", json={"stcg_rate_bp": 1500})
    assert r.json()["stcg_rate_bp"] == 1500 and r.json()["confirmed_on"] is None
    r = client.put("/api/live/tax-settings", json={"ltcg_rate_bp": 1000, "confirm": True})  # edit + confirm in one go
    assert r.json()["confirmed_on"] == today_ist().isoformat() and r.json()["ltcg_rate_bp"] == 1000
    for bad in ({"stcg_rate_bp": 6001}, {"cess_bp": -1}, {"surcharge_bp": 7000}, {"ltcg_exemption_paise": -1},
                {"holding_months": 0}, {"holding_months": 61}):
        assert client.put("/api/live/tax-settings", json=bad).status_code == 422, bad
    assert client.put("/api/live/tax-settings", json={"holding_months": 6}).json()["holding_months"] == 6
    assert client.get("/api/live/tax?fy=2026").json()["settings"]["holding_months"] == 6


def test_holding_months_setting_changes_classification(client):
    ok(client, d="2026-01-01", qty=10, price=100)
    ok(client, side="sell", d="2026-07-02", qty=10, price=110)
    assert client.get("/api/live/realized?fy=2026").json()["pieces"][0]["class"] == "short"
    client.put("/api/live/tax-settings", json={"holding_months": 6})
    assert client.get("/api/live/realized?fy=2026").json()["pieces"][0]["class"] == "long"


def test_carry_forward_upsert_and_use_in_tax(client):
    r = client.put("/api/live/carry-forward/2026", json={"stcl": 20000, "ltcl": 0})
    assert r.json() == {"fy": 2026, "fy_label": "FY 2026-27", "stcl": 20000.0, "ltcl": 0.0}
    client.put("/api/live/carry-forward/2026", json={"stcl": 20000, "ltcl": 500.5})
    w = client.get("/api/live/tax?fy=2026").json()
    assert w["working"]["opening_stcl"] == 20000.0 and w["working"]["opening_ltcl"] == 500.5
    assert w["closing_carry_forward"] == {"stcl": 20000.0, "ltcl": 500.5}
    assert client.put("/api/live/carry-forward/2026", json={"stcl": -1, "ltcl": 0}).status_code == 422
    assert client.put("/api/live/carry-forward/2026", json={"stcl": 1.234, "ltcl": 0}).status_code == 422
    assert client.get("/api/live/tax?fy=2027").json()["working"]["opening_stcl"] == 0.0
    with __import__("app.db", fromlist=["connection"]).connection() as conn:
        assert live_repo.get_carry_forward(conn, "local", 2026) == (2_000_000, 50_050)


def test_default_fy_is_current_and_bad_fy_is_422(client):
    assert client.get("/api/live/tax").json()["fy"] in (today_ist().year, today_ist().year - 1)
    assert client.get("/api/live/realized?fy=12").status_code == 422
    assert client.get("/api/live/export.csv").status_code == 200


def test_csv_for_empty_year_has_only_header(client):
    assert client.get("/api/live/export.csv?fy=2020").text.strip().splitlines() == [
        "Symbol,Buy date,Sell date,Quantity,Buy price,Sell price,Days held,Type,Cost,Proceeds,Gain,Fees,STT,Net cash P&L"]


def test_practice_routes_untouched_and_live_does_not_use_paper_trades(client):
    ok(client)
    assert client.get("/api/trades").json() == []
    assert client.get("/api/trades/summary").status_code == 200


def test_owned_analysis_id_is_kept_and_nulled_when_the_analysis_is_deleted(client):
    from app.db import connection
    from test_db_repo import result_for

    with connection() as conn:
        mine = repo.save_analysis(conn, "local", result_for("INFY.NS"), limit=50)
        theirs = repo.save_analysis(conn, "someone-else", result_for("INFY.NS"), limit=50)
    assert ok(client, analysis_id=mine)["analysis_id"] == mine
    assert ok(client, analysis_id=theirs)["analysis_id"] is None
    assert client.delete(f"/api/analyses/{mine}").status_code == 204
    assert all(t["analysis_id"] is None for t in client.get("/api/live/txns").json())


# --- the day's gain or loss on each holding ("since yesterday's close") --------------------------------------
def refresh_with(client, monkeypatch, table):
    """table: {symbol: (latest paise, latest date, (prev paise, prev date) | None)}; a missing symbol fails."""
    def fake(sym):
        if sym not in table:
            raise RuntimeError("yahoo down")
        return table[sym]

    monkeypatch.setattr(prices, "fetch_last_two_closes", fake)
    return client.post("/api/live/prices/refresh")


def holdings(client):
    j = client.get("/api/live/holdings").json()
    return {h["symbol"]: h for h in j["holdings"]}, j["totals"]


def test_a_holding_shows_what_it_gained_or_lost_since_the_previous_close(client, monkeypatch):
    ok(client, symbol="BEL.NS", qty=730, price=267.5)
    ok(client, symbol="RVNL.NS", qty=550, price=453.92)
    refresh_with(client, monkeypatch, {"BEL.NS": (40000, date(2026, 12, 29), (41380, date(2026, 12, 28))),
                                       "RVNL.NS": (17980, date(2026, 12, 29), (18275, date(2026, 12, 28)))})
    h, t = holdings(client)
    assert h["BEL.NS"]["day_change"] == -10074.0 and h["BEL.NS"]["day_change_pct"] == -3.33     # 730 x (400.00 - 413.80)
    assert h["BEL.NS"]["prev_close"] == 413.8 and h["BEL.NS"]["prev_close_as_of"] == "2026-12-28"
    assert h["RVNL.NS"]["day_change"] == -1622.5 and h["RVNL.NS"]["day_change_pct"] == -1.61    # 550 x (179.80 - 182.75)
    assert t["day_known"] is True and t["day_change"] == -11696.5
    prev_total = 730 * 413.8 + 550 * 182.75
    assert t["day_change_pct"] == pytest.approx(-11696.5 / prev_total * 100, abs=0.01)


def test_a_gain_is_positive(client, monkeypatch):
    ok(client, symbol="INFY.NS", qty=10, price=100)
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), (148000, date(2026, 12, 28)))})
    h, t = holdings(client)
    assert h["INFY.NS"]["day_change"] == 200.0 and h["INFY.NS"]["day_change_pct"] == 1.35 and t["day_change"] == 200.0


def test_the_day_change_uses_the_shares_you_hold_now_after_a_partial_sale(client, monkeypatch):
    ok(client, symbol="INFY.NS", qty=100, price=100, d="2026-01-05")
    ok(client, symbol="INFY.NS", side="sell", qty=60, price=110, d="2026-02-05")
    refresh_with(client, monkeypatch, {"INFY.NS": (20000, date(2026, 12, 29), (19000, date(2026, 12, 28)))})
    h, _ = holdings(client)
    assert h["INFY.NS"]["quantity"] == 40 and h["INFY.NS"]["day_change"] == 400.0                # 40 shares x 10.00


def test_a_price_you_typed_in_never_claims_a_day_change(client, monkeypatch):
    ok(client, symbol="INFY.NS")
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), (148000, date(2026, 12, 28)))})
    assert holdings(client)[0]["INFY.NS"]["day_change"] is not None
    client.put("/api/live/prices/INFY.NS", json={"price": 1600})
    h, t = holdings(client)
    assert h["INFY.NS"]["day_change"] is None and h["INFY.NS"]["prev_close"] is None and t["day_known"] is False and t["day_change"] is None


def test_no_previous_close_means_no_claim_not_a_zero(client, monkeypatch):
    ok(client, symbol="INFY.NS")
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), None)})
    h, t = holdings(client)
    assert h["INFY.NS"]["day_change"] is None and h["INFY.NS"]["day_change_pct"] is None and t["day_change"] is None and t["day_known"] is False


@pytest.mark.parametrize("prev", [(0, date(2026, 12, 28)), (-5, date(2026, 12, 28)), (148000, date(2026, 12, 29)), (148000, date(2026, 12, 30)), (148000, "2026-12-28"), ("148000", date(2026, 12, 28))])
def test_a_bad_previous_close_is_ignored_rather_than_trusted(client, monkeypatch, prev):
    ok(client, symbol="INFY.NS")
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), prev)})
    h, _ = holdings(client)
    assert h["INFY.NS"]["day_change"] is None and h["INFY.NS"]["price"] == 1500.0           # the price itself still saved fine


def test_the_total_is_only_given_when_every_holding_has_a_day_change(client, monkeypatch):
    ok(client, symbol="INFY.NS", qty=10, price=100)
    ok(client, symbol="TCS.NS", qty=10, price=100)
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), (148000, date(2026, 12, 28))),
                                       "TCS.NS": (300000, date(2026, 12, 29), None)})
    h, t = holdings(client)
    assert h["INFY.NS"]["day_change"] == 200.0 and h["TCS.NS"]["day_change"] is None
    assert t["day_change"] is None and t["day_change_pct"] is None and t["day_known"] is False        # a partial total would mislead


def test_a_holding_with_no_price_at_all_has_no_day_change_and_nothing_breaks(client):
    ok(client, symbol="INFY.NS")
    h, t = holdings(client)
    assert h["INFY.NS"]["day_change"] is None and t["day_known"] is False


def test_an_empty_portfolio_makes_no_day_change_claim(client):
    j = client.get("/api/live/holdings").json()
    assert j["holdings"] == [] and j["totals"]["day_change"] is None and j["totals"]["day_known"] is False


def test_a_later_refresh_replaces_the_previous_close(client, monkeypatch):
    ok(client, symbol="INFY.NS", qty=10, price=100)
    refresh_with(client, monkeypatch, {"INFY.NS": (150000, date(2026, 12, 29), (148000, date(2026, 12, 28)))})
    refresh_with(client, monkeypatch, {"INFY.NS": (152000, date(2026, 12, 30), (150000, date(2026, 12, 29)))})
    h, _ = holdings(client)
    assert h["INFY.NS"]["price_as_of"] == "2026-12-30" and h["INFY.NS"]["prev_close_as_of"] == "2026-12-29" and h["INFY.NS"]["day_change"] == 200.0


def test_the_watchlist_refresh_stores_the_previous_close_too(client, monkeypatch):
    ok(client, symbol="INFY.NS", qty=10, price=100)
    client.post("/api/watchlist", json={"symbol": "INFY.NS"})
    def fake(sym):
        return 150000, date(2026, 12, 29), (148000, date(2026, 12, 28))
    monkeypatch.setattr(prices, "fetch_last_two_closes", fake)
    assert client.post("/api/watchlist/refresh").status_code == 200
    assert holdings(client)[0]["INFY.NS"]["day_change"] == 200.0                              # one refresh feeds both tabs


def test_the_fetcher_reads_the_last_two_closes_and_skips_junk(monkeypatch):
    import pandas as pd
    import yfinance as yf

    class T:
        def __init__(self, s): self.s = s
        def history(self, **k): return HIST[self.s]

    idx = pd.to_datetime(["2026-12-24", "2026-12-26", "2026-12-28", "2026-12-29"])
    HIST = {"A": pd.DataFrame({"Close": [10.0, 11.0, 12.5, 13.0]}, index=idx),
            "B": pd.DataFrame({"Close": [10.0, float("nan"), 12.5, 13.0]}, index=idx),
            "C": pd.DataFrame({"Close": [13.0]}, index=idx[-1:]),
            "D": pd.DataFrame({"Close": [0.0, 12.0, 0.0, 13.0]}, index=idx),
            "E": pd.DataFrame({"Close": []}, index=pd.to_datetime([]))}
    monkeypatch.setattr(yf, "Ticker", T)
    assert prices.fetch_last_two_closes("A") == (1300, date(2026, 12, 29), (1250, date(2026, 12, 28)))
    assert prices.fetch_last_two_closes("B")[2] == (1250, date(2026, 12, 28))                    # a missing bar is skipped, not read as zero
    assert prices.fetch_last_two_closes("C")[2] is None and prices.fetch_last_two_closes("C")[0] == 1300
    assert prices.fetch_last_two_closes("D")[2] is None                                          # a zero close is not a usable yesterday
    with pytest.raises(LookupError):
        prices.fetch_last_two_closes("E")
    assert prices.fetch_latest_close.__name__ == "fetch_latest_close"
