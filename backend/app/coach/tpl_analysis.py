"""Deterministic, beginner-friendly notes for the Analyze tab, built only from the digest.

Voice: a friendly coach talking to a smart 21-year-old. Short sentences, a term is explained the first time it
appears, at most one small analogy per note, teach and never advise. A sentence is skipped when its number is
missing, so the text can never contain a placeholder.
"""
from __future__ import annotations

from .fmt import human_list, join_sentences, md, money, num, pct, plural, times
from .tpl_base import PAST, PRACTICE, g, item, note, quiz

STATE_WORDS = {
    "NEUTRAL": "no special pattern",
    "QUIET_BASE": "a quiet base (low trading activity with the price near its lows)",
    "FLUSH": "a recent flush (a sharp drop on heavy volume)",
    "IGNITION": "a recent ignition day (a sudden jump on heavy volume)",
    "FADING": "a fading spike (a jump that is giving its gains back)",
    "CAMPAIGN": "a possible campaign pattern (repeated spikes or bulk buying)",
}
STANCE_TITLE = {"WAIT": "WAIT", "STARTER": "STARTER", "BUY_TRIGGERED": "BUY TRIGGERED", "SELL_ZONE": "SELL ZONE"}
STANCE_TERM = STANCE_TITLE
FLAG_TEXT = {
    "IGNITION": "Ignition flag: a sharp jump on heavy volume, the kind of move that can fade as fast as it came",
    "FLUSH": "Flush flag: a heavy-volume drop that can shake out nervous holders",
    "QUIET_BASE": "Quiet base flag: trading dried up while the price sat near its lows",
    "LOW_DELIVERY_SPIKE": "Low-delivery flag: lots of shares traded but few were actually kept by buyers",
    "BULK_BUY": "Bulk-buy flag: a large disclosed purchase",
    "PUMP_FADE": "Pump-fade flag: the earlier jump did not hold",
    "CEILING_REJECT": "Ceiling-rejection flag: the price hit a known ceiling and fell back",
}
FLAG_NAME = {
    "IGNITION": "ignition", "FLUSH": "flush", "QUIET_BASE": "quiet base", "LOW_DELIVERY_SPIKE": "low-delivery spike",
    "BULK_BUY": "bulk buy", "PUMP_FADE": "pump fade", "CEILING_REJECT": "ceiling rejection",
}
RISK_NAME = {
    "volume_concentration": "Volume concentration", "ignition_frequency": "Ignition frequency",
    "pump_fade_rate": "Pump-fade rate", "low_delivery_share": "Low-delivery spike share", "volatility": "20-day volatility",
}
RULE_NAME = {"E1": "Support starter", "E2": "Flush add", "E3": "Quiet base then spark", "E4": "Campaign start"}
REASON_TEXT = {
    "target": "it reached a profit target or the ceiling zone and the position was sold",
    "stop": "the price closed below the stop, so the trade was closed to cap the loss",
    "trail": "the price fell back from its high by the trailing-stop distance, so the gains were locked in",
    "time": "the time limit ran out, so the trade was closed whatever the result",
}


class V:
    """A small read-only view over the analysis digest."""

    def __init__(self, d: dict):
        self.d = d
        self.c = d.get("common") or {}
        self.cur = d.get("current") or {}
        self.sf = d.get("story_facts") or {}
        self.cs = self.c.get("currency") or "$"
        self.plan = d.get("plan") or {}
        self.risk = d.get("risk") or {}
        self.we = d.get("worked_example")
        self.tl = d.get("trade_log") or {}

    def p(self, x):
        return money(self.cs, x, 2)

    def entry(self, rid):
        return next((e for e in self.plan.get("entries") or [] if e.get("id") == rid), None)

    @property
    def sym(self):
        return self.c.get("symbol") or "this stock"

    @property
    def thin_n(self):
        return self.c.get("thin_n", 8)


def _dd_text(dd) -> str | None:
    if dd is None:
        return None
    if dd < -0.05:
        return f"{pct(dd)} below the highest close of the last 20 trading days"
    return "right at the highest close of the last 20 trading days"


# =============================================================== verdict
def verdict(v: V) -> dict:
    cur = v.cur
    stance, state = cur.get("stance"), cur.get("state")
    close, dd, vr = cur.get("close"), cur.get("dd20_pct"), cur.get("vol_ratio")
    c = v.c
    head = f"Today's reading: {STANCE_TITLE[stance]}" if stance in STANCE_TITLE else "How to read today's verdict"
    stance_txt = {
        "WAIT": "WAIT means none of the entry rules is triggered today. Doing nothing is a valid choice, and a trader following the rules would just keep watching.",
        "STARTER": "STARTER means the price has fallen to a support level (a price where buyers have stepped in before). A trader following this rule would start small, with one third of the planned money (the 1/3 size), and set a stop.",
        "BUY_TRIGGERED": "BUY TRIGGERED means one of the stronger entry rules, E2 to E4, has all its conditions met today. A trader following the plan would still set a stop-loss first.",
        "SELL_ZONE": "SELL ZONE means the price is near resistance or a ceiling, where it has been turned back before. A trader following the plan would think about taking profit rather than adding more.",
    }.get(stance, "The label at the top is the app's one-word summary of its entry and exit rules.")
    state_txt = None
    if state in STATE_WORDS and state != "NEUTRAL":
        state_txt = f"The chart pattern right now is {STATE_WORDS[state]}."
    elif state == "NEUTRAL":
        state_txt = "The chart shows no special pattern right now."
    body = join_sentences([stance_txt, state_txt, "The label summarises rules. It does not predict what the price will do next."])
    dd_t = _dd_text(dd)
    vr_means = None
    if vr is not None:
        if vr < 0.8:
            vr_means = f"Today's volume is {times(vr)} the 20-day average, so fewer shares than usual changed hands. It is a quiet day."
        elif vr > 1.5:
            vr_means = f"Today's volume is {times(vr)} the 20-day average, so more shares than usual changed hands. Something got attention."
        else:
            vr_means = f"Today's volume is {times(vr)} the 20-day average, which is a fairly normal day."
    score, label = v.risk.get("score"), v.risk.get("label")
    numbers = [
        item("Last close", v.p(close), f"The price the stock finished at on {md(cur.get('date')) or 'the last day'}. Every other number starts from this one." if close is not None else None),
        item("From 20-day high", pct(dd, 1, True) if dd is not None else None,
             (f"Today's price is {dd_t}, so it has been falling." if dd <= -5 else f"Today's price is {dd_t}, so it has pulled back a little.") if dd is not None and dd < -0.05 else (f"Today's price is {dd_t}." if dd is not None else None)),
        item("Volume vs average", f"{num(vr, 2)}x" if vr is not None else None, vr_means),
        item("Pattern risk", f"{num(score)} out of 100 ({label})" if score is not None and label else None,
             f"How often this stock has behaved in jumpy, pump-style ways, scored from 0 to 100. Higher means rougher, not better." if score is not None else None),
    ]
    return note("verdict", head, body,
                "A one-word label is a summary of the rules, so always read the numbers behind it.",
                numbers, quiz=quiz("If the label says WAIT, what would a rule-following trader do today?",
                                    "Nothing. No entry rule is met, and doing nothing is a valid choice.") if stance == "WAIT" else
                quiz("What is a label like STARTER or WAIT based on?", "On the app's entry and exit rules applied to the latest prices, not on a prediction."),
                terms=[STANCE_TERM.get(stance, "WAIT"), "From 20-day high", "Volume vs average", "Pattern risk (0 to 100)", "Close"])


# =============================================================== chart story
def _pick(events: list[tuple[int, str, str]]) -> list[dict]:
    best: dict[str, tuple[int, str]] = {}
    for prio, date, text in events:
        if date and (date not in best or prio < best[date][0]):
            best[date] = (prio, text)
    chosen = sorted(best.items(), key=lambda kv: (kv[1][0], kv[0]))[:8]
    chosen.sort(key=lambda kv: kv[0])
    return [{"date": d, "text": t} for d, (_p, t) in chosen]


def story_chapters(v: V) -> list[dict]:
    sf, cur = v.sf, v.cur
    ev: list[tuple[int, str, str]] = []
    ws, we_ = sf.get("window_start"), sf.get("window_end")
    hi, lo = sf.get("window_high"), sf.get("window_low")
    if ws:
        ev.append((1, ws["date"], f"The chart starts here, with a close of {v.p(ws['close'])}."))
    if we_:
        dd_t = _dd_text(cur.get("dd20_pct"))
        tail = f", {dd_t}" if dd_t else ""
        ev.append((1, we_["date"], f"Today: the close is {v.p(we_['close'])}{tail}."))
    if hi and hi.get("date") != (we_ or {}).get("date"):
        fh = sf.get("from_window_high_pct")
        tail = f" Today's price is {pct(fh)} below that peak." if fh is not None and fh < -0.05 else ""
        ev.append((2, hi["date"], f"The highest close of the whole chart, {v.p(hi['close'])}.{tail}"))
    if lo and lo.get("date") != (we_ or {}).get("date"):
        fl = sf.get("from_window_low_pct")
        tail = f" Today's price is {pct(fl)} above that low." if fl is not None and fl > 0.05 else ""
        ev.append((2, lo["date"], f"The lowest close of the whole chart, {v.p(lo['close'])}.{tail}"))
    for vd in sf.get("top_volume_days") or []:
        r, ret = vd.get("vol_ratio"), vd.get("day_ret_pct")
        if r is not None and r >= 2:
            move = f" and the price moved {pct(ret, 1, True)}" if ret is not None else ""
            ev.append((3, vd["date"], f"A very busy day: volume was {times(r)} the usual level{move}. Big volume means many people were trading, often because of news."))
    for leg in (sf.get("swing_legs") or [])[-3:]:
        up = leg["direction"] == "up"
        ev.append((3, leg["end_date"], f"A {'rally' if up else 'fall'} of {pct(leg['pct'])} ended here, after {plural(leg['days'], 'trading day')}, from {v.p(leg['start_px'])} to {v.p(leg['end_px'])}."))
    for f in (sf.get("flags") or [])[-3:]:
        px = f" The close was {v.p(f['price'])}." if f.get("price") is not None else ""
        ev.append((3 if f.get("severity", 1) >= 2 else 4, f["date"], FLAG_TEXT.get(f["type"], "A pattern flag appeared") + "." + px))
    for r in (sf.get("state_runs") or [])[-1:]:
        ev.append((4, r["start"], f"The pattern turned to {STATE_WORDS.get(r['state'], 'a new state')}, lasting {plural(r['days'], 'trading day')}."))
    for cp in sf.get("checkpoints") or []:
        ev.append((5, cp["date"], f"Along the way the close was {v.p(cp['close'])}."))
    return _pick(ev)


def chart_story(v: V) -> dict:
    sf, cur = v.sf, v.cur
    if not sf.get("window_start"):
        return note("chart_story", "The story of this chart",
                    "There are no usable prices here, so there is no story to tell yet. Run an analysis on a stock first.",
                    "A chart is a record of what happened, one day at a time.", terms=["Close"])
    ws, we_, hi, lo = sf["window_start"], sf["window_end"], sf["window_high"], sf["window_low"]
    ch = sf.get("window_change_pct")
    direction = "rose" if (ch or 0) > 0 else "fell"
    s1 = (f"Over this chart {v.sym} {direction} from {v.p(ws['close'])} to {v.p(we_['close'])}, a change of {pct(ch, 1, True)}." if ch is not None
          else f"The chart runs from a close of {v.p(ws['close'])} to {v.p(we_['close'])}.")
    s2 = f"The highest close was {v.p(hi['close'])} and the lowest was {v.p(lo['close'])}."
    l20 = (sf.get("last20") or {}).get("change_pct")
    s3 = f"In the last 20 trading days it moved {pct(l20, 1, True)}, which is the recent mood." if l20 is not None else None
    ma20 = sf.get("ma20")
    s4 = None
    if ma20:
        s4 = f"Today's price sits {pct(ma20['diff_pct'])} {'above' if ma20['side'] == 'above' else 'below'} its 20-day average ({v.p(ma20['value'])})." if ma20.get("side") in ("above", "below") and ma20.get("diff_pct") is not None else None
    s5 = None
    legs = (sf.get("swing_summary") or {})
    if legs.get("n_legs"):
        s5 = f"The price made {plural(legs['n_legs'], 'big move')} of {num(v.c.get('swing_pct'))}% or more, so the story has {plural(legs['n_legs'], 'main chapter')}."
    body = join_sentences([s1, s2, s3, s4, s5])
    nums = [
        item("Over the whole chart", pct(ch, 1, True), f"The close went from {v.p(ws['close'])} on {md(ws['date'])} to {v.p(we_['close'])} on {md(we_['date'])}." if ch is not None else None),
        item("Highest close", v.p(hi["close"]), f"Set on {md(hi['date'])}. The stock has not closed higher in this window."),
        item("Lowest close", v.p(lo["close"]), f"Set on {md(lo['date'])}. The stock has not closed lower in this window."),
        item("Last 20 trading days", pct(l20, 1, True) if l20 is not None else None, "The most recent stretch, which tells you the current mood better than the whole chart."),
    ]
    tv = (sf.get("top_volume_days") or [])
    if tv:
        b = max(tv, key=lambda x: x["vol_ratio"])
        nums.append(item("Busiest day", times(b["vol_ratio"]), f"On {md(b['date'])} the volume was {times(b['vol_ratio'])} its usual level, so many more people than normal were trading."))
    fh = sf.get("from_window_high_pct")
    if fh is not None:
        nums.append(item("From the chart's high", pct(fh, 1, True), "How far today's close is from the highest close in this window. A big negative number means the stock has fallen a long way from its peak."))
    return note("chart_story", "The story of this chart", body,
                "Read a chart like a story: calm stretches, sudden spikes, drops, and where the price sits today.",
                nums, story=story_chapters(v),
                quiz=quiz("A tall volume bar on the same day as a big price jump: what does it tell you?",
                          "Many more people than usual were trading that day, so the move had real activity behind it. Check the date for news."),
                terms=["Close", "Volume", "From 20-day high", "Support", "Resistance"])


# =============================================================== chart reading
def chart_reading(v: V) -> dict:
    sf, c = v.sf, v.c
    ohlc = c.get("has_ohlc")
    s1 = ("Each candle is one day: the thin line is the day's range from low to high, and the body shows open to close. A green candle means the price closed higher than it opened, and a red one means lower."
          if ohlc else "This chart is a line joining each day's closing price, because the data has no open, high and low prices. Up means the price rose, down means it fell.")
    ma20, ma50 = sf.get("ma20"), sf.get("ma50")
    ma_bits = []
    if ma20 and ma20.get("side") in ("above", "below") and ma20.get("diff_pct") is not None:
        ma_bits.append(f"Today's close is {pct(ma20['diff_pct'])} {ma20['side']} the 20-day average (MA20)")
    if ma50 and ma50.get("side") in ("above", "below") and ma50.get("diff_pct") is not None:
        ma_bits.append(f"{pct(ma50['diff_pct'])} {ma50['side']} the 50-day average (MA50)")
    s2 = ("The smooth lines are moving averages, the average close of the last 20 or 50 days. " + (" and ".join(ma_bits) + ". Price above an average means recent buyers are winning, below means sellers are." if ma_bits else "Price above an average means recent buyers are winning, below means sellers are."))
    tv = sf.get("top_volume_days") or []
    s3 = "The bars along the bottom are volume, how many shares traded each day." + (f" The tallest recent bar was {times(max(tv, key=lambda x: x['vol_ratio'])['vol_ratio'])} the usual level." if tv else "")
    if c.get("has_volume") is False:
        s3 = "There is no volume data for this stock, so there are no volume bars."
    nf = sf.get("n_flags")
    s4 = (f"Small markers are pattern flags such as ignition or flush; there are {plural(nf, 'flag')} on this chart." if nf else "Small markers would show pattern flags such as ignition or flush; there are none on this chart.")
    s5 = "The shaded green band is the buy zone and the red band the sell zone, and the lines mark the stop. They move day by day, so use the replay control to watch them change."
    lv = sf.get("levels_now") or {}
    sell_hi = lv.get("sell_lo") or lv.get("sell_hi")
    nums = [
        item("20-day average (MA20)", v.p(ma20["value"]) if ma20 else None,
             f"The average close of the last 20 days. Price is {pct(ma20['diff_pct'])} {ma20['side']} it, a short-term mood check." if ma20 and ma20.get("side") in ("above", "below") and ma20.get("diff_pct") is not None else "The average close of the last 20 days, a short-term mood check."),
        item("50-day average (MA50)", v.p(ma50["value"]) if ma50 else None,
             f"The average close of the last 50 days. Price is {pct(ma50['diff_pct'])} {ma50['side']} it, a slower mood check." if ma50 and ma50.get("side") in ("above", "below") and ma50.get("diff_pct") is not None else "The average close of the last 50 days, a slower mood check."),
    ]
    rel = sf.get("ma20_vs_ma50")
    if rel in ("above", "below"):
        nums.append(item("MA20 vs MA50", rel, f"The fast average is {rel} the slow one. {'Recent prices are stronger than the longer trend.' if rel == 'above' else 'Recent prices are weaker than the longer trend.'}"))
    if tv:
        b = max(tv, key=lambda x: x["vol_ratio"])
        nums.append(item("Tallest volume bar", times(b["vol_ratio"]), f"On {md(b['date'])}: many more shares than usual traded."))
    if lv.get("buy_lo") is not None and lv.get("buy_hi") is not None:
        nums.append(item("Buy zone today", f"{v.p(lv['buy_lo'])} to {v.p(lv['buy_hi'])}", "The green band: the prices where the rules would start looking at an entry."))
    if lv.get("stop") is not None:
        nums.append(item("Stop line today", v.p(lv["stop"]), "The price below which a trader following the plan would exit to limit the loss."))
    return note("chart_reading", "How to read this chart", join_sentences([s1, s2, s3, s4, s5]),
                "Candles show what happened each day, the averages show the mood, and the volume bars show how many people took part.",
                nums, quiz=quiz("The price is below both moving averages. What does that suggest?",
                                 "Recent prices are weaker than the 20-day and 50-day averages, so sellers have had the upper hand lately. It describes the past, not the future."),
                terms=["Volume", "Buy zone / Sell zone", "Support", "Resistance", "Stop-loss (stop)"])


# =============================================================== swing map
def swing_map(v: V) -> dict:
    ss = v.sf.get("swing_summary") or {}
    up, dn = ss.get("biggest_up"), ss.get("biggest_down")
    thr = v.c.get("swing_pct")
    s1 = f"A swing (or leg) is one move from a turning point to the next. The app starts a new leg when the price reverses by {num(thr)}% or more, which filters out the daily wiggles."
    if not ss.get("n_legs"):
        body = join_sentences([s1, f"This stock has not made a move of {num(thr)}% yet, so there are no swings to show. That usually means a calm stretch."])
        return note("swing_map", "What is a swing?", body, "Swings show how far the price tends to travel in one go.", terms=["Support", "Resistance"])
    bits = []
    if up:
        bits.append(f"the biggest rally was {pct(up['pct'])} over {plural(up['days'], 'trading day')}, from {v.p(up['start_px'])} to {v.p(up['end_px'])}")
    if dn:
        bits.append(f"the biggest fall was {pct(dn['pct'])} over {plural(dn['days'], 'trading day')}, from {v.p(dn['start_px'])} to {v.p(dn['end_px'])}")
    s2 = ("; ".join(bits)[0].upper() + "; ".join(bits)[1:] + ".") if bits else None
    avg = ss.get("avg_abs_pct")
    s3 = f"The average swing is {pct(avg)} in size, so this stock tends to move a long way before turning." if avg is not None and avg >= 15 else (f"The average swing is {pct(avg)} in size." if avg is not None else None)
    s4 = "Big, fast swings make a stock harder to hold, because a stop can be hit by an ordinary-looking wobble."
    nums = [
        item("Biggest rally", pct(up["pct"], 1, True) if up else None, f"From {md(up['start_date'])} to {md(up['end_date'])} the price climbed {pct(up['pct'])}, over {plural(up['days'], 'trading day')}." if up else None),
        item("Biggest fall", pct(dn["pct"], 1, True) if dn else None, f"From {md(dn['start_date'])} to {md(dn['end_date'])} the price dropped {pct(dn['pct'])}, over {plural(dn['days'], 'trading day')}." if dn else None),
        item("Number of swings", num(ss["n_legs"]), f"{ss.get('n_up', 0)} up and {ss.get('n_down', 0)} down. More swings mean a busier, less predictable chart."),
        item("Average swing size", pct(avg), "The typical distance the price travels per swing, up or down."),
    ]
    return note("swing_map", "What the swings tell you", join_sentences([s1, s2, s3, s4]),
                "Swings show how violent a stock is: the bigger they are, the more room you need for a stop and the more a position can hurt.",
                nums, quiz=quiz("Why does a stock with huge swings need extra care?",
                                "Its price can move a lot in a few days, so a position can lose or gain quickly and a stop can be hit by a normal-looking dip."),
                terms=["Support", "Resistance", "Stop-loss (stop)"])


# =============================================================== risk
def _comp_text(v: V, c: dict) -> str | None:
    k = c.get("key")
    if not c.get("measured"):
        return None
    if k == "volume_concentration" and c.get("share_pct") is not None:
        return f"The busiest {num(v.c.get('risk_top_days_pct'))}% of days carried {pct(c['share_pct'], 0)} of all the volume. When a few days hold most of the trading, the stock is driven by bursts."
    if k == "ignition_frequency" and c.get("n_ignitions") is not None:
        return f"There were {plural(c['n_ignitions'], 'ignition day')} in {plural(c['n_sessions'], 'trading session')}. An ignition day is a sudden jump on heavy volume."
    if k == "pump_fade_rate" and c.get("n_faded") is not None and c.get("n_settled"):
        return f"{c['n_faded']} of {plural(c['n_settled'], 'ignition')} gave back all their gains within {v.c.get('fade_days')} sessions. Jumps that do not hold are a classic sign of short-lived pumps."
    if k == "low_delivery_share" and c.get("n_low") is not None and c.get("n_heavy"):
        return f"{c['n_low']} of {plural(c['n_heavy'], 'high-volume day')} had low delivery, meaning most shares traded were bought and sold again the same day."
    if k == "volatility" and c.get("annualised_pct") is not None:
        return f"Over the last 20 days the price moved about {pct(c['annualised_pct'], 0)} a year, if that pace continued. That is how jumpy it has been lately."
    return None


def risk(v: V) -> dict:
    r = v.risk
    score, label = r.get("score"), r.get("label")
    comps = [c for c in r.get("components") or [] if c.get("measured") is not False]
    s1 = "The pattern-risk score runs from 0 to 100 and shows how often this stock has behaved in jumpy, pump-style ways. Higher means rougher, not better."
    s2 = f"This stock scores {num(score)}, which the app calls {label}." if score is not None and label else None
    top = max(comps, key=lambda c: (c.get("points") or 0, c.get("key") or "")) if comps else None
    s3 = None
    if top and (top.get("points") or 0) > 0:
        s3 = f"The biggest part came from {RISK_NAME.get(top['key'], 'one check').lower()}, which added {num(top['points'])} of a possible {num(top['max'])} points."
    elif comps:
        s3 = "No check added any points, which means the usual pump-style behaviour has not shown up."
    s4 = "The score only looks at prices and volume. It cannot prove that anyone is manipulating a stock."
    nums = []
    for c in sorted(r.get("components") or [], key=lambda c: -(c.get("points") or 0))[:5]:
        name = RISK_NAME.get(c.get("key"), "Check")
        if not c.get("measured"):
            nums.append(item(name, "not measured", "This check needs data that this source does not have, so it is left out and the score is scaled to the checks that can run."))
        else:
            nums.append(item(name, f"{num(c['points'])} of {num(c['max'])} points", _comp_text(v, c)))
    nums.insert(0, item("Pattern risk", f"{num(score)} out of 100" if score is not None else None, "Under 25 is Low, from 25 up is Elevated, from 50 up is High and from 75 up is Extreme." if score is not None else None))
    return note("risk", "What the risk score means", join_sentences([s1, s2, s3, s4]),
                "Use the score to decide how small and how careful to be, not as a buy or sell signal.",
                nums[:6], quiz=quiz("Does a high pattern-risk score mean the price will fall?", "No. It says the stock has behaved in jumpy ways before. It describes the past and cannot predict the next move."),
                terms=["Pattern risk (0 to 100)", "Ignition", "Pump fade", "Low-delivery spike"])


# =============================================================== delivery / deals
def delivery_deals(v: V) -> dict:
    dl, dz = v.sf.get("delivery"), v.sf.get("deals")
    intro = ("Delivery % is the share of traded shares that buyers actually kept instead of selling again the same day. Low delivery means mostly quick in-and-out trading. A bulk or block deal is a very large purchase or sale that the exchange publishes.")
    if not dl and not dz:
        return note("delivery_deals", "Delivery and deal data not available",
                    join_sentences([intro, "This source did not provide that data, so those signals are switched off. Upload a CSV with delivery % or bulk-deal columns to use them."]),
                    "Missing data is shown as missing, never guessed.", terms=["Delivery %", "Bulk / block deal"])
    bits = []
    nums = []
    if dl:
        low = dl.get("n_low_days") or 0
        bits.append(f"Delivery was {pct(dl['latest_pct'])} on {md(dl['latest_date'])} and {pct(dl['avg_pct'])} on average across {plural(dl['n_days'], 'day')} with data.")
        bits.append(f"{plural(low, 'day')} had delivery under {num(v.c.get('low_deliv_pct'))}%, which is where the app starts to worry." if low else f"No day had delivery under {num(v.c.get('low_deliv_pct'))}%.")
        nums += [item("Latest delivery %", pct(dl["latest_pct"]), f"On {md(dl['latest_date'])}, {pct(dl['latest_pct'])} of traded shares were kept by buyers."),
                 item("Average delivery %", pct(dl["avg_pct"]), "The usual level for this stock. Compare a spike day against it."),
                 item("Low-delivery days", num(low), f"Days with delivery under {num(v.c.get('low_deliv_pct'))}%.")]
    if dz:
        bits.append(f"There {'was' if dz['n_days'] == 1 else 'were'} {plural(dz['n_days'], 'day')} with bulk deals, the largest {num(dz['biggest_cr'])} Cr on {md(dz['biggest_date'])}.")
        nums += [item("Bulk-deal days", num(dz["n_days"]), "Days with a published bulk or block purchase."),
                 item("Biggest bulk buy", f"{num(dz['biggest_cr'])} Cr", f"On {md(dz['biggest_date'])}. One Cr (crore) is ten million rupees."),]
    return note("delivery_deals", "Delivery and bulk deals", join_sentences([intro] + bits),
                "Heavy volume with low delivery is churn; heavy volume with high delivery is more likely real holding.",
                nums[:6], terms=["Delivery %", "Low-delivery spike", "Bulk / block deal"])


# =============================================================== position size
def position_size(v: V) -> dict:
    we = v.we
    terms = ["Position size (1/3)", "Entry", "Stop-loss (stop)", "Target", "Exit", "Paper trade"]
    if not we:
        return note("position_size", "What does 1/3 mean?",
                    join_sentences(["The 1/3 size means putting in only a third of the money you planned to use for a first purchase, and keeping the other two thirds back in case you are wrong.",
                                    "There is no usable price here to work an example, so run an analysis first.", PRACTICE]),
                    "Starting with a third lets you be wrong without it hurting too much.", terms=terms)
    cs = we["currency"]
    m = lambda x, nd=2: money(cs, x, nd)  # noqa: E731
    s1 = f"Say you had a pretend {m(we['budget'], 0)} to work with. The app's \"1/3\" size means using only a third of it, {m(we['per_trade'], 0)}, for the first purchase and keeping the rest back in case you are wrong."
    rule = f" (from rule {we['rule_id']})" if we.get("rule_id") else ""
    if we["shares"] == 0:
        s2 = f"At an entry price of {m(we['entry_price'])}{rule}, the share price is bigger than one third of the pretend budget, so not even one whole share fits."
        parts = [s1, s2]
    else:
        parts = [s1, f"At an entry price of {m(we['entry_price'])}{rule}, {m(we['per_trade'], 0)} buys {plural(we['shares'], 'whole share')}, costing {m(we['cost'])}. The entry is the price you buy at."]
        if we.get("stop_price") is not None and we.get("loss_if_stop") is not None:
            tag = "" if we.get("rule_id") else " (a pretend 5% below the entry, because no rule has a stop right now)"
            parts.append(f"The stop is {m(we['stop_price'])}{tag}: if the price closes below it, a trader following the plan sells and takes a loss of about {m(we['loss_if_stop'])}, which is {pct(we['loss_pct_of_budget'])} of the pretend money.")
        if we.get("target_price") is not None and we.get("gain_if_target") is not None:
            parts.append(f"The first target is {m(we['target_price'])}: reaching it would be a gain of {m(we['gain_if_target'])}, or {pct(we['gain_pct_of_budget'])}.")
        elif we.get("stop_price") is not None:
            parts.append("There is no profit target above the price yet, so there is no reward to compare.")
    rr = we.get("reward_to_risk")
    nums = [
        item("Pretend budget", m(we["budget"], 0), f"A made-up amount so the arithmetic is easy. No real money is involved."),
        item("One third (1/3)", m(we["per_trade"], 0), "The part of the budget used for the first purchase."),
        item("Entry price", m(we["entry_price"]), "The price a trader following the rule would buy at." if we.get("rule_id") else "The last close, used as a pretend entry."),
        item("Shares", num(we["shares"]) if we["shares"] else None, f"{m(we['per_trade'], 0)} divided by the price, rounded down to whole shares."),
        item("Loss at the stop", m(we["loss_if_stop"]) if we.get("loss_if_stop") is not None else None, f"That is {pct(we['loss_pct_of_budget'])} of the pretend budget, which is why a small first position keeps a bad trade survivable." if we.get("loss_pct_of_budget") is not None else None),
        item("Reward vs risk", f"{num(rr)} to 1" if rr is not None else None, f"The gain at the first target is {num(rr)} times the loss at the stop. Many traders look for at least 1 to 1 before they bother." if rr is not None else None),
    ]
    tk = "Work out the entry, stop and target first, compare what could be lost with what could be gained, and practise it with pretend money in the Journal tab."
    qz = (quiz("If the price falls to the stop, how much does this pretend trade lose?", f"About {m(we['loss_if_stop'])}, which is {pct(we['loss_pct_of_budget'])} of the pretend {m(we['budget'], 0)}.")
          if we.get("loss_if_stop") is not None else quiz("Why start with only a third of the money?", "So that being wrong costs less, and there is money left to act on if the idea works."))
    return note("position_size", "What does \"1/3\" mean? A worked example", join_sentences(parts), tk, nums, quiz=qz, terms=terms)


# =============================================================== entries (table)
def entries(v: V) -> dict:
    c = v.c
    sc = v.plan.get("status_counts") or {}
    s1 = "Each row is an entry rule: a checklist that says when a starter purchase would make sense. Status says whether the checklist is met today: live means yes, waiting means not yet, and not applicable means the data it needs is missing."
    if sc.get("n_rules"):
        s1b = f"Right now {sc.get('live', 0)} live, {sc.get('waiting', 0)} waiting and {sc.get('not_applicable', 0)} not applicable."
    else:
        s1b = None
    s2 = "Trigger is the price level the rule watches, Stop is where it would give up, and Size is how much to put in, here a third (1/3) of the planned money."
    s3 = f"Trades, Win rate, Median and Worst come from replaying the rule on old prices. A rule with fewer than {c.get('thin_n')} trades is a thin sample, so treat its numbers as stories, not evidence."
    ex = next((e for e in v.plan.get("entries") or [] if e["status"] == "live" and (e.get("backtest") or {}).get("n")), None) or \
        next((e for e in v.plan.get("entries") or [] if (e.get("backtest") or {}).get("n")), None)
    nums = [
        item("Status", f"{sc.get('live', 0)} live, {sc.get('waiting', 0)} waiting" if sc.get("n_rules") else None, "How many rules are met today and how many are still waiting."),
        item("Trigger / Stop", "price levels", "The Trigger is the price the rule watches and the Stop is the price at which the trade would be abandoned."),
        item("Size", "1/3", "A third of the planned money, so a wrong call costs less."),
    ]
    if ex:
        bt = ex["backtest"]
        nums.append(item(f"Trades ({ex['id']})", num(bt["n"]), f"The rule {ex['id']} would have triggered {plural(bt['n'], 'time')} in this window."))
        if bt.get("win_rate_pct") is not None:
            nums.append(item(f"Win rate ({ex['id']})", pct(bt["win_rate_pct"], 0), "The share of those trades that ended in profit."))
        if bt.get("worst_pct") is not None:
            nums.append(item(f"Worst ({ex['id']})", pct(bt["worst_pct"], 1, True), "The biggest loss among them. Ask whether you could live with it."))
    return note("entries", "How to read the entry rules table", join_sentences([s1, s1b, s2, s3]),
                "An entry rule is a checklist, and the table shows which boxes are ticked today and how the checklist did on old prices.",
                nums[:6], quiz=quiz("What does 'thin sample' mean?", f"The rule triggered fewer than {c.get('thin_n')} times, so its win rate could easily be luck."),
                terms=["Entry", "Stop-loss (stop)", "Position size (1/3)", "Trades", "Win rate", "Median", "Worst", "Thin sample"])


RULE_DESC = {
    "E1": lambda c: f"E1, the Support starter, looks for a stock that has fallen to a support level (a price where buyers stepped in before). The close must be within {num(c.get('e1_near_pct'))}% of that support and the stock must already be at least {num(abs(c.get('e1_dd_pct') or 0))}% below its 20-day high. The stop sits {num(c.get('e1_stop_pct'))}% under the support.",
    "E2": lambda c: f"E2, the Flush add, waits for a flush: a drop of {num(abs(c.get('flush_ret_pct') or 0))}% or more on at least {num(c.get('flush_vol'))} times the usual volume. A trader following it waits one session and only starts if the close holds above the flush day's low. The stop is {num(c.get('e2_stop_pct'))}% under that low.",
    "E3": lambda c: f"E3, Quiet base then spark, waits for at least {num(c.get('base_min_days'))} quiet days (volume under {num(c.get('quiet_vol'))} times normal) with the price near its lows, then a close {num(c.get('e3_break_pct'))}% above the base on at least {num(c.get('e3_vol'))} times volume. The stop is {num(c.get('e3_stop_pct'))}% under the base low.",
    "E4": lambda c: f"E4, Campaign start, looks for an ignition day (a jump of {num(c.get('ign_ret_pct'))}% or more on at least {num(c.get('ign_vol'))} times volume) backed by a bulk buy of {num(c.get('bulk_cr'))} Cr or more, or by delivery under {num(c.get('low_deliv_pct'))}%. It starts the next session if the open is within {num(c.get('e4_open_max_pct'))}% of the spike close, with the stop {num(c.get('e4_stop_pct'))}% under the pre-spike close.",
}
RULE_QUIZ = {
    "E1": ("Why does E1 want the stock to be well below its 20-day high first?", "The idea is to start only after a pullback to a floor, not while the price is stretched upwards."),
    "E2": ("Why does E2 wait one session after the flush?", "To see whether the flush low holds. If the price keeps falling, there is no entry."),
    "E3": ("Why does E3 want volume to rise on the breakout?", "A move on rising volume has more people behind it than a move on thin trading."),
    "E4": ("Why is E4 the riskiest of the four?", "It starts right after a sudden spike, which is when pump-style moves are most likely to fade."),
}
RULE_TERMS = {
    "E1": ["Support", "From 20-day high", "Stop-loss (stop)"], "E2": ["Flush", "Stop-loss (stop)"],
    "E3": ["Quiet base", "Volume vs average"], "E4": ["Ignition", "Bulk / block deal", "Delivery %"],
}


def entry_rule(v: V, rid: str) -> dict:
    nid = f"entry_{rid}"
    e = v.entry(rid)
    c = v.c
    name = RULE_NAME[rid]
    desc = RULE_DESC[rid](c)
    if e is None:
        return note(nid, f"{rid}: {name}", join_sentences([desc, "This rule is not in the analysis, so there are no numbers for it."]),
                    "A rule is a checklist, nothing more.", terms=RULE_TERMS[rid])
    cs = v.cs
    status = e.get("status")
    trig, stop, dist = e.get("trigger_price"), e.get("stop"), e.get("dist_to_trigger_pct")
    bt = e.get("backtest") or {}
    parts = [desc]
    if status == "not_applicable":
        needs = [n for n in e.get("needs") or []]
        need_txt = human_list([{"volume": "volume data", "delivery": "delivery % data", "deals": "bulk-deal data"}.get(n, n) for n in needs])
        parts.append(f"It is not applicable here because it needs {need_txt}, and this source does not have it." if need_txt else "It is not applicable here because the data it needs is missing.")
        parts.append("That is not a bad sign. It only means the rule cannot be checked. A CSV with those columns would switch it on.")
        status_val, status_mean = "not applicable", "The rule cannot be checked without the missing data."
    elif status == "live":
        parts.append("Today its conditions are all met, so the rule is live.")
        if trig is not None and stop is not None:
            parts.append(f"A trader following it would look at an entry near {money(cs, trig)} with the stop at {money(cs, stop)}.")
        status_val, status_mean = "live", "Every box on the checklist is ticked today."
    else:
        parts.append("Today it is waiting, which means one or more conditions are not met yet.")
        if trig is not None:
            d = f", {pct(abs(dist))} {'away' if dist is not None else ''}".rstrip() if dist is not None and abs(dist) >= 0.05 else ""
            parts.append(f"The level it watches is {money(cs, trig)}{d}.")
        if rid == "E1" and v.cur.get("dd20_pct") is not None:
            dd = v.cur["dd20_pct"]
            need = abs(c.get("e1_dd_pct") or 0)
            if abs(dd) >= need:
                parts.append(f"The stock is {pct(dd)} below its 20-day high, which is enough, so the price still has to get close to support.")
            else:
                parts.append(f"The stock is only {pct(dd)} below its 20-day high, and the rule needs {num(need)}% or more.")
        status_val, status_mean = "waiting", "Not all the conditions are met yet. The rule watches and waits."
    if status != "not_applicable":
        n = bt.get("n")
        if not n:
            parts.append("Replaying it on this window found no trades, so there is nothing to judge it by yet.")
        else:
            wr = f", and {pct(bt['win_rate_pct'], 0)} of them made money" if bt.get("win_rate_pct") is not None else ""
            parts.append(f"Replayed on this window it triggered {plural(n, 'time')}{wr}.")
            if bt.get("thin"):
                parts.append(f"That is a thin sample, fewer than {v.thin_n} trades, so it is closer to a few anecdotes than to evidence.")
    nums = [item("Status", status_val, status_mean)]
    if trig is not None:
        nums.append(item("Trigger", money(cs, trig), "The price level this rule watches."))
    if stop is not None:
        nums.append(item("Stop", money(cs, stop), "The price below which a trader following the rule would give up on the trade."))
    if bt.get("n"):
        nums.append(item("Trades", num(bt["n"]), "How many times the rule triggered in this window."))
        if bt.get("win_rate_pct") is not None:
            nums.append(item("Win rate", pct(bt["win_rate_pct"], 0), "The share of those trades that ended in profit."))
        if bt.get("median_ret_pct") is not None:
            nums.append(item("Median", pct(bt["median_ret_pct"], 1, True), "The middle result of the trades. Less affected by one lucky trade than the average."))
        if bt.get("worst_pct") is not None:
            nums.append(item("Worst", pct(bt["worst_pct"], 1, True), "The biggest loss among the trades."))
    tk = ("A back-test describes the past and does not predict. With few trades, trust it even less." if status != "not_applicable"
          else "A rule that cannot be checked is simply switched off; it is not a failed rule.")
    q, a = RULE_QUIZ[rid]
    return note(nid, f"{rid}: {name}", join_sentences(parts), tk, nums[:6], quiz=quiz(q, a),
                terms=RULE_TERMS[rid] + (["Thin sample"] if bt.get("thin") else []))


# =============================================================== exits
def exits(v: V) -> dict:
    c, plan = v.c, v.plan
    xs = {x["id"]: x for x in plan.get("exits") or []}
    targets = (xs.get("X1") or {}).get("targets") or []
    stop = plan.get("stop_level")
    ceil, ceil_exit = v.d.get("levels", {}).get("ceiling"), plan.get("ceiling_exit_price")
    parts = ["An exit rule says how a trade ends before it begins. The plan has several, and whichever happens first wins."]
    if stop is not None:
        parts.append(f"First is the stop: a close below {v.p(stop)} ends the trade to cap the loss.")
    else:
        parts.append("First is the stop: a close below the entry rule's stop ends the trade to cap the loss.")
    if targets:
        parts.append(f"Next come the targets. At each of the first {plural(len(targets), 'resistance level')} ({', '.join(v.p(t) for t in targets)}) the plan sells one third (1/3) of the position, so profit is taken in steps.")
    else:
        parts.append("Next come the targets, but there is no resistance level above the price yet.")
    parts.append(f"A trailing stop sells everything if the close falls {num(c.get('trail_pct'))}% below the highest close since entry. A time stop leaves after {num(plan.get('time_stop_days'))} sessions whatever the result.")
    if ceil is not None:
        parts.append(f"The ceiling zone is the last guard: the plan never holds through the area near {v.p(ceil)}.")
    nums = [
        item("Stop", v.p(stop) if stop is not None else None, "A close below this price ends the trade and limits the loss."),
        item("Targets (sell 1/3 at each)", ", ".join(v.p(t) for t in targets) if targets else None, "Nearby resistance levels, where the price was turned back before. One third is sold at each."),
        item("Trailing stop", f"{num(c.get('trail_pct'))}%", "A stop that moves up with the price but never down. It sits this far below the highest close since entry."),
        item("Time stop", f"{num(plan.get('time_stop_days'))} sessions", "If nothing has happened by then, the trade ends. These patterns are short-lived."),
        item("Ceiling zone", f"{v.p(ceil_exit)} to {v.p(ceil)}" if ceil is not None and ceil_exit is not None else None, "A resistance the price has failed at more than once. The plan exits before or inside this zone."),
    ]
    return note("exits", "How the plan gets out of a trade", join_sentences(parts),
                "Decide the exit before you enter: the stop for being wrong, the targets for being right, and the time limit for doing nothing.",
                nums, quiz=quiz("Why sell one third at each target instead of everything at once?", "It locks in some profit early and still lets the rest run if the price keeps climbing."),
                terms=["Stop-loss (stop)", "Target", "Trailing stop", "Time stop", "Ceiling", "Exit"])


# =============================================================== trade log
def trade_log(v: V) -> dict:
    tl = v.tl
    cols = "Each row is one pretend trade from replaying the rules on old prices: which rule, when it entered and at what price, when it exited, the return, and why it ended."
    terms = ["Back-test", "Return", "Why it ended", "Entry", "Exit"]
    if not tl.get("n"):
        return note("trade_log", "The back-test trade log",
                    join_sentences([cols, "There are no trades in this window. Either no rule triggered, or the trades were still open when the data ended. With no trades there is nothing to learn about the rule from this stock, so be careful not to read that as good or bad."]),
                    "No trades means no evidence, which is different from a good result.", terms=terms)
    ex = (tl.get("examples") or [None])[-1]
    parts = [cols]
    nums = [item("Trades", num(tl["n"]), "How many pretend trades the rules made in this window."),
            item("Winners", num(tl["n_wins"]), "Trades that ended with a profit after the exit.")]
    if tl.get("avg_ret_pct") is not None:
        nums.append(item("Average return", pct(tl["avg_ret_pct"], 1, True), "The average result per trade. Look at it next to the worst trade."))
    if ex:
        gain = ex["ret_pct"] >= 0
        parts.append(f"Take the latest one: rule {ex['rule']} entered on {md(ex['entry_date'])} at {v.p(ex['entry_px'])} and exited on {md(ex['exit_date'])} at {v.p(ex['exit_px'])}, because {REASON_TEXT[ex['exit_reason']]}. The result was {pct(ex['ret_pct'], 1, True)}, a {'gain' if gain else 'loss'}.")
        nums.append(item("Example return", pct(ex["ret_pct"], 1, True), f"The change from the entry price {v.p(ex['entry_px'])} to the exit price {v.p(ex['exit_px'])}."))
    parts.append(f"In total {plural(tl['n'], 'trade')} were made and {tl['n_wins']} ended in profit. " + (f"That is a thin sample, fewer than {v.thin_n} trades, so do not lean on it." if tl["n"] < v.thin_n else "It is enough to see a pattern, though it is still only the past."))
    return note("trade_log", "How to read the trade log", join_sentences(parts),
                "A log of past trades shows how a rule behaved, with its wins and its losses. It does not show what will happen next.",
                nums, quiz=quiz("What does the 'why it ended' column tell you?", "Which exit rule closed the trade: a target, the stop, the trailing stop or the time limit."), terms=terms)


BUILDERS = {"verdict": verdict, "chart_story": chart_story, "chart_reading": chart_reading, "swing_map": swing_map,
            "risk": risk, "delivery_deals": delivery_deals, "position_size": position_size, "entries": entries,
            "exits": exits, "trade_log": trade_log}


def builders(digest: dict) -> dict:
    v = V(digest)
    out = {k: (lambda fn=fn: fn(v)) for k, fn in BUILDERS.items()}
    for rid in ("E1", "E2", "E3", "E4"):
        out[f"entry_{rid}"] = lambda rid=rid: entry_rule(v, rid)
    return out
