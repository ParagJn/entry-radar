"""Entry Radar API."""
from __future__ import annotations

import asyncio
import logging
import math
from contextlib import asynccontextmanager
from datetime import date

import httpx
import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from . import config, db, deps
from .db import repo
from .routers import backtest, coach, errors, history, live, patterns, screener, signals, trades, watchlist
from .data import loaders, symbols
from .llm import ica, narrator
from .schemas import HealthOut, ResolveOut

log = logging.getLogger("entry_radar")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
THIN_ROWS = 60


@asynccontextmanager
async def lifespan(app: FastAPI):
    if config.db_auto_migrate():
        try:
            await asyncio.to_thread(db.init_db)
        except Exception:  # the app must still start; saving will report the problem per request
            log.exception("Database migration failed at startup; saving is unavailable until it is fixed.")
    app.state.http = ica.make_client()
    try:
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(title="Entry Radar", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5310", "http://127.0.0.1:5310"],
    allow_methods=["*"],
    allow_headers=["*"],
)
errors.install(app)
app.include_router(history.router)
app.include_router(watchlist.router)
app.include_router(trades.router)
app.include_router(live.router)
app.include_router(backtest.router)
app.include_router(coach.router)
app.include_router(patterns.router)
app.include_router(screener.router)
app.include_router(signals.router)


def run_engine(df: pd.DataFrame) -> dict:
    """Indirection so tests can swap the engine; imported lazily so the API loads without it."""
    from .analysis.engine import analyze

    return analyze(df)


def _clean(o):
    """Make the engine output JSON-safe: NaN/inf -> None, numpy scalars -> python."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    if isinstance(o, (pd.Timestamp, date)):
        return o.strftime("%Y-%m-%d")
    return o


def _truthy(v: str | None, default: bool = True) -> bool:
    if v is None or v == "":
        return default
    return v.strip().lower() not in ("0", "false", "no", "off")


@app.get("/api/health", response_model=HealthOut)
async def health():
    return HealthOut(ica_configured=config.ica_configured(), model=config.ica_model())


@app.get("/api/resolve", response_model=ResolveOut)
async def resolve(q: str = Query("")):
    try:
        return ResolveOut(input=q, yahoo_symbol=symbols.resolve(q))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


def _has(df: pd.DataFrame, col: str) -> bool:
    return col in df.columns and bool(df[col].notna().any())


@app.post("/api/analyze")
async def analyze_endpoint(
    symbol: str | None = Form(None),
    file: UploadFile | None = File(None),
    start: str | None = Form(None),
    end: str | None = Form(None),
    narrate: str | None = Form(None),
    save: str | None = Form(None),
):
    has_file = file is not None and bool(file.filename)
    has_symbol = bool(symbol and symbol.strip())
    if has_file == has_symbol:
        raise HTTPException(400, "Give either a ticker symbol or a CSV file, not both and not neither.")
    try:
        s, e = loaders.resolve_range(start, end)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None

    warnings: list[str] = []
    if has_file:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(400, "The CSV is larger than 5 MB.")
        try:
            df = loaders.load_csv(data)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        source = "csv"
        label = (file.filename or "CSV").rsplit(".", 1)[0] or "CSV"
        if start or end:
            df = loaders.apply_range(df, s, e)
        if len(df) < loaders.MIN_ROWS:
            raise HTTPException(404, f"Only {len(df)} rows fall inside {s} to {e}; widen the date range.")
    else:
        try:
            sym = symbols.resolve(symbol)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        try:
            df = await loaders.fetch_yahoo(sym, s, e)
        except loaders.DataNotFound as exc:
            raise HTTPException(404, str(exc)) from None
        except loaders.DataSourceError as exc:
            raise HTTPException(502, str(exc)) from None
        df = loaders.apply_range(df, s, e)
        if len(df) < loaders.MIN_ROWS:
            raise HTTPException(
                404, f"Only {len(df)} trading days of data for {sym} in {s} to {e}; at least {loaders.MIN_ROWS} are needed."
            )
        source, label = "yahoo", sym

    has_ohlc = all(_has(df, c) for c in ("open", "high", "low"))
    has_volume = _has(df, "volume")
    has_delivery = _has(df, "delivery_pct")
    has_deals = _has(df, "bulk_cr")
    if source == "yahoo":
        warnings.append("Yahoo has no delivery % or bulk-deal data, so those signals are off for this source.")
    else:
        if not has_delivery:
            warnings.append("The CSV has no delivery % column; delivery-based signals are off.")
        if not has_deals:
            warnings.append("The CSV has no bulk/block deal column; deal-based signals are off.")
    if not has_volume:
        warnings.append("No volume data; volume-based signals and the risk components that need it are off.")
    if not has_ohlc:
        warnings.append("No open/high/low columns; showing a line chart instead of candles.")
    if len(df) < THIN_ROWS:
        warnings.append(f"Only {len(df)} rows; results are thin.")

    try:
        result = await asyncio.to_thread(run_engine, df)
    except ModuleNotFoundError as exc:
        raise HTTPException(500, "The analysis engine is not installed.") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except Exception:
        raise HTTPException(500, "The analysis failed on this data. Try a different range or file.") from None
    result = _clean(result)

    result["meta"] = {
        "symbol": label,
        "source": source,
        "start": df["date"].iloc[0].strftime("%Y-%m-%d"),
        "end": df["date"].iloc[-1].strftime("%Y-%m-%d"),
        "n_days": int(len(df)),
        "has_ohlc": has_ohlc,
        "has_volume": has_volume,
        "has_delivery": has_delivery,
        "has_deals": has_deals,
        "warnings": warnings,
    }

    result["narrative"] = None
    if _truthy(narrate):
        try:
            narrative, warn = await narrator.narrate_ex(result, app.state.http)
        except Exception:  # the narrator must never fail the analysis
            narrative, warn = None, "The AI read failed unexpectedly; the analysis is unaffected."
        result["narrative"] = narrative
        if warn:
            result["meta"]["warnings"].append(warn)

    # Save last, so the stored copy is exactly what the caller receives (minus analysis_id).
    # A database problem must never fail an analysis that already succeeded.
    result["analysis_id"] = None
    if _truthy(save):
        try:
            result["analysis_id"] = await asyncio.to_thread(_save_result, {k: v for k, v in result.items() if k != "analysis_id"})
        except Exception:
            log.exception("Could not save the analysis")
            result["meta"]["warnings"].append("This analysis could not be saved to your history. The result below is still correct.")
    return result


def _save_result(result: dict) -> str:
    with db.connection() as conn:
        return repo.save_analysis(conn, deps.current_owner(), result, limit=config.history_limit())
