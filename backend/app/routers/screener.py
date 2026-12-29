"""POST /api/screener/ask (sentence -> rules -> results) and POST /api/screener/run (edited rules -> results, no AI).

Prices come from Yahoo only. The AI only turns a sentence into rules from a fixed menu; every rule is validated before it runs,
and the matching and the numbers are computed here, never by the AI."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from .. import config, db
from ..analysis import screener as S
from ..analysis import screener_text as T
from ..data import symbols as symbol_tools
from .. import deps
from ..data import nse_lists, universe
from ..db import screen_repo
from ..llm import ica

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api/screener", tags=["screener"])

AI_ATTEMPTS = 2
AI_TIMEOUT_S = 45.0
MAX_TOKENS = 1200
RUN_TIMEOUT_S = 150.0
EXAMPLES = [
    "Nifty 500 stocks in IT and banking with market cap above 5,000 crore",
    "Stocks in Markup with RSI between 50 and 70, strongest relative strength first",
    "Stocks within 5% of their 52-week high on heavy volume",
    "Nifty 200 healthcare and pharma stocks above their 200-day average",
]


class Ask(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    save: bool = True


class Run(BaseModel):
    spec: dict
    prompt: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, max_length=120)      # the page passes back the title it was shown
    source: Literal["ai", "manual"] = "manual"                    # "ai" when the rules were first written from a sentence
    save: bool = True


def _clean_title(title: str | None) -> str:
    """A title the page sends back is shown as plain text, but it is still cleaned like one the AI wrote."""
    t = re.sub(r"[\x00-\x1f\x7f]+", " ", title or "")
    t = re.sub(r"\s+", " ", t).strip()[:80]
    return t if t and not any(w in t.lower() for w in T.BANNED) else "Your screen"


def _problem(msg: str) -> dict:
    return {"detail": msg}


def _universe(spec: dict) -> tuple[list[dict], dict]:
    """(members, source note). Each member: symbol (Yahoo style), code (NSE), name, industry (NSE sector or None)."""
    u = spec["universe"]
    note: dict = {"label": "", "source": "", "fetched_on": None, "stale": False}
    if u["kind"] == "list":
        out, seen = [], set()
        for raw in u["symbols"]:
            try:
                sym = symbol_tools.resolve(raw)
            except ValueError:
                continue
            if sym not in seen:
                seen.add(sym)
                code = sym[:-3] if sym.endswith(".NS") else sym
                out.append({"symbol": sym, "code": code, "name": "", "industry": None})
        if not out:
            raise S.SpecError("None of the pasted tickers could be read. Use Yahoo style (KROSS.NS) or Google style (NSE:KROSS).")
        note["label"] = f"{len(out)} stocks from your list"
        return out, note
    if u["kind"] == "index":
        try:
            lst = nse_lists.load(u["index"])
        except LookupError as exc:
            raise S.SpecError(str(exc)) from None
        note.update(label=lst["label"], source=lst["source"], fetched_on=lst["fetched_on"], stale=lst["stale"])
        return [{"symbol": m["symbol"] + ".NS", "code": m["symbol"], "name": m["name"], "industry": m["industry"]} for m in lst["members"]], note
    try:
        top = universe.top_universe(u["size"])
    except LookupError as exc:
        raise S.SpecError(str(exc)) from None
    note["label"] = f"{u['size']} largest NSE stocks"
    return [{"symbol": m["symbol"], "code": m["symbol"][:-3], "name": m["name"], "industry": None, "cap": m.get("market_cap_cr")} for m in top], note


def _execute(spec: dict, verify_symbols: bool = False) -> dict:
    """Blocking: fetch, compute, filter. With verify_symbols, a user-supplied list is cut down to stocks on NSE's official list."""
    members, note = _universe(spec)
    dropped = 0
    if verify_symbols and spec["universe"]["kind"] == "list":
        try:
            official = nse_lists.sector_map()
        except LookupError as exc:
            raise S.SpecError(str(exc)) from None
        kept = [m for m in members if m["symbol"].endswith(".NS") and m["code"] in official]
        dropped = len(members) - len(kept)
        members = kept
        if not members:
            raise S.SpecError("None of those tickers are on NSE's official stock list, so there is nothing to put in a TradingView file.")
    prices_needed = S.needs_prices(spec)
    wants_cap = any(c["metric"] == "market_cap_cr" for c in spec["conditions"]) or spec["sort"]["metric"] == "market_cap_cr"
    wants_sector = any(c["metric"] == "sector" for c in spec["conditions"])
    notes: list[str] = []
    if dropped:
        notes.append(f"{dropped} ticker{'s' if dropped != 1 else ''} in your list {'are' if dropped != 1 else 'is'} not on NSE's official stock list, so {'they were' if dropped != 1 else 'it was'} left out.")

    caps: dict[str, float] = {}
    try:
        caps = universe.market_caps()
    except Exception:
        if wants_cap:
            raise S.SpecError("Yahoo Finance did not return market caps just now, so I cannot check market cap. Try again in a moment.") from None
    banks: set[str] = set()
    sectors: dict[str, str] = {}
    if wants_sector:
        try:
            sectors = nse_lists.sector_map()
        except LookupError as exc:
            raise S.SpecError(str(exc)) from None
        try:
            banks = universe.bank_symbols()
        except Exception:
            if any(c["metric"] == "sector" and "Banks" in (c["value"] if isinstance(c["value"], list) else [c["value"]]) for c in spec["conditions"]):
                raise S.SpecError("Yahoo Finance did not return its bank list just now, so I cannot pick out banks. Try again in a moment.") from None

    hist = universe.histories([m["symbol"] for m in members]) if prices_needed else {}
    rows: list[dict] = []
    for m in members:
        row: dict = {"symbol": m["symbol"], "name": m["name"], "tv_symbol": S.tv_symbol(m["code"])}
        if prices_needed:
            met = S.compute_metrics(hist.get(m["symbol"]))
            if not met:
                continue
            row.update(met)
        cap = caps.get(m["code"]) or m.get("cap")
        row["market_cap_cr"] = cap
        ind = m["industry"] or sectors.get(m["code"])
        row["sector"] = ind
        row["is_bank"] = m["code"] in banks
        row["sector_tags"] = tuple(x for x in (ind, "Banks" if row["is_bank"] else None) if x)
        rows.append(row)
    if not rows:
        raise S.SpecError("Yahoo Finance did not return usable prices just now. Try again in a moment.")
    if prices_needed:
        S.add_relative_strength(rows)
    missing = S.missing_counts(rows, spec)
    for mid, n in missing.items():
        notes.append(f"{n} stock{'s' if n != 1 else ''} had no {S.METRICS[mid].label.lower()} figure, so {'they' if n != 1 else 'it'} cannot match a rule about it and {'are' if n != 1 else 'is'} left out.")
    if note["stale"]:
        notes.append(f"NSE could not be reached just now, so this uses the saved copy of the {note['label']} list from {note['fetched_on']}.")
    res = S.run_screen(rows, spec)
    as_of = max((r["as_of"] for r in rows if r.get("as_of")), default=None)
    return {"matched": res["matched"], "screened": res["screened"], "requested": len(members), "as_of": as_of, "prices_used": prices_needed,
            "universe_note": note, "notes": notes, "rows": [S.row_out(r) for r in res["rows"]], "all_matches": [r["tv_symbol"] for r in res["all"] if r.get("tv_symbol")]}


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


def _save(prompt: str | None, payload: dict) -> str:
    """Blocking. Stores the question, the response the page received and every matched TradingView symbol."""
    resp = {k: v for k, v in payload.items() if k not in ("all_matches", "run_id")}
    syms = list(payload.get("all_matches") or [])[: S.MAX_TV_SYMBOLS]
    with db.connection() as conn:
        return screen_repo.save_run(conn, deps.current_owner(), prompt=prompt, response=resp, tv_symbols=syms, limit=config.screen_history_limit())


async def _finish(prompt: str | None, payload: dict, save: bool) -> dict:
    """Save last, so a database problem can never fail a screen that already worked. The page gets `run_id` (None if not saved)."""
    payload["run_id"] = None
    if save:
        try:
            payload["run_id"] = await asyncio.to_thread(_save, prompt, dict(payload))
        except Exception:
            log.exception("Could not save the screen")
            payload.setdefault("notes", []).append("This screen could not be saved to your history. The result below is still correct.")
    payload.pop("all_matches", None)      # the file is rebuilt on the server; the browser never needs (or supplies) the symbol list
    return payload


class RunSummary(BaseModel):
    id: str
    prompt: str | None
    title: str
    source: str
    universe_label: str
    matched: int
    screened: int
    requested: int
    n_symbols: int
    prices_used: bool
    as_of: str | None = None
    created_at: str


def _summary(r: dict) -> dict:
    return {**{k: r[k] for k in ("id", "prompt", "title", "source", "universe_label", "matched", "screened", "requested", "n_symbols", "prices_used")},
            "as_of": r["as_of"].isoformat() if r["as_of"] else None, "created_at": r["created_at"].isoformat()}


@router.get("/history")
def list_history(conn: deps.Conn, owner: deps.Owner, limit: int = Query(30, ge=1, le=100)):
    return {"items": [_summary(r) for r in screen_repo.list_runs(conn, owner, limit=limit)]}


@router.get("/history/{run_id}")
def get_history(run_id: str, conn: deps.Conn, owner: deps.Owner):
    """The saved response exactly as it was shown: the question, the rules, the table and the notes. Nothing is re-fetched."""
    r = screen_repo.get_run(conn, owner, run_id)
    if r is None:
        raise HTTPException(404, "That saved screen was not found. It may have been removed to make room for newer ones.")
    return {**_summary(r), "response": {**r["response"], "run_id": r["id"]}}


@router.get("/history/{run_id}/tradingview")
def history_tradingview(run_id: str, conn: deps.Conn, owner: deps.Owner):
    """The TradingView file for a saved screen, from the symbols stored with it. Works offline: nothing is fetched."""
    r = screen_repo.get_run(conn, owner, run_id)
    if r is None:
        raise HTTPException(404, "That saved screen was not found.")
    ok = [x for x in r["tv_symbols"] if isinstance(x, str) and re.fullmatch(r"NSE:[A-Z0-9_]{1,20}", x)]
    if not ok:
        raise HTTPException(422, "This saved screen has no symbols to export.")
    spec = (r["response"] or {}).get("spec") or {}
    if (spec.get("universe") or {}).get("kind") == "top":
        raise HTTPException(422, "TradingView lists are built from NSE's official index lists, and this screen used a different group of stocks.")
    return Response(content=S.tradingview_text(ok), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{_file_stem(r["title"])}.txt"', "X-Symbol-Count": str(len(ok)), "Cache-Control": "no-store"})


@router.delete("/history/{run_id}", status_code=204)
def delete_history(run_id: str, conn: deps.Conn, owner: deps.Owner):
    if not screen_repo.delete_run(conn, owner, run_id):
        raise HTTPException(404, "That saved screen was not found.")
    return Response(status_code=204)


@router.get("/metrics")
def metrics():
    return {"metrics": S.catalogue(), "examples": EXAMPLES, "ai": config.ica_configured(),
            "universe_sizes": list(S.UNIVERSE_SIZES), "stages": list(S.STAGES), "sectors": list(S.SECTORS),
            "indexes": [{"id": k, "label": v[0]} for k, v in nse_lists.INDEX_FILES.items()]}


async def _interpret(body: Ask, request: Request):
    """(spec, title, unsupported) or a JSONResponse describing why not."""
    if not config.ica_configured():
        return _problem_response("Asking in plain English needs the AI key (IBM_ICA_API_KEY in .env). You can still build a screen by hand.", 503)
    try:
        spec, title, unsupported = await asyncio.wait_for(_ai_spec(body.question, getattr(request.app.state, "http", None)), AI_TIMEOUT_S)
        if not spec["conditions"] and unsupported:
            # Everything that was asked for was left out. Running "no rules" would return the whole list, which is not what was asked.
            left = "; ".join(unsupported[:3])
            return _problem_response(f"I could not turn that into rules: I cannot check {left}. I can filter by sector, market cap, price moves, RSI, "
                                     "volume, moving averages and the 52-week range. Try describing the kind of stocks you want rather than naming them.", 422)
        return spec, title, unsupported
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
    return await _run(spec, title, unsupported, "ai", body.question, body.save)


class Export(BaseModel):
    spec: dict
    name: str | None = Field(default=None, max_length=60)


def _file_stem(name: str | None) -> str:
    import re
    from datetime import date

    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")[:40] or "watchlist"
    return f"{slug}-{date.today().isoformat()}"


@router.post("/tradingview")
async def tradingview(body: Export):
    """Re-run the screen from its rules and return ONLY the symbols that matched, as a TradingView import file (NSE:SYMBOL per line).

    The symbols come from the official NSE lists through the rules, never from anything the browser or the AI sends."""
    from fastapi.responses import Response

    try:
        spec = S.clean_spec(body.spec)
        if spec["universe"]["kind"] == "top":
            raise S.SpecError("TradingView lists are built from NSE's official index lists. Pick an index such as NIFTY 500.")
        result = await asyncio.wait_for(asyncio.to_thread(_execute, spec, True), RUN_TIMEOUT_S)
    except S.SpecError as exc:
        return _problem_response(str(exc), 422)
    except asyncio.TimeoutError:
        return _problem_response("That took too long. Try again in a moment.", 504)
    except Exception:
        log.exception("TradingView export failed")
        return _problem_response("The list could not be built just now. Try again in a moment.", 500)
    syms = result["all_matches"][: S.MAX_TV_SYMBOLS]
    if not syms:
        return _problem_response("No stock matches these rules, so there is nothing to export. Loosen a rule and try again.", 422)
    stem = _file_stem(body.name)
    return Response(content=S.tradingview_text(syms), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.txt"', "X-Symbol-Count": str(len(syms)), "Cache-Control": "no-store"})


@router.post("/run")
async def run(body: Run):
    try:
        spec = S.clean_spec(body.spec)
    except S.SpecError as exc:
        return _problem_response(str(exc), 422)
    return await _run(spec, _clean_title(body.title), [], body.source, body.prompt, body.save)


async def _run(spec: dict, title: str, unsupported: list[str], source: str, prompt: str | None = None, save: bool = True):
    try:
        result = await asyncio.wait_for(asyncio.to_thread(_execute, spec), RUN_TIMEOUT_S)
    except S.SpecError as exc:
        return _problem_response(str(exc), 502)
    except asyncio.TimeoutError:
        return _problem_response("Yahoo Finance took too long. Try a smaller group of stocks.", 504)
    except Exception:
        log.exception("Screener run failed")
        return _problem_response("The screen could not be run just now. Try again in a moment.", 500)
    return await _finish(prompt, _payload(spec, title, unsupported, result, source), save)


def _problem_response(msg: str, status: int):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=status, content={"detail": msg})


__all__ = ["router", "json"]
