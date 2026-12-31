"""Live mode queries (SQLAlchemy Core). Every owner table query filters on owner_id. Money is integer paise."""
from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Connection

from ..portfolio.fifo import LedgerError, simulate
from ..portfolio.money import paise_to_rupees as R
from ..portfolio.tax import TaxSettings
from .repo import aware, new_id, utcnow
from .schema import live_txns, price_quotes, tax_carry_forward, tax_settings

SETTING_COLS = ("holding_months", "stcg_rate_bp", "ltcg_rate_bp", "ltcg_exemption_paise", "cess_bp", "surcharge_bp")
RATE_COLS = ("stcg_rate_bp", "ltcg_rate_bp", "cess_bp", "surcharge_bp")
DEFAULTS = TaxSettings()


# --- transactions -----------------------------------------------------------------------------------
def _txn(row) -> dict:
    """Stored row as a plain dict (paise); timestamps tz-aware, JSON decoded."""
    m = dict(row._mapping)
    m["created_at"], m["updated_at"] = aware(m["created_at"]), aware(m["updated_at"])
    if isinstance(m.get("setup"), str):
        m["setup"] = json.loads(m["setup"])
    return m


def txn_json(t: dict) -> dict:
    """API shape (rupees)."""
    return {
        "id": t["id"], "symbol": t["symbol"], "side": t["side"], "txn_date": t["txn_date"], "quantity": t["quantity"],
        "price": R(t["price_paise"]), "fees": R(t["fees_paise"]), "stt": R(t["stt_paise"]),
        "amount": R(t["quantity"] * t["price_paise"]), "rule_id": t["rule_id"], "analysis_id": t["analysis_id"],
        "stop_price": R(t["stop_paise"]), "target_price": R(t["target_paise"]), "setup": t["setup"],
        "notes": t["notes"], "created_at": t["created_at"], "updated_at": t["updated_at"],
    }


def get_txn(conn: Connection, owner_id: str, txn_id: str) -> dict | None:
    row = conn.execute(sa.select(live_txns).where(live_txns.c.id == txn_id, live_txns.c.owner_id == owner_id)).first()
    return _txn(row) if row else None


def list_txns(conn: Connection, owner_id: str, symbol: str | None = None) -> list[dict]:
    """Newest first."""
    q = sa.select(live_txns).where(live_txns.c.owner_id == owner_id)
    if symbol:
        q = q.where(live_txns.c.symbol == symbol)
    rows = [_txn(r) for r in conn.execute(q)]
    rows.sort(key=lambda t: (t["txn_date"], t["created_at"], t["id"]), reverse=True)
    return rows


def symbol_txns(conn: Connection, owner_id: str, symbol: str) -> list[dict]:
    return list_txns(conn, owner_id, symbol)


def _validate(rows: list[dict], holding_months: int) -> None:
    simulate(rows, holding_months)  # raises LedgerError


def create_txn(conn: Connection, owner_id: str, f: dict, holding_months: int) -> dict:
    """Insert after replaying the whole symbol with the new row included. LedgerError (nothing written) if impossible."""
    now = utcnow()
    row = {"id": new_id(), "owner_id": owner_id, "created_at": now, "updated_at": now, **f}
    _validate(symbol_txns(conn, owner_id, f["symbol"]) + [row], holding_months)
    # A missing setup must be SQL NULL (not the JSON value null) so the 'sells carry no plan' check holds everywhere.
    values = {**row, "setup": row["setup"] if row.get("setup") is not None else sa.null()}
    conn.execute(live_txns.insert().values(**values))
    return get_txn(conn, owner_id, row["id"])  # type: ignore[return-value]


def update_txn(conn: Connection, owner_id: str, current: dict, changes: dict, holding_months: int) -> dict:
    merged = {**current, **changes}
    others = [t for t in symbol_txns(conn, owner_id, current["symbol"]) if t["id"] != current["id"]]
    _validate(others + [merged], holding_months)
    conn.execute(live_txns.update().where(live_txns.c.id == current["id"], live_txns.c.owner_id == owner_id)
                 .values(updated_at=utcnow(), **changes))
    return get_txn(conn, owner_id, current["id"])  # type: ignore[return-value]


def delete_txn(conn: Connection, owner_id: str, current: dict, holding_months: int) -> None:
    others = [t for t in symbol_txns(conn, owner_id, current["symbol"]) if t["id"] != current["id"]]
    try:
        _validate(others, holding_months)
    except LedgerError:
        raise LedgerError("A later sale uses these shares, so this purchase cannot be deleted. "
                          "Delete or change that sale first.") from None
    conn.execute(live_txns.delete().where(live_txns.c.id == current["id"], live_txns.c.owner_id == owner_id))


# --- price quotes (market data, shared) -------------------------------------------------------------
def get_quotes(conn: Connection, symbols: list[str] | None = None) -> dict[str, dict]:
    q = sa.select(price_quotes)
    if symbols is not None:
        if not symbols:
            return {}
        q = q.where(price_quotes.c.symbol.in_(symbols))
    out = {}
    for r in conn.execute(q):
        m = dict(r._mapping)
        m["fetched_at"] = aware(m["fetched_at"])
        out[m["symbol"]] = m
    return out


def upsert_quote(conn: Connection, symbol: str, price_paise: int, as_of: date, source: str, *,
                 prev_price_paise: int | None = None, prev_as_of: date | None = None) -> None:
    """Portable upsert (no dialect-specific syntax): update, and insert if nothing was updated.
    A typed-in (manual) price carries no previous close: nobody knows what yesterday's was, so none is shown for it."""
    if source != "yahoo":
        prev_price_paise = prev_as_of = None
    vals = dict(price_paise=price_paise, as_of=as_of, source=source, fetched_at=utcnow(), prev_price_paise=prev_price_paise, prev_as_of=prev_as_of)
    res = conn.execute(price_quotes.update().where(price_quotes.c.symbol == symbol).values(**vals))
    if res.rowcount == 0:
        try:
            with conn.begin_nested():
                conn.execute(price_quotes.insert().values(symbol=symbol, **vals))
        except sa.exc.IntegrityError:  # another request inserted it first
            conn.execute(price_quotes.update().where(price_quotes.c.symbol == symbol).values(**vals))


# --- tax settings -----------------------------------------------------------------------------------
def get_settings_row(conn: Connection, owner_id: str) -> dict:
    """Settings row, created lazily with the defaults."""
    row = conn.execute(sa.select(tax_settings).where(tax_settings.c.owner_id == owner_id)).first()
    if row is None:
        vals = {c: getattr(DEFAULTS, c) for c in SETTING_COLS}
        try:
            with conn.begin_nested():
                conn.execute(tax_settings.insert().values(owner_id=owner_id, confirmed_on=None, updated_at=utcnow(), **vals))
        except sa.exc.IntegrityError:
            pass
        row = conn.execute(sa.select(tax_settings).where(tax_settings.c.owner_id == owner_id)).first()
    m = dict(row._mapping)  # type: ignore[union-attr]
    m["updated_at"] = aware(m["updated_at"])
    return m


def get_settings(conn: Connection, owner_id: str) -> TaxSettings:
    m = get_settings_row(conn, owner_id)
    return TaxSettings(confirmed_on=m["confirmed_on"], **{c: m[c] for c in SETTING_COLS})


def update_settings(conn: Connection, owner_id: str, changes: dict, confirm: bool, today: date) -> dict:
    """Apply changes; editing a setting's value clears `confirmed_on`; `confirm` then sets it to today."""
    cur = get_settings_row(conn, owner_id)
    changed = {k: v for k, v in changes.items() if cur[k] != v}
    vals: dict[str, Any] = dict(changed)
    if changed:
        vals["confirmed_on"] = None
    if confirm:
        vals["confirmed_on"] = today
    if vals:
        conn.execute(tax_settings.update().where(tax_settings.c.owner_id == owner_id).values(updated_at=utcnow(), **vals))
    return get_settings_row(conn, owner_id)


# --- carry-forward ----------------------------------------------------------------------------------
def get_carry_forward(conn: Connection, owner_id: str, fy: int) -> tuple[int, int]:
    row = conn.execute(sa.select(tax_carry_forward.c.stcl_paise, tax_carry_forward.c.ltcl_paise)
                       .where(tax_carry_forward.c.owner_id == owner_id, tax_carry_forward.c.fy == fy)).first()
    return (int(row[0]), int(row[1])) if row else (0, 0)


def set_carry_forward(conn: Connection, owner_id: str, fy: int, stcl: int, ltcl: int) -> None:
    res = conn.execute(tax_carry_forward.update()
                       .where(tax_carry_forward.c.owner_id == owner_id, tax_carry_forward.c.fy == fy)
                       .values(stcl_paise=stcl, ltcl_paise=ltcl))
    if res.rowcount == 0:
        try:
            with conn.begin_nested():
                conn.execute(tax_carry_forward.insert().values(id=new_id(), owner_id=owner_id, fy=fy,
                                                               stcl_paise=stcl, ltcl_paise=ltcl))
        except sa.exc.IntegrityError:
            conn.execute(tax_carry_forward.update()
                         .where(tax_carry_forward.c.owner_id == owner_id, tax_carry_forward.c.fy == fy)
                         .values(stcl_paise=stcl, ltcl_paise=ltcl))
