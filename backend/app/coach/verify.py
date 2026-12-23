"""Per-note verification: schema first, then the narrator's number check against the digest.

Rules (COACH.md): every number must be in the digest (rounding tolerant) or be one of ALLOWED_SMALL (1, 2, 3, for
"1/3", "2/3", "one of three"); dates must come from the digest; the narrator's banned wording is rejected, plus
a few advice phrases; story chapter dates must be digest dates in date order.
"""
from __future__ import annotations

import re

from ..llm import narrator
from . import GLOSSARY_TERMS, STORY_IDS

ALLOWED_SMALL = {1.0, 2.0, 3.0}
ADVICE = [
    "you should buy", "you should sell", "you must buy", "you must sell", "i recommend", "we recommend",
    "buy now", "sell now", "go all in", "can't lose", "cannot lose", "easy money", "to the moon", "financial advice:",
]
BAD_TOKENS = ["None", "NaN", "nan", "undefined", "null", "Infinity", "inf"]  # case-sensitive: "none of" is fine
_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_MD1 = re.compile(rf"\b{_MON}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
_MD2 = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON}\b", re.I)
_DATE_PATTERNS = [
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b"),
    re.compile(rf"\b{_MON}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s+\d{{4}})?\b", re.I),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{_MON}(?:,?\s+\d{{4}})?\b", re.I),
]
_NUM_RE = re.compile(rf"(?<![A-Za-z0-9_.]){narrator.NUM_PATTERN}")
_NUMERIC_DATE = re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b")

LIMITS = {"headline": 90, "body": 1100, "label": 70, "value": 48, "meaning": 340, "story": 260, "takeaway": 320,
          "question": 260, "answer": 380, "term": 60}


class NoteError(ValueError):
    pass


def _s(v, field: str, *, required: bool = True, limit: int | None = None) -> str:
    if not isinstance(v, str):
        raise NoteError(f"{field} must be text")
    v = " ".join(v.split())
    if required and not v:
        raise NoteError(f"{field} is empty")
    if len(v) > (limit or LIMITS.get(field, 400)):
        raise NoteError(f"{field} is too long")
    return v


def coerce_note(raw, note_id: str, *, strict_story_count: bool = True) -> dict:
    """Validate the shape of one AI note and return the clean Note (without id/origin). Raises NoteError."""
    if not isinstance(raw, dict):
        raise NoteError("the note is not an object")
    out = {
        "headline": _s(raw.get("headline"), "headline"),
        "body": _s(raw.get("body"), "body"),
        "numbers": [], "story": [],
        "takeaway": _s(raw.get("takeaway"), "takeaway"),
        "quiz": None, "terms": [],
    }
    nums = raw.get("numbers", [])
    if nums is None:
        nums = []
    if not isinstance(nums, list) or len(nums) > 6:
        raise NoteError("numbers must be a list of at most 6 items")
    for it in nums:
        if not isinstance(it, dict):
            raise NoteError("a numbers item is not an object")
        out["numbers"].append({"label": _s(it.get("label"), "label"), "value": _s(it.get("value"), "value"),
                               "meaning": _s(it.get("meaning"), "meaning")})
    story = raw.get("story", [])
    if story is None:
        story = []
    if not isinstance(story, list):
        raise NoteError("story must be a list")
    if note_id in STORY_IDS:
        if strict_story_count and not (3 <= len(story) <= 8):
            raise NoteError("story needs 3 to 8 chapters")
        for it in story:
            if not isinstance(it, dict):
                raise NoteError("a story chapter is not an object")
            d = _s(it.get("date"), "date", limit=10)
            if not _ISO.fullmatch(d):
                raise NoteError("a chapter date is not YYYY-MM-DD")
            out["story"].append({"date": d, "text": _s(it.get("text"), "story")})
        if [c["date"] for c in out["story"]] != sorted(c["date"] for c in out["story"]):
            raise NoteError("story chapters are not in date order")
    elif story:
        raise NoteError("this note must not have story chapters")
    quiz = raw.get("quiz")
    if quiz is not None:
        if not isinstance(quiz, dict):
            raise NoteError("quiz must be an object or null")
        out["quiz"] = {"question": _s(quiz.get("question"), "question"), "answer": _s(quiz.get("answer"), "answer")}
    terms = raw.get("terms", [])
    if terms is None:
        terms = []
    if not isinstance(terms, list) or not all(isinstance(t, str) for t in terms):
        raise NoteError("terms must be a list of text")
    out["terms"] = [t for t in dict.fromkeys(terms) if t in GLOSSARY_TERMS][:6]  # unknown names are simply not linked
    return out


def flatten(note: dict) -> str:
    parts = [note.get("headline", ""), note.get("body", ""), note.get("takeaway", "")]
    for n in note.get("numbers") or []:
        parts += [n.get("value", ""), n.get("meaning", "")]  # labels are short names, checked for banned words below
    for c in note.get("story") or []:
        parts.append(c.get("text", ""))
    q = note.get("quiz")
    if q:
        parts += [q.get("question", ""), q.get("answer", "")]
    return " \u00a6 ".join(parts)


def _all_text(note: dict) -> str:
    extra = [n.get("label", "") for n in note.get("numbers") or []]
    return flatten(note) + " \u00a6 " + " \u00a6 ".join(extra)


def extract_numbers(text: str) -> list[tuple[str, float, int]]:
    """Like narrator.extract_numbers, but only REAL dates are removed first (the narrator's month pattern also
    swallows words such as 'decline 12'), so a number can never hide behind a word that starts like a month."""
    for pat in _DATE_PATTERNS:
        text = pat.sub(" ", text)
    out = []
    for m in _NUM_RE.finditer(text):
        tok = m.group(0).rstrip(",")
        clean = tok.replace(",", "")
        try:
            val = float(clean)
        except ValueError:
            continue
        out.append((tok, val, len(clean.split(".")[1]) if "." in clean else 0))
    return out


def check_numbers(text: str, digest: dict, pool: list[float] | None = None) -> list[str]:
    pool = pool if pool is not None else narrator.digest_values(digest)
    bad: list[str] = []
    for tok, val, dec in extract_numbers(text):
        if dec == 0 and val in ALLOWED_SMALL:
            continue
        if not narrator.number_matches(val, dec, pool) and tok not in bad:
            bad.append(tok)
    return bad


def check_dates(text: str, dates: set[str]) -> list[str]:
    problems = []
    for d in dict.fromkeys(_ISO.findall(text)):
        if d not in dates:
            problems.append(f"date {d} is not in the digest")
    md = {(int(x[5:7]), int(x[8:10])) for x in dates}
    for m in _MD1.finditer(text):
        if (_MONTHS[m.group(1).lower()[:3]], int(m.group(2))) not in md:
            problems.append(f"date '{m.group(0)}' is not in the digest")
    for m in _MD2.finditer(text):
        if (_MONTHS[m.group(2).lower()[:3]], int(m.group(1))) not in md:
            problems.append(f"date '{m.group(0)}' is not in the digest")
    if _NUMERIC_DATE.search(text):
        problems.append("write dates as YYYY-MM-DD")
    return problems


def verify_note(note: dict, digest: dict, dates: set[str], pool: list[float] | None = None) -> list[str]:
    """Problems with one (already shape-checked) note; empty means it passed."""
    problems: list[str] = []
    text = _all_text(note)
    lower = text.lower()
    for word in narrator.BANNED + ADVICE:
        if word in lower:
            problems.append(f"banned wording '{word}'")
    for tok in BAD_TOKENS:
        if re.search(rf"\b{tok}\b", text):
            problems.append(f"the word '{tok}' must not appear")
    if "<" in text or ">" in text or "http" in lower or "```" in text:
        problems.append("no markup, code or links")
    bad = check_numbers(text, digest, pool)
    if bad:
        problems.append("numbers not found in the digest: " + ", ".join(bad))
    problems += check_dates(text, dates)
    for c in note.get("story") or []:
        if c["date"] not in dates:
            problems.append(f"chapter date {c['date']} is not in the digest")
    return problems
