"""Coach generation: digest -> per-group AI calls (concurrent) -> per-note verification -> template fallback."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import logging
from collections import OrderedDict

import httpx

from .. import config
from ..llm import ica
from . import GROUPS, KIND_ANALYSIS, SECTION_IDS
from . import digest as digest_mod
from . import prompts, templates, verify

log = logging.getLogger("entry_radar")

MAX_TOKENS = 8000
TOTAL_TIMEOUT = 120.0
CACHE_SIZE = 32
MAX_ATTEMPTS = 2  # the first reply, then ONE retry of only the failing notes

W_OFF = "The AI part is switched off, so these notes are standard explanations."
W_DOWN = "The AI could not be reached just now, so these notes are standard explanations."
W_SLOW = "The AI took too long, so these notes are standard explanations."
W_MIXED = "Some AI notes did not match the computed numbers, so those use standard explanations instead."

_cache: OrderedDict[str, dict] = OrderedDict()


def clear_cache() -> None:
    _cache.clear()


def cache_key(kind: str, digest: dict, model: str) -> str:
    raw = "\x1f".join([kind, digest_mod.dumps(digest), model])
    return hashlib.sha256(raw.encode()).hexdigest()


def _scrub(text: str) -> str:
    key = config.ica_key()
    return text.replace(key, "***") if key else text


async def _run_group(kind: str, digest: dict, ids: list[str], http: httpx.AsyncClient, pool: list[float],
                     dates: set[str]) -> tuple[dict[str, dict], str | None]:
    """Returns (accepted AI notes by id, error code or None). Never raises except CancelledError."""
    accepted: dict[str, dict] = {}
    pending = list(ids)
    complaints: dict[str, list[str]] | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            raw = await ica.chat(http, prompts.SYSTEM, prompts.user_prompt(kind, digest, pending, complaints), max_tokens=MAX_TOKENS)
            data = ica.parse_json(raw)
        except ica.LlmError as exc:
            if attempt == 0:
                log.warning("Coach AI call failed: %s", _scrub(str(exc)))
                return accepted, "down"
            data = {}  # the retry could not be read: keep the notes already accepted
        raw_notes = data.get("notes") if isinstance(data.get("notes"), dict) else {}
        complaints = {}
        for nid in pending:
            try:
                n = verify.coerce_note(raw_notes.get(nid), nid)
            except verify.NoteError as exc:
                complaints[nid] = [f"the note was unusable: {exc}"]
                continue
            problems = verify.verify_note(n, digest, dates, pool)
            if problems:
                complaints[nid] = problems
            else:
                accepted[nid] = {"id": nid, "origin": "ai", **n}
        pending = [i for i in pending if i not in accepted]
        if not pending:
            break
    return accepted, None


async def generate(kind: str, digest: dict, http: httpx.AsyncClient | None) -> dict:
    """The full response body. Never raises for a valid digest."""
    templ = templates.build_all(kind, digest)
    ids = SECTION_IDS[kind]
    symbol = (digest.get("common") or {}).get("symbol") or ""
    out = {
        "kind": kind, "source": "template", "model": None,
        "generated_for": {"symbol": symbol, "as_of": (digest.get("common") or {}).get("as_of")},
        "notes": dict(templ), "warnings": [],
        "worked_example": digest.get("worked_example") if kind == KIND_ANALYSIS else None,
    }
    if not config.ica_configured():
        out["warnings"].append(W_OFF)
        return out

    model = config.ica_model()
    key = cache_key(kind, digest, model)
    hit = _cache.get(key)
    if hit is not None:
        _cache.move_to_end(key)
        out.update(copy.deepcopy(hit))
        return out

    own_http = http is None
    client = ica.make_client() if own_http else http
    try:
        pool = verify.narrator.digest_values(digest)
        dates = digest_mod.digest_dates(digest)
        tasks = [asyncio.ensure_future(_run_group(kind, digest, list(g), client, pool, dates)) for g in GROUPS[kind]]
        done, pending = await asyncio.wait(tasks, timeout=TOTAL_TIMEOUT)
        for t in pending:
            t.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
    finally:
        if own_http:
            await client.aclose()

    errors: list[str] = []
    n_ai = 0
    for t in tasks:
        if t in pending:
            errors.append("slow")
            continue
        try:
            accepted, err = t.result()
        except Exception:  # defensive: a bug in one group must not fail the response
            log.exception("Coach group failed")
            errors.append("down")
            continue
        if err:
            errors.append(err)
        for nid, n in accepted.items():
            out["notes"][nid] = n
            n_ai += 1

    if n_ai:
        out["model"] = model
        out["source"] = "ai" if n_ai == len(ids) else "mixed"
        if n_ai < len(ids) and not errors:
            out["warnings"].append(W_MIXED)
    if "slow" in errors:
        out["warnings"].append(W_SLOW)
    elif "down" in errors:
        out["warnings"].append(W_DOWN)
    if errors and n_ai:
        out["warnings"].append("Part of the AI was not available, so some notes are standard explanations.")
    if out["source"] == "ai" and not errors:
        _cache[key] = copy.deepcopy({"source": "ai", "model": model, "notes": out["notes"], "warnings": []})
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return out
