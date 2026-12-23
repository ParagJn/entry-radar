"""POST /api/coach: stateless learning notes. Never touches /api/analyze; never fails for a valid request."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ..coach import KIND_ANALYSIS, KIND_LAB, service
from ..coach import digest as digest_mod

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api", tags=["coach"])

MAX_BODY_BYTES = 6 * 1024 * 1024
MAX_TRIES = 100_000


def _bad(detail: str, status: int = 422) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail})


@router.post("/coach")
async def coach(request: Request):
    too_big = "That request is larger than 6 MB. Send fewer price rows."
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
        return _bad(too_big)
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        return _bad(too_big)
    try:
        body = json.loads(raw)
    except ValueError:
        return _bad("That request was not valid JSON.")
    if not isinstance(body, dict):
        return _bad("The request should be a JSON object.")

    kind = body.get("kind")
    if kind not in (KIND_ANALYSIS, KIND_LAB):
        return _bad('The kind should be "analysis" or "lab".')
    level = body.get("level", "beginner")
    if level != "beginner":
        return _bad('The level should be "beginner".')
    tries = body.get("lab_tries")
    if tries is not None and (isinstance(tries, bool) or not isinstance(tries, int) or tries < 0 or tries > MAX_TRIES):
        return _bad("The number of tries should be a whole number, zero or more.")

    analysis, lab = body.get("analysis"), body.get("lab")
    if kind == KIND_ANALYSIS:
        if not isinstance(analysis, dict):
            return _bad("Please send the analysis result as analysis.")
        if not isinstance(analysis.get("current"), dict) or not isinstance(analysis.get("series"), list):
            return _bad("The analysis is missing its current reading or its price rows.")
    else:
        if not isinstance(lab, dict):
            return _bad("Please send the lab result as lab.")
        if not isinstance(lab.get("summary"), dict) or not isinstance(lab.get("equity"), list):
            return _bad("The lab result is missing its summary or its equity curve.")
        if analysis is not None and not isinstance(analysis, dict):
            return _bad("The analysis should be a JSON object.")

    try:
        digest = digest_mod.build(kind, analysis, lab, tries)
    except digest_mod.DigestError as exc:
        return _bad(str(exc))
    except Exception:
        log.exception("Coach digest failed")
        return _bad("The Coach could not read that result. Run the analysis again and retry.")

    http = getattr(request.app.state, "http", None)
    try:
        return await service.generate(kind, digest, http)
    except Exception:  # last line of defence: still answer with the standard notes
        log.exception("Coach generation failed")
        from ..coach import templates

        return {"kind": kind, "source": "template", "model": None,
                "generated_for": {"symbol": digest["common"].get("symbol") or "", "as_of": digest["common"].get("as_of")},
                "notes": templates.build_all(kind, digest), "warnings": [service.W_DOWN],
                "worked_example": digest.get("worked_example") if kind == KIND_ANALYSIS else None}
