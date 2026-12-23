# Entry Radar: plan

A web app that studies a stock's own price/volume history (plus delivery % and bulk deals when available),
flags the pump-style patterns in it, and turns them into **explicit entry / exit / stop levels** that are
back-tested on that same stock. It is for a high-risk, informed short-term decision. It is not advice.

## Honest framing (applies to code, UI and copy)
- Prices and volume cannot prove manipulation. The app reports **pattern flags** and a **pattern-risk score**, never "manipulated".
- Every rule shows its back-test **sample size**. n < 8 gets a visible "thin sample" badge.
- No look-ahead: every level/signal on day D uses data up to D only (walk-forward).
- Yahoo has no delivery % or bulk/block deals. Those signals are used only when a CSV supplies them; otherwise the UI says "not available for this source".
- The AI narrator only explains computed numbers; a verifier loop rejects any number it cites that is not in the result.

## Stack
- Backend: FastAPI (Python 3.12, shared venv `/Users/paragjain/dev-works/myenv`), pandas/numpy, yfinance, httpx. Port **8110**.
- Frontend: React + Vite + TypeScript, **Apache ECharts** (`echarts` + `echarts-for-react`). Light, white theme. Port **5310**, proxies `/api` to 8110.
- LLM: IBM ICA chat-completions gateway, same env names as `job-search-app` (`IBM_ICA_ENDPOINT`, `IBM_ICA_API_KEY`, `IBM_ICA_MODEL_ID`, `IBM_ICA_INSECURE_TLS`).
- `.env` (blank, user fills) + `.env.example`; `start.sh` starts backend + frontend.

## Layout
```
entry-radar/
  PLAN.md  start.sh  .env  .env.example  .gitignore
  backend/
    requirements.txt
    app/  main.py  config.py  schemas.py
          data/    loaders.py  symbols.py        (CSV parse, Yahoo fetch, symbol resolve)
          analysis/ engine.py features.py swings.py flags.py levels.py rules.py backtest.py risk.py
          llm/     ica.py  narrator.py            (gateway client, narrative + verifier loop)
    tests/
  frontend/  (Vite app: src/api, src/components, src/charts, src/theme)
```

## Coordinator + sub-agents (build process)
1. Coordinator (me): plan, this contract, integration, final review.
2. Agent A: `analysis/` engine + tests (pure functions, no network).
3. Agent B: `data/`, `llm/`, `main.py`, `config.py`, `schemas.py`, `.env*`, `start.sh`, API tests (mocked network).
4. Agent C: frontend (against a fixture JSON that matches the contract).
5. Coordinator integrates, runs pytest + `tsc`/`vite build` (never starts servers), fixes seams.

In-app, `engine.analyze` is itself a coordinator over small specialists (features → swings → flags → levels →
rules/back-test → risk), then the narrator runs a generate → verify → retry loop (max 2 retries).

## Inputs
- **Ticker**: accepts Yahoo (`KROSS.NS`, `AAPL`) or Google style (`NSE:KROSS`, `BOM:500325`, `NASDAQ:AAPL`). `symbols.resolve()` maps Google exchange prefixes: NSE→`.NS`, BOM/BSE→`.BO`, US exchanges→bare. Default range = last ~2 years; user can change start/end.
- **CSV**: `date,close` required. Optional `open,high,low,volume,delivery_pct,bulk_block_bought_cr`. Blank cells allowed. Date range filter still applies. Close-only CSV => line chart, no candles.

## API contract
`GET /api/health` -> `{ "ica_configured": bool, "model": str }`

`GET /api/resolve?q=NSE:KROSS` -> `{ "input": str, "yahoo_symbol": str }`

`POST /api/analyze` (multipart/form-data). Fields: `symbol?`, `file?` (CSV), `start?` `end?` (YYYY-MM-DD), `narrate?` (bool, default true).
Exactly one of `symbol` / `file`. Errors: JSON `{ "detail": str }` with 400 (bad input), 404 (no data), 502 (Yahoo/ICA unreachable; for ICA the analysis still returns with `narrative: null` and a warning).

Response `AnalysisResult`:
```jsonc
{
  "meta": { "symbol": "KROSS.NS", "source": "yahoo|csv", "start": "2025-06-23", "end": "2026-12-21",
            "n_days": 371, "has_ohlc": true, "has_volume": true, "has_delivery": false, "has_deals": false,
            "warnings": ["..."] },
  "series": [ { "date": "2026-12-21", "open": 0|null, "high": 0|null, "low": 0|null, "close": 240.55,
                "volume": 422751|null, "delivery_pct": 36.4|null, "bulk_cr": 0|null,
                "ma20": 0|null, "ma50": 0|null, "vol_ratio": 0.67|null, "dd20": -15.2|null } ],
  "swings": [ { "direction": "up|down", "start_date": "", "start_px": 0, "end_date": "", "end_px": 0, "pct": -21.3, "days": 25 } ],
  "flags": [ { "date": "", "type": "IGNITION|QUIET_BASE|FLUSH|LOW_DELIVERY_SPIKE|BULK_BUY|PUMP_FADE|CEILING_REJECT",
               "severity": 1, "title": "", "detail": "", "price": 0 } ],
  "levels": { "support": [ { "price": 239.7, "touches": 3, "label": "Oct 8 low" } ],
              "resistance": [ { "price": 259, "touches": 4, "label": "" } ],
              "ceiling": { "price": 306, "label": "Two tops near 306" } | null },
  "timeline": [ { "date": "", "buy_lo": 0|null, "buy_hi": 0|null, "sell_lo": 0|null, "sell_hi": 0|null, "stop": 0|null,
                  "state": "NEUTRAL|QUIET_BASE|FLUSH|IGNITION|FADING|CAMPAIGN" } ],   // walk-forward, drives the replay animation
  "current": { "date": "", "close": 0, "dd20": 0, "vol_ratio": 0, "state": "...", "stance": "WAIT|STARTER|BUY_TRIGGERED|SELL_ZONE",
               "headline": "one line, plain English" },
  "plan": { "entries": [ { "id": "E1", "name": "Support starter", "rule": "plain-English rule", "trigger_price": 0|null,
                           "stop": 0|null, "size": "1/3", "status": "live|waiting|not_applicable",
                           "needs": ["delivery","deals"]|[], "backtest": { "n": 6, "win_rate": 0.5, "median_ret": 1.2,
                           "avg_ret": 2.0, "worst": -7.1, "horizon_days": 10, "thin": true } } ],
            "exits":   [ { "id": "X1", "name": "Scale out at resistance", "rule": "", "targets": [0,0,0] } ],
            "stop_rule": "close below X", "time_stop_days": 10 },
  "backtest": { "trades": [ { "rule": "E3", "entry_date": "", "entry_px": 0, "exit_date": "", "exit_px": 0,
                              "ret_pct": 0, "exit_reason": "target|stop|trail|time" } ] },
  "risk": { "score": 0-100, "label": "Low|Elevated|High|Extreme",
            "components": [ { "name": "Volume concentration", "value": "top 5% of days = 71% of volume", "points": 20 } ] },
  "narrative": { "summary": "", "bullets": [""], "caveats": [""], "model": "claude-sonnet-5-5", "verified": true } | null
}
```
Frontend must tolerate any nullable field being null and any array being empty.

## Signal / rule definitions (engine; all parameters in one `Params` dataclass)
- `vol_ratio` = volume / mean(volume of previous 20 days). `dd20` = close / rolling-20d-high - 1 (%).
- IGNITION: ret ≥ +7% and vol_ratio ≥ 4. FLUSH: ret ≤ -4% and vol_ratio ≥ 2 (or dd20 ≤ -15% with vol_ratio ≥ 1.8).
- QUIET_BASE: ≥3 consecutive closes with vol_ratio < 0.7 within 8% of the 20-day low.
- LOW_DELIVERY_SPIKE: vol_ratio ≥ 3 and delivery_pct < 20 (needs delivery). BULK_BUY: bulk_cr ≥ 10 (needs deals).
- PUMP_FADE: 5 sessions after an IGNITION the close is below the ignition close. CEILING_REJECT: close within 2% of a prior swing high then -5% in ≤3 days.
- Entries: E1 Support starter (close within 1.5% of nearest support and dd20 ≤ -12%, 1/3 size, stop = support -3%);
  E2 Flush add (buy next session after FLUSH if close > flush low); E3 Quiet base then spark (close > base high × 1.03 and vol_ratio ≥ 1.5, stop = base low -1%);
  E4 Campaign start (IGNITION with BULK_BUY or delivery < 20; buy next session if open ≤ +4% of spike close; needs delivery/deals, else `not_applicable`).
- Exits: scale out 1/3 each at the first three resistance levels above entry; on campaign trades sell 1/3 on each BULK_BUY day;
  stop = rule stop; trailing 7% off highest close since entry; time stop 10 sessions; never hold through the ceiling zone.
- Back-test: walk-forward, signals use only past data, entry at the next session's close, one open position per rule, report n/win/median/avg/worst.
- Risk score (0-100): volume concentration, ignition frequency, pump-fade rate, low-delivery-spike share, 20d volatility, with points shown per component.

## Frontend views
1. **Input panel**: ticker box (with Google/Yahoo hint) or CSV drop zone; date range (default 2y; presets 6M/1Y/2Y/Max + custom); Analyze.
2. **Verdict strip**: stance chip, headline, risk score gauge, last price, state.
3. **Main chart** (ECharts): candles (or line), MA20/50, volume bars underneath coloured by flag, flag markers, **horizontal buy/sell/stop lines** (markLine), shaded buy and sell zones, dataZoom.
4. **Replay**: play/pause/speed/scrubber; the chart reveals day by day and the buy/sell/stop lines move using `timeline`; current state chip updates.
5. Swing map (bar chart of legs), delivery % & bulk-deal panel (if data), risk breakdown.
6. **Plan tables**: entries and exits (clean tables, back-test stats, thin-sample badge), trade log.
7. AI read (narrative) with caveats; always-visible disclaimer.
Light theme: white background, slate text, one accent, green/red only for up/down.

## Done criteria
- `pytest` green (engine, loaders, symbol resolve, API with mocked yfinance/ICA); `tsc --noEmit` and `vite build` pass.
- The engine reproduces, on a synthetic series with planted ignition/flush/base events, the expected flags (tested).
- Nothing is started or served by me; the user tests with `./start.sh`.
