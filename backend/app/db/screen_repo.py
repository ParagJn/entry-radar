"""Saved screens. Every function takes a Connection and the owner_id, and filters on it."""
from __future__ import annotations

import json
from datetime import date

import sqlalchemy as sa
from sqlalchemy import Connection

from .repo import aware, new_id, utcnow
from .schema import screen_run_payloads, screen_runs

SCHEMA_VERSION = 1
LIST_COLS = ("id", "prompt", "title", "source", "universe_label", "matched", "screened", "requested", "n_symbols", "prices_used", "as_of", "created_at")
_CHUNK = 400


def _light(response: dict, tv_symbols: list[str], prompt: str | None) -> dict:
    note = response.get("universe_note") or {}
    as_of = response.get("as_of")
    try:
        as_of_d = date.fromisoformat(str(as_of)[:10]) if as_of else None
    except ValueError:
        as_of_d = None
    return {
        "prompt": (prompt or "").strip()[:500] or None,
        "title": str(response.get("title") or "Your screen")[:80],
        "source": "ai" if response.get("source") == "ai" else "manual",
        "universe_label": str(note.get("label") or "")[:80],
        "matched": int(response.get("matched") or 0),
        "screened": int(response.get("screened") or 0),
        "requested": int(response.get("requested") or 0),
        "n_symbols": len(tv_symbols),
        "prices_used": bool(response.get("prices_used", True)),
        "as_of": as_of_d,
    }


def save_run(conn: Connection, owner_id: str, *, prompt: str | None, response: dict, tv_symbols: list[str], limit: int) -> str:
    """Store the list row plus the full response, then prune old ones. Returns the new id."""
    light = _light(response, tv_symbols, prompt)
    rid = new_id()
    conn.execute(screen_runs.insert().values(id=rid, owner_id=owner_id, created_at=utcnow(), **light))
    conn.execute(screen_run_payloads.insert().values(run_id=rid, schema_version=SCHEMA_VERSION, response=response, tv_symbols=list(tv_symbols)))
    prune_runs(conn, owner_id, limit)
    return rid


def prune_runs(conn: Connection, owner_id: str, limit: int) -> int:
    ids = list(conn.execute(
        sa.select(screen_runs.c.id).where(screen_runs.c.owner_id == owner_id)
        .order_by(screen_runs.c.created_at.desc(), screen_runs.c.id.desc())
    ).scalars())
    old = ids[limit:]
    for i in range(0, len(old), _CHUNK):
        conn.execute(screen_runs.delete().where(screen_runs.c.owner_id == owner_id, screen_runs.c.id.in_(old[i:i + _CHUNK])))
    return len(old)


def _row(r) -> dict:
    d = {k: r._mapping[k] for k in LIST_COLS}
    d["created_at"] = aware(d["created_at"])
    return d


def list_runs(conn: Connection, owner_id: str, *, limit: int = 30) -> list[dict]:
    q = (sa.select(*[screen_runs.c[c] for c in LIST_COLS]).where(screen_runs.c.owner_id == owner_id)
         .order_by(screen_runs.c.created_at.desc(), screen_runs.c.id.desc()).limit(limit))
    return [_row(r) for r in conn.execute(q)]


def _json(v):
    return json.loads(v) if isinstance(v, str) else v   # defensive: some drivers hand JSON back as text


def get_run(conn: Connection, owner_id: str, run_id: str) -> dict | None:
    """{**list columns, response, tv_symbols} or None (also None for another owner's run)."""
    row = conn.execute(
        sa.select(*[screen_runs.c[c] for c in LIST_COLS], screen_run_payloads.c.response, screen_run_payloads.c.tv_symbols)
        .select_from(screen_runs.join(screen_run_payloads, screen_run_payloads.c.run_id == screen_runs.c.id))
        .where(screen_runs.c.id == run_id, screen_runs.c.owner_id == owner_id)
    ).first()
    if row is None:
        return None
    d = _row(row)
    d["response"] = _json(row._mapping["response"])
    d["tv_symbols"] = _json(row._mapping["tv_symbols"])
    return d


def delete_run(conn: Connection, owner_id: str, run_id: str) -> bool:
    return conn.execute(screen_runs.delete().where(screen_runs.c.id == run_id, screen_runs.c.owner_id == owner_id)).rowcount > 0
