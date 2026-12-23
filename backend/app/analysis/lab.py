"""Backtest Lab engine: replays the existing entry rules (E1..E4) with adjustable exits, costs and an equity curve.

One engine: candidates come from `rules.detect` (same flags, levels and parameters as /api/analyze) and
trades from `backtest.run_rule`; the lab only adds exit variants, costs, capital allocation and honesty checks.
Stateless and pure: the caller passes the price rows, nothing is stored. Returns are PERCENT.
It describes the past; it never predicts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from numbers import Real

import numpy as np
import pandas as pd

from . import backtest as bt
from . import flags as flags_mod
from . import levels as levels_mod
from . import lab_stats as ls
from . import rules as rules_mod
from . import swings as swings_mod
from .engine import _num, _sanitize
from .features import prepare
from .params import Params

MIN_ROWS, MAX_ROWS = 30, 5000
RULE_IDS = ["E1", "E2", "E3", "E4"]
SKIP_REASON = "Not enough free money: other trades were already using it"

NOTES = [
    "A back-test replays the past. It cannot tell you what happens next.",
    "Costs here are a guess. Small, thinly traded stocks can cost much more to buy and sell than shown.",
    "Every trade is assumed to fill at the closing price. Real fills can be worse.",
    "The more settings you try, the more likely you are to find one that only worked by luck.",
]

# name -> (low, high, whole_number, plain label)
OVERRIDES: dict[str, tuple[float, float, bool, str]] = {
    "ign_ret": (0.03, 0.30, False, "the ignition day rise"),
    "ign_vol": (1.5, 20, False, "the ignition volume multiple"),
    "flush_ret": (-0.30, -0.02, False, "the flush day drop"),
    "flush_vol": (1, 10, False, "the flush volume multiple"),
    "e1_near": (0.002, 0.05, False, "how close to support rule E1 must be"),
    "e1_dd": (-40, -3, False, "how far below the 20-day high rule E1 needs the stock to be"),
    "e1_stop": (0.005, 0.2, False, "the E1 stop distance under support"),
    "e3_break": (0.005, 0.15, False, "how far above the base rule E3 needs the close to be"),
    "e3_vol": (1, 6, False, "the E3 breakout volume multiple"),
    "e3_stop": (0.002, 0.1, False, "the E3 stop distance under the base low"),
    "base_min_days": (2, 10, True, "the minimum number of quiet days in a base"),
    "e3_window": (3, 40, True, "how many days a base stays usable"),
}

SERIES_NUMERIC = ["open", "high", "low", "close", "volume", "delivery_pct", "bulk_cr"]


class LabError(ValueError):
    """A validation problem. The message is one plain-English sentence safe to show to a child."""


# ----------------------------------------------------------------------------- request parsing
@dataclass
class LabRequest:
    df: pd.DataFrame
    rules: list[str]
    stop_mode: str = "rule"
    fixed_stop_pct: float = 6.0
    trail_pct: float = 7.0
    time_stop_days: int = 10
    targets_mode: str = "resistance"
    target_steps_pct: list[float] = field(default_factory=lambda: [6.0, 12.0, 20.0])
    brokerage_pct: float = 0.10
    slippage_pct: float = 0.10
    position_frac: float = 0.33
    entry_overrides: dict = field(default_factory=dict)
    include_luck_check: bool = True
    include_sensitivity: bool = False

    @property
    def cost_pct(self) -> float:
        return 2.0 * (self.brokerage_pct + self.slippage_pct)


def _is_num(v) -> bool:
    return isinstance(v, Real) and not isinstance(v, bool)


def _number(v, label: str, lo: float, hi: float, *, whole: bool = False) -> float:
    if not _is_num(v) or not math.isfinite(float(v)):
        raise LabError(f"{label[0].upper()}{label[1:]} should be a number.")
    x = float(v)
    if x < lo or x > hi:
        raise LabError(f"{label[0].upper()}{label[1:]} should be between {lo:g} and {hi:g}.")
    if whole:
        if x != int(x):
            raise LabError(f"{label[0].upper()}{label[1:]} should be a whole number.")
        return int(x)
    return x


def _series_frame(rows) -> pd.DataFrame:
    if not isinstance(rows, list):
        raise LabError("Please send the price rows as a list called series.")
    if len(rows) < MIN_ROWS:
        raise LabError(f"The lab needs at least {MIN_ROWS} days of prices, but only {len(rows)} were sent.")
    if len(rows) > MAX_ROWS:
        raise LabError(f"The lab accepts at most {MAX_ROWS} days of prices, but {len(rows)} were sent.")
    cols: dict[str, list] = {"date": []} | {c: [] for c in SERIES_NUMERIC}
    for k, r in enumerate(rows, start=1):
        if not isinstance(r, dict):
            raise LabError(f"Price row {k} is not a set of fields.")
        cols["date"].append(r.get("date"))
        for c in SERIES_NUMERIC:
            v = r.get(c)
            if v is None:
                if c == "close":
                    raise LabError(f"Price row {k} has no closing price.")
                cols[c].append(np.nan)
                continue
            if not _is_num(v) or not math.isfinite(float(v)):
                raise LabError(f"Price row {k} has a {c.replace('_', ' ')} that is not a usable number.")
            if float(v) < 0 or (c == "close" and float(v) == 0):
                raise LabError(f"Price row {k} has a negative or zero {c.replace('_', ' ')}.")
            cols[c].append(float(v))
    dates = pd.to_datetime(pd.Series(cols["date"], dtype="object"), errors="coerce")
    if dates.isna().any():
        bad = int(np.flatnonzero(dates.isna().to_numpy())[0]) + 1
        raise LabError(f"Price row {bad} has a date that does not look like 2026-12-21.")
    cols["date"] = dates
    df = pd.DataFrame(cols)
    from .features import clean  # same cleaning as the main analysis (sort, drop duplicate dates)

    out = clean(df)
    if len(out) < MIN_ROWS:
        raise LabError(f"The lab needs at least {MIN_ROWS} different days of prices, but only {len(out)} were usable.")
    return out


def parse_request(body) -> LabRequest:
    if not isinstance(body, dict):
        raise LabError("The request should be a JSON object.")
    df = _series_frame(body.get("series"))

    rules_in = body.get("rules")
    if not isinstance(rules_in, list) or not rules_in:
        raise LabError("Pick at least one entry rule to test (E1, E2, E3 or E4).")
    rules: list[str] = []
    for r in rules_in:
        if r not in RULE_IDS:
            raise LabError(f"'{r}' is not an entry rule I know. Use E1, E2, E3 or E4.")
        if r not in rules:  # a repeated rule is simply tested once
            rules.append(r)

    ex = body.get("exits") if body.get("exits") is not None else {}
    if not isinstance(ex, dict):
        raise LabError("The exit settings should be a set of fields.")
    req = LabRequest(df=df, rules=rules)
    sm = ex.get("stop_mode", "rule")
    if sm not in ("rule", "fixed", "none"):
        raise LabError("The stop should be the rule's own stop, a fixed percentage, or none.")
    req.stop_mode = sm
    req.fixed_stop_pct = _number(ex.get("fixed_stop_pct", 6.0), "the fixed stop percentage", 0.5, 40)
    tr = ex.get("trail_pct", 7.0)
    if not _is_num(tr) or not math.isfinite(float(tr)):
        raise LabError("The trailing stop should be a number.")
    if float(tr) != 0:
        tr = _number(tr, "the trailing stop percentage (0 turns it off)", 1, 40)
    req.trail_pct = float(tr)
    req.time_stop_days = int(_number(ex.get("time_stop_days", 10), "the time stop (days)", 1, 60, whole=True))
    tm = ex.get("targets_mode", "resistance")
    if tm not in ("resistance", "fixed"):
        raise LabError("Targets should be resistance levels or fixed steps.")
    req.targets_mode = tm
    steps = ex.get("target_steps_pct", [6, 12, 20])
    if not isinstance(steps, list) or not 1 <= len(steps) <= 3:
        raise LabError("Give one to three target steps, for example 6, 12 and 20 percent.")
    vals = [_number(s, "each target step", 0.5, 200) for s in steps]
    if any(b <= a for a, b in zip(vals, vals[1:])):
        raise LabError("Target steps should get bigger each time, for example 6, 12, 20.")
    req.target_steps_pct = vals

    co = body.get("costs") if body.get("costs") is not None else {}
    if not isinstance(co, dict):
        raise LabError("The cost settings should be a set of fields.")
    req.brokerage_pct = _number(co.get("brokerage_pct", 0.10), "brokerage", 0, 5)
    req.slippage_pct = _number(co.get("slippage_pct", 0.10), "slippage", 0, 5)
    req.position_frac = _number(body.get("position_frac", 0.33), "the share of money per trade", 0.05, 1)

    ov = body.get("entry_overrides") if body.get("entry_overrides") is not None else {}
    if not isinstance(ov, dict):
        raise LabError("The extra rule settings should be a set of fields.")
    for key, v in ov.items():
        if key not in OVERRIDES:
            raise LabError(f"'{key}' is not a rule setting you can change here.")
        lo, hi, whole, label = OVERRIDES[key]
        req.entry_overrides[key] = _number(v, f"{label} ({key})", lo, hi, whole=whole)

    for flag in ("include_luck_check", "include_sensitivity"):
        v = body.get(flag, getattr(req, flag))
        if not isinstance(v, bool):
            raise LabError(f"{flag.replace('_', ' ').capitalize()} should be true or false.")
        setattr(req, flag, v)
    return req


def make_params(req: LabRequest) -> Params:
    p = Params(**req.entry_overrides)
    return replace(p, trail_pct=req.trail_pct / 100.0, time_stop_days=req.time_stop_days)


def settings_echo(req: LabRequest) -> dict:
    return {
        "rules": list(req.rules),
        "exits": {"stop_mode": req.stop_mode, "fixed_stop_pct": req.fixed_stop_pct, "trail_pct": req.trail_pct,
                  "time_stop_days": req.time_stop_days, "targets_mode": req.targets_mode,
                  "target_steps_pct": list(req.target_steps_pct)},
        "costs": {"brokerage_pct": req.brokerage_pct, "slippage_pct": req.slippage_pct},
        "position_frac": req.position_frac,
        "entry_overrides": dict(req.entry_overrides),
        "include_luck_check": req.include_luck_check,
        "include_sensitivity": req.include_sensitivity,
    }


def exits_are_default(req: LabRequest) -> bool:
    base = Params()
    return (req.stop_mode == "rule" and req.targets_mode == "resistance"
            and abs(req.trail_pct / 100.0 - base.trail_pct) < 1e-12 and req.time_stop_days == base.time_stop_days)


def overrides_are_default(req: LabRequest) -> bool:
    base = Params()
    return all(abs(float(v) - float(getattr(base, k))) < 1e-12 for k, v in req.entry_overrides.items())


# ----------------------------------------------------------------------------- candidates and trades
@dataclass
class Context:
    d: pd.DataFrame
    avail: dict
    p: Params
    close: np.ndarray
    dates: list[str]
    fl: dict
    states: list[dict]
    cands: dict[str, list[dict]]


def build_context(df: pd.DataFrame, p: Params) -> Context:
    """Same pipeline as engine.analyze up to the entry candidates (no look-ahead is added or removed)."""
    d, avail = prepare(df, p)
    close = d["close"].to_numpy(float)
    dates = d["date"].dt.strftime("%Y-%m-%d").tolist()
    piv_lvl, _ = swings_mod.zigzag(close, p.level_swing_pct)
    fl = flags_mod.compute_flags(d, p, avail, piv_lvl)
    states = levels_mod.level_state(close, d["hi60"].to_numpy(float), d["lo60"].to_numpy(float), piv_lvl, p)
    cands = rules_mod.detect(d, fl, states, avail, p)
    return Context(d, avail, p, close, dates, fl, states, cands)


def simulate_rules(ctx: Context, rules: list[str], p: Params, *, stop_mode="rule", fixed_stop_pct=None,
                   fixed_targets_pct=None, cost_pct=0.0, trace=False) -> tuple[list[dict], int]:
    """Raw trades (before capital allocation) for the runnable rules, sorted like the Entry rules table.
    Returns (trades, number of trades still open at the end of the data)."""
    out: list[dict] = []
    unresolved: list[int] = []
    for rid in rules:
        for t in bt.run_rule(ctx.close, ctx.cands[rid], ctx.states, ctx.fl["bulk"], rid == "E4", p,
                             stop_mode=stop_mode, fixed_stop_pct=fixed_stop_pct, fixed_targets_pct=fixed_targets_pct,
                             trace=trace, unresolved=unresolved):
            g = round(t["ret_pct"], 2)
            net = round(g - cost_pct, 2)
            row = {"rule": rid, "entry_idx": t["entry_idx"], "exit_idx": t["exit_idx"],
                   "entry_date": ctx.dates[t["entry_idx"]], "exit_date": ctx.dates[t["exit_idx"]],
                   "entry_px": _num(t["entry_px"]), "exit_px": _num(t["exit_px"]),
                   "gross_ret_pct": g, "cost_pct": round(cost_pct, 4), "ret_pct": net,
                   "exit_reason": t["exit_reason"], "days_held": t["exit_idx"] - t["entry_idx"]}
            if trace:
                row["path"] = t["path"]
                row["stop"] = t["stop"]
                row["entry_px_raw"] = t["entry_px"]
            out.append(row)
    out.sort(key=lambda t: (t["entry_date"], t["rule"]))
    return out, len(unresolved)


def _fixed_targets(req: LabRequest):
    return req.target_steps_pct if req.targets_mode == "fixed" else None


def runnable_rules(req: LabRequest, avail: dict) -> tuple[list[str], list[dict]]:
    ok, unavailable = [], []
    for rid in req.rules:
        needs = rules_mod.na_reason(rid, avail)
        if needs:
            unavailable.append({"rule": rid, "needs": needs})
        else:
            ok.append(rid)
    return ok, unavailable


def raw_trades(df: pd.DataFrame, rules: list[str] | None = None, *, stop_mode="rule", fixed_stop_pct=6.0,
               trail_pct=7.0, time_stop_days=10, fixed_targets_pct=None, cost_pct=0.0,
               entry_overrides: dict | None = None) -> list[dict]:
    """Public helper: the lab's raw trade list (before capital allocation). With defaults it equals
    engine.analyze(df)["backtest"]["trades"] (the parity guard)."""
    p = replace(Params(**(entry_overrides or {})), trail_pct=trail_pct / 100.0, time_stop_days=time_stop_days)
    ctx = build_context(df, p)
    ok = [r for r in (rules or RULE_IDS) if not rules_mod.na_reason(r, ctx.avail)]
    trades, _ = simulate_rules(ctx, ok, p, stop_mode=stop_mode, fixed_stop_pct=fixed_stop_pct,
                               fixed_targets_pct=fixed_targets_pct, cost_pct=cost_pct)
    return [{k: t[k] for k in ("rule", "entry_date", "entry_px", "exit_date", "exit_px", "ret_pct", "exit_reason")}
            for t in trades]


# ----------------------------------------------------------------------------- capital allocation / equity
def allocate(n: int, trades: list[dict], frac: float) -> tuple[list[float], list[bool], float]:
    """Run trades (ordered by entry day, then rule) through a 100-based account, one day at a time.

    Each trade invests `frac` of the equity at its entry day; it is skipped if the money already invested
    plus this trade would be more than 100% of equity. The entry-side cost (half of `cost_pct`) is paid on the
    entry day and the exit-side half on the exit day. Returns (daily equity, taken flags, time-in-market %).
    A trade needs entry_idx, exit_idx, cost_pct and path (value per 1.0 invested at each close from entry to exit)."""
    cash = 100.0
    open_pos: list[dict] = []
    by_entry: dict[int, list[int]] = {}
    for k, t in enumerate(trades):
        by_entry.setdefault(t["entry_idx"], []).append(k)
    taken = [False] * len(trades)
    equity: list[float] = []
    in_market = 0

    def mtm(pos, i):
        return pos["size"] * (pos["t"]["path"][i - pos["t"]["entry_idx"]] - pos["c"] / 2.0)

    for i in range(n):
        busy = bool(open_pos)  # a position carried into today counts as "in the market" today, exit day included
        for pos in [x for x in open_pos if x["t"]["exit_idx"] == i]:
            cash += pos["size"] * (pos["t"]["path"][-1] - pos["c"])
            open_pos.remove(pos)
        for k in by_entry.get(i, []):
            eq_now = cash + sum(mtm(x, i) for x in open_pos)
            invested = eq_now - cash
            if eq_now <= 0 or invested / eq_now + frac > 1.0 + 1e-9:
                continue
            size = frac * eq_now
            cash -= size
            open_pos.append({"t": trades[k], "size": size, "c": trades[k]["cost_pct"] / 100.0})
            taken[k] = True
        equity.append(cash + sum(mtm(x, i) for x in open_pos))
        if busy or open_pos:
            in_market += 1
    return equity, taken, 100.0 * in_market / n if n else 0.0


def _drawdowns(equity: list[float]) -> list[float]:
    peak, out = 100.0, []
    for e in equity:
        peak = max(peak, e)
        out.append((e / peak - 1.0) * 100.0)
    return out


# ----------------------------------------------------------------------------- main
def run_lab(req: LabRequest) -> dict:
    p = make_params(req)
    ctx = build_context(req.df, p)
    n = len(ctx.d)
    ok, unavailable = runnable_rules(req, ctx.avail)
    fixed_targets = _fixed_targets(req)
    cost = req.cost_pct

    trades, n_unresolved = simulate_rules(ctx, ok, p, stop_mode=req.stop_mode, fixed_stop_pct=req.fixed_stop_pct,
                                          fixed_targets_pct=fixed_targets, cost_pct=cost, trace=True)
    order = {r: k for k, r in enumerate(RULE_IDS)}
    trades.sort(key=lambda t: (t["entry_idx"], order[t["rule"]]))
    equity, taken_flags, tim = allocate(n, trades, req.position_frac)
    for t, tk in zip(trades, taken_flags):
        t["taken"] = tk
        t["skipped_reason"] = None if tk else SKIP_REASON
    taken = [t for t in trades if t["taken"]]
    n_skipped = len(trades) - len(taken)

    close = ctx.close
    dd = _drawdowns(equity)
    summary = ls.trade_stats([t["ret_pct"] for t in taken])
    summary.update(max_drawdown_pct=_num(min(dd) if dd else 0.0), time_in_market_pct=_num(tim, 1),
                   total_return_pct=_num(equity[-1] - 100.0))
    by_rule = {rid: ls.trade_stats([t["ret_pct"] for t in taken if t["rule"] == rid]) for rid in ok}

    eq_rows = [{"date": ctx.dates[i], "strategy": round(equity[i], 3), "buy_hold": round(close[i] / close[0] * 100.0, 3),
                "drawdown_pct": round(dd[i], 2)} for i in range(n)]

    out_trades = []
    for t in sorted(trades, key=lambda t: (t["entry_date"], t["rule"])):
        out_trades.append({k: t[k] for k in ("rule", "entry_date", "entry_px", "exit_date", "exit_px", "gross_ret_pct",
                                            "cost_pct", "ret_pct", "exit_reason", "days_held", "taken", "skipped_reason")})

    split = ls.split_check(taken)

    luck = None
    warnings: list[str] = []
    if req.include_luck_check:
        if len(taken) >= 3:
            luck = ls.luck_check(close, ctx.states, taken, p, stop_mode=req.stop_mode,
                                 fixed_stop_pct=req.fixed_stop_pct, fixed_targets_pct=fixed_targets, cost_pct=cost)
        if luck is None:
            warnings.append("The random-luck check needs at least 3 trades, so it was skipped.")

    sens = None
    if req.include_sensitivity:
        sens = ls.sensitivity(close, {r: ctx.cands[r] for r in ok}, ctx.states, ctx.fl["bulk"], p,
                              trail_on=req.trail_pct > 0, stop_mode=req.stop_mode, fixed_stop_pct=req.fixed_stop_pct,
                              fixed_targets_pct=fixed_targets, cost_pct=cost)

    is_default = exits_are_default(req) and overrides_are_default(req) and cost == 0
    tuned = not (exits_are_default(req) and overrides_are_default(req))

    # ---- warnings (plain English)
    nt = len(taken)
    if nt < ls.THIN_N:
        warnings.insert(0, "No trades were taken, so there is nothing to measure." if nt == 0 else
                        f"Only {nt} trade{'s' if nt != 1 else ''} {'were' if nt != 1 else 'was'} taken. That is a thin sample, "
                        "so treat the numbers as a rough hint, not a result.")
    if n_skipped:
        warnings.append(f"{n_skipped} trade{'s were' if n_skipped != 1 else ' was'} skipped because other trades were already "
                        "using all the money. They are still listed, greyed out.")
    for u in unavailable:
        warnings.append(f"{u['rule']} was left out because the data it needs ({', '.join(u['needs'])}) is missing.")
    if n_unresolved:
        warnings.append(f"{n_unresolved} trade{'s were' if n_unresolved != 1 else ' was'} still open at the end of the data "
                        "and are not counted.")
    if tuned:
        warnings.append("These settings differ from the defaults. If you chose them because they looked best on this "
                        "history, the result will look better than it should.")
    if n < 250:
        warnings.append("Less than a year of prices; results are very uncertain.")

    return _sanitize({
        "settings": settings_echo(req),
        "is_default": is_default,
        "window": {"start": ctx.dates[0], "end": ctx.dates[-1], "n_days": n},
        "unavailable": unavailable,
        "summary": summary,
        "by_rule": by_rule,
        "trades": out_trades,
        "equity": eq_rows,
        "split": split,
        "luck_check": luck,
        "sensitivity": sens,
        "warnings": warnings,
        "notes": list(NOTES),
    })


def run_lab_body(body) -> dict:
    return run_lab(parse_request(body))
