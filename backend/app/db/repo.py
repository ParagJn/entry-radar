"""All queries (SQLAlchemy Core). Every function takes a Connection and the owner_id, and filters on it."""
from __future__ import annotations

import json
import statistics
import uuid
from datetime import date, datetime, timezone
from typing import Any, Iterable

import sqlalchemy as sa
from sqlalchemy import Connection

from .schema import analyses, analysis_payloads, paper_trades, price_quotes, watchlist_items

SCHEMA_VERSION = 1
SUMMARY_COLS = (
    "id", "symbol", "source", "range_start", "range_end", "n_days", "last_close", "stance", "state",
    "risk_score", "risk_label", "has_delivery", "has_deals", "narrated", "created_at",
)
_CHUNK = 400


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite hands timestamps back without a zone; everything we store is UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _chunks(items: list, n: int = _CHUNK) -> Iterable[list]:
    for i in range(0, len(items), n):
        yield items[i:i + n]


# --- analyses -------------------------------------------------------------------------------------
def summary_from_result(result: dict) -> dict:
    """Light columns from a finished analysis result. Raises KeyError/ValueError/TypeError if it is malformed."""
    meta, cur, risk = result["meta"], result["current"], result["risk"]
    narrative = result.get("narrative")
    return {
        "symbol": str(meta["symbol"])[:32],
        "source": str(meta["source"]),
        "range_start": date.fromisoformat(meta["start"]),
        "range_end": date.fromisoformat(meta["end"]),
        "n_days": int(meta["n_days"]),
        "last_close": float(cur["close"]),
        "stance": str(cur["stance"])[:16],
        "state": str(cur["state"])[:16],
        "risk_score": int(risk["score"]),
        "risk_label": str(risk["label"])[:16],
        "has_delivery": bool(meta.get("has_delivery")),
        "has_deals": bool(meta.get("has_deals")),
        "narrated": bool(isinstance(narrative, dict) and narrative.get("model")),
    }


def save_analysis(conn: Connection, owner_id: str, result: dict, *, limit: int, now: datetime | None = None) -> str:
    """Store the light row plus the full result, then prune old history. Returns the new id."""
    light = summary_from_result(result)
    aid = new_id()
    conn.execute(analyses.insert().values(id=aid, owner_id=owner_id, created_at=now or utcnow(), **light))
    conn.execute(analysis_payloads.insert().values(analysis_id=aid, schema_version=SCHEMA_VERSION, result=result))
    prune_analyses(conn, owner_id, limit)
    return aid


def prune_analyses(conn: Connection, owner_id: str, limit: int) -> int:
    """Keep the newest `limit` analyses, plus any an OPEN practice trade still points at."""
    ids = list(conn.execute(
        sa.select(analyses.c.id).where(analyses.c.owner_id == owner_id)
        .order_by(analyses.c.created_at.desc(), analyses.c.id.desc())
    ).scalars())
    old = ids[limit:]
    if not old:
        return 0
    pinned: set[str] = set()
    for part in _chunks(old):
        pinned.update(conn.execute(
            sa.select(paper_trades.c.analysis_id).where(
                paper_trades.c.owner_id == owner_id,
                paper_trades.c.status == "open",
                paper_trades.c.analysis_id.in_(part),
            )
        ).scalars())
    doomed = [i for i in old if i not in pinned]
    for part in _chunks(doomed):
        conn.execute(analyses.delete().where(analyses.c.owner_id == owner_id, analyses.c.id.in_(part)))
    return len(doomed)


def _summary(row) -> dict:
    d = {k: row._mapping[k] for k in SUMMARY_COLS}
    d["created_at"] = aware(d["created_at"])
    return d


def list_analyses(conn: Connection, owner_id: str, *, symbols: list[str] | None = None, limit: int = 30) -> list[dict]:
    q = sa.select(*[analyses.c[c] for c in SUMMARY_COLS]).where(analyses.c.owner_id == owner_id)
    if symbols:
        q = q.where(analyses.c.symbol.in_(symbols))
    q = q.order_by(analyses.c.created_at.desc(), analyses.c.id.desc()).limit(limit)
    return [_summary(r) for r in conn.execute(q)]


def get_analysis(conn: Connection, owner_id: str, analysis_id: str) -> dict | None:
    """The stored result plus `analysis_id`, or None."""
    row = conn.execute(
        sa.select(analysis_payloads.c.result)
        .select_from(analysis_payloads.join(analyses, analyses.c.id == analysis_payloads.c.analysis_id))
        .where(analyses.c.id == analysis_id, analyses.c.owner_id == owner_id)
    ).first()
    if row is None:
        return None
    result = row[0]
    if isinstance(result, str):  # defensive: some drivers hand JSON back as text
        result = json.loads(result)
    return {**result, "analysis_id": analysis_id}


def analysis_exists(conn: Connection, owner_id: str, analysis_id: str) -> bool:
    return conn.execute(
        sa.select(analyses.c.id).where(analyses.c.id == analysis_id, analyses.c.owner_id == owner_id)
    ).first() is not None


def delete_analysis(conn: Connection, owner_id: str, analysis_id: str) -> bool:
    res = conn.execute(analyses.delete().where(analyses.c.id == analysis_id, analyses.c.owner_id == owner_id))
    return res.rowcount > 0


def latest_by_symbol(conn: Connection, owner_id: str, symbols: list[str]) -> dict[str, dict]:
    """Newest saved analysis for each symbol: {symbol: summary}."""
    out: dict[str, dict] = {}
    if not symbols:
        return out
    for part in _chunks(sorted(set(symbols))):
        rows = conn.execute(
            sa.select(*[analyses.c[c] for c in SUMMARY_COLS])
            .where(analyses.c.owner_id == owner_id, analyses.c.symbol.in_(part))
            .order_by(analyses.c.created_at.desc(), analyses.c.id.desc())
        )
        for r in rows:
            out.setdefault(r._mapping["symbol"], _summary(r))
    return out


# --- watchlist --------------------------------------------------------------------------------------
def _quotes_for(conn: Connection, symbols: list[str]) -> dict[str, dict]:
    """Latest refreshed close per symbol, from the shared price_quotes table."""
    if not symbols:
        return {}
    out = {}
    for r in conn.execute(sa.select(price_quotes).where(price_quotes.c.symbol.in_(symbols))):
        m = r._mapping
        out[m["symbol"]] = {"price": round(m["price_paise"] / 100, 2), "as_of": m["as_of"],
                            "source": m["source"], "fetched_at": aware(m["fetched_at"])}
    return out


def _watch(row, latest: dict | None, quote: dict | None = None) -> dict:
    m = row._mapping
    snap = None
    if latest:
        snap = {
            "analysis_id": latest["id"], "as_of": latest["range_end"], "last_close": latest["last_close"],
            "stance": latest["stance"], "state": latest["state"], "risk_score": latest["risk_score"],
            "risk_label": latest["risk_label"], "analyzed_at": latest["created_at"],
        }
    return {"id": m["id"], "symbol": m["symbol"], "note": m["note"], "created_at": aware(m["created_at"]), "latest": snap, "quote": quote}


def list_watchlist(conn: Connection, owner_id: str) -> list[dict]:
    rows = conn.execute(
        sa.select(watchlist_items).where(watchlist_items.c.owner_id == owner_id)
        .order_by(watchlist_items.c.created_at.desc(), watchlist_items.c.id.desc())
    ).all()
    syms = [r._mapping["symbol"] for r in rows]
    latest = latest_by_symbol(conn, owner_id, syms)
    quotes = _quotes_for(conn, syms)
    return [_watch(r, latest.get(r._mapping["symbol"]), quotes.get(r._mapping["symbol"])) for r in rows]


def get_watch(conn: Connection, owner_id: str, item_id: str) -> dict | None:
    row = conn.execute(
        sa.select(watchlist_items).where(watchlist_items.c.id == item_id, watchlist_items.c.owner_id == owner_id)
    ).first()
    if row is None:
        return None
    sym = row._mapping["symbol"]
    return _watch(row, latest_by_symbol(conn, owner_id, [sym]).get(sym), _quotes_for(conn, [sym]).get(sym))


def _watch_by_symbol(conn: Connection, owner_id: str, symbol: str) -> dict | None:
    row = conn.execute(
        sa.select(watchlist_items.c.id).where(watchlist_items.c.owner_id == owner_id, watchlist_items.c.symbol == symbol)
    ).first()
    return get_watch(conn, owner_id, row[0]) if row else None


def add_watch(conn: Connection, owner_id: str, symbol: str, note: str | None) -> tuple[dict, bool]:
    """Returns (item, created). Adding a symbol that is already there returns the existing item."""
    existing = _watch_by_symbol(conn, owner_id, symbol)
    if existing:
        return existing, False
    item_id = new_id()
    try:
        with conn.begin_nested():  # savepoint, so a lost race does not poison the surrounding transaction
            conn.execute(watchlist_items.insert().values(
                id=item_id, owner_id=owner_id, symbol=symbol, note=note, created_at=utcnow()))
    except sa.exc.IntegrityError:
        existing = _watch_by_symbol(conn, owner_id, symbol)
        if existing:
            return existing, False
        raise
    return get_watch(conn, owner_id, item_id), True  # type: ignore[return-value]


def update_watch_note(conn: Connection, owner_id: str, item_id: str, note: str | None) -> dict | None:
    res = conn.execute(
        watchlist_items.update().where(watchlist_items.c.id == item_id, watchlist_items.c.owner_id == owner_id).values(note=note)
    )
    return get_watch(conn, owner_id, item_id) if res.rowcount else None


def delete_watch(conn: Connection, owner_id: str, item_id: str) -> bool:
    res = conn.execute(
        watchlist_items.delete().where(watchlist_items.c.id == item_id, watchlist_items.c.owner_id == owner_id))
    return res.rowcount > 0


# --- practice journal -------------------------------------------------------------------------------
TRADE_COLS = (
    "id", "symbol", "analysis_id", "rule_id", "setup", "entry_date", "entry_price", "stop_price", "target_price",
    "quantity", "status", "exit_date", "exit_price", "exit_reason", "notes", "created_at", "updated_at",
)


def _r2(x: float | None) -> float | None:
    return None if x is None else round(float(x), 2)


def decorate_trade(row, latest: dict | None, today: date | None = None) -> dict:
    """Stored columns plus ret_pct, pnl, last_close, last_close_as_of, held_days."""
    t = {k: row._mapping[k] for k in TRADE_COLS}
    if isinstance(t["setup"], str):
        t["setup"] = json.loads(t["setup"])
    t["created_at"], t["updated_at"] = aware(t["created_at"]), aware(t["updated_at"])
    t["last_close"] = latest["last_close"] if latest else None
    t["last_close_as_of"] = latest["range_end"] if latest else None
    closed = t["status"] == "closed"
    price = t["exit_price"] if closed else t["last_close"]
    entry = t["entry_price"]
    t["ret_pct"] = _r2((price / entry - 1.0) * 100.0) if price is not None else None
    t["pnl"] = _r2((price - entry) * t["quantity"]) if price is not None and t["quantity"] is not None else None
    end = t["exit_date"] if closed else (today or utcnow().date())
    t["held_days"] = max(0, (end - t["entry_date"]).days)
    return t


def _decorate_many(conn: Connection, owner_id: str, rows: list) -> list[dict]:
    latest = latest_by_symbol(conn, owner_id, [r._mapping["symbol"] for r in rows])
    return [decorate_trade(r, latest.get(r._mapping["symbol"])) for r in rows]


def create_trade(conn: Connection, owner_id: str, **f: Any) -> dict:
    now = utcnow()
    tid = new_id()
    conn.execute(paper_trades.insert().values(id=tid, owner_id=owner_id, status="open", created_at=now, updated_at=now, **f))
    return get_trade(conn, owner_id, tid)  # type: ignore[return-value]


def get_trade(conn: Connection, owner_id: str, trade_id: str) -> dict | None:
    row = conn.execute(
        sa.select(paper_trades).where(paper_trades.c.id == trade_id, paper_trades.c.owner_id == owner_id)).first()
    return _decorate_many(conn, owner_id, [row])[0] if row else None


def list_trades(conn: Connection, owner_id: str, status: str | None = None) -> list[dict]:
    """Open trades first (newest entry first), then closed ones (most recently closed first)."""
    q = sa.select(paper_trades).where(paper_trades.c.owner_id == owner_id)
    if status:
        q = q.where(paper_trades.c.status == status)
    rows = conn.execute(q).all()
    out = _decorate_many(conn, owner_id, rows)
    far_past = date.min
    out.sort(key=lambda t: (
        t["status"] != "open",
        -(t["entry_date"] if t["status"] == "open" else (t["exit_date"] or far_past)).toordinal(),
        t["id"],
    ))
    return out


def close_trade(conn: Connection, owner_id: str, trade_id: str, *, exit_date: date, exit_price: float,
                exit_reason: str, notes: str | None) -> dict:
    values: dict[str, Any] = dict(status="closed", exit_date=exit_date, exit_price=exit_price,
                                  exit_reason=exit_reason, updated_at=utcnow())
    if notes is not None:
        values["notes"] = notes
    conn.execute(paper_trades.update().where(paper_trades.c.id == trade_id, paper_trades.c.owner_id == owner_id).values(**values))
    return get_trade(conn, owner_id, trade_id)  # type: ignore[return-value]


def update_trade(conn: Connection, owner_id: str, trade_id: str, changes: dict) -> dict:
    conn.execute(
        paper_trades.update().where(paper_trades.c.id == trade_id, paper_trades.c.owner_id == owner_id)
        .values(updated_at=utcnow(), **changes))
    return get_trade(conn, owner_id, trade_id)  # type: ignore[return-value]


def delete_trade(conn: Connection, owner_id: str, trade_id: str) -> bool:
    res = conn.execute(paper_trades.delete().where(paper_trades.c.id == trade_id, paper_trades.c.owner_id == owner_id))
    return res.rowcount > 0


def trades_summary(conn: Connection, owner_id: str) -> dict:
    """win_rate is a 0..1 fraction (like the back-test); returns are percent. Null when nothing is closed."""
    rows = conn.execute(
        sa.select(paper_trades.c.status, paper_trades.c.entry_price, paper_trades.c.exit_price)
        .where(paper_trades.c.owner_id == owner_id)
    ).all()
    open_n = sum(1 for r in rows if r.status == "open")
    rets = [(r.exit_price / r.entry_price - 1.0) * 100.0 for r in rows if r.status == "closed"]
    out: dict[str, Any] = {"open_n": open_n, "closed_n": len(rets), "wins": 0, "win_rate": None,
                           "median_ret": None, "avg_ret": None, "worst": None}
    if rets:
        wins = sum(1 for x in rets if x > 0)
        out.update(wins=wins, win_rate=round(wins / len(rets), 3), median_ret=round(statistics.median(rets), 2),
                   avg_ret=round(sum(rets) / len(rets), 2), worst=round(min(rets), 2))
    return out
