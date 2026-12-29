"""POST /api/patterns: chart patterns and plain-English commentary for the latest analysed data.

Stateless: the page sends the closing prices it already holds, so it also works for a saved analysis opened from History.
The commentary is always available from templates; when the AI gateway is configured it is reworded and checked against the
computed numbers, and any reply that cites a number not in the digest is thrown away."""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import config
from ..analysis import pattern_text as text
from ..analysis import patterns
from ..llm import ica, narrator

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api", tags=["patterns"])

MAX_ROWS = 6000
AI_TIMEOUT_S = 45.0
AI_ATTEMPTS = 2
MAX_TOKENS = 1500


class Row(BaseModel):
    date: date
    close: float = Field(gt=0)


class PatternsIn(BaseModel):
    symbol: str | None = Field(default=None, max_length=40)
    series: list[Row] = Field(min_length=1, max_length=MAX_ROWS)
    narrate: bool = True


def _flat(c: dict) -> str:
    return " \n".join([c["headline"], c["body"], *c["watch"]])


async def _ai_commentary(digest: dict, http: httpx.AsyncClient | None) -> tuple[dict | None, str | None]:
    """(commentary, warning). Never raises."""
    own = http is None
    client = ica.make_client() if own else http
    base = "Digest:\n" + json.dumps(digest, separators=(",", ":"), default=str)
    user = base
    try:
        for _ in range(AI_ATTEMPTS):
            try:
                raw = await ica.chat(client, text.AI_SYSTEM, user, max_tokens=MAX_TOKENS)
                c = text.coerce_ai(ica.parse_json(raw))
            except (ica.LlmError, ValueError) as exc:
                if isinstance(exc, ica.LlmError) and "not valid JSON" not in str(exc):
                    log.warning("Patterns AI call failed: %s", str(exc).replace(config.ica_key(), "***") if config.ica_key() else exc)
                    return None, "The AI could not be reached just now, so this is the standard explanation."
                problems = [str(exc)]
            else:
                flat = _flat(c).lower()
                problems = narrator.verify_text(_flat(c), digest)
                problems += [f"banned wording '{w}'" for w in text.BANNED if w in flat]
                if not problems:
                    return c, None
            user = base + "\n\nYour previous reply was rejected: " + "; ".join(problems) + ". Reply again with JSON only, using only numbers from the digest."
        return None, "The AI wording did not match the computed numbers, so this is the standard explanation."
    finally:
        if own:
            await client.aclose()


@router.post("/patterns")
async def chart_patterns(body: PatternsIn, request: Request):
    rows = sorted({r.date: r.close for r in body.series}.items())
    dates = [d.isoformat() for d, _ in rows]
    close = [c for _, c in rows]
    guide = text.guide_list()
    if len(close) < patterns.MIN_BARS:
        return {
            "symbol": body.symbol, "as_of": dates[-1], "patterns": [], "recent_break": None, "guide": guide, "source": "template", "warnings": [],
            "commentary": {
                "headline": "Not enough history to look for patterns",
                "body": f"Chart patterns need at least {patterns.MIN_BARS} trading days of prices. This analysis has {len(close)}. Analyse a longer date range and this view will fill in.",
                "watch": [], "caveat": text.LIMITS,
            },
        }
    found = await asyncio.to_thread(patterns.detect, dates, close)
    rb = await asyncio.to_thread(patterns.recent_break, dates, close)
    if rb and any(p["id"] == rb["id"] and p["start_date"] == rb["pattern"]["start_date"] for p in found):
        rb = None  # already shown as a current pattern (a break from the last session or two)
    ctx = text.market_context(dates, close)
    commentary, source, warnings = text.template_commentary(found, ctx, rb), "template", []
    if body.narrate and config.ica_configured():
        try:
            ai, warn = await asyncio.wait_for(_ai_commentary(text.ai_digest(found, ctx, body.symbol, rb), getattr(request.app.state, "http", None)), AI_TIMEOUT_S)
        except asyncio.TimeoutError:
            ai, warn = None, "The AI took too long, so this is the standard explanation."
        if ai:
            commentary = {**ai, "caveat": text.LIMITS}
            source = "ai"
        if warn:
            warnings.append(warn)
    return {"symbol": body.symbol, "as_of": dates[-1], "patterns": found, "recent_break": rb, "guide": guide, "commentary": commentary,
            "source": source, "model": config.ica_model() if source == "ai" else None, "warnings": warnings}
