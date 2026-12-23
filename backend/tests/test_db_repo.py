"""Repository behaviour on a real (temp) database. Also runs against TEST_DATABASE_URL when it is set."""
import os
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from app import db
from app.db import repo
from app.db.schema import analyses, analysis_payloads, paper_trades

PARAMS = ["sqlite"] + (["external"] if os.environ.get("TEST_DATABASE_URL") else [])


@pytest.fixture(params=PARAMS)
def conn(request, monkeypatch):
    if request.param == "external":
        monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
        db.reset_engine()
        db.upgrade()
        with db.connection() as c:
            for t in ("paper_trades", "analysis_payloads", "watchlist_items", "analyses"):
                c.execute(sa.text(f"DELETE FROM {t}"))
    else:
        db.upgrade()
    with db.connection() as c:
        yield c


def result_for(symbol="KROSS.NS", close=100.0, end="2026-06-30", narrated=False):
    return {
        "meta": {"symbol": symbol, "source": "yahoo", "start": "2026-01-01", "end": end, "n_days": 120,
                 "has_ohlc": True, "has_volume": True, "has_delivery": False, "has_deals": False, "warnings": []},
        "current": {"date": end, "close": close, "state": "NEUTRAL", "stance": "WAIT", "headline": "x"},
        "risk": {"score": 40, "label": "Elevated", "components": []},
        "series": [{"date": end, "close": close}],
        "narrative": {"model": "m" if narrated else None},
    }


def add_trade(conn, owner="local", symbol="KROSS.NS", analysis_id=None, entry=100.0, day=date(2026, 6, 1), **kw):
    return repo.create_trade(conn, owner, symbol=symbol, analysis_id=analysis_id, rule_id="E1", setup={"rule": "x"},
                             entry_date=day, entry_price=entry, stop_price=kw.get("stop"), target_price=kw.get("target"),
                             quantity=kw.get("qty"), notes=None)


def test_save_and_load_roundtrip(conn):
    r = result_for(narrated=True)
    aid = repo.save_analysis(conn, "local", r, limit=50)
    assert repo.get_analysis(conn, "local", aid) == {**r, "analysis_id": aid}
    (row,) = repo.list_analyses(conn, "local")
    assert row["id"] == aid and row["narrated"] is True and row["risk_label"] == "Elevated"
    assert row["range_end"] == date(2026, 6, 30) and row["created_at"].tzinfo is not None
    assert conn.execute(sa.select(analysis_payloads.c.schema_version)).scalar() == 1


def test_list_filters_symbol_and_orders_newest_first(conn):
    t0 = datetime(2026, 7, 1, tzinfo=timezone.utc)
    a = repo.save_analysis(conn, "local", result_for("AAA"), limit=50, now=t0)
    b = repo.save_analysis(conn, "local", result_for("BBB"), limit=50, now=t0 + timedelta(minutes=1))
    c = repo.save_analysis(conn, "local", result_for("AAA"), limit=50, now=t0 + timedelta(minutes=2))
    assert [r["id"] for r in repo.list_analyses(conn, "local")] == [c, b, a]
    assert [r["id"] for r in repo.list_analyses(conn, "local", symbols=["AAA"])] == [c, a]
    assert len(repo.list_analyses(conn, "local", limit=2)) == 2


def test_owner_isolation(conn):
    aid = repo.save_analysis(conn, "alice", result_for(), limit=50)
    wid = repo.add_watch(conn, "alice", "AAPL", None)[0]["id"]
    tid = add_trade(conn, owner="alice", analysis_id=aid)["id"]
    assert repo.list_analyses(conn, "bob") == []
    assert repo.get_analysis(conn, "bob", aid) is None
    assert repo.delete_analysis(conn, "bob", aid) is False
    assert repo.list_watchlist(conn, "bob") == [] and repo.get_watch(conn, "bob", wid) is None
    assert repo.delete_watch(conn, "bob", wid) is False
    assert repo.update_watch_note(conn, "bob", wid, "hi") is None
    assert repo.get_trade(conn, "bob", tid) is None and repo.list_trades(conn, "bob") == []
    assert repo.delete_trade(conn, "bob", tid) is False
    assert repo.trades_summary(conn, "bob")["open_n"] == 0
    assert repo.analysis_exists(conn, "bob", aid) is False
    assert repo.get_analysis(conn, "alice", aid) is not None and repo.get_trade(conn, "alice", tid) is not None
    assert repo.add_watch(conn, "bob", "AAPL", None)[1] is True  # same symbol, different owner: allowed


def test_pruning_keeps_newest_and_open_trade_analyses(conn):
    t0 = datetime(2026, 7, 1, tzinfo=timezone.utc)
    ids = [repo.save_analysis(conn, "local", result_for(close=100 + i), limit=100, now=t0 + timedelta(minutes=i))
           for i in range(6)]
    add_trade(conn, analysis_id=ids[0])  # an open trade pins the oldest
    closed = add_trade(conn, analysis_id=ids[1])
    repo.close_trade(conn, "local", closed["id"], exit_date=date(2026, 6, 20), exit_price=110.0,
                     exit_reason="target", notes=None)
    repo.prune_analyses(conn, "local", 3)
    kept = {r["id"] for r in repo.list_analyses(conn, "local")}
    assert kept == {ids[0], ids[3], ids[4], ids[5]}  # newest 3 + the one an OPEN trade needs; a closed trade does not pin


def test_save_prunes_with_limit(conn):
    t0 = datetime(2026, 7, 1, tzinfo=timezone.utc)
    for i in range(5):
        repo.save_analysis(conn, "local", result_for(), limit=3, now=t0 + timedelta(minutes=i))
    assert len(repo.list_analyses(conn, "local")) == 3


def test_pruning_is_per_owner(conn):
    for _ in range(3):
        repo.save_analysis(conn, "bob", result_for(), limit=50)
    for _ in range(4):
        repo.save_analysis(conn, "alice", result_for(), limit=2)
    assert len(repo.list_analyses(conn, "bob")) == 3 and len(repo.list_analyses(conn, "alice")) == 2


def test_delete_cascades_payload_and_nulls_trade_link(conn):
    aid = repo.save_analysis(conn, "local", result_for(), limit=50)
    tid = add_trade(conn, analysis_id=aid)["id"]
    assert repo.delete_analysis(conn, "local", aid) is True
    assert conn.execute(sa.select(sa.func.count()).select_from(analysis_payloads)).scalar() == 0
    assert conn.execute(sa.select(sa.func.count()).select_from(analyses)).scalar() == 0
    t = repo.get_trade(conn, "local", tid)
    assert t is not None and t["analysis_id"] is None and t["setup"] == {"rule": "x"}


def test_watchlist_idempotent_and_latest_snapshot(conn):
    item, created = repo.add_watch(conn, "local", "KROSS.NS", "note")
    assert created and item["latest"] is None and item["note"] == "note"
    again, created = repo.add_watch(conn, "local", "KROSS.NS", "other")
    assert not created and again["id"] == item["id"] and again["note"] == "note"
    t0 = datetime(2026, 7, 1, tzinfo=timezone.utc)
    repo.save_analysis(conn, "local", result_for(close=90), limit=50, now=t0)
    newest = repo.save_analysis(conn, "local", result_for(close=95), limit=50, now=t0 + timedelta(hours=1))
    (w,) = repo.list_watchlist(conn, "local")
    assert w["latest"]["analysis_id"] == newest and w["latest"]["last_close"] == 95.0
    assert w["latest"]["as_of"] == date(2026, 6, 30) and w["latest"]["analyzed_at"].tzinfo is not None
    assert repo.update_watch_note(conn, "local", item["id"], None)["note"] is None
    assert repo.delete_watch(conn, "local", item["id"]) is True and repo.list_watchlist(conn, "local") == []


def test_trade_computed_fields_open_and_closed(conn):
    repo.save_analysis(conn, "local", result_for(close=110.0, end="2026-06-30"), limit=50)
    t = add_trade(conn, entry=100.0, qty=10, stop=90, target=130)
    assert t["last_close"] == 110.0 and t["last_close_as_of"] == date(2026, 6, 30)
    assert t["ret_pct"] == 10.0 and t["pnl"] == 100.0 and t["held_days"] >= 29
    closed = repo.close_trade(conn, "local", t["id"], exit_date=date(2026, 6, 11), exit_price=95.0,
                              exit_reason="stop", notes="oops")
    assert closed["status"] == "closed" and closed["ret_pct"] == -5.0 and closed["pnl"] == -50.0
    assert closed["held_days"] == 10 and closed["notes"] == "oops"


def test_trade_without_analysis_has_null_prices(conn):
    t = add_trade(conn, symbol="NOPE", entry=50.0, qty=2)
    assert t["last_close"] is None and t["ret_pct"] is None and t["pnl"] is None


def test_trade_list_order_and_summary(conn):
    a = add_trade(conn, day=date(2026, 6, 1))
    b = add_trade(conn, day=date(2026, 6, 10))
    c = add_trade(conn, day=date(2026, 5, 1))
    d = add_trade(conn, day=date(2026, 5, 2), entry=200.0)
    repo.close_trade(conn, "local", c["id"], exit_date=date(2026, 5, 10), exit_price=110.0, exit_reason="target", notes=None)
    repo.close_trade(conn, "local", d["id"], exit_date=date(2026, 5, 20), exit_price=180.0, exit_reason="stop", notes=None)
    assert [t["id"] for t in repo.list_trades(conn, "local")] == [b["id"], a["id"], d["id"], c["id"]]
    assert [t["id"] for t in repo.list_trades(conn, "local", "closed")] == [d["id"], c["id"]]
    assert [t["id"] for t in repo.list_trades(conn, "local", "open")] == [b["id"], a["id"]]
    s = repo.trades_summary(conn, "local")
    assert s == {"open_n": 2, "closed_n": 2, "wins": 1, "win_rate": 0.5, "median_ret": 0.0, "avg_ret": 0.0, "worst": -10.0}


def test_summary_empty_is_null(conn):
    assert repo.trades_summary(conn, "local") == {"open_n": 0, "closed_n": 0, "wins": 0, "win_rate": None,
                                                  "median_ret": None, "avg_ret": None, "worst": None}


def test_db_constraints_reject_bad_rows(conn):
    now = datetime.now(timezone.utc)
    base = dict(id="x", owner_id="local", symbol="A", entry_date=date(2026, 1, 1), entry_price=1.0,
                created_at=now, updated_at=now, status="open")
    for bad in (
        dict(status="closed"),
        dict(entry_price=0),
        dict(exit_price=-1.0),
        dict(status="nope"),
        dict(status="closed", exit_date=date(2026, 1, 2), exit_price=1.0, exit_reason="weird"),
    ):
        with pytest.raises(sa.exc.IntegrityError):
            with conn.begin_nested():
                conn.execute(paper_trades.insert().values(**{**base, **bad}))
