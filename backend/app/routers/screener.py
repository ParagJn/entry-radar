"""POST /api/screener/ask (sentence -> rules -> results) and POST /api/screener/run (edited rules -> results, no AI).

Prices come from Yahoo only. The AI only turns a sentence into rules from a fixed menu; every rule is validated before it runs,
and the matching and the numbers are computed here, never by the AI."""
from __future__ import annotations

import asyncio
import json
import logging

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import config
from ..analysis import screener as S
from ..analysis import screener_text as T
from ..data import symbols as symbol_tools
from ..data import universe
from ..llm import ica

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api/screener", tags=["screener"])

AI_ATTEMPTS = 2
AI_TIMEOUT_S = 45.0
MAX_TOKENS = 1200
RUN_TIMEOUT_S = 150.0
EXAMPLES = [
    "Stocks in Markup with RSI between 50 and 70, strongest relative strength first",
    "Stocks within 5% of their 52-week high on heavy volume",
    "Stocks down more than 20% from their 52-week high but up over the last 5 days",
    "Stocks trading above their 200-day average with RSI under 40",
]


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class Run(BaseModel):
    spec: dict


def _problem(msg: str) -> dict:
    return {"detail": msg}


def _universe(spec: dict) -> list[dict]:
    u = spec["universe"]
    if u["kind"] == "list":
        out, seen = [], set()
        for raw in u["symbols"]:
            try:
                s = symbol_tools.resolve(raw)
            except ValueError:
                continue
            if s not in seen:
                seen.add(s)
                out.append({"symbol": s, "name": "", "market_cap_cr": None})
        if not out:
            raise S.SpecError("None of the pasted tickers could be read. Use Yahoo style (KROSS.NS) or Google style (NSE:KROSS).")
        return out
    return universe.top_universe(u["size"])


def _execute(spec: dict) -> dict:
    """Blocking: fetch, compute, filter."""
    try:
        members = _universe(spec)
    except LookupError as exc:
        raise S.SpecError(str(exc)) from None
    hist = universe.histories([m["symbol"] for m in members])
    rows: list[dict] = []
    for m in members:
        met = S.compute_metrics(hist.get(m["symbol"]))
        if met:
            rows.append({"symbol": m["symbol"], "name": m["name"], "market_cap_cr": m["market_cap_cr"], **met})
    if not rows:
        raise S.SpecError("Yahoo Finance did not return usable prices just now. Try again in a moment.")
    S.add_relative_strength(rows)
    res = S.run_screen(rows, spec)
    as_of = max((r["as_of"] for r in rows if r.get("as_of")), default=None)
    return {"matched": res["matched"], "screened": res["screened"], "requested": len(members), "as_of": as_of,
            "rows": [S.row_out(r) for r in res["rows"]]}


async def _ai_spec(question: str, http: httpx.AsyncClient | None) -> tuple[dict, str, list[str]]:
    """(spec, title, unsupported). Raises S.SpecError / ica.LlmError."""
    own = http is None
    client = ica.make_client() if own else http
    problem = None
    try:
        for _ in range(AI_ATTEMPTS):
            raw = await ica.chat(client, T.SYSTEM, T.user_prompt(question, problem), max_tokens=MAX_TOKENS)
            try:
                return T.coerce(ica.parse_json(raw))
            except (S.SpecError, ica.LlmError) as exc:
                problem = str(exc)
        raise S.SpecError("I could not turn that into rules I can check. Try describing it with prices, RSI, volume, moving averages or the 52-week range.")
    finally:
        if own:
            await client.aclose()


def _payload(spec: dict, title: str, unsupported: list[str], result: dict, source: str) -> dict:
    return {"title": title, "summary": T.summary_of(spec), "spec": spec,
            "chips": [{"metric": c["metric"], "text": S.describe_condition(c)} for c in spec["conditions"]],
            "unsupported": unsupported, "source": source, **result}


@router.get("/metrics")
def metrics():
    return {"metrics": S.catalogue(), "examples": EXAMPLES, "ai": config.ica_configured(),
            "universe_sizes": list(S.UNIVERSE_SIZES), "stages": list(S.STAGES)}


async def _interpret(body: Ask, request: Request):
    """(spec, title, unsupported) or a JSONResponse describing why not."""
    if not config.ica_configured():
        return _problem_response("Asking in plain English needs the AI key (IBM_ICA_API_KEY in .env). You can still build a screen by hand.", 503)
    try:
        return await asyncio.wait_for(_ai_spec(body.question, getattr(request.app.state, "http", None)), AI_TIMEOUT_S)
    except S.SpecError as exc:
        return _problem_response(str(exc), 422)
    except asyncio.TimeoutError:
        return _problem_response("The AI took too long to read that. Try again.", 504)
    except ica.LlmError as exc:
        log.warning("Screener AI call failed: %s", str(exc).replace(config.ica_key(), "***") if config.ica_key() else exc)
        return _problem_response("The AI could not be reached just now. You can still build a screen by hand.", 502)


@router.post("/interpret")
async def interpret(body: Ask, request: Request):
    """Sentence -> validated rules, without fetching any prices. Lets the page show how the request was read first."""
    got = await _interpret(body, request)
    if not isinstance(got, tuple):
        return got
    spec, title, unsupported = got
    return {"title": title, "summary": T.summary_of(spec), "spec": spec, "unsupported": unsupported, "source": "ai",
            "chips": [{"metric": c["metric"], "text": S.describe_condition(c)} for c in spec["conditions"]]}


@router.post("/ask")
async def ask(body: Ask, request: Request):
    got = await _interpret(body, request)
    if not isinstance(got, tuple):
        return got
    spec, title, unsupported = got
    return await _run(spec, title, unsupported, "ai")


@router.post("/run")
async def run(body: Run):
    try:
        spec = S.clean_spec(body.spec)
    except S.SpecError as exc:
        return _problem_response(str(exc), 422)
    return await _run(spec, "Your screen", [], "manual")


async def _run(spec: dict, title: str, unsupported: list[str], source: str):
    try:
        result = await asyncio.wait_for(asyncio.to_thread(_execute, spec), RUN_TIMEOUT_S)
    except S.SpecError as exc:
        return _problem_response(str(exc), 502)
    except asyncio.TimeoutError:
        return _problem_response("Yahoo Finance took too long. Try a smaller group of stocks.", 504)
    except Exception:
        log.exception("Screener run failed")
        return _problem_response("The screen could not be run just now. Try again in a moment.", 500)
    return _payload(spec, title, unsupported, result, source)


def _problem_response(msg: str, status: int):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=status, content={"detail": msg})


__all__ = ["router", "json"]
