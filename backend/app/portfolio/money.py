"""Exact money helpers for Live mode.

Money is whole paise (int) in the database and in every calculation. Rounding is always Decimal ROUND_HALF_UP to a
whole paise. Floats appear only at the very edge: when a JSON number is read (converted with Decimal(str(x))) and when a
rupee amount is written back to JSON.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

MAX_RUPEES = Decimal("100000000000")  # Rs 10,000 crore: far above any real amount, far below any overflow


def round_half_up(x: Decimal) -> int:
    """Round a Decimal to a whole number, halves away from zero."""
    with localcontext() as ctx:
        ctx.prec = 60
        return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def rupees_to_paise(value, label: str = "amount") -> int:
    """JSON rupees (int/float/str, at most 2 decimals) -> whole paise. Raises ValueError with a plain sentence."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"The {label} should be a number.")
    try:
        d = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"The {label} should be a number.") from None
    if not d.is_finite():
        raise ValueError(f"The {label} should be a number.")
    if abs(d) > MAX_RUPEES:
        raise ValueError(f"The {label} is too large.")
    paise = d * 100
    if paise != paise.to_integral_value():
        raise ValueError(f"The {label} can have at most 2 decimal places (paise), for example 252.45.")
    return int(paise)


def paise_to_rupees(p: int | None) -> float | None:
    """Whole paise -> rupees for JSON (exact to 2 decimals)."""
    if p is None:
        return None
    return float(Decimal(int(p)).scaleb(-2))


def paise_str(p: int) -> str:
    """Exact '1234.50' text for CSV (no float)."""
    sign = "-" if p < 0 else ""
    a = abs(int(p))
    return f"{sign}{a // 100}.{a % 100:02d}"


def fmt_inr(p: int) -> str:
    """'Rs 1,25,000.00' with Indian digit grouping (used in the plain-English working)."""
    sign = "-" if p < 0 else ""
    a = abs(int(p))
    whole, frac = a // 100, a % 100
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return f"{sign}Rs {s}.{frac:02d}"


def mul_bp(paise: int, bp: int) -> int:
    """paise * basis_points / 10000, half-up to a whole paise."""
    with localcontext() as ctx:
        ctx.prec = 60
        return round_half_up(Decimal(int(paise)) * int(bp) / Decimal(10000))


def pct(numer: int, denom: int) -> float | None:
    """numer/denom as a percent with 2 decimals (half-up); None when denom is 0."""
    if not denom:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        v = (Decimal(int(numer)) * 100 / Decimal(int(denom))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(v)


def unit_rupees(paise: int, qty: int) -> float | None:
    """paise / qty in rupees, 4 decimals (an average cost per share is not a whole paise)."""
    if not qty:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        v = (Decimal(int(paise)) / Decimal(int(qty)) / 100).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return float(v)


def allocate(total: int, weights: list[int]) -> list[int]:
    """Largest-remainder split of `total` paise across pieces by weight. The parts always sum to `total` exactly.
    Ties on the remainder go to the earlier piece."""
    if not weights:
        return []
    w_sum = sum(weights)
    if w_sum <= 0:
        raise ValueError("weights must be positive")
    base = [total * w // w_sum for w in weights]
    rem = [total * w % w_sum for w in weights]
    left = total - sum(base)
    order = sorted(range(len(weights)), key=lambda i: (-rem[i], i))
    for i in order[:left]:
        base[i] += 1
    return base


def cumulative_share(total: int, whole: int, start: int, end: int) -> int:
    """Paise of `total` that belong to shares [start, end) of a block of `whole` shares.

    Used for a BUY's fee, because the buy is consumed by sales over time. Rounding the running total (not each piece)
    means an earlier piece never changes when a later sale happens, the pieces (plus what is still held) always sum
    to exactly `total`, and each piece is within half a paise of true pro-rata."""
    def upto(k: int) -> int:
        with localcontext() as ctx:
            ctx.prec = 60
            return round_half_up(Decimal(total) * k / Decimal(whole))
    return upto(end) - upto(start)


# --- calendar -----------------------------------------------------------------------------------------
def add_months(d: date, months: int) -> date:
    """Calendar months, clamping the day (29 Feb + 12 months -> 28 Feb)."""
    idx = d.year * 12 + (d.month - 1) + months
    y, m = divmod(idx, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def fy_of(d: date) -> int:
    """Indian financial year (1 Apr to 31 Mar) by start year: 2027-03-31 -> 2026, 2027-04-01 -> 2027."""
    return d.year if d.month >= 4 else d.year - 1


def fy_label(fy: int) -> str:
    return f"FY {fy}-{(fy + 1) % 100:02d}"


def fy_range(fy: int) -> tuple[date, date]:
    return date(fy, 4, 1), date(fy + 1, 3, 31)


def today_ist() -> date:
    """'Today' for an Indian investor (UTC+5:30), so late-evening entries land on the right day."""
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
