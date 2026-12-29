"""Official NSE index constituent lists (company, sector, symbol): the stock universe for screens and TradingView watchlists.

The files are public CSVs published by NSE. They are treated as untrusted input: size-capped, parsed strictly, and every symbol
is checked before it is used. A copy is kept on disk, so a list still works when NSE cannot be reached (and says so)."""
from __future__ import annotations

import csv
import io
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from .. import config

log = logging.getLogger("entry_radar")

BASE = "https://nsearchives.nseindia.com/content/indices/"
SOURCE = "NSE Indices (nsearchives.nseindia.com)"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
MAX_BYTES = 2_000_000
MAX_ROWS = 1000
MIN_ROWS = 10
TTL_S = 24 * 3600
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
CACHE_DIR = config.ROOT / "data" / "nse"

#: id -> (label, file name on NSE's site). The ids are the only values a request may name.
INDEX_FILES: dict[str, tuple[str, str]] = {
    "nifty50": ("NIFTY 50", "ind_nifty50list.csv"),
    "nifty100": ("NIFTY 100", "ind_nifty100list.csv"),
    "nifty200": ("NIFTY 200", "ind_nifty200list.csv"),
    "nifty500": ("NIFTY 500", "ind_nifty500list.csv"),
    "midcap150": ("NIFTY Midcap 150", "ind_niftymidcap150list.csv"),
    "smallcap250": ("NIFTY Smallcap 250", "ind_niftysmallcap250list.csv"),
    "totalmarket": ("NIFTY Total Market", "ind_niftytotalmarket_list.csv"),
}

SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&-]{0,19}$")
_mem: dict[str, tuple[float, dict]] = {}


def clear_cache() -> None:
    _mem.clear()


def parse(text: str) -> list[dict]:
    """Rows of an NSE index CSV as [{symbol, name, industry}]. Rows that do not look right are dropped, not guessed at."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    cols = {c.strip(): c for c in (reader.fieldnames or [])}
    if not {"Symbol", "Company Name", "Industry"} <= set(cols):
        raise ValueError("unexpected columns")
    out: list[dict] = []
    seen: set[str] = set()
    for row in reader:
        sym = (row.get(cols["Symbol"]) or "").strip().upper()
        if not SYMBOL_RE.match(sym) or sym in seen:
            continue
        seen.add(sym)
        name = " ".join((row.get(cols["Company Name"]) or "").split())[:120]
        industry = " ".join((row.get(cols["Industry"]) or "").split())[:60]
        out.append({"symbol": sym, "name": name, "industry": industry})
        if len(out) >= MAX_ROWS:
            break
    return out


def _download(file: str) -> str:
    r = httpx.get(BASE + file, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, follow_redirects=False)
    if r.status_code != 200:
        raise LookupError(f"NSE answered {r.status_code}")
    if len(r.content) > MAX_BYTES:
        raise LookupError("NSE file too large")
    return r.content.decode("utf-8-sig", errors="replace")


def _write_cache(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        log.warning("Could not save the NSE list to disk; continuing without a saved copy.")


def _on(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def load(index_id: str, fetcher: Callable[[str], str] | None = None) -> dict:
    """{id, label, members:[{symbol, name, industry}], source, fetched_on, stale}. Raises LookupError with a plain reason."""
    if index_id not in INDEX_FILES:
        raise LookupError(f"I do not have an index called '{index_id}'.")
    label, file = INDEX_FILES[index_id]
    hit = _mem.get(index_id)
    if hit and time.monotonic() - hit[0] < TTL_S:
        return hit[1]
    path = CACHE_DIR / f"{index_id}.csv"
    try:
        text = (fetcher or _download)(file)
        members = parse(text)
        if len(members) < MIN_ROWS:
            raise ValueError("too few rows")
        _write_cache(path, text)
        out = {"id": index_id, "label": label, "members": members, "source": SOURCE, "fetched_on": _on(time.time()), "stale": False}
    except Exception as exc:  # network, format or size problem: fall back to the saved copy if there is one
        log.warning("Could not refresh the NSE list %s (%s).", index_id, type(exc).__name__)
        try:
            members = parse(path.read_text(encoding="utf-8"))
            if len(members) < MIN_ROWS:
                raise ValueError("saved copy too small")
            out = {"id": index_id, "label": label, "members": members, "source": SOURCE, "fetched_on": _on(path.stat().st_mtime), "stale": True}
        except Exception:
            raise LookupError("I could not get the official NSE stock list just now. Check your internet connection and try again.") from None
    _mem[index_id] = (time.monotonic(), out)
    return out


def sector_map(fetcher: Callable[[str], str] | None = None) -> dict[str, str]:
    """{NSE symbol: NSE industry} for every stock NSE classifies (the Total Market list)."""
    return {m["symbol"]: m["industry"] for m in load("totalmarket", fetcher)["members"] if m["industry"]}
