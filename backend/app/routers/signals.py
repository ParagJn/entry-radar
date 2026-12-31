"""Daily signal scan and the signal ledger.

The app only describes what its rules say. It never places an order: you read a signal and place any order yourself, at your broker.
Signals come from the same rules as the Analyze tab. The ledger records each one once and follows it afterwards with the same exit
rules, so after a while it shows how the signals really did, not how a back-test says they would."""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import date

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .. import config, deps
from ..analysis import signals as G
from ..data import loaders, nse_lists, universe
from ..data import symbols as symbol_tools
from ..db import repo, signal_repo

log = logging.getLogger("entry_radar")
router = APIRouter(prefix="/api/signals", tags=["signals"])

SCAN_TIMEOUT_S = 150.0
MIN_AMOUNT, MAX_AMOUNT = 1_000.0, 100_000_000.0
DEFAULT_AMOUNT = 20_000.0
SCOPES = ("watchlist", "nifty100", "both", "midsmall")
MAX_SYMBOLS = 600
# which official NSE lists each scope reads (the watchlist is added separately)
SCOPE_INDEXES = {"watchlist": (), "nifty100": ("nifty100",), "both": ("nifty100",), "midsmall": ("midcap150", "smallcap250")}


class ScanIn(BaseModel):
    scope: str = "both"
    amount: float = Field(default=DEFAULT_AMOUNT, ge=MIN_AMOUNT, le=MAX_AMOUNT)
    record: bool = True


def _bad(msg: str, status: int = 422):
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=status, content={"detail": msg})


def _members(scope: str, watch: list[str]) -> tuple[list[dict], list[str]]:
    """The stocks to scan: [{symbol, name, from}] and any notes. Index lists come from NSE's official files."""
    notes: list[str] = []
    out: dict[str, dict] = {}
    if scope in ("watchlist", "both"):
        for s in watch:
            out[s] = {"symbol": s, "name": "", "from": "watchlist"}
    indexes = SCOPE_INDEXES[scope]
    failed = 0
    for idx in indexes:
        try:
            lst = nse_lists.load(idx)
        except LookupError as exc:
            failed += 1
            if failed == len(indexes) and scope != "both":
                raise
            notes.append(str(exc))
            continue
        if lst["stale"]:
            notes.append(f"NSE could not be reached just now, so the {lst['label']} list is the saved copy from {lst['fetched_on']}.")
        for m in lst["members"]:
            sym = m["symbol"] + ".NS"
            if sym in out:
                out[sym]["name"] = m["name"]
                out[sym]["from"] = "both"
            else:
                out[sym] = {"symbol": sym, "name": m["name"], "from": idx}
    members = list(out.values())
    if len(members) > MAX_SYMBOLS:
        notes.append(f"That is more than {MAX_SYMBOLS} stocks, so only the first {MAX_SYMBOLS} were scanned.")
    return members[:MAX_SYMBOLS], notes


def _frame(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Yahoo bars -> the frame the engine expects (the same cleaning the Analyze tab uses)."""
    return loaders._from_history(raw.copy(), symbol)


def _scan(members: list[dict], amount: float) -> dict:
    """Blocking. Analyse every stock with the engine and collect its live entry signals."""
    from ..main import run_engine

    hist = universe.daily_histories([m["symbol"] for m in members])
    found: list[dict] = []
    ok = skipped = 0
    for m in members:
        raw = hist.get(m["symbol"])
        if raw is None:
            skipped += 1
            continue
        try:
            res = run_engine(_frame(raw, m["symbol"]))
        except Exception:
            skipped += 1
            continue
        ok += 1
        for sg in G.extract_signals(res, m["symbol"], m["name"]):
            sg["from"] = m["from"]
            sg["dates"] = None
            found.append(sg)
    as_of = max((s["signal_date"] for s in found), default=None)
    return {"scanned": ok, "skipped": skipped, "requested": len(members), "signals": found, "as_of": as_of}


def _decorate(sg: dict, amount: float) -> dict:
    return {**sg, "position": G.position(amount, sg["ref_price"], sg.get("stop"))}


def _update_open(conn, owner: str) -> dict:
    """Bring pending and open signals up to date from fresh prices. Returns counts. Blocking."""
    rows = signal_repo.list_signals(conn, owner, status=["pending", "open"], limit=500)
    if not rows:
        return {"checked": 0, "closed": 0, "failed": 0}
    hist = universe.daily_histories(sorted({r["symbol"] for r in rows}))
    closed = failed = 0
    for r in rows:
        raw = hist.get(r["symbol"])
        if raw is None:
            failed += 1
            continue
        try:
            df = _frame(raw, r["symbol"])
            dates = [d.strftime("%Y-%m-%d") for d in df["date"]]
            fields = G.track({"signal_date": r["signal_date"].isoformat(), "stop": r["stop"], "targets": r["targets"], "ceiling": r["ceiling"]},
                             dates, df["close"].to_numpy(float))
        except Exception:
            failed += 1
            continue
        if fields:
            signal_repo.update_tracking(conn, owner, r["id"], fields)
            closed += fields.get("status") == "closed"
    return {"checked": len(rows), "closed": closed, "failed": failed}


@router.get("/watchlist-size")
def watchlist_size(conn: deps.Conn, owner: deps.Owner):
    return {"n": len(repo.list_watchlist(conn, owner))}


@router.post("/scan")
async def scan(body: ScanIn):
    """Run the daily scan. Records each new signal once (never twice for the same stock, rule and day), then updates older ones."""
    if body.scope not in SCOPES:
        return _bad("Scope should be watchlist, nifty100, both or midsmall.")
    amount = float(body.amount)
    if not math.isfinite(amount):
        return _bad("The amount should be a number.")

    def work() -> dict:
        with __import__("app.db", fromlist=["connection"]).connection() as conn:
            watch = [w["symbol"] for w in repo.list_watchlist(conn, deps.current_owner())]
        members, notes = _members(body.scope, watch)
        if not members:
            raise LookupError("Your watchlist is empty. Add stocks on the Watchlist tab, or include the NIFTY 100.")
        res = _scan(members, amount)
        res["notes"] = notes
        if res["scanned"] == 0:
            raise LookupError("Yahoo Finance did not return usable prices just now. Try again in a moment.")
        new = dup = 0
        updated = {"checked": 0, "closed": 0, "failed": 0}
        if body.record:
            from .. import db

            with db.connection() as conn:
                owner = deps.current_owner()
                for sg in res["signals"]:
                    if signal_repo.recently_signalled(conn, owner, sg["symbol"], sg["rule_id"], G.recent_cutoff(date.fromisoformat(sg["signal_date"]))):
                        dup += 1
                        continue
                    new += signal_repo.add_signal(conn, owner, sg) is not None
                try:
                    updated = _update_open(conn, owner)
                except Exception:
                    log.exception("Could not update older signals")
                    notes.append("Older signals could not be updated just now.")
        res["recorded"] = {"new": new, "already_recorded": dup, **{f"updated_{k}": v for k, v in updated.items()}}
        return res

    try:
        res = await asyncio.wait_for(asyncio.to_thread(work), SCAN_TIMEOUT_S)
    except LookupError as exc:
        return _bad(str(exc), 502)
    except asyncio.TimeoutError:
        return _bad("The scan took too long. Try again, or scan only your watchlist.", 504)
    except Exception:
        log.exception("Signal scan failed")
        return _bad("The scan could not be run just now. Try again in a moment.", 500)
    rows = [_decorate({k: v for k, v in sg.items() if k != "dates"}, amount) for sg in res["signals"]]
    rows.sort(key=lambda r: (-(r["bt_win_rate"] or 0) * (0 if r["bt_thin"] else 1), r["symbol"]))
    return {**{k: res[k] for k in ("scanned", "skipped", "requested", "as_of", "notes", "recorded")}, "amount": amount, "scope": body.scope,
            "signals": rows, "disclaimer": DISCLAIMER}


DISCLAIMER = ("These are what the app's rules say on the latest close. They are not a forecast and not advice, and the app places no orders. "
              "Many signals fail, and the back-tests behind them are usually small. Decide and place any order yourself.")


def _out(r: dict, amount: float) -> dict:
    def iso(x):
        return x.isoformat() if x else None

    d = {k: r[k] for k in ("id", "symbol", "name", "rule_id", "rule_name", "ref_price", "stop", "targets", "ceiling", "bt_n", "bt_win_rate", "bt_thin",
                           "status", "entry_price", "exit_price", "exit_reason", "ret_pct", "last_close")}
    for k in ("signal_date", "entry_date", "exit_date", "last_date"):
        d[k] = iso(r[k])
    d["created_at"] = r["created_at"].isoformat()
    d["position"] = G.position(amount, r["ref_price"], r["stop"])
    return d


@router.get("")
def ledger(conn: deps.Conn, owner: deps.Owner, status: str = Query("all"), limit: int = Query(200, ge=1, le=500),
           amount: float = Query(DEFAULT_AMOUNT, ge=MIN_AMOUNT, le=MAX_AMOUNT)):
    if status not in ("all", "pending", "open", "closed", "active"):
        raise HTTPException(422, "Status should be all, active, pending, open or closed.")
    want = None if status == "all" else ["pending", "open"] if status == "active" else [status]
    rows = [_out(r, amount) for r in signal_repo.list_signals(conn, owner, status=want, limit=limit)]
    stats = G.summarize(signal_repo.closed_returns(conn, owner))
    return {"items": rows, "stats": stats, "disclaimer": DISCLAIMER}


@router.post("/refresh")
async def refresh():
    """Update every pending and open signal from fresh prices, without scanning for new ones."""
    from .. import db

    def work():
        with db.connection() as conn:
            return _update_open(conn, deps.current_owner())

    try:
        return await asyncio.wait_for(asyncio.to_thread(work), SCAN_TIMEOUT_S)
    except asyncio.TimeoutError:
        return _bad("That took too long. Try again.", 504)
    except Exception:
        log.exception("Signal refresh failed")
        return _bad("The signals could not be updated just now. Try again in a moment.", 500)


@router.delete("/{signal_id}", status_code=204)
def delete_one(signal_id: str, conn: deps.Conn, owner: deps.Owner):
    if not signal_repo.delete_signal(conn, owner, signal_id):
        raise HTTPException(404, "That signal was not found.")
    return Response(status_code=204)
