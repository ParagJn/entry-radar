"""Backtest Lab route: stateless, the request carries the price rows and nothing is saved."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..analysis import lab

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api/backtest", tags=["backtest"])


def _bad(detail: str, status: int = 422) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


@router.post("/lab")
async def run_lab(request: Request):
    try:
        body = await request.json()
    except Exception:
        return _bad("That request was not valid JSON.")
    try:
        req = lab.parse_request(body)
    except lab.LabError as exc:
        return _bad(str(exc))
    try:
        return await asyncio.to_thread(lab.run_lab, req)
    except Exception:
        log.exception("Backtest lab failed")
        return _bad("The lab could not run on these prices. Try a different range or fewer settings.", 500)
