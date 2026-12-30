"""The signal ledger. Every function takes a Connection and the owner_id, and filters on it."""
from __future__ import annotations

import json
from datetime import date

import sqlalchemy as sa
from sqlalchemy import Connection

from .repo import aware, new_id, utcnow
from .schema import signals

COLS = ("id", "symbol", "name", "rule_id", "rule_name", "signal_date", "ref_price", "stop", "targets", "ceiling", "bt_n", "bt_win_rate",
        "bt_thin", "status", "entry_date", "entry_price", "exit_date", "exit_price", "exit_reason", "ret_pct", "last_close", "last_date",
        "created_at", "updated_at")
TRACK_COLS = ("status", "entry_date", "entry_price", "exit_date", "exit_price", "exit_reason", "ret_pct", "last_close", "last_date")
DATE_COLS = ("signal_date", "entry_date", "exit_date", "last_date")


def _d(v):
    return date.fromisoformat(v) if isinstance(v, str) and v else v


def _row(r) -> dict:
    d = {k: r._mapping[k] for k in COLS}
    if isinstance(d["targets"], str):
        d["targets"] = json.loads(d["targets"])
    for k in ("created_at", "updated_at"):
        d[k] = aware(d[k])
    return d


def add_signal(conn: Connection, owner_id: str, sig: dict) -> str | None:
    """Record a signal. Returns its id, or None if that stock, rule and day is already in the ledger."""
    exists = conn.execute(sa.select(signals.c.id).where(
        signals.c.owner_id == owner_id, signals.c.symbol == sig["symbol"], signals.c.rule_id == sig["rule_id"],
        signals.c.signal_date == _d(sig["signal_date"]))).first()
    if exists:
        return None
    sid, now = new_id(), utcnow()
    try:
        with conn.begin_nested():        # savepoint: a lost race on the unique key must not poison the whole request
            conn.execute(signals.insert().values(
                id=sid, owner_id=owner_id, symbol=sig["symbol"], name=sig.get("name"), rule_id=sig["rule_id"], rule_name=sig["rule_name"],
                signal_date=_d(sig["signal_date"]), ref_price=sig["ref_price"], stop=sig.get("stop"), targets=list(sig.get("targets") or []),
                ceiling=sig.get("ceiling"), bt_n=sig.get("bt_n", 0), bt_win_rate=sig.get("bt_win_rate"), bt_thin=bool(sig.get("bt_thin", True)),
                status="pending", created_at=now, updated_at=now))
    except sa.exc.IntegrityError:
        return None
    return sid


def recently_signalled(conn: Connection, owner_id: str, symbol: str, rule_id: str, since: str) -> bool:
    """Was this rule already recorded for this stock on or after `since`? (Stops the same setup being logged day after day.)"""
    return conn.execute(sa.select(signals.c.id).where(
        signals.c.owner_id == owner_id, signals.c.symbol == symbol, signals.c.rule_id == rule_id,
        signals.c.signal_date >= _d(since))).first() is not None


def list_signals(conn: Connection, owner_id: str, *, status: list[str] | None = None, limit: int = 200) -> list[dict]:
    q = sa.select(*[signals.c[c] for c in COLS]).where(signals.c.owner_id == owner_id)
    if status:
        q = q.where(signals.c.status.in_(status))
    q = q.order_by(signals.c.signal_date.desc(), signals.c.created_at.desc(), signals.c.id.desc()).limit(limit)
    return [_row(r) for r in conn.execute(q)]


def get_signal(conn: Connection, owner_id: str, signal_id: str) -> dict | None:
    r = conn.execute(sa.select(*[signals.c[c] for c in COLS]).where(signals.c.id == signal_id, signals.c.owner_id == owner_id)).first()
    return _row(r) if r else None


def update_tracking(conn: Connection, owner_id: str, signal_id: str, fields: dict) -> None:
    vals = {k: (_d(v) if k in DATE_COLS else v) for k, v in fields.items() if k in TRACK_COLS}
    if vals:
        conn.execute(signals.update().where(signals.c.id == signal_id, signals.c.owner_id == owner_id).values(updated_at=utcnow(), **vals))


def delete_signal(conn: Connection, owner_id: str, signal_id: str) -> bool:
    return conn.execute(signals.delete().where(signals.c.id == signal_id, signals.c.owner_id == owner_id)).rowcount > 0


def closed_returns(conn: Connection, owner_id: str) -> list[float]:
    return [float(x) for x in conn.execute(sa.select(signals.c.ret_pct).where(
        signals.c.owner_id == owner_id, signals.c.status == "closed", signals.c.ret_pct.is_not(None))).scalars()]
