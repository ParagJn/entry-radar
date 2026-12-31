"""Live mode: a ledger of REAL trades the user made at their broker, FIFO matching, and an India tax estimate.
This app only records; it never places orders. See LIVE.md."""
from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import AliasChoices, BaseModel, Field, field_validator

from .. import deps
from ..data import symbols as symbol_tools
from ..db import live_repo, repo
from ..portfolio import prices
from ..portfolio.fifo import LedgerError
from ..portfolio.money import fy_label, fy_of, paise_str, paise_to_rupees as R, rupees_to_paise, today_ist
from ..portfolio.tax import NOT_HANDLED, NOTES, TaxResult, compute_tax
from ..portfolio import views

router = APIRouter(prefix="/api/live", tags=["live"])

NOTES_MAX = 1000
SETUP_MAX_BYTES = 20_000
MAX_QTY = 100_000_000
SCOPE_MESSAGE = "Live mode supports NSE (.NS) and BSE (.BO) shares for now, because the tax rules built in are Indian."


def _today() -> date:
    return today_ist()


def _future_limit() -> date:
    # One day of slack for time zones, as in the practice journal.
    return datetime.now(timezone.utc).date() + timedelta(days=1)


# --- input helpers ------------------------------------------------------------------------------------
def _paise(v, label: str, *, positive: bool = False, allow_zero: bool = True) -> int:
    p = rupees_to_paise(v, label)
    if p < 0:
        raise ValueError(f"The {label} cannot be negative.")
    if positive and p == 0:
        raise ValueError(f"The {label} must be more than 0.")
    return p


def _notes(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if len(v) > NOTES_MAX:
        raise ValueError(f"Keep notes under {NOTES_MAX} characters.")
    return v or None


def _qty(v) -> int:
    if isinstance(v, bool) or v is None:
        raise ValueError("The quantity should be a whole number of shares.")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("The quantity should be a whole number of shares.") from None
    if f != f or f != int(f):  # NaN or fractional
        raise ValueError("The quantity should be a whole number of shares, for example 10.")
    if f < 1:
        raise ValueError("The quantity must be at least 1 share.")
    if f > MAX_QTY:
        raise ValueError("That quantity is too large.")
    return int(f)


def _live_symbol(raw: str) -> str:
    try:
        sym = symbol_tools.resolve(raw)
    except ValueError as exc:
        raise ValueError(str(exc)) from None
    if not (sym.endswith(".NS") or sym.endswith(".BO")):
        raise ValueError(SCOPE_MESSAGE)
    return sym


def _check_future(d: date) -> None:
    if d > _future_limit():
        raise ValueError("The date cannot be in the future. Pick today or an earlier day.")


def _check_plan(price: int, stop: int | None, target: int | None) -> None:
    if stop is not None and stop >= price:
        raise ValueError("The stop price must be lower than the price you paid. A stop is where you would get out if it goes wrong.")
    if target is not None and target <= price:
        raise ValueError("The target price must be higher than the price you paid. A target is where you would take your profit.")


class TxnIn(BaseModel):
    symbol: str
    side: str
    txn_date: date
    quantity: float
    price: float
    fees: float = 0
    stt: float = 0
    rule_id: str | None = None
    analysis_id: str | None = None
    stop_price: float | None = None
    target_price: float | None = None
    setup: dict[str, Any] | None = None
    notes: str | None = None

    @field_validator("symbol")
    @classmethod
    def _sym(cls, v):
        return _live_symbol(v)

    @field_validator("side")
    @classmethod
    def _side(cls, v):
        v = (v or "").strip().lower()
        if v not in ("buy", "sell"):
            raise ValueError("The side should be buy or sell.")
        return v

    @field_validator("txn_date")
    @classmethod
    def _date(cls, v):
        _check_future(v)
        return v

    @field_validator("quantity")
    @classmethod
    def _q(cls, v):
        _qty(v)
        return v

    @field_validator("price")
    @classmethod
    def _p(cls, v):
        _paise(v, "price", positive=True)
        return v

    @field_validator("fees")
    @classmethod
    def _f(cls, v):
        _paise(v, "fees")
        return v

    @field_validator("stt")
    @classmethod
    def _s(cls, v):
        _paise(v, "STT")
        return v

    @field_validator("stop_price")
    @classmethod
    def _stop(cls, v):
        if v is not None:
            _paise(v, "stop price", positive=True)
        return v

    @field_validator("target_price")
    @classmethod
    def _target(cls, v):
        if v is not None:
            _paise(v, "target price", positive=True)
        return v

    @field_validator("rule_id")
    @classmethod
    def _rule(cls, v):
        v = (v or "").strip()
        if len(v) > 16:
            raise ValueError("The rule id is too long.")
        return v or None

    @field_validator("setup")
    @classmethod
    def _setup(cls, v):
        if v is not None and len(json.dumps(v, default=str)) > SETUP_MAX_BYTES:
            raise ValueError("The saved setup details are too big.")
        return v

    @field_validator("notes")
    @classmethod
    def _n(cls, v):
        return _notes(v)


class TxnPatch(BaseModel):
    txn_date: date | None = Field(None, validation_alias=AliasChoices("txn_date", "date"))
    quantity: float | None = None
    price: float | None = None
    fees: float | None = None
    stt: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    notes: str | None = None

    @field_validator("notes")
    @classmethod
    def _n(cls, v):
        return _notes(v)


class SettingsIn(BaseModel):
    holding_months: int | None = None
    stcg_rate_bp: int | None = None
    ltcg_rate_bp: int | None = None
    ltcg_exemption_paise: int | None = None
    cess_bp: int | None = None
    surcharge_bp: int | None = None
    confirm: bool = False


class CarryIn(BaseModel):
    stcl: float
    ltcl: float


class PriceIn(BaseModel):
    price: float


def _fy(fy: int | None) -> int:
    if fy is None:
        return fy_of(_today())
    if not 1990 <= fy <= 2100:
        raise HTTPException(422, "The financial year should be the year it starts in, for example 2026 for FY 2026-27.")
    return fy


def _symbol_param(raw: str) -> str:
    try:
        return _live_symbol(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def _ledger(conn, owner: str):
    settings = live_repo.get_settings(conn, owner)
    txns = live_repo.list_txns(conn, owner)
    try:
        results = views.simulate_all(txns, settings.holding_months)
    except LedgerError as exc:
        raise HTTPException(409, f"Your saved transactions do not add up: {exc}") from None
    return settings, results


def _held_quotes(conn, results) -> dict[str, dict]:
    held = [s for s, r in results.items() if r.open_lots]
    # Bets on a closed position need no price; but a symbol with any remaining shares does.
    return live_repo.get_quotes(conn, held)


# --- transactions -------------------------------------------------------------------------------------
@router.post("/txns", status_code=201)
def create_txn(body: TxnIn, conn: deps.Conn, owner: deps.Owner):
    f: dict[str, Any] = dict(
        symbol=body.symbol, side=body.side, txn_date=body.txn_date, quantity=_qty(body.quantity),
        price_paise=_paise(body.price, "price", positive=True), fees_paise=_paise(body.fees, "fees"),
        stt_paise=_paise(body.stt, "STT"), notes=body.notes,
        rule_id=None, analysis_id=None, stop_paise=None, target_paise=None, setup=None,
    )
    if body.side == "buy":  # plan fields on a sale are ignored
        stop = _paise(body.stop_price, "stop price", positive=True) if body.stop_price is not None else None
        target = _paise(body.target_price, "target price", positive=True) if body.target_price is not None else None
        try:
            _check_plan(f["price_paise"], stop, target)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        f.update(
            rule_id=body.rule_id, stop_paise=stop, target_paise=target, setup=body.setup,
            analysis_id=body.analysis_id if body.analysis_id and repo.analysis_exists(conn, owner, body.analysis_id) else None,
        )
    settings = live_repo.get_settings(conn, owner)
    try:
        t = live_repo.create_txn(conn, owner, f, settings.holding_months)
    except LedgerError as exc:
        raise HTTPException(422, str(exc)) from None
    return live_repo.txn_json(t)


@router.get("/txns")
def list_txns(conn: deps.Conn, owner: deps.Owner, symbol: str | None = Query(None)):
    sym = None
    if symbol:
        try:
            sym = symbol_tools.resolve(symbol)
        except ValueError:
            sym = symbol.strip().upper()
    return [live_repo.txn_json(t) for t in live_repo.list_txns(conn, owner, sym)]


@router.patch("/txns/{txn_id}")
def patch_txn(txn_id: str, body: TxnPatch, conn: deps.Conn, owner: deps.Owner):
    cur = live_repo.get_txn(conn, owner, txn_id)
    if cur is None:
        raise HTTPException(404, "That transaction was not found.")
    given = body.model_fields_set
    changes: dict[str, Any] = {}
    try:
        if "txn_date" in given:
            if body.txn_date is None:
                raise ValueError("The date cannot be cleared.")
            _check_future(body.txn_date)
            changes["txn_date"] = body.txn_date
        if "quantity" in given:
            changes["quantity"] = _qty(body.quantity)
        if "price" in given:
            if body.price is None:
                raise ValueError("The price cannot be cleared.")
            changes["price_paise"] = _paise(body.price, "price", positive=True)
        for name, col, label in (("fees", "fees_paise", "fees"), ("stt", "stt_paise", "STT")):
            if name in given:
                if getattr(body, name) is None:
                    raise ValueError(f"The {label} cannot be cleared; use 0 for none.")
                changes[col] = _paise(getattr(body, name), label)
        if cur["side"] == "buy":
            if "stop_price" in given:
                changes["stop_paise"] = None if body.stop_price is None else _paise(body.stop_price, "stop price", positive=True)
            if "target_price" in given:
                changes["target_paise"] = None if body.target_price is None else _paise(body.target_price, "target price", positive=True)
            merged = {**cur, **changes}
            _check_plan(merged["price_paise"], merged["stop_paise"], merged["target_paise"])
        if "notes" in given:
            changes["notes"] = body.notes
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if not changes:
        return live_repo.txn_json(cur)
    settings = live_repo.get_settings(conn, owner)
    try:
        t = live_repo.update_txn(conn, owner, cur, changes, settings.holding_months)
    except LedgerError as exc:
        raise HTTPException(422, str(exc)) from None
    return live_repo.txn_json(t)


@router.delete("/txns/{txn_id}", status_code=204)
def delete_txn(txn_id: str, conn: deps.Conn, owner: deps.Owner):
    cur = live_repo.get_txn(conn, owner, txn_id)
    if cur is None:
        raise HTTPException(404, "That transaction was not found.")
    settings = live_repo.get_settings(conn, owner)
    try:
        live_repo.delete_txn(conn, owner, cur, settings.holding_months)
    except LedgerError as exc:
        raise HTTPException(409, str(exc)) from None
    return Response(status_code=204)


# --- holdings, bets, realized -------------------------------------------------------------------------
@router.get("/holdings")
def holdings(conn: deps.Conn, owner: deps.Owner):
    settings, results = _ledger(conn, owner)
    h = views.build_holdings(results, _held_quotes(conn, results), settings, _today())
    h.pop("_paise")
    return h


@router.get("/bets")
def bets(conn: deps.Conn, owner: deps.Owner, status: str | None = Query(None, pattern="^(open|closed)$")):
    _, results = _ledger(conn, owner)
    rows = views.build_bets(results, _held_quotes(conn, results), _today())
    if status == "open":
        rows = [b for b in rows if b["status"] in ("open", "partly_sold")]
    elif status == "closed":
        rows = [b for b in rows if b["status"] == "closed"]
    return rows


@router.get("/realized")
def realized(conn: deps.Conn, owner: deps.Owner, fy: int | None = Query(None)):
    fy = _fy(fy)
    _, results = _ledger(conn, owner)
    r = views.build_realized(results, fy)
    return {k: v for k, v in r.items() if not k.startswith("_")}


# --- tax ----------------------------------------------------------------------------------------------
def _settings_json(s) -> dict:
    return s.as_dict()


def _tax(conn, owner: str, fy: int, settings=None, results=None) -> tuple[TaxResult, Any]:
    if settings is None or results is None:
        settings, results = _ledger(conn, owner)
    opening = live_repo.get_carry_forward(conn, owner, fy)
    return compute_tax(views.all_pieces(results), settings, opening[0], opening[1], fy), settings


@router.get("/tax")
def tax(conn: deps.Conn, owner: deps.Owner, fy: int | None = Query(None)):
    fy = _fy(fy)
    t, settings = _tax(conn, owner, fy)
    working = {k: (R(v)) for k, v in t.working().items()}
    working["steps"] = t.steps
    return {
        "fy": fy, "fy_label": fy_label(fy), "settings": _settings_json(settings),
        "rates_confirmed": settings.confirmed_on is not None, "working": working,
        "closing_carry_forward": {"stcl": R(t.closing_stcl), "ltcl": R(t.closing_ltcl)},
        "intraday_excluded": t.intraday_excluded, "intraday_gain": R(t.intraday_gain),
        "not_handled": list(NOT_HANDLED), "notes": list(NOTES),
    }


@router.get("/tax-settings")
def get_tax_settings(conn: deps.Conn, owner: deps.Owner):
    s = live_repo.get_settings(conn, owner)
    return {**_settings_json(s), "rates_confirmed": s.confirmed_on is not None}


@router.put("/tax-settings")
def put_tax_settings(body: SettingsIn, conn: deps.Conn, owner: deps.Owner):
    changes = {k: getattr(body, k) for k in body.model_fields_set if k != "confirm" and getattr(body, k) is not None}
    for k in ("stcg_rate_bp", "ltcg_rate_bp", "cess_bp", "surcharge_bp"):
        if k in changes and not 0 <= changes[k] <= 6000:
            raise HTTPException(422, "A rate must be between 0% and 60% (0 to 6000 basis points, where 100 basis points is 1%).")
    if "ltcg_exemption_paise" in changes and changes["ltcg_exemption_paise"] < 0:
        raise HTTPException(422, "The yearly tax-free amount cannot be negative.")
    if "holding_months" in changes and not 1 <= changes["holding_months"] <= 60:
        raise HTTPException(422, "The holding period should be between 1 and 60 months.")
    row = live_repo.update_settings(conn, owner, changes, body.confirm, _today())
    s = live_repo.get_settings(conn, owner)
    return {**_settings_json(s), "rates_confirmed": row["confirmed_on"] is not None}


@router.put("/carry-forward/{fy}")
def put_carry_forward(fy: int, body: CarryIn, conn: deps.Conn, owner: deps.Owner):
    fy = _fy(fy)
    try:
        stcl = _paise(body.stcl, "short-term loss")
        ltcl = _paise(body.ltcl, "long-term loss")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    live_repo.set_carry_forward(conn, owner, fy, stcl, ltcl)
    return {"fy": fy, "fy_label": fy_label(fy), "stcl": R(stcl), "ltcl": R(ltcl)}


# --- prices -------------------------------------------------------------------------------------------
@router.post("/prices/refresh")
def refresh_prices(conn: deps.Conn, owner: deps.Owner):
    _, results = _ledger(conn, owner)
    held = [s for s, r in results.items() if r.open_lots]
    outcome = prices.refresh(held)
    out = []
    for r in outcome:
        if r["ok"]:
            live_repo.upsert_quote(conn, r["symbol"], r["price_paise"], r["as_of"], "yahoo",
                                prev_price_paise=r.get("prev_price_paise"), prev_as_of=r.get("prev_as_of"))
        out.append({"symbol": r["symbol"], "ok": r["ok"], "price": R(r["price_paise"]), "as_of": r["as_of"],
                    "message": r["message"]})
    return {"results": out}


@router.put("/prices/{symbol}")
def set_price(symbol: str, body: PriceIn, conn: deps.Conn, owner: deps.Owner):
    sym = _symbol_param(symbol)
    try:
        p = _paise(body.price, "price", positive=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    as_of = _today()
    live_repo.upsert_quote(conn, sym, p, as_of, "manual")
    return {"symbol": sym, "price": R(p), "as_of": as_of, "source": "manual"}


# --- summary and CSV ----------------------------------------------------------------------------------
@router.get("/summary")
def summary(conn: deps.Conn, owner: deps.Owner, fy: int | None = Query(None)):
    """Top cards. `realized_fy` is the net cash result of sales in the FY (gain after fees, minus STT);
    `net_after_tax_fy` = realized_fy - est_tax_fy."""
    fy = _fy(fy)
    settings, results = _ledger(conn, owner)
    quotes = _held_quotes(conn, results)
    today = _today()
    h = views.build_holdings(results, quotes, settings, today)
    t, _ = _tax(conn, owner, fy, settings, results)
    realized_paise = views.build_realized(results, fy)["_totals_paise"]["net_cash_pnl"]
    bets_ = views.build_bets(results, quotes, today)
    tot = h["totals"]
    return {
        "invested": tot["invested"], "value": tot["value"], "unrealized": tot["unrealized"],
        "unrealized_pct": tot["unrealized_pct"], "value_known": tot["value_known"],
        "realized_fy": R(realized_paise), "est_tax_fy": R(t.total_tax),
        "net_after_tax_fy": R(realized_paise - t.total_tax),
        "open_bets": sum(1 for b in bets_ if b["status"] in ("open", "partly_sold")),
        "closed_bets": sum(1 for b in bets_ if b["status"] == "closed"),
        "rates_confirmed": settings.confirmed_on is not None,
    }


CSV_HEADER = ["Symbol", "Buy date", "Sell date", "Quantity", "Buy price", "Sell price", "Days held", "Type",
              "Cost", "Proceeds", "Gain", "Fees", "STT", "Net cash P&L"]
_TYPE = {"short": "Short-term", "long": "Long-term", "intraday": "Same-day"}


@router.get("/export.csv")
def export_csv(conn: deps.Conn, owner: deps.Owner, fy: int | None = Query(None)):
    fy = _fy(fy)
    _, results = _ledger(conn, owner)
    pieces = views.build_realized(results, fy)["_pieces"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_HEADER)
    for p in pieces:
        w.writerow([
            p.symbol, p.buy_date.isoformat(), p.sell_date.isoformat(), p.qty, paise_str(p.buy_price_paise),
            paise_str(p.sell_price_paise), p.days_held, _TYPE[p.holding_class], paise_str(p.cost_paise),
            paise_str(p.proceeds_paise), paise_str(p.gain_paise), paise_str(p.fees_paise), paise_str(p.stt_paise),
            paise_str(p.net_cash_paise),
        ])
    label = fy_label(fy).replace(" ", "")
    return Response(content=buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="entry-radar-realized-{label}.csv"'})
