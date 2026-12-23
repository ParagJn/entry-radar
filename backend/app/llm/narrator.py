"""AI read of the computed result: generate -> verify -> retry, with a deterministic fallback.

The model may only explain numbers that are already in the analysis. A verifier extracts every
number the text cites and rejects the text if any is not in the digest (within rounding), or if it
uses banned certainty wording.
"""
from __future__ import annotations

import json
import re
from datetime import date

import httpx

from .. import config
from . import ica

MAX_RETRIES = 2
RECENT_DAYS = 60
THIN_N = 8

BANNED = [
    "guaranteed", "guarantee", "sure profit", "sure-shot", "sure shot", "will rise", "will surge",
    "is manipulated", "are manipulated", "was manipulated", "certain profit", "risk-free", "risk free",
]

BASE_CAVEAT = "Thin samples and missing delivery % or bulk-deal data limit confidence in every rule shown here."
DISCLAIMER_CAVEAT = "This describes past price and volume patterns. It is not investment advice and cannot show manipulation."

SYSTEM_PROMPT = (
    "You explain a stock-pattern analysis to a retail trader taking a high-risk, short-term decision. "
    "You are given a JSON digest of numbers that were already computed. Rules:\n"
    "1. Use ONLY numbers that appear in the digest. Never invent, estimate, sum or convert numbers. "
    "Quote them as they appear (rounding to the digest's precision is fine).\n"
    "2. Describe patterns and levels, never claim manipulation or certainty. Do not use words like "
    "'guaranteed', 'sure profit', 'will rise', 'is manipulated'. Say 'pattern flags' and 'pattern risk'.\n"
    "3. Mention sample sizes for any back-test result you cite, and call samples with thin=true thin.\n"
    "4. Plain English, short sentences.\n"
    'Reply with JSON only: {"summary": "2-3 sentences", "bullets": ["3 to 6 short points"], '
    '"caveats": ["1 to 3 short points"]}.'
)

# ------------------------------------------------------------------ digest

_NUM = r"-?\d[\d,]*(?:\.\d+)?"


def _g(d, *path, default=None):
    cur = d
    for p in path:
        if isinstance(cur, dict):
            cur = cur.get(p)
        else:
            return default
        if cur is None:
            return default
    return cur


def build_digest(result: dict) -> dict:
    """Compact, number-bearing view of the analysis. Everything the narrative may cite lives here."""
    cur = result.get("current") or {}
    meta = result.get("meta") or {}
    risk = result.get("risk") or {}
    plan = result.get("plan") or {}
    levels = result.get("levels") or {}
    flags = result.get("flags") or []

    end = None
    try:
        end = date.fromisoformat(str(cur.get("date") or meta.get("end"))[:10])
    except ValueError:
        pass
    recent = []
    for f in flags:
        try:
            fd = date.fromisoformat(str(f.get("date"))[:10])
        except ValueError:
            continue
        if end is None or 0 <= (end - fd).days <= RECENT_DAYS:
            recent.append(
                {"date": f.get("date"), "type": f.get("type"), "severity": f.get("severity"),
                 "price": f.get("price"), "title": f.get("title")}
            )

    entries = []
    for e in plan.get("entries") or []:
        bt = e.get("backtest") or {}
        entries.append(
            {
                "id": e.get("id"), "name": e.get("name"), "status": e.get("status"),
                "trigger_price": e.get("trigger_price"), "stop": e.get("stop"), "size": e.get("size"),
                "needs": e.get("needs") or [],
                "backtest": (
                    {
                        "n": bt.get("n"),
                        "win_rate_pct": round(bt["win_rate"] * 100, 1) if isinstance(bt.get("win_rate"), (int, float)) else None,
                        "median_ret_pct": bt.get("median_ret"), "avg_ret_pct": bt.get("avg_ret"),
                        "worst_pct": bt.get("worst"), "horizon_days": bt.get("horizon_days"), "thin": bt.get("thin"),
                    }
                    if bt else None
                ),
            }
        )
    exits = [{"id": x.get("id"), "name": x.get("name"), "targets": x.get("targets") or []} for x in plan.get("exits") or []]

    return {
        "window_days": RECENT_DAYS,
        "meta": {
            "symbol": meta.get("symbol"), "n_days": meta.get("n_days"),
            "has_delivery": meta.get("has_delivery"), "has_deals": meta.get("has_deals"),
        },
        "current": {
            "date": cur.get("date"), "close": cur.get("close"), "dd20_pct": cur.get("dd20"),
            "vol_ratio": cur.get("vol_ratio"), "state": cur.get("state"), "stance": cur.get("stance"),
            "headline": cur.get("headline"),
        },
        "risk": {
            "score": risk.get("score"), "label": risk.get("label"),
            "components": [
                {"name": c.get("name"), "value": c.get("value"), "points": c.get("points")}
                for c in risk.get("components") or []
            ],
        },
        "recent_flags": recent,
        "recent_flag_count": len(recent),
        "levels": {
            "support": [{"price": s.get("price"), "touches": s.get("touches")} for s in levels.get("support") or []][:4],
            "resistance": [{"price": s.get("price"), "touches": s.get("touches")} for s in levels.get("resistance") or []][:4],
            "ceiling": _g(levels, "ceiling", "price"),
        },
        "plan": {
            "entries": entries, "exits": exits, "stop_rule": plan.get("stop_rule"),
            "time_stop_days": plan.get("time_stop_days"),
        },
    }


# ------------------------------------------------------------------ verifier

_DATE_PATTERNS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b"),
    re.compile(
        r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?\b",
        re.I,
    ),
    re.compile(
        r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:,?\s+\d{4})?\b",
        re.I,
    ),
]


def _strip_dates(text: str) -> str:
    for pat in _DATE_PATTERNS:
        text = pat.sub(" ", text)
    return text


def extract_numbers(text: str) -> list[tuple[str, float, int]]:
    """(token, value, decimals) for each number in `text`, ignoring dates and ids like E1 / MA20."""
    out = []
    for m in re.finditer(rf"(?<![A-Za-z0-9_.]){_NUM}", _strip_dates(text)):
        tok = m.group(0).rstrip(",")
        clean = tok.replace(",", "")
        try:
            val = float(clean)
        except ValueError:
            continue
        dec = len(clean.split(".")[1]) if "." in clean else 0
        out.append((tok, val, dec))
    return out


def _digest_values(digest: dict) -> list[float]:
    blob = json.dumps(digest, default=str)
    vals: list[float] = []

    def walk(o):
        if isinstance(o, bool) or o is None:
            return
        if isinstance(o, (int, float)):
            vals.append(float(o))
        elif isinstance(o, str):
            for _t, v, _d in extract_numbers(o):
                vals.append(v)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.loads(blob))
    return vals


ALLOWED_CONTEXT = {20.0, 50.0, 60.0, 100.0}  # MA20/MA50, the 60-day window, "out of 100"


def _matches(value: float, dec: int, pool: list[float]) -> bool:
    if value in ALLOWED_CONTEXT:
        return True
    tol = 0.5 * 10 ** (-dec) + 1e-9
    for p in pool:
        for cand in (p, -p):
            if abs(value - cand) <= tol:
                return True
            if cand != 0 and abs(value - cand) / abs(cand) <= 0.005:
                return True
    return False


def verify_text(text: str, digest: dict) -> list[str]:
    """Return a list of problems (empty = passed)."""
    problems: list[str] = []
    lower = text.lower()
    for word in BANNED:
        if word in lower:
            problems.append(f"banned wording '{word}'")
    pool = _digest_values(digest)
    bad = []
    for tok, val, dec in extract_numbers(text):
        if not _matches(val, dec, pool) and tok not in bad:
            bad.append(tok)
    if bad:
        problems.append("numbers not found in the digest: " + ", ".join(bad))
    return problems


def _flatten_narrative(n: dict) -> str:
    return " \n".join([n.get("summary", "")] + list(n.get("bullets", [])) + list(n.get("caveats", [])))


# ------------------------------------------------------------------ fallback

def _fmt(x, nd=2):
    if x is None:
        return None
    if isinstance(x, float) and x == int(x) and abs(x) >= 100:
        return str(int(x))
    return f"{x:.{nd}f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def templated(digest: dict) -> dict:
    """Rule-based summary built straight from the digest numbers. No LLM."""
    cur, risk = digest["current"], digest["risk"]
    sym = digest["meta"].get("symbol") or "This stock"
    parts = []
    if cur.get("headline"):
        parts.append(str(cur["headline"]).rstrip(".") + ".")
    if cur.get("close") is not None:
        parts.append(f"{sym} last closed at {_fmt(cur['close'])}; stance is {cur.get('stance') or 'WAIT'}.")
    if risk.get("score") is not None:
        parts.append(f"Pattern risk is {risk.get('label')} at {_fmt(risk['score'])} out of 100.")
    bullets = []
    for c in (risk.get("components") or [])[:3]:
        if c.get("name") and c.get("value"):
            bullets.append(f"{c['name']}: {c['value']} ({_fmt(c.get('points'))} risk points).")
    n_flags = digest.get("recent_flag_count") or 0
    bullets.append(f"{n_flags} pattern flags fired in the last {digest['window_days']} days.")
    lv = digest["levels"]
    if lv["support"]:
        bullets.append("Nearest support: " + ", ".join(_fmt(s["price"]) for s in lv["support"][:2]) + ".")
    if lv["resistance"]:
        bullets.append("Nearest resistance: " + ", ".join(_fmt(s["price"]) for s in lv["resistance"][:2]) + ".")
    if lv.get("ceiling") is not None:
        bullets.append(f"Ceiling zone near {_fmt(lv['ceiling'])}; the plan never holds through it.")
    caveats = [BASE_CAVEAT, DISCLAIMER_CAVEAT]
    for e in digest["plan"]["entries"]:
        bt = e.get("backtest") or {}
        if e.get("status") == "live":
            line = f"Entry {e.get('id')} ({e.get('name')}) is live"
            if e.get("trigger_price") is not None:
                line += f" near {_fmt(e['trigger_price'])}"
            if e.get("stop") is not None:
                line += f" with stop {_fmt(e['stop'])}"
            if bt.get("n") is not None:
                line += f"; back-test n={bt['n']}"
                if bt.get("win_rate_pct") is not None:
                    line += f", win rate {_fmt(bt['win_rate_pct'])}%"
                if bt.get("thin"):
                    line += " (thin sample)"
            bullets.append(line + ".")
    return {"summary": " ".join(parts) or "Analysis computed; see the plan tables.", "bullets": bullets[:7], "caveats": caveats}


def _finalize(n: dict, model: str | None, verified: bool) -> dict:
    caveats = [c for c in n.get("caveats", []) if isinstance(c, str) and c.strip()]
    if not any("thin" in c.lower() and "delivery" in c.lower() for c in caveats):
        caveats.insert(0, BASE_CAVEAT)
    return {
        "summary": n.get("summary", "").strip(),
        "bullets": [b for b in n.get("bullets", []) if isinstance(b, str) and b.strip()][:7],
        "caveats": caveats[:4],
        "model": model,
        "verified": verified,
    }


# ------------------------------------------------------------------ loop

def _coerce(data: dict) -> dict:
    summary = data.get("summary")
    bullets = data.get("bullets")
    caveats = data.get("caveats")
    if not isinstance(summary, str) or not summary.strip():
        raise ica.LlmError("the AI reply had no summary")
    if not isinstance(bullets, list):
        bullets = []
    if not isinstance(caveats, list):
        caveats = []
    return {
        "summary": summary,
        "bullets": [str(b) for b in bullets if isinstance(b, (str, int, float))],
        "caveats": [str(c) for c in caveats if isinstance(c, (str, int, float))],
    }


async def narrate_ex(result: dict, http: httpx.AsyncClient) -> tuple[dict, str | None]:
    """Returns (narrative, warning). Never raises. Falls back to the templated summary."""
    digest = build_digest(result)
    fallback = _finalize(templated(digest), None, True)
    if not config.ica_configured():
        return fallback, None

    base_user = "Digest:\n" + json.dumps(digest, separators=(",", ":"), default=str)
    user = base_user
    for attempt in range(MAX_RETRIES + 1):
        try:
            raw = await ica.chat(http, SYSTEM_PROMPT, user)
        except ica.LlmError as exc:
            return fallback, f"AI read unavailable ({exc}); showing a rule-based summary instead."
        try:
            narrative = _coerce(ica.parse_json(raw))
        except ica.LlmError as exc:
            problems = [str(exc)]
        else:
            problems = verify_text(_flatten_narrative(narrative), digest)
            if not problems:
                return _finalize(narrative, config.ica_model(), True), None
        user = (
            base_user
            + "\n\nYour previous reply was rejected: "
            + "; ".join(problems)
            + ". Reply again with JSON only, using only numbers from the digest and no banned wording."
        )
    return fallback, "The AI read could not be verified against the computed numbers; showing a rule-based summary instead."


async def narrate(result: dict, http: httpx.AsyncClient) -> dict | None:
    narrative, _warning = await narrate_ex(result, http)
    return narrative


# Public names for the verifier helpers, so other modules (the Coach) can reuse them without touching privates.
strip_dates = _strip_dates
digest_values = _digest_values
number_matches = _matches
NUM_PATTERN = _NUM
