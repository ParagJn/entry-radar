"""Turning a sentence into a screen: the prompt for the AI and the plain-English summary of the result.

The AI only proposes rules from the fixed menu. clean_spec() then validates every one, so a wrong or invented rule is rejected
before anything runs. The AI never sees prices and never decides which stocks match."""
from __future__ import annotations

import json
import re

from . import screener as S
from ..data.nse_lists import INDEX_FILES

BANNED = ("guaranteed", "guarantee", "sure profit", "will rise", "will surge", "will crash", "risk-free", "buy now", "sell now", "you should buy")


def _menu() -> str:
    lines = []
    for m in S.METRICS.values():
        if m.kind == "stage":
            lines.append(f'- {m.id} (text): one of {", ".join(S.STAGES)}. Use op "eq" with a string, or "in" with a list. {m.meaning}')
        elif m.kind == "sector":
            lines.append(f'- {m.id} (text): one of {"; ".join(S.SECTORS)}. Use op "eq" with a string, or "in" with a list. {m.meaning}')
        else:
            unit = f" in {m.unit}" if m.unit else ""
            lines.append(f"- {m.id}{unit}: {m.meaning}")
    return "\n".join(lines)


SYSTEM = (
    "You turn a beginner's plain-English request about Indian stocks into a screen. You do not look up stocks and you do not "
    "know any prices. You only write rules from the fixed menu below.\n\nMETRICS:\n" + _menu() + "\n\n"
    "RULES:\n"
    '1. Each condition is {"metric": <id>, "op": <gt|gte|lt|lte|between|eq|in>, "value": <number | [low, high] | text>}. '
    'Use "between" with [low, high] for ranges.\n'
    "2. Percentages are plain numbers: 'up more than 5%' is op gt, value 5. 'within 10% of the 52-week high' is from_52w_high_pct gt -10. "
    "'near the 52-week low' is from_52w_low_pct lt 15. 'heavy volume' means vol_ratio gte 2 unless a number is given.\n"
    "3. Only use metrics from the menu. If part of the request cannot be written with them (for example P/E, dividends, "
    "news), leave it out and put a short phrase for it in \"unsupported\". Never invent a metric.\n"
    '4. universe is {"index": <id>} where id is one of: ' + ", ".join(f"{k} ({v[0]})" for k, v in INDEX_FILES.items()) + ". "
    "Use nifty500 when the request does not say. 'mid caps' is midcap150, 'small caps' is smallcap250, 'all NSE stocks' is totalmarket.\n"
    "4b. Market cap is in CRORE rupees: 5,000 crore is 5000, 1 lakh crore is 100000. Convert rupee amounts to crore.\n"
    "4c. Sector rules (sector) use only the names in the menu. 'IT' or 'software' is Information Technology, 'pharma' is Healthcare, "
    "'banking' or 'banks' is Banks, 'finance', 'NBFC' or 'insurance' is Financial Services, 'FMCG' is Fast Moving Consumer Goods, "
    "'auto' is Automobile and Auto Components, 'oil and gas' is Oil Gas & Consumable Fuels. Several sectors in one request mean ONE "
    'sector rule with op "in" and a list of values.\n'
    "4d. You never name individual stocks and never write stock symbols. If the request asks for specific companies, leave that out and "
    'say so in "unsupported".\n'
    '5. sort is {"metric": <numeric metric id>, "dir": "asc"|"desc"}. "strongest first" is rs_score desc.\n'
    "6. title: at most 7 words, plain, no numbers, no advice.\n"
    "7. Describe screens only. Never recommend buying or selling.\n"
    'Reply with JSON only: {"title": "...", "universe": {"index": "nifty500"}, "conditions": [...], "sort": {"metric": "market_cap_cr", "dir": "desc"}, '
    '"limit": 100, "unsupported": ["..."]}.'
)


def coerce(data: dict) -> tuple[dict, str, list[str]]:
    """(validated spec, title, unsupported). Raises S.SpecError with a plain reason."""
    if not isinstance(data, dict):
        raise S.SpecError("The AI reply was not in a form I can read.")
    u = data.get("universe") if isinstance(data.get("universe"), dict) else {}
    # The AI may choose WHICH official list to look at, never name stocks. Anything else it puts in "universe" is dropped.
    safe_universe = {k: u[k] for k in ("index", "size") if k in u}
    spec = S.clean_spec({"universe": safe_universe, **{k: data.get(k) for k in ("conditions", "sort", "limit")}})
    title = data.get("title") if isinstance(data.get("title"), str) else ""
    title = re.sub(r"\s+", " ", title).strip()[:70]
    if not title or any(w in title.lower() for w in BANNED):
        title = "Your screen"
    un = data.get("unsupported")
    unsupported = [re.sub(r"\s+", " ", x).strip()[:80] for x in un if isinstance(x, str) and x.strip()][:5] if isinstance(un, list) else []
    return spec, title, unsupported


def summary_of(spec: dict) -> str:
    u = spec["universe"]
    where = ("the stocks in your list" if u["kind"] == "list" else f"the {INDEX_FILES[u['index']][0]} stocks" if u["kind"] == "index"
             else f"the {u['size']} largest NSE stocks")
    if not spec["conditions"]:
        return f"Every stock among {where}, sorted by {S.METRICS[spec['sort']['metric']].label.lower()}."
    return f"Stocks among {where} where " + ", and ".join(S.describe_condition(c).replace(' is ', ' is ', 1) for c in spec["conditions"]) + "."


def user_prompt(question: str, problem: str | None = None) -> str:
    q = "Request: " + json.dumps(question.strip())
    if problem:
        q += f"\n\nYour previous reply was rejected: {problem} Reply again with JSON only, using only the menu."
    return q
