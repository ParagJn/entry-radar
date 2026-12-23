"""Practice journal: pretend trades, no real money."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, field_validator, model_validator

from .. import deps
from ..data import symbols
from ..db import repo

router = APIRouter(prefix="/api", tags=["journal"])

NOTES_MAX = 1000
SETUP_MAX_BYTES = 20_000
ExitReason = Literal["target", "stop", "trail", "time", "manual"]


def _today_allowing_timezones() -> date:
    # Someone ahead of UTC (like India) can already be on "tomorrow" in UTC terms, so allow one day of slack.
    return datetime.now(timezone.utc).date() + timedelta(days=1)


def _price(v: float | None, label: str) -> float | None:
    if v is not None and not v > 0:  # also rejects NaN
        raise ValueError(f"The {label} must be more than 0.")
    return v


def _notes(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if len(v) > NOTES_MAX:
        raise ValueError(f"Keep notes under {NOTES_MAX} characters.")
    return v or None


def _check_levels(entry: float, stop: float | None, target: float | None) -> None:
    if stop is not None and stop >= entry:
        raise ValueError("The stop price must be lower than the entry price. A stop is where you would get out if it goes wrong.")
    if target is not None and target <= entry:
        raise ValueError("The target price must be higher than the entry price. A target is where you would take your profit.")


class TradeIn(BaseModel):
    symbol: str
    entry_date: date
    entry_price: float
    stop_price: float | None = None
    target_price: float | None = None
    quantity: float | None = None
    rule_id: str | None = None
    analysis_id: str | None = None
    setup: dict[str, Any] | None = None
    notes: str | None = None

    @field_validator("entry_price")
    @classmethod
    def _entry(cls, v):
        return _price(v, "entry price")

    @field_validator("stop_price")
    @classmethod
    def _stop(cls, v):
        return _price(v, "stop price")

    @field_validator("target_price")
    @classmethod
    def _target(cls, v):
        return _price(v, "target price")

    @field_validator("quantity")
    @classmethod
    def _qty(cls, v):
        return _price(v, "quantity")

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

    @model_validator(mode="after")
    def _levels(self):
        _check_levels(self.entry_price, self.stop_price, self.target_price)
        if self.entry_date > _today_allowing_timezones():
            raise ValueError("The entry date cannot be in the future. Pick today or an earlier day.")
        return self


class CloseIn(BaseModel):
    exit_date: date
    exit_price: float
    exit_reason: ExitReason
    notes: str | None = None

    @field_validator("exit_price")
    @classmethod
    def _px(cls, v):
        return _price(v, "exit price")

    @field_validator("notes")
    @classmethod
    def _n(cls, v):
        return _notes(v)

    @model_validator(mode="after")
    def _future(self):
        if self.exit_date > _today_allowing_timezones():
            raise ValueError("The exit date cannot be in the future. Pick today or an earlier day.")
        return self


class TradePatch(BaseModel):
    stop_price: float | None = None
    target_price: float | None = None
    notes: str | None = None

    @field_validator("stop_price")
    @classmethod
    def _stop(cls, v):
        return _price(v, "stop price")

    @field_validator("target_price")
    @classmethod
    def _target(cls, v):
        return _price(v, "target price")

    @field_validator("notes")
    @classmethod
    def _n(cls, v):
        return _notes(v)


class Trade(BaseModel):
    id: str
    symbol: str
    analysis_id: str | None
    rule_id: str | None
    setup: dict[str, Any] | None
    entry_date: date
    entry_price: float
    stop_price: float | None
    target_price: float | None
    quantity: float | None
    status: Literal["open", "closed"]
    exit_date: date | None
    exit_price: float | None
    exit_reason: ExitReason | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    ret_pct: float | None
    pnl: float | None
    last_close: float | None
    last_close_as_of: date | None
    held_days: int


class Summary(BaseModel):
    open_n: int
    closed_n: int
    wins: int
    win_rate: float | None
    median_ret: float | None
    avg_ret: float | None
    worst: float | None


def _get_or_404(conn, owner: str, trade_id: str) -> dict:
    t = repo.get_trade(conn, owner, trade_id)
    if t is None:
        raise HTTPException(404, "That practice trade was not found.")
    return t


@router.post("/trades", response_model=Trade, status_code=201)
def create_trade(body: TradeIn, conn: deps.Conn, owner: deps.Owner):
    try:
        sym = symbols.resolve(body.symbol)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    analysis_id = body.analysis_id if body.analysis_id and repo.analysis_exists(conn, owner, body.analysis_id) else None
    return repo.create_trade(
        conn, owner, symbol=sym, analysis_id=analysis_id, rule_id=body.rule_id, setup=body.setup,
        entry_date=body.entry_date, entry_price=body.entry_price, stop_price=body.stop_price,
        target_price=body.target_price, quantity=body.quantity, notes=body.notes,
    )


@router.get("/trades", response_model=list[Trade])
def list_trades(conn: deps.Conn, owner: deps.Owner, status: Literal["open", "closed"] | None = Query(None)):
    return repo.list_trades(conn, owner, status)


@router.get("/trades/summary", response_model=Summary)
def trades_summary(conn: deps.Conn, owner: deps.Owner):
    return repo.trades_summary(conn, owner)


@router.post("/trades/{trade_id}/close", response_model=Trade)
def close_trade(trade_id: str, body: CloseIn, conn: deps.Conn, owner: deps.Owner):
    t = _get_or_404(conn, owner, trade_id)
    if t["status"] == "closed":
        raise HTTPException(409, "This trade is already closed.")
    if body.exit_date < t["entry_date"]:
        raise HTTPException(422, "The exit date cannot be before the entry date.")
    return repo.close_trade(conn, owner, trade_id, exit_date=body.exit_date, exit_price=body.exit_price,
                            exit_reason=body.exit_reason, notes=body.notes)


@router.patch("/trades/{trade_id}", response_model=Trade)
def patch_trade(trade_id: str, body: TradePatch, conn: deps.Conn, owner: deps.Owner):
    t = _get_or_404(conn, owner, trade_id)
    if t["status"] == "closed":
        raise HTTPException(409, "A closed trade cannot be changed.")
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    try:
        _check_levels(t["entry_price"], changes.get("stop_price", t["stop_price"]),
                      changes.get("target_price", t["target_price"]))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if not changes:
        return t
    return repo.update_trade(conn, owner, trade_id, changes)


@router.delete("/trades/{trade_id}", status_code=204)
def delete_trade(trade_id: str, conn: deps.Conn, owner: deps.Owner):
    if not repo.delete_trade(conn, owner, trade_id):
        raise HTTPException(404, "That practice trade was not found.")
    return Response(status_code=204)
