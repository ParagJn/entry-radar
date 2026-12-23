"""Number and sentence formatting for templates. Callers skip a sentence when a value is None, so text never
contains None/nan."""
from __future__ import annotations

RUPEE = "\u20b9"
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def num(x, nd: int | None = None) -> str | None:
    """20.0 -> '20', 0.67 -> '0.67', 1.30 -> '1.3'. Rounds to nd places first when given."""
    if x is None:
        return None
    if nd is not None:
        x = round(float(x), nd)
    s = f"{x:.6f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)
    return "0" if s in ("-0", "") else s


def _grouped(x: float, nd: int, indian: bool) -> str:
    if not indian or abs(x) < 100_000:
        return f"{abs(x):,.{nd}f}"
    whole, _, frac = f"{abs(x):.{nd}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    parts: list[str] = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail]) + ("." + frac if frac else "")


def money(cur: str, x, nd: int = 2) -> str | None:
    if x is None:
        return None
    return f"{'-' if x < 0 else ''}{cur}{_grouped(x, nd, cur == RUPEE)}"


def pct(x, nd: int = 1, sign: bool = False) -> str | None:
    """Percent with trailing zeros trimmed. sign=True adds + or - ; otherwise the absolute value is shown."""
    if x is None:
        return None
    s = num(abs(x), nd)
    if sign:
        return ("+" if x > 0 else ("-" if x < 0 else "")) + s + "%"
    return s + "%"


def times(x) -> str | None:
    return None if x is None else f"{num(x, 2)} times"


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {many or one + 's'}"


def md(iso: str | None) -> str | None:
    """'2026-10-14' -> '14 Oct' (a short date inside a sentence)."""
    if not iso or len(iso) < 10:
        return None
    try:
        return f"{int(iso[8:10])} {_MONTHS[int(iso[5:7]) - 1]}"
    except (ValueError, IndexError):
        return None


def join_sentences(parts) -> str:
    out = []
    for p in parts:
        if not p:
            continue
        p = " ".join(str(p).split())
        if p and p[-1] not in ".!?":
            p += "."
        out.append(p)
    return " ".join(out)


def human_list(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + ", and " + items[-1] if len(items) > 2 else items[0] + " and " + items[1]
