"""Deterministic, beginner-friendly notes for the Backtest Lab tab, built only from the lab digest."""
from __future__ import annotations

from .fmt import human_list, join_sentences, md, num, pct, plural
from .tpl_base import PAST, g, item, note, quiz

REASON_NAME = {"target": "a target", "stop": "the stop", "trail": "the trailing stop", "time": "the time limit"}


class L:
    def __init__(self, d: dict):
        self.d = d
        self.c = d.get("common") or {}
        self.s = d.get("summary") or {}
        self.set = d.get("settings") or {}
        self.eq = d.get("equity") or {}
        self.tr = d.get("trades") or {}
        self.real = d.get("real") or {}

    @property
    def n(self):
        return self.s.get("n") or 0

    @property
    def sym(self):
        return self.c.get("symbol") or "this stock"


def lab_numbers(l: L) -> dict:
    s, c = l.s, l.c
    terms = ["Win rate", "Median", "Worst", "Best trade", "Expectancy", "Profit factor", "Drawdown / max drop", "Time in the market", "Buy and hold"]
    if not l.n:
        return note("lab_numbers", "What the stat cards mean",
                    join_sentences(["The stat cards summarise every trade the rules would have taken on this stock.",
                                    "No trades were taken with these settings, so there is nothing to measure. That is not a good or a bad result, it is just no evidence."]),
                    "No trades means no evidence.", terms=terms)
    thin = s.get("thin")
    s1 = f"The stat cards summarise the {plural(l.n, 'trade')} the rules would have taken on {l.sym}, after costs."
    s2 = f"{s['wins']} of them made money, a win rate of {pct(s['win_rate_pct'], 0)}." if s.get("wins") is not None and s.get("win_rate_pct") is not None else None
    s3 = (f"The median trade returned {pct(s['median_ret_pct'], 1, True)} and the average {pct(s['avg_ret_pct'], 1, True)}. The median is the middle trade, so one lucky win does not distort it." if s.get("median_ret_pct") is not None and s.get("avg_ret_pct") is not None else None)
    s4 = f"With fewer than {c.get('thin_n')} trades this is a thin sample, so read the numbers as a rough hint." if thin else "That is enough trades to see a rough pattern, though it is still only the past."
    tot, bh = s.get("total_return_pct"), l.eq.get("buy_hold_return_pct")
    s5 = None
    if tot is not None and bh is not None:
        s5 = f"Over the whole window the strategy returned {pct(tot, 1, True)}, while simply buying and holding returned {pct(bh, 1, True)}."
    nums = [
        item("Trades", num(l.n), "How many times the rules entered. Fewer than 8 is a thin sample." ),
        item("Win rate", pct(s.get("win_rate_pct"), 0), "The share of trades that ended in profit after costs."),
        item("Median", pct(s.get("median_ret_pct"), 1, True), "The middle trade when all results are lined up. Less distorted than the average."),
        item("Worst", pct(s.get("worst_pct"), 1, True), "The biggest loss on one trade. Ask whether you could live with it."),
        item("Max drop", pct(s.get("max_drawdown_pct"), 1, True), "The deepest fall of the strategy's money from a previous high point. It shows how bad the bad patch felt."),
        item("Time in the market", pct(s.get("time_in_market_pct"), 0), "The share of days with a trade open. The rest of the time the money sits in cash."),
    ]
    return note("lab_numbers", "What the stat cards mean", join_sentences([s1, s2, s3, s4, s5, PAST]),
                "Look at the win rate, the worst loss and the number of trades together, never one card alone.",
                nums, quiz=quiz("Why is the median often more useful than the average?", "One lucky trade can drag the average up. The median is the middle result, so it shows what a typical trade did."),
                terms=terms)


def lab_equity(l: L) -> dict:
    eq, s = l.eq, l.s
    terms = ["Equity curve", "Buy and hold", "Drawdown / max drop", "Time in the market", "Position size"]
    if not eq:
        return note("lab_equity", "The story of the money chart",
                    "There is no equity curve yet, so run the lab on an analysed stock first.", "The curve tracks what 100 would have turned into.", terms=terms)
    se, be = eq.get("strategy_end"), eq.get("buy_hold_end")
    pk, md_ = eq.get("strategy_peak") or {}, eq.get("max_drop") or {}
    s1 = f"The chart follows what {num(eq.get('start_value'))} would have become. The strategy line is the rules; the buy-and-hold line is simply buying on the first day and never selling."
    s2 = f"The strategy ended at {num(se, 1)} and buy-and-hold at {num(be, 1)}." if se is not None and be is not None else None
    s3 = "The strategy is often in cash while a trade is closed, so it does not rise and fall with the stock all the time. Compare the risk as well as the return." if s.get("time_in_market_pct") is not None else None
    s4 = f"The shaded area below shows drawdown, the fall from the previous high point. The deepest was {pct(md_['pct'])}, on {md(md_['date'])}." if md_.get("pct") is not None else None
    s5 = f"Buy-and-hold's own deepest fall was {pct(eq.get('buy_hold_max_drop_pct'))}." if eq.get("buy_hold_max_drop_pct") is not None else None
    story = []
    if eq.get("checkpoints") or pk:
        first = (eq.get("checkpoints") or [None])[0]
        if l.c.get("window_start"):
            story.append({"date": l.c["window_start"], "text": f"Both lines start at {num(eq.get('start_value'))}. From here on we watch how each one grows or shrinks."})
        for cp in eq.get("checkpoints") or []:
            lead = "ahead of" if cp["strategy"] > cp["buy_hold"] else ("behind" if cp["strategy"] < cp["buy_hold"] else "level with")
            story.append({"date": cp["date"], "text": f"The strategy was at {num(cp['strategy'], 1)}, {lead} buy-and-hold at {num(cp['buy_hold'], 1)}."})
        if pk.get("date"):
            story.append({"date": pk["date"], "text": f"The strategy's highest point, {num(pk['value'], 1)}. Anything after is measured as a fall from here."})
        if md_.get("date") and md_.get("pct") is not None and md_["pct"] < 0:
            story.append({"date": md_["date"], "text": f"The deepest drop, {pct(md_['pct'])} below the previous high. This is the bad patch to ask 'could I have stayed calm here?'"})
        end = l.c.get("window_end")
        if end and se is not None:
            story.append({"date": end, "text": f"The end: the strategy is at {num(se, 1)}" + (f" and buy-and-hold at {num(be, 1)}." if be is not None else ".")})
    by_date = {}
    for ch in story:
        by_date.setdefault(ch["date"], ch)
    story = sorted(by_date.values(), key=lambda x: x["date"])[:8]
    nums = [
        item("Strategy end", num(se, 1), f"What {num(eq.get('start_value'))} grew or shrank to by following the rules." if se is not None else None),
        item("Buy-and-hold end", num(be, 1), "What the same money would be worth by just owning the stock all the way." if be is not None else None),
        item("Deepest drop", pct(md_.get("pct"), 1, True), "The biggest fall from a high point in the strategy's money." if md_.get("pct") is not None else None),
        item("Final drop", pct(eq.get("final_drop_pct"), 1, True), "How far below its high the strategy is on the last day.") if eq.get("final_drop_pct") is not None else None,
    ]
    return note("lab_equity", "The story of the money chart", join_sentences([s1, s2, s3, s4, s5]),
                "A good curve rises steadily; a curve that rises and then collapses tells you the ride would have been hard.",
                [n for n in nums if n], story=story,
                quiz=quiz("Can a strategy end below buy-and-hold and still be useful?", "Yes, if it was in cash much of the time and had smaller drops. Compare the risk, not just the final number."),
                terms=terms)


def lab_costs(l: L) -> dict:
    tr, st = l.tr, l.set
    terms = ["Brokerage and costs", "Slippage", "Average return"]
    rt = st.get("round_trip_cost_pct")
    s1 = "Every trade costs something: brokerage (the fee paid to the broker) and slippage (getting a slightly worse price than you wanted). The lab charges both when buying and again when selling."
    s2 = (f"With brokerage {pct(st.get('brokerage_pct'), 2)} and slippage {pct(st.get('slippage_pct'), 2)} per side, one round trip (buy then sell) costs {pct(rt, 2)}." if rt is not None and st.get("brokerage_pct") is not None and st.get("slippage_pct") is not None else None)
    g_, n_, c_ = tr.get("avg_gross_ret_pct"), tr.get("avg_net_ret_pct"), tr.get("avg_cost_pct")
    s3 = None
    if tr.get("n_taken") and g_ is not None and n_ is not None:
        drag = "so the costs ate the whole profit" if (g_ > 0 and n_ <= 0) else ("so the costs shaved off part of it" if g_ > n_ else "")
        s3 = f"On average a trade made {pct(g_, 1, True)} before costs and {pct(n_, 1, True)} after them" + (f", {drag}." if drag else ".")
    s4 = "Small, thinly traded stocks can cost much more to trade than these guesses, and real fills at the close can be worse."
    if rt == 0:
        s2 = "Right now costs are set to zero, which matches the Entry rules table but is not realistic."
    nums = [item("Costs per round trip", pct(rt, 2), "Brokerage plus slippage, paid on both the buy and the sell." if rt is not None else None),
            item("Average before costs", pct(g_, 1, True), "The average trade result before any costs were taken off." if g_ is not None else None),
            item("Average after costs", pct(n_, 1, True), "The average trade result once costs are taken off." if n_ is not None else None),
            item("Average cost per trade", pct(c_, 1), "How much each trade gives up to costs, on average." if c_ is not None else None)]
    return note("lab_costs", "What costs did to the result", join_sentences([s1, s2, s3, s4]),
                "A rule that only works with zero costs is not working, because costs are always there.",
                nums, quiz=quiz("Why does a rule with many small trades suffer more from costs?", "Every trade pays the round-trip cost, so many trades add up to a big drag even when each one costs little."),
                terms=terms)


def lab_trades(l: L) -> dict:
    tr = l.tr
    terms = ["Why it ended", "Return", "Entry", "Exit", "Back-test"]
    s1 = "Each row is one pretend trade: the rule that triggered it, the entry date and price, the exit date and price, the return after costs, why it ended and how many days it was held."
    if not tr.get("n_total"):
        return note("lab_trades", "How to read the trade list",
                    join_sentences([s1, "There are no trades with these settings. Try a different rule, or widen the date range, but remember that trying many settings can fool you."]),
                    "A list with no rows means no evidence.", terms=terms)
    s2 = f"There are {plural(tr['n_total'], 'trade')} in the list" + (f", and {tr['n_skipped']} {'was' if tr['n_skipped'] == 1 else 'were'} skipped because other trades were already using all the money. Skipped trades stay visible but greyed, so nothing is hidden." if tr.get("n_skipped") else ".")
    reasons = [f"{n} by {REASON_NAME[r]}" for r, n in (tr.get("by_reason") or {}).items() if n]
    s3 = f"Of the trades taken, they ended like this: {human_list(reasons)}." if reasons else None
    b, w = tr.get("best"), tr.get("worst")
    s4 = None
    if b and w and tr.get("n_taken", 0) > 1:
        s4 = f"The best trade returned {pct(b['ret_pct'], 1, True)} and the worst {pct(w['ret_pct'], 1, True)}. Compare the two before getting excited about one."
    elif w:
        s4 = f"The only trade returned {pct(w['ret_pct'], 1, True)}."
    nums = [item("Trades taken", num(tr.get("n_taken")), "Trades that were actually entered with the money available."),
            item("Skipped", num(tr["n_skipped"]), "Signals ignored because the money was already in use.") if tr.get("n_skipped") else None,
            item("Best", pct(b["ret_pct"], 1, True) if b else None, f"The best trade, entered on {md(b['entry_date'])}." if b else None),
            item("Worst", pct(w["ret_pct"], 1, True) if w else None, f"The worst trade, entered on {md(w['entry_date'])}." if w else None),
            item("Average days held", num(tr.get("avg_days_held")), "How long a typical trade lasted, in trading days." if tr.get("avg_days_held") is not None else None)]
    return note("lab_trades", "How to read the trade list", join_sentences([s1, s2, s3, s4]),
                "Look for the losers as much as the winners: how deep they go and why they ended.",
                [n for n in nums if n], quiz=quiz("Why does the list keep skipped trades?", "So that nothing is hidden. Leaving them out would make the results look better or different than the full story."),
                terms=terms)


def lab_real(l: L) -> dict:
    r, c = l.real, l.c
    terms = ["Earlier vs later (out-of-sample)", "Random-luck check", "Sensitivity", "Overfitting (curve fitting)", "Back-test", "Survivorship bias"]
    parts = ["This panel asks the honest question: is the result real, or could it be luck? A good-looking back-test is easy to produce and hard to trust."]
    nums = []
    sp = r.get("split")
    if sp and sp.get("verdict") and sp["verdict"] != "too_few" and sp.get("earlier") and sp.get("later"):
        e, la = sp["earlier"], sp["later"]
        word = {"similar": "The two halves look similar, which is a good sign.", "weaker_later": "The later part did noticeably worse, a common sign a rule was fitted to the past.", "stronger_later": "The later part did better, which is encouraging but could be a lucky stretch."}.get(sp["verdict"])
        parts.append(f"First, earlier versus later: the trades are split in two. The earlier part had a median of {pct(e['median_ret_pct'], 1, True)} and the later part {pct(la['median_ret_pct'], 1, True)}. {word}")
        nums.append(item("Earlier median", pct(e["median_ret_pct"], 1, True), "How the first 70% of trades did."))
        nums.append(item("Later median", pct(la["median_ret_pct"], 1, True), "How the last part did. A rule that works only on old data is suspicious."))
    else:
        parts.append(f"First, earlier versus later: with fewer than 10 trades the lab cannot split them into two halves, so this check is skipped.")
    lk = r.get("luck")
    if lk and lk.get("percentile") is not None:
        band = {"strong": "That beats most random tries, which is a point in its favour but not proof.", "some": "That is a little better than random, not convincing.", "weak": "That is not clearly better than picking days at random."}.get(lk.get("band"), "")
        parts.append(f"Next, the random-luck check ran {lk['runs']} sets of random entry days. The rules beat {pct(lk['percentile'], 0)} of them. {band}")
        nums.append(item("Beats random runs", pct(lk["percentile"], 0), f"The share of {lk['runs']} random-entry runs that the real rules did better than."))
    else:
        parts.append("The random-luck check was not run, or there were too few trades for it.")
    se = r.get("sensitivity")
    if se and se.get("stable") is not None:
        parts.append("The fragility check nudges the exit settings: " + ("nearby settings give similar results, which is reassuring." if se["stable"] else "the result changes a lot when settings move a little, so be suspicious."))
        if se.get("share_positive_pct") is not None:
            nums.append(item("Settings that worked", pct(se["share_positive_pct"], 0), "The share of nearby settings with a positive median result."))
    tries = l.d.get("tries")
    if tries:
        parts.append(f"You have tried {plural(tries, 'setting')} this visit. The more you try, the more likely the best-looking one is just luck, a trap called overfitting.")
        nums.append(item("Settings tried", num(tries), "Every try is another lottery ticket. Pick settings for a reason, before you look at the result."))
    else:
        parts.append("The more settings you try, the more likely the best-looking one is just luck.")
    return note("lab_real", "Is this result real?", join_sentences(parts),
                "Be most suspicious of a result you tuned until it looked good.",
                nums[:6], quiz=quiz("Why does trying many settings make a result less trustworthy?", "With enough tries, some settings will look good by pure chance. Only a rule that also works on data it was not tuned on deserves trust."),
                terms=terms)


def builders(digest: dict) -> dict:
    l = L(digest)
    return {"lab_numbers": lambda: lab_numbers(l), "lab_equity": lambda: lab_equity(l), "lab_costs": lambda: lab_costs(l),
            "lab_trades": lambda: lab_trades(l), "lab_real": lambda: lab_real(l)}
