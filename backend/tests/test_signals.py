"""Signals: extraction, sizing, following a signal to its exit, the ledger, and the scan endpoint. No network, no orders."""
import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import db, main
from app.analysis import signals as G
from app.analysis.params import Params
from app.data import nse_lists, universe
from app.db import signal_repo


def dates(n, start="2026-01-01"):
    return [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, periods=n)]


def analysis(entries=None, close=100.0, as_of="2026-12-30", exits=None, ceiling=None):
    return {
        "current": {"date": as_of, "close": close, "stance": "STARTER", "state": "NEUTRAL"},
        "levels": {"ceiling": ceiling},
        "plan": {"entries": entries if entries is not None else [], "exits": exits if exits is not None else [{"id": "X1", "targets": [105.0, 110.0, 120.0]}]},
    }


def entry(rid="E1", status="live", stop=95.0, n=6, win=0.5, thin=True):
    return {"id": rid, "name": "x", "status": status, "stop": stop, "trigger_price": 100.0, "backtest": {"n": n, "win_rate": win, "thin": thin}}


# ---- extraction ------------------------------------------------------------------------------
def test_only_live_entry_rules_become_signals():
    r = analysis([entry("E1"), entry("E2", status="waiting"), entry("E3", status="not_applicable"), entry("E4")])
    out = G.extract_signals(r, "KROSS.NS", "Kross Ltd")
    assert [s["rule_id"] for s in out] == ["E1"]                                  # waiting and n/a rules are not signals; E4 needs data Yahoo lacks
    s = out[0]
    assert s["symbol"] == "KROSS.NS" and s["name"] == "Kross Ltd" and s["rule_name"] == "Support starter"
    assert s["ref_price"] == 100.0 and s["stop"] == 95.0 and s["signal_date"] == "2026-12-30"
    assert s["targets"] == [105.0, 110.0, 120.0] and s["bt_n"] == 6 and s["bt_win_rate"] == 0.5 and s["bt_thin"] is True


def test_targets_at_or_below_the_price_are_dropped_and_the_ceiling_is_kept():
    r = analysis([entry()], close=108.0, ceiling={"price": 130.0, "label": "2 tops"})
    s = G.extract_signals(r, "A.NS")[0]
    assert s["targets"] == [110.0, 120.0] and s["ceiling"] == 130.0


def test_a_signal_whose_price_is_already_through_its_stop_is_not_usable():
    assert G.extract_signals(analysis([entry(stop=105.0)]), "A.NS") == []
    assert G.extract_signals(analysis([entry(stop=0.0)]), "A.NS") == []


def test_a_rule_with_no_stop_still_makes_a_signal_with_no_stop():
    s = G.extract_signals(analysis([entry("E2", stop=None)]), "A.NS")[0]
    assert s["stop"] is None and G.position(20000, 100, None)["risk_at_stop"] is None


@pytest.mark.parametrize("bad", [{}, {"current": {}}, {"current": {"date": "2026-01-01", "close": None}}, {"current": {"date": "2026-01-01", "close": float("nan")}},
                                 {"current": {"date": "2026-01-01", "close": -5}}, {"current": {"date": None, "close": 5}}, {"current": {"date": "2026-01-01", "close": 5}}])
def test_a_broken_or_empty_analysis_gives_no_signals_instead_of_an_error(bad):
    assert G.extract_signals(bad, "A.NS") == []


# ---- sizing ------------------------------------------------------------------------------------
def test_position_buys_whole_shares_only_and_reports_the_loss_at_the_stop():
    p = G.position(20000, 327.7, 313.99)
    assert p["qty"] == 61 and p["cost"] == pytest.approx(61 * 327.7, abs=0.01) and p["cost"] <= 20000
    assert p["risk_at_stop"] == pytest.approx(61 * (327.7 - 313.99), abs=0.01) and p["risk_pct"] == 4.2


def test_position_never_spends_more_than_the_amount_and_handles_unaffordable_or_bad_input():
    assert G.position(20000, 25000, 20000)["qty"] == 0
    for amt, px in ((0, 10), (-5, 10), (float("nan"), 10), (float("inf"), 10), (100, 0), (100, None), ("100", 10)):
        assert G.position(amt, px, 5)["qty"] == 0
    for amt in (1000, 12345, 99999.99):
        for px in (7.3, 333.33, 4999.9):
            q = G.position(amt, px, px * 0.9)
            assert q["cost"] <= amt + 1e-6 and q["qty"] == int(amt // px)


def test_the_loss_at_the_stop_is_never_reported_when_the_stop_is_above_the_price():
    assert G.position(10000, 100, 105)["risk_at_stop"] is None


# ---- following a signal to its exit (must agree with the back-test) -----------------------------
def sig(stop=95.0, targets=(105.0, 110.0, 120.0), ceiling=None, day="2026-01-05"):
    return {"signal_date": day, "stop": stop, "targets": list(targets), "ceiling": ceiling}


def bars(closes, start="2026-01-01"):
    d = dates(len(closes), start)
    return d, np.asarray(closes, float)


def test_a_signal_on_the_latest_day_is_pending_until_the_next_session_closes():
    d, c = bars([100, 100, 100, 100, 100])                       # the signal day is the last bar
    out = G.track(sig(day=d[-1]), d, c)
    assert out["status"] == "pending" and out["entry_price"] is None and out["last_close"] == 100.0


def test_the_entry_is_the_close_of_the_session_after_the_signal_not_the_signal_close():
    d, c = bars([100, 100, 100, 102, 103, 103])
    out = G.track(sig(day=d[2]), d, c)
    assert out["entry_date"] == d[3] and out["entry_price"] == 102.0 and out["status"] == "open"
    assert out["ret_pct"] == pytest.approx((103 / 102 - 1) * 100, abs=0.01) and out["exit_date"] is None


def test_a_close_below_the_stop_closes_it_at_that_close():
    d, c = bars([100, 100, 100, 101, 99, 94, 96])
    out = G.track(sig(day=d[2], stop=95.0), d, c)
    assert out["status"] == "closed" and out["exit_reason"] == "stop" and out["exit_date"] == d[5] and out["exit_price"] == 94.0
    assert out["ret_pct"] == pytest.approx((94 / 101 - 1) * 100, abs=0.01)


def test_selling_a_third_at_each_target_gives_the_blended_return():
    d, c = bars([100, 100, 100, 100, 105, 110, 120])
    out = G.track(sig(day=d[2], stop=90.0, targets=(105.0, 110.0, 120.0)), d, c)
    assert out["status"] == "closed" and out["exit_reason"] == "target"
    assert out["ret_pct"] == pytest.approx(((105 + 110 + 120) / 3 / 100 - 1) * 100, abs=0.01)


def test_the_time_stop_closes_it_after_ten_sessions():
    d, c = bars([100, 100, 100] + [100.5] * 14)
    out = G.track(sig(day=d[2], stop=90.0, targets=(200.0,)), d, c)
    assert out["status"] == "closed" and out["exit_reason"] == "time" and out["exit_date"] == d[2 + 1 + 10]


def test_the_trailing_stop_protects_a_gain():
    d, c = bars([100, 100, 100, 100, 110, 120, 111, 105, 105])
    out = G.track(sig(day=d[2], stop=90.0, targets=(500.0,)), d, c)
    assert out["exit_reason"] == "trail" and out["exit_date"] == d[6] and out["ret_pct"] == pytest.approx(11.0, abs=0.01)


def test_tracking_gives_exactly_the_same_result_as_the_back_test_for_the_same_trade():
    from app.analysis import backtest as bt
    rng = np.random.default_rng(7)
    for _ in range(60):
        c = 100 * np.cumprod(1 + rng.normal(0.001, 0.02, 40))
        i0, stop = 10, float(c[9]) * 0.93
        targets = [float(c[9]) * 1.04, float(c[9]) * 1.08, float(c[9]) * 1.15]
        d = dates(len(c))
        ref = bt.simulate_trade(c, i0, stop, targets, None, None, Params())
        out = G.track({"signal_date": d[i0 - 1], "stop": stop, "targets": targets, "ceiling": None}, d, c)
        if ref is None:
            assert out["status"] == "open"
        else:
            assert out["status"] == "closed" and out["exit_date"] == d[ref["exit_idx"]] and out["exit_reason"] == ref["exit_reason"]
            assert out["ret_pct"] == pytest.approx(round(ref["ret_pct"], 2), abs=0.011)


def test_tracking_only_uses_bars_that_exist_and_survives_junk():
    d, c = bars([100] * 6)
    assert G.track(sig(), [], []) == {} and G.track(sig(), d, c[:3]) == {}
    out = G.track(sig(day="2030-01-01"), d, c)                     # a signal dated after every bar is simply pending
    assert out["status"] == "pending"


def test_tracking_is_repeatable_so_running_it_daily_never_changes_a_finished_result():
    d, c = bars([100, 100, 100, 101, 99, 94, 96, 97, 98])
    once = G.track(sig(day=d[2], stop=95.0), d, c)
    again = G.track(sig(day=d[2], stop=95.0), d, c)
    assert once == again and once["status"] == "closed"
    longer_d, longer_c = bars([100, 100, 100, 101, 99, 94, 96, 97, 98, 130, 140])
    later = G.track(sig(day=d[2], stop=95.0), longer_d, longer_c)
    assert {k: later[k] for k in ("status", "exit_date", "exit_price", "exit_reason", "ret_pct")} == {k: once[k] for k in ("status", "exit_date", "exit_price", "exit_reason", "ret_pct")}


# ---- the summary --------------------------------------------------------------------------------
def test_summary_says_when_there_are_too_few_finished_signals_to_judge():
    s = G.summarize([5.0, -2.0, 3.0])
    assert s["n"] == 3 and s["enough"] is False and s["needed"] == 20 and s["wins"] == 2 and s["win_rate"] == pytest.approx(0.667, abs=0.001)
    assert G.summarize([]) == {"n": 0, "wins": 0, "win_rate": None, "avg_ret": None, "median_ret": None, "worst": None, "best": None, "enough": False, "needed": 20}
    assert G.summarize([1.0] * 20)["enough"] is True


# ---- the ledger and the endpoints -----------------------------------------------------------------
NSE_CSV = ("Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(f"Company {c} Ltd.,Healthcare,{c},EQ,INE{i:09d}\n" for i, c in enumerate(["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "JJJ", "KKK"])))


def frame(closes, volume=1000, end="2026-12-30"):
    idx = pd.bdate_range(end=end, periods=len(closes))
    c = np.asarray(closes, float)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Volume": float(volume)}, index=idx)


@pytest.fixture
def client(monkeypatch, tmp_path):
    universe.clear_cache(); nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "CACHE_DIR", tmp_path / "nse")
    monkeypatch.setattr(nse_lists, "_download", lambda f: NSE_CSV)
    monkeypatch.delenv("IBM_ICA_API_KEY", raising=False)
    db.upgrade()
    fake_engine = {"calls": []}

    def run_engine(df):
        fake_engine["calls"].append(len(df))
        last = float(df["close"].iloc[-1])
        live = last > 100 and last < 110        # a stand-in rule: "live" only for prices between 100 and 110
        return {"current": {"date": df["date"].iloc[-1].strftime("%Y-%m-%d"), "close": last, "stance": "STARTER", "state": "NEUTRAL"}, "levels": {"ceiling": None},
                "plan": {"entries": [entry("E1", "live" if live else "waiting", stop=round(last * 0.95, 2))] , "exits": [{"id": "X1", "targets": [round(last * 1.05, 2), round(last * 1.1, 2), round(last * 1.2, 2)]}]}}

    monkeypatch.setattr(main, "run_engine", run_engine)
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([50 + 3 * (i % 5) + 0.1 * j for j in range(120)]) for i, s in enumerate(syms)}, axis=1)
                        if len(syms) > 1 else frame([105.0] * 120))
    c = TestClient(main.app)
    c.fake = fake_engine
    return c


def scan(client, **kw):
    return client.post("/api/signals/scan", json={"scope": "nifty100", "amount": 20000, **kw})


def test_a_scan_returns_sized_signals_without_placing_or_recording_anything_when_asked(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    j = scan(client, record=False).json()
    assert j["scanned"] == 11 and j["skipped"] == 0 and j["as_of"] == "2026-12-30" and j["recorded"]["new"] == 0
    assert len(j["signals"]) == 11 and all(s["position"]["qty"] > 0 and s["position"]["cost"] <= 20000 for s in j["signals"])
    assert "places no orders" in j["disclaimer"] and client.get("/api/signals").json()["items"] == []


def test_a_scan_records_each_signal_once_and_a_second_scan_adds_nothing(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    a = scan(client).json()
    assert a["recorded"]["new"] == 11 and len(client.get("/api/signals").json()["items"]) == 11
    b = scan(client).json()
    assert b["recorded"]["new"] == 0 and b["recorded"]["already_recorded"] == 11 and len(client.get("/api/signals").json()["items"]) == 11


def test_the_same_setup_is_not_logged_again_on_the_following_days(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    scan(client)
    from app.db import schema
    with db.connection() as conn:                                            # pretend those were logged 5 days ago
        import datetime as dt
        conn.execute(schema.signals.update().values(signal_date=dt.date(2026, 12, 25)))
    again = scan(client).json()
    assert again["recorded"]["new"] == 0 and again["recorded"]["already_recorded"] == 11


def test_an_empty_watchlist_scan_explains_itself(client):
    r = client.post("/api/signals/scan", json={"scope": "watchlist"})
    assert r.status_code == 502 and "watchlist is empty" in r.json()["detail"]


def test_the_watchlist_is_scanned_alongside_nifty_100(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    client.post("/api/watchlist", json={"symbol": "KROSS.NS"})
    client.post("/api/watchlist", json={"symbol": "AAA.NS"})                 # also in NIFTY 100: must not be counted twice
    j = client.post("/api/signals/scan", json={"scope": "both", "record": False}).json()
    syms = [s["symbol"] for s in j["signals"]]
    assert j["requested"] == 12 and syms.count("AAA.NS") == 1 and "KROSS.NS" in syms
    only = client.post("/api/signals/scan", json={"scope": "watchlist", "record": False}).json()
    assert only["requested"] == 2


@pytest.mark.parametrize("body", [{"scope": "everything"}, {"amount": 5}, {"amount": 10**9}, {"amount": "lots"}, {"amount": None}])
def test_a_bad_scan_request_is_refused(client, body):
    r = client.post("/api/signals/scan", json=body)
    assert r.status_code == 422 and "Traceback" not in r.text


def test_stocks_yahoo_cannot_supply_are_counted_and_skipped_not_fatal(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms[:7]}, axis=1))
    j = scan(client, record=False).json()
    assert j["scanned"] == 7 and j["skipped"] == 4 and j["requested"] == 11


def test_one_stock_that_breaks_the_engine_does_not_stop_the_scan(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    real = main.run_engine
    n = {"i": 0}

    def flaky(df):
        n["i"] += 1
        if n["i"] == 3:
            raise ValueError("bad data")
        return real(df)

    monkeypatch.setattr(main, "run_engine", flaky)
    j = scan(client, record=False).json()
    assert j["scanned"] == 10 and j["skipped"] == 1 and len(j["signals"]) == 10


def test_yahoo_down_fails_plainly_and_records_nothing(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: (_ for _ in ()).throw(RuntimeError("down")))
    r = scan(client)
    assert r.status_code == 502 and "usable prices" in r.json()["detail"] and client.get("/api/signals").json()["items"] == []


def test_the_ledger_follows_a_recorded_signal_to_its_stop_and_reports_how_signals_really_did(client, monkeypatch):
    up = lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1)  # noqa: E731
    monkeypatch.setattr(universe, "_yahoo_daily", up)
    scan(client)
    first = client.get("/api/signals").json()["items"]
    assert {i["status"] for i in first} == {"pending"} and all(i["entry_price"] is None for i in first)
    # three sessions later every stock has slid through its stop
    def later(syms):
        out = {}
        for s in syms:
            base = [100 + 0.05 * j for j in range(120)]
            tail = [base[-1] + 0.5, base[-1] - 3, base[-1] - 12, base[-1] - 14]
            # the same 120 bars as before, then four NEW sessions after the signal day (2026-12-30), so the history is not shifted
            out[s] = frame(base + tail, end="2027-01-05")
        return pd.concat(out, axis=1)

    monkeypatch.setattr(universe, "_yahoo_daily", later)
    universe.clear_daily_cache()
    r = client.post("/api/signals/refresh").json()
    assert r["checked"] == 11 and r["closed"] == 11 and r["failed"] == 0
    led = client.get("/api/signals?status=closed").json()
    assert len(led["items"]) == 11 and all(i["exit_reason"] == "stop" and i["ret_pct"] < 0 for i in led["items"])
    st = led["stats"]
    assert st["n"] == 11 and st["wins"] == 0 and st["win_rate"] == 0.0 and st["enough"] is False and st["needed"] == 20
    assert client.get("/api/signals?status=active").json()["items"] == []


def test_the_ledger_is_filtered_limited_and_newest_first(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    scan(client)
    assert len(client.get("/api/signals?limit=3").json()["items"]) == 3
    assert client.get("/api/signals?status=open").json()["items"] == [] and len(client.get("/api/signals?status=pending").json()["items"]) == 11
    for bad in ("status=bogus", "limit=0", "limit=501", "amount=5"):
        assert client.get("/api/signals?" + bad).status_code == 422
    sized = client.get("/api/signals?amount=50000").json()["items"][0]["position"]
    small = client.get("/api/signals?amount=5000").json()["items"][0]["position"]
    assert sized["qty"] > small["qty"] and sized["cost"] <= 50000 and small["cost"] <= 5000


def test_a_signal_can_be_deleted_and_another_owner_cannot_see_or_remove_it(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    scan(client)
    sid = client.get("/api/signals").json()["items"][0]["id"]
    with db.connection() as conn:
        assert signal_repo.list_signals(conn, "someone-else") == []
        assert signal_repo.get_signal(conn, "someone-else", sid) is None
        assert signal_repo.delete_signal(conn, "someone-else", sid) is False
    assert client.delete(f"/api/signals/{sid}").status_code == 204
    assert client.delete(f"/api/signals/{sid}").status_code == 404 and len(client.get("/api/signals").json()["items"]) == 10


def test_a_database_problem_while_updating_old_signals_does_not_lose_the_scan(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    from app.routers import signals as R
    monkeypatch.setattr(R, "_update_open", lambda conn, owner: (_ for _ in ()).throw(RuntimeError("boom")))
    j = scan(client).json()
    assert len(j["signals"]) == 11 and j["recorded"]["new"] == 11 and any("could not be updated" in n for n in j["notes"])


def test_nothing_in_the_app_can_place_an_order():
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    text = "\n".join(p.read_text() for p in root.rglob("*.py"))
    for word in ("breeze", "place_order", "icicidirect", "kiteconnect", "upstox", "angelone", "smartapi"):
        assert word not in text.lower(), f"found '{word}': the app must not contain broker order code"


# ---- the mid and small cap scope --------------------------------------------------------------------------
def csv_of(codes, industry="Healthcare"):
    return "Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(f"{c} Ltd.,{industry},{c},EQ,INE{i:09d}\n" for i, c in enumerate(codes))


@pytest.fixture
def lists(monkeypatch):
    files = {"ind_nifty100list.csv": csv_of(["LRG1", "LRG2", "LRG3", "LRG4", "LRG5", "LRG6", "LRG7", "LRG8", "LRG9", "LRG10"]),
             "ind_niftymidcap150list.csv": csv_of(["MID1", "MID2", "MID3", "MID4", "MID5", "MID6", "MID7", "MID8", "MID9", "MID10"]),
             "ind_niftysmallcap250list.csv": csv_of(["SML1", "SML2", "SML3", "SML4", "SML5", "SML6", "SML7", "SML8", "SML9", "SML10", "MID1"])}   # MID1 is in both
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "_download", lambda f: files[f])
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    return files


def test_the_mid_and_small_cap_scope_reads_both_official_lists_once_each(client, lists):
    j = client.post("/api/signals/scan", json={"scope": "midsmall", "record": False}).json()
    syms = {s["symbol"] for s in j["signals"]}
    assert j["requested"] == 20 and j["scanned"] == 20                       # 10 mid + 11 small, MID1 counted once
    assert all(x.startswith(("MID", "SML")) for x in (s[:-3] for s in syms)) and not any(s.startswith("LRG") for s in syms)
    assert len([s for s in j["signals"] if s["symbol"] == "MID1.NS"]) == 1


def test_the_large_cap_and_watchlist_scopes_do_not_read_the_mid_and_small_lists(client, lists):
    j = client.post("/api/signals/scan", json={"scope": "nifty100", "record": False}).json()
    assert j["requested"] == 10 and all(s["symbol"].startswith("LRG") for s in j["signals"])
    client.post("/api/watchlist", json={"symbol": "KROSS.NS"})
    w = client.post("/api/signals/scan", json={"scope": "watchlist", "record": False}).json()
    assert w["requested"] == 1 and [s["symbol"] for s in w["signals"]] == ["KROSS.NS"]


def test_the_mid_and_small_scope_ignores_the_watchlist(client, lists):
    client.post("/api/watchlist", json={"symbol": "KROSS.NS"})
    j = client.post("/api/signals/scan", json={"scope": "midsmall", "record": False}).json()
    assert "KROSS.NS" not in {s["symbol"] for s in j["signals"]} and j["requested"] == 20


def test_if_one_of_the_two_lists_is_unavailable_the_other_still_scans_and_the_page_is_told(client, lists, monkeypatch):
    def only_mid(f):
        if "smallcap" in f:
            raise LookupError("down")
        return lists[f]

    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "CACHE_DIR", nse_lists.CACHE_DIR.parent / "empty")      # no saved copy to fall back on
    monkeypatch.setattr(nse_lists, "_download", only_mid)
    j = client.post("/api/signals/scan", json={"scope": "midsmall", "record": False}).json()
    assert j["requested"] == 10 and any("could not get the official NSE stock list" in n for n in j["notes"])


def test_if_neither_list_is_available_the_scan_fails_plainly(client, lists, monkeypatch):
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "CACHE_DIR", nse_lists.CACHE_DIR.parent / "empty2")
    monkeypatch.setattr(nse_lists, "_download", lambda f: (_ for _ in ()).throw(LookupError("down")))
    r = client.post("/api/signals/scan", json={"scope": "midsmall", "record": False})
    assert r.status_code == 502 and "official NSE stock list" in r.json()["detail"] and "Traceback" not in r.text


def test_mid_and_small_signals_are_recorded_and_not_duplicated_like_any_other(client, lists):
    a = client.post("/api/signals/scan", json={"scope": "midsmall"}).json()
    assert a["recorded"]["new"] == 20 and len(client.get("/api/signals").json()["items"]) == 20
    b = client.post("/api/signals/scan", json={"scope": "midsmall"}).json()
    assert b["recorded"]["new"] == 0 and b["recorded"]["already_recorded"] == 20


def test_a_huge_group_is_capped_with_a_note(client, monkeypatch):
    big = csv_of([f"S{i:04d}" for i in range(450)])
    nse_lists.clear_cache()
    monkeypatch.setattr(nse_lists, "_download", lambda f: big)
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    from app.routers import signals as R
    monkeypatch.setattr(R, "MAX_SYMBOLS", 300)
    j = client.post("/api/signals/scan", json={"scope": "midsmall", "record": False}).json()
    assert j["requested"] == 300 and any("only the first 300" in n for n in j["notes"])


def test_a_one_stock_download_has_the_same_two_level_layout_as_a_batch_and_is_read_correctly():
    """Real Yahoo wraps even a single stock under its symbol (group_by='ticker'). Reading it as a flat table lost every column."""
    wrapped = pd.concat({"ONE.NS": frame([100 + 0.05 * j for j in range(60)])}, axis=1)
    assert isinstance(wrapped.columns, pd.MultiIndex)
    got = universe._slice(wrapped, "ONE.NS")
    assert got is not None and len(got) == 60 and "Close" in got.columns
    assert universe._slice(wrapped, "OTHER.NS") is None                        # asking for a different symbol finds nothing
    flat = frame([100 + 0.05 * j for j in range(60)])                          # a plain one-level table is still accepted
    assert len(universe._slice(flat, "ANY.NS")) == 60


def test_a_watchlist_of_one_stock_scans_through_the_real_download_shape(client, monkeypatch):
    monkeypatch.setattr(universe, "_yahoo_daily", lambda syms: pd.concat({s: frame([100 + 0.05 * j for j in range(120)]) for s in syms}, axis=1))
    client.post("/api/watchlist", json={"symbol": "KROSS.NS"})
    j = client.post("/api/signals/scan", json={"scope": "watchlist", "record": False}).json()
    assert j["requested"] == 1 and j["scanned"] == 1 and [s["symbol"] for s in j["signals"]] == ["KROSS.NS"]
