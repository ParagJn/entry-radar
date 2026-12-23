"""Small sanitising helpers: the Coach only ever lets numbers, ISO dates, known enum codes and a cleaned symbol through."""
from __future__ import annotations

import math
import re
from datetime import date

_SYMBOL_OK = re.compile(r"[A-Za-z0-9.\-:_]*")


def clean_symbol(v) -> str:
    """Letters, digits and . - : _ only, at most 32 characters. The text is CUT at the first other character
    (a space, bracket, slash...), so a sentence smuggled into a file name cannot survive as a run of words."""
    if not isinstance(v, str):
        return ""
    return _SYMBOL_OK.match(v.strip()).group(0)[:32]


def currency_for(symbol: str) -> str:
    return "\u20b9" if symbol.upper().endswith((".NS", ".BO")) else "$"


def fnum(v, nd: int | None = None) -> float | None:
    """A finite number or None (bools, strings, NaN and inf are not numbers)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    if not math.isfinite(f):
        return None
    return round(f, nd) if nd is not None else f


def inum(v) -> int | None:
    f = fnum(v)
    if f is None or f != int(f):
        return None
    return int(f)


def iso(v) -> str | None:
    if not isinstance(v, str):
        return None
    s = v[:10]
    if len(s) != 10 or len(v) > 32:
        return None
    try:
        date.fromisoformat(s)
    except ValueError:
        return None
    return s


def code(v, allowed) -> str | None:
    return v if isinstance(v, str) and v in allowed else None
