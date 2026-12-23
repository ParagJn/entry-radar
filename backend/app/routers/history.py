"""Saved analyses."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from .. import deps
from ..data import symbols
from ..db import repo

router = APIRouter(prefix="/api", tags=["history"])


class AnalysisSummary(BaseModel):
    id: str
    symbol: str
    source: str
    range_start: date
    range_end: date
    n_days: int
    last_close: float
    stance: str
    state: str
    risk_score: int
    risk_label: str
    has_delivery: bool
    has_deals: bool
    narrated: bool
    created_at: datetime


class AnalysisList(BaseModel):
    items: list[AnalysisSummary]


@router.get("/analyses", response_model=AnalysisList)
def list_analyses(conn: deps.Conn, owner: deps.Owner, symbol: str | None = Query(None), limit: int = Query(30, ge=1, le=100)):
    wanted: list[str] | None = None
    if symbol and symbol.strip():
        raw = symbol.strip()
        wanted = [raw]
        try:
            wanted.append(symbols.resolve(raw))
        except ValueError:
            pass
    return {"items": repo.list_analyses(conn, owner, symbols=wanted, limit=limit)}


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str, conn: deps.Conn, owner: deps.Owner):
    found = repo.get_analysis(conn, owner, analysis_id)
    if found is None:
        raise HTTPException(404, "That saved analysis was not found. It may have been removed to make room for newer ones.")
    return found


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: str, conn: deps.Conn, owner: deps.Owner):
    if not repo.delete_analysis(conn, owner, analysis_id):
        raise HTTPException(404, "That saved analysis was not found.")
    return Response(status_code=204)
