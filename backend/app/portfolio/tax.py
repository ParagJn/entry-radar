"""India capital-gains estimate for one financial year. Pure functions of (pieces, settings, opening carry-forward).

An ESTIMATE for learning and planning, not tax advice. Defaults are the rules in force from 23 Jul 2024 for listed
equity shares sold on a recognised exchange with STT paid; they must be confirmed for the year in question.
All amounts are whole paise (int); rates are basis points (1 bp = 0.01%).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from typing import Iterable

from .fifo import Piece
from .money import fmt_inr, fy_label, fy_of, mul_bp

NOT_HANDLED = [
    "Same-day buy-and-sell (intraday) trades: these are taxed as speculative business income, so they are shown separately and left out of the totals.",
    "Futures and options (F&O).",
    "Shares bought before 1 Feb 2018 (grandfathering of old gains).",
    "Bonus issues, splits, dividends and other corporate actions.",
    "Surcharge slabs (you enter one percentage yourself, if it applies to you).",
    "Basic-exemption adjustment (using up the tax-free part of your income with short-term gains).",
    "Advance tax and interest.",
    "Foreign shares.",
    "Shares not sold on a recognised exchange.",
]

NOTES = [
    "This is an estimate for learning and planning. It is not tax advice.",
    "The rates are the author's understanding of the rules from 23 Jul 2024 and were not checked for this year. Confirm them before relying on any number.",
    "Carrying a loss forward needs the return to be filed on time, and it can be carried for up to 8 years (check with your CA).",
]


@dataclass(frozen=True)
class TaxSettings:
    holding_months: int = 12
    stcg_rate_bp: int = 2000
    ltcg_rate_bp: int = 1250
    ltcg_exemption_paise: int = 12_500_000
    cess_bp: int = 400
    surcharge_bp: int = 0
    confirmed_on: date | None = None

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TaxResult:
    fy: int
    stcg: int
    stcl: int
    ltcg: int
    ltcl: int
    opening_stcl: int
    opening_ltcl: int
    net_stcg: int                 # after losses absorbed within the short bucket
    net_ltcg: int                 # after losses absorbed within the long bucket and by leftover short-term loss
    stcl_absorbed_by_ltcg: int
    exemption_used: int
    taxable_ltcg: int
    stcg_tax: int
    ltcg_tax: int
    surcharge: int
    cess: int
    total_tax: int
    closing_stcl: int
    closing_ltcl: int
    intraday_excluded: int
    intraday_gain: int
    steps: list[str]

    @property
    def tax_before_cess(self) -> int:
        return self.stcg_tax + self.ltcg_tax

    def working(self) -> dict:
        keys = ("stcg", "stcl", "ltcg", "ltcl", "opening_stcl", "opening_ltcl", "net_stcg", "net_ltcg",
                "stcl_absorbed_by_ltcg", "exemption_used", "taxable_ltcg", "stcg_tax", "ltcg_tax", "surcharge",
                "cess", "total_tax")
        return {k: getattr(self, k) for k in keys}


def pieces_in_fy(pieces: Iterable[Piece], fy: int) -> list[Piece]:
    return [p for p in pieces if fy_of(p.sell_date) == fy]


def compute_tax(pieces: Iterable[Piece], settings: TaxSettings, opening_stcl: int = 0, opening_ltcl: int = 0,
                fy: int | None = None) -> TaxResult:
    """Set-off for one FY.

    1. Current-year gains and losses are collected per bucket (short / long). Same-day (intraday) pieces are set aside.
    2. Loss pools = this year's loss + the opening carried-forward loss. A loss first absorbs gains in its own bucket.
    3. Any short-term loss still left absorbs long-term gain. A long-term loss NEVER absorbs short-term gain.
    4. Long-term gain left, minus the yearly exemption (not below 0), is taxed at the LTCG rate; short at the STCG rate.
    5. tax = stcg_tax + ltcg_tax; surcharge on the tax; cess on (tax + surcharge). Each rounded half-up to the paise.
    6. Losses left over are carried forward.
    """
    ps = list(pieces)
    if fy is not None:
        ps = pieces_in_fy(ps, fy)
    stcg = sum(p.gain_paise for p in ps if p.holding_class == "short" and p.gain_paise > 0)
    stcl = -sum(p.gain_paise for p in ps if p.holding_class == "short" and p.gain_paise < 0)
    ltcg = sum(p.gain_paise for p in ps if p.holding_class == "long" and p.gain_paise > 0)
    ltcl = -sum(p.gain_paise for p in ps if p.holding_class == "long" and p.gain_paise < 0)
    intraday = [p for p in ps if p.holding_class == "intraday"]
    intraday_gain = sum(p.gain_paise for p in intraday)
    opening_stcl, opening_ltcl = max(0, int(opening_stcl)), max(0, int(opening_ltcl))

    s_pool = stcl + opening_stcl
    l_pool = ltcl + opening_ltcl
    s_used = min(stcg, s_pool)
    net_stcg, stcl_left = stcg - s_used, s_pool - s_used
    l_used = min(ltcg, l_pool)
    net_ltcg, ltcl_left = ltcg - l_used, l_pool - l_used
    s_into_l = min(stcl_left, net_ltcg)
    net_ltcg -= s_into_l
    stcl_left -= s_into_l
    exemption_used = min(net_ltcg, max(0, settings.ltcg_exemption_paise))
    taxable_ltcg = net_ltcg - exemption_used
    stcg_tax = mul_bp(net_stcg, settings.stcg_rate_bp)
    ltcg_tax = mul_bp(taxable_ltcg, settings.ltcg_rate_bp)
    tax = stcg_tax + ltcg_tax
    surcharge = mul_bp(tax, settings.surcharge_bp)
    cess = mul_bp(tax + surcharge, settings.cess_bp)
    total = tax + surcharge + cess

    r = fmt_inr
    pc = lambda bp: f"{bp / 100:g}%"  # noqa: E731
    steps = [
        f"Step 1. Short-term (held up to {settings.holding_months} months): gains {r(stcg)}, losses {r(stcl)}. "
        f"Long-term: gains {r(ltcg)}, losses {r(ltcl)}."
        + (f" {len(intraday)} same-day trade(s) are set aside (not in these totals)." if intraday else ""),
        f"Step 2. Losses first cancel gains of their own kind. Short-term: you start with losses of "
        f"{r(s_pool)} (this year {r(stcl)} + carried in {r(opening_stcl)}), which cancel {r(s_used)} of short-term gains, "
        f"leaving a net short-term gain of {r(net_stcg)}. Long-term: losses of {r(l_pool)} "
        f"(this year {r(ltcl)} + carried in {r(opening_ltcl)}) cancel {r(l_used)}, leaving a net long-term gain of "
        f"{r(ltcg - l_used)}.",
        f"Step 3. A short-term loss that is still unused ({r(stcl_left + s_into_l)}) may cancel long-term gain: it cancelled "
        f"{r(s_into_l)}, so the long-term gain is now {r(net_ltcg)}. A long-term loss can never cancel a short-term gain.",
        f"Step 4. The first {r(settings.ltcg_exemption_paise)} of long-term gain in a year is tax-free: {r(exemption_used)} used, "
        f"so {r(taxable_ltcg)} is taxable.",
        f"Step 5. Short-term tax: {r(net_stcg)} x {pc(settings.stcg_rate_bp)} = {r(stcg_tax)}. "
        f"Long-term tax: {r(taxable_ltcg)} x {pc(settings.ltcg_rate_bp)} = {r(ltcg_tax)}. Tax so far {r(tax)}.",
        f"Step 6. Surcharge {pc(settings.surcharge_bp)} of the tax = {r(surcharge)}. Cess {pc(settings.cess_bp)} of "
        f"(tax + surcharge) = {r(cess)}. Estimated total = {r(total)}.",
        f"Step 7. Losses left to carry forward: short-term {r(stcl_left)}, long-term {r(ltcl_left)}.",
    ]
    return TaxResult(
        fy=fy if fy is not None else -1, stcg=stcg, stcl=stcl, ltcg=ltcg, ltcl=ltcl, opening_stcl=opening_stcl,
        opening_ltcl=opening_ltcl, net_stcg=net_stcg, net_ltcg=net_ltcg, stcl_absorbed_by_ltcg=s_into_l,
        exemption_used=exemption_used, taxable_ltcg=taxable_ltcg, stcg_tax=stcg_tax, ltcg_tax=ltcg_tax,
        surcharge=surcharge, cess=cess, total_tax=total, closing_stcl=stcl_left, closing_ltcl=ltcl_left,
        intraday_excluded=len(intraday), intraday_gain=intraday_gain, steps=steps,
    )


def label(fy: int) -> str:
    return fy_label(fy)
