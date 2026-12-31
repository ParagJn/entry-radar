"""Watchlist: stocks to keep an eye on."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, field_validator

from .. import deps
from ..data import symbols
from ..db import live_repo, repo
from ..portfolio import intraday, prices

router = APIRouter(prefix="/api", tags=["watchlist"])

NOTE_MAX = 500


def _clean_note(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if len(v) > NOTE_MAX:
        raise ValueError(f"Keep the note under {NOTE_MAX} characters.")
    return v or None


class Latest(BaseModel):
    analysis_id: str
    as_of: date
    last_close: float
    stance: str
    state: str
    risk_score: int
    risk_label: str
    analyzed_at: datetime


class Quote(BaseModel):
    price: float
    as_of: date
    source: str
    fetched_at: datetime


class WatchItem(BaseModel):
    id: str
    symbol: str
    note: str | None
    created_at: datetime
    latest: Latest | None
    quote: Quote | None = None


class WatchIn(BaseModel):
    symbol: str
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v):
        return _clean_note(v)


class WatchPatch(BaseModel):
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _note(cls, v):
        return _clean_note(v)


@router.get("/watchlist", response_model=list[WatchItem])
def list_watchlist(conn: deps.Conn, owner: deps.Owner):
    return repo.list_watchlist(conn, owner)


@router.get("/watchlist/intraday")
def watchlist_intraday(conn: deps.Conn, owner: deps.Owner):
    """Hourly swing (10 am to the 3:30 pm close) of the latest session for every watched symbol."""
    items = repo.list_watchlist(conn, owner)
    return {"results": intraday.hourly([i["symbol"] for i in items])}


@router.post("/watchlist/refresh")
def refresh_watchlist(conn: deps.Conn, owner: deps.Owner):
    """Fetch the latest close from Yahoo for every watched symbol. One symbol failing never fails the rest."""
    items = repo.list_watchlist(conn, owner)
    outcome = prices.refresh([i["symbol"] for i in items])
    for r in outcome:
        if r["ok"]:
            live_repo.upsert_quote(conn, r["symbol"], r["price_paise"], r["as_of"], "yahoo",
                                prev_price_paise=r.get("prev_price_paise"), prev_as_of=r.get("prev_as_of"))
    return {
        "results": [{"symbol": r["symbol"], "ok": r["ok"], "message": r["message"]} for r in outcome],
        "items": repo.list_watchlist(conn, owner),
    }


@router.post("/watchlist", response_model=WatchItem)
def add_watchlist(body: WatchIn, response: Response, conn: deps.Conn, owner: deps.Owner):
    try:
        sym = symbols.resolve(body.symbol)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    item, created = repo.add_watch(conn, owner, sym, body.note)
    response.status_code = 201 if created else 200
    return item


@router.patch("/watchlist/{item_id}", response_model=WatchItem)
def patch_watchlist(item_id: str, body: WatchPatch, conn: deps.Conn, owner: deps.Owner):
    item = repo.update_watch_note(conn, owner, item_id, body.note)
    if item is None:
        raise HTTPException(404, "That watchlist item was not found.")
    return item


@router.delete("/watchlist/{item_id}", status_code=204)
def delete_watchlist(item_id: str, conn: deps.Conn, owner: deps.Owner):
    if not repo.delete_watch(conn, owner, item_id):
        raise HTTPException(404, "That watchlist item was not found.")
    return Response(status_code=204)
