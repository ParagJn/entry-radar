# Entry Radar: Backtest Lab (step 1 of 2)

Step 1 = **Lab on one stock** (this document). Step 2 (later, separate spec) = run the same rules across a basket of tickers.
The lab replays the existing entry rules (E1..E4) on the stock's history with **adjustable exits, trading costs, an equity
curve vs buy-and-hold, and honesty checks** (earlier-vs-later split, random-entry "luck" check, sensitivity grid).
It describes the past. It never predicts. Every screen must say so in plain words (the audience includes a child learning to trade).

## Principles
- **One engine.** The lab reuses `app/analysis` (prepare, flags, levels, rules.detect, backtest). No second copy of rule logic.
- **Parity guard.** With default settings, zero costs, `stop_mode="rule"`, `targets_mode="resistance"`, the lab's raw trade list
  (before capital allocation) must equal `engine.analyze(df)["backtest"]["trades"]` for the same rules: same rule, entry_date, exit_date, exit_reason, ret_pct (to 2 dp). A test enforces this on the KROSS-like synthetic series and on a close-only series.
- **No look-ahead** is inherited; do not weaken it. Entry at the NEXT session's close as today.
- **Stateless.** The request carries the price rows. No database access, nothing saved (works unchanged on Vercel later).
- **Honest by default.** Costs are ON by default in the lab (preset "No costs" reproduces the Entry-rules table). Every result carries `warnings`/`notes` in plain English.
- Python: shared venv `/Users/paragjain/dev-works/myenv/bin/python`. No new packages (numpy/pandas only).

## Backend

### Files (new unless noted)
`backend/app/analysis/lab.py` (engine), `backend/app/analysis/lab_stats.py` (stats, split, luck, sensitivity),
`backend/app/routers/backtest.py` (route), `backend/app/main.py` (include the router only), `backend/app/schemas.py` only if needed.
Existing `analysis/*` may get **minimal refactors** (e.g. extracting a helper) but all 175 existing backend tests must stay green and behaviour of `/api/analyze` must not change.
Tests: `backend/tests/test_lab_*.py`.

### Endpoint
`POST /api/backtest/lab` (JSON). Errors: 422 `{ "detail": "<plain sentence>" }` (use the app-wide handler pattern already in `routers/errors.py`).

Request:
```jsonc
{
  "series": [ { "date": "2026-05-12", "open": null, "high": null, "low": null, "close": 203.75,
                "volume": 759609, "delivery_pct": 44.0, "bulk_cr": null } ],   // 30..5000 rows; same fields as AnalysisResult.series (extra fields ignored)
  "rules": ["E1","E2","E3"],            // subset of E1..E4, at least one; rules lacking required data come back in `unavailable`, not an error
  "exits": {
    "stop_mode": "rule",                // "rule" (each rule's own stop) | "fixed" | "none"
    "fixed_stop_pct": 6.0,              // used when stop_mode="fixed": stop = entry * (1 - pct/100); 0.5..40
    "trail_pct": 7.0,                   // trailing stop off highest close since entry; 0 = off; else 1..40
    "time_stop_days": 10,               // 1..60
    "targets_mode": "resistance",       // "resistance" (first three resistances above entry, gaps filled by the engine's fallback steps) | "fixed"
    "target_steps_pct": [6,12,20]       // used when targets_mode="fixed": 1..3 increasing numbers, each 0.5..200; sell 1/3 at each
  },
  "costs": { "brokerage_pct": 0.10, "slippage_pct": 0.10 },   // per side, percent, each 0..5
  "position_frac": 0.33,                // fraction of current equity used per trade, 0.05..1
  "entry_overrides": { "e3_vol": 2.0 }, // optional; WHITELIST ONLY (below); unknown key => 422 naming the key; out-of-range => 422
  "include_luck_check": true,
  "include_sensitivity": false
}
```
Whitelisted `entry_overrides` (Params field: allowed range): `ign_ret` 0.03..0.30, `ign_vol` 1.5..20, `flush_ret` -0.30..-0.02, `flush_vol` 1..10, `e1_near` 0.002..0.05, `e1_dd` -40..-3 (percent), `e1_stop` 0.005..0.2, `e3_break` 0.005..0.15, `e3_vol` 1..6, `e3_stop` 0.002..0.1, `base_min_days` 2..10, `e3_window` 3..40.
(`exits`/`costs`/`position_frac` map onto existing Params: `trail_pct`=trail/100, `time_stop_days`, etc.; costs/position are lab-only.)

Response (all numbers plain JSON, NaN -> null, dates `YYYY-MM-DD`):
```jsonc
{
  "settings": { /* normalised echo of what was used, same shape as the request minus series */ },
  "is_default": true,                    // true only if exits/overrides equal engine defaults AND costs are 0 (i.e. matches the Entry rules table)
  "window": { "start": "", "end": "", "n_days": 0 },
  "unavailable": [ { "rule": "E4", "needs": ["delivery","deals"] } ],
  "summary":  Stats,                     // over the trades actually taken
  "by_rule":  { "E1": Stats, "E3": Stats },
  "trades": [ { "rule": "E1", "entry_date": "", "entry_px": 0, "exit_date": "", "exit_px": 0,
                "gross_ret_pct": 0, "cost_pct": 0, "ret_pct": 0, "exit_reason": "target|stop|trail|time",
                "days_held": 0, "taken": true, "skipped_reason": null } ],   // includes skipped trades (taken=false, skipped_reason="Not enough free money: other trades were already using it") so nothing is hidden
  "equity": [ { "date": "", "strategy": 100.0, "buy_hold": 100.0, "drawdown_pct": 0.0 } ],   // one row per series date, base 100 at window start
  "split":  null | { "boundary_date": "", "earlier": Stats, "later": Stats, "verdict": "similar|weaker_later|stronger_later|too_few", "message": "" },
  "luck_check": null | { "runs": 300, "rule_mean_ret": 0, "random_median_mean_ret": 0, "percentile": 0, "message": "" },
  "sensitivity": null | { "x_label": "Trailing stop %", "x_values": [4,5.5,7,9,12], "y_label": "Time stop (days)", "y_values": [5,7,10,15,20],
                          "cells": [ { "x": 7, "y": 10, "n": 6, "median_ret": 1.2, "win_rate": 0.5 } ], "stable": false, "message": "" },
  "warnings": [ "" ],                    // plain English problems (thin sample, skipped trades, rules unavailable, costs are a guess...)
  "notes": [ "" ]                        // fixed plain-English caveats that always apply (see below)
}
```
`Stats` = `{ n, wins, win_rate (0..1), median_ret, avg_ret, best, worst, avg_win, avg_loss, expectancy (avg_ret, restated), profit_factor (sum wins / abs(sum losses), null if no losses or no trades), max_drawdown_pct, time_in_market_pct, total_return_pct, thin (n < 8) }`. Return fields are PERCENT (like the existing back-test). `max_drawdown_pct`, `time_in_market_pct` and `total_return_pct` are only meaningful on the whole-portfolio `summary`; for `by_rule`, `split` and trade-only stats they are null.

### Computation rules
1. **Candidates and levels** come from the existing engine pieces using `Params` with the allowed overrides applied. Reuse `prepare`, flags, levels, `rules.detect`.
2. **Trade simulation**: reuse `backtest.simulate_trade` where possible; add parameters/variants for `stop_mode` (rule | fixed | none), `trail_pct=0` (off), `targets_mode="fixed"` and `target_steps_pct`. With defaults the behaviour must be byte-identical (parity test). One open position per rule at a time (as today). Trades unresolved at the end of the data are excluded (as today) and counted in a warning ("N trade(s) were still open at the end of the data and are not counted").
3. **Costs**: `cost_pct = 2 * (brokerage_pct + slippage_pct)` per trade, `ret_pct = gross_ret_pct - cost_pct`. Wins/losses/stats use `ret_pct` (net).
4. **Capital allocation across rules (equity curve)**: process trades in entry-date order. Each trade uses `position_frac` of the equity at its entry. If total open exposure + this fraction would exceed 100%, SKIP it (`taken=false`, reason above). Daily equity = cash + mark-to-market of open positions at each close, applying the entry-side cost on the entry day and the exit-side cost on the exit day (the two sides together must equal that trade's `cost_pct` of its position). `buy_hold` = close / first close * 100. Max drawdown from the strategy curve. `time_in_market_pct` = share of days with any open position.
5. **Split** (earlier vs later): order taken trades by entry date; if fewer than 10 taken trades -> `verdict="too_few"`, `earlier`/`later` null, message "Too few trades to compare the earlier and later halves." Otherwise first 70% = earlier, rest = later; boundary_date = entry date of the first "later" trade. Verdict: `weaker_later` if later median_ret < earlier median_ret - 1.0 pct-point AND later win_rate < earlier win_rate - 0.15; `stronger_later` mirror; else `similar`. Message plain English ("The rule did noticeably worse in the later part, a common sign it was fitted to the past.").
6. **Luck check** (when `include_luck_check` and >= 3 taken trades): with a fixed seed (deterministic), draw 300 sets of random entry days (same number of trades as taken, non-overlapping, same simulation settings; for `stop_mode="rule"` use the median stop distance of the real trades as a fixed % below entry; if stop_mode is `none`, no stop). Compare the real mean net return to the 300 random means: `percentile` = share of random means that the real mean beats (0..100). Message: >=90 "Better than 9 out of 10 random-entry runs: not proof, but it beats plain luck on this stock." 60..90 "Somewhat better than random, not convincing."; <60 "Not clearly better than picking days at random." If < 3 trades -> `luck_check` null and a warning.
7. **Sensitivity** (only when `include_sensitivity`): grid trail% x time-stop days around the chosen values (x: [4, 5.5, 7, 9, 12] when trail is on, else [0]; y: [5, 7, 10, 15, 20]); reuse the SAME candidate list (exit parameters do not change candidates), so it is fast. Each cell = median net ret and win rate over the taken trades under those exits (ignore capital skipping inside cells). `stable` = at least 60% of cells with n >= 3 have median_ret > 0 AND the best cell's median is not more than 3x the median of cell medians (not a lone spike). Message explains in plain English either way ("The result changes a lot when the settings move a little: be suspicious." / "Nearby settings give similar results.").
8. **Fixed `notes`** (always returned, in this order): "A back-test replays the past. It cannot tell you what happens next." / "Costs here are a guess. Small, thinly traded stocks can cost much more to buy and sell than shown." / "Every trade is assumed to fill at the closing price. Real fills can be worse." / "The more settings you try, the more likely you are to find one that only worked by luck."
9. **Warnings** include: thin sample (<8 taken trades overall), skipped trades count, unavailable rules, unresolved trades, `is_default=false and any tuned setting` -> "These settings differ from the defaults. If you chose them because they looked best on this history, the result will look better than it should." and, if the window has < 250 days, "Less than a year of prices; results are very uncertain."
10. **Performance**: whole request (no sensitivity) < 1 s and with sensitivity < 3 s on 600 rows; set a hard cap `series` <= 5000 rows, `rules` unique, and reject NaN/inf/negative prices with a plain 422.

### Backend tests (`test_lab_*.py`)
- Parity: default lab raw trades == engine backtest trades (volume-rich synthetic series with planted events, and a close-only series).
- Each setting changes behaviour in the expected direction on a hand-made price path (stop_mode none vs fixed vs rule; trail 0 vs 7; time stop; fixed targets; costs reduce every ret by exactly `2*(b+s)`).
- Equity: curve starts at 100 on the first date; ends equal to compounding of taken trades (+/- rounding); buy_hold correct; drawdown correct on a hand case; skipped trades when exposure would exceed 100%.
- Split verdicts (too_few, similar, weaker_later) on constructed trade lists.
- Luck check deterministic (same output twice) and a constructed always-winning rule reaches a high percentile, a coin-flip rule does not.
- Sensitivity shape, `stable` true/false on constructed cases.
- Validation: unknown override key, out-of-range values, bad stop_mode, empty rules, too few rows, NaN price -> 422 with plain sentences.
- JSON-serialisable; the endpoint via TestClient on the KROSS-like synthetic series; request without `volume` works and puts E2/E3/E4 in `unavailable`.

## Frontend

### Files
New: `frontend/src/components/LabTab.tsx` (+ small sub-components in `frontend/src/components/lab/`), `frontend/src/lab.ts` (pure helpers: defaults, presets, validation, tries counter, formatting; unit-tested), `frontend/src/lab.test.ts`.
Changed: `App.tsx`/`Tabs.tsx` (add a 5th tab "Backtest Lab" after Journal; keep the Analyze panel mounted), `api.ts`, `types.ts`, `echarts.ts` (register ONLY what is needed, e.g. HeatmapChart, VisualMapComponent, LegendComponent, MarkPointComponent), `glossary.ts` (add ONE new group "Back-testing"; do not edit other groups), `styles.css` (append).
Use the existing `EChart` wrapper (`components/EChart.tsx`), `ErrorBoundary`, `ui.tsx` helpers, light white theme and tokens. Do not reintroduce `echarts-for-react`.

### Behaviour
- The tab needs an analysis result: if none is loaded, show a friendly card "Run an analysis first. The lab replays the rules on that stock's prices." with a button back to Analyze. It sends the loaded result's `series` rows. Show which stock and date range is being tested.
- **Controls panel** (plain-English labels, each with a one-line "what this does" hint; use native inputs/range sliders; keep it tidy in two columns):
  1. Rules to test: E1..E4 checkboxes with names; E4 (and any rule whose data is missing) disabled with the reason.
  2. Exits: stop (Rule's own stop | Fixed % | No stop), fixed stop %, trailing stop % (0 = off), time stop days, targets (Resistance levels | Fixed steps) + steps.
  3. Costs: brokerage % and slippage % per side; preset buttons "No costs" (0/0, matches the Entry rules table), "Typical" (0.10/0.10), "Thinly traded stock" (0.15/0.50).
  4. Money per trade: slider 5..100% of equity.
  5. "More rule settings" (collapsed): the whitelisted entry overrides as numeric inputs with min/max/step and hints; a "Reset to defaults" button for everything.
  6. Checkboxes: "Check against random luck" (default on), "Check how fragile the settings are" (default off; slower).
  Run button (disabled while loading; abort in-flight request on a new run). Client-side validation mirrors the backend ranges with friendly messages; API 422 `{detail}` shown inline.
- **Results** (scroll below the controls; skeleton while loading):
  1. Warning/notes strip (amber, plain English) from `warnings`; `notes` as a collapsed "Read this first" box that is OPEN on the first visit.
  2. Stat cards: Trades, Win rate, Median, Average, Worst, Best, Expectancy, Profit factor, Max drop (drawdown), Time in the market, Total return vs Buy and hold. Each card has a ? tooltip with the glossary definition; "Thin sample" badge. Colours: green/red only for up/down.
  3. **Equity chart** (ECharts line, white background): strategy vs buy-and-hold (base 100), drawdown as a light red area on a second small grid below, trade entry markers (green triangles) and exit markers (by exit reason, using existing colours), dataZoom slider, tooltip with date, both values, drawdown. Caption in plain English: "If you had put the chosen share of your money into each signal. Buy-and-hold is always fully invested, the strategy is often in cash, so compare risk as well as return."
  4. Per-rule table (rule, trades, win rate, median, worst) and the trade list (all trades including skipped ones, which are greyed with their reason; sortable by date only; return coloured; exit reason using `EXIT_REASON_HELP` labels with tooltips; days held).
  5. **"Is this real?" panel** (the honesty section, visually distinct): (a) Earlier vs later split with two mini stat blocks and the verdict message; (b) Random-luck check as a simple horizontal gauge/bar with the percentile and the message; (c) Sensitivity heatmap (ECharts heatmap + visualMap, green = positive median, red = negative, cell label = median %, tooltip with n and win rate) and its message, only when run; (d) **Tries counter**: keep a list in memory of the settings tried this session (do not persist) and show "You have tried N different settings. The more you try, the more likely the best-looking one is luck." with the best-looking vs first-run median side by side once N >= 3.
  6. A "Compare with the Entry rules table" hint when `is_default` is true ("These numbers match the table because the settings are the defaults and costs are zero.").
- Empty/error states; never blank the page; wrap the tab in `ErrorBoundary` (with `detail` text for non-analysis errors).
- Glossary group "Back-testing" with plain-English entries: Back-test, Equity curve, Buy and hold, Drawdown / max drop, Expectancy, Profit factor, Slippage, Brokerage and costs, Overfitting (curve fitting), Earlier vs later (out-of-sample), Random-luck check, Sensitivity, Time in the market, Position size, Survivorship bias. Short, concrete, with one example each.

### Frontend verification (allowed)
`cd frontend && npx tsc --noEmit && npx vitest run && npx vite build` must pass. Add vitest tests for the pure helpers (defaults match the backend ranges in this doc, validation messages, presets, tries counter, request builder omits nothing it should send, result formatting).
**Chart safety (we were bitten before):** tests that only build option objects are NOT enough. Add a temporary jsdom mount test (delete it and any jsdom config afterwards; `jsdom` is already in node_modules, do not add it to package.json) that mounts the equity chart and the heatmap through `EChart`, then reads `chart.getOption().series` back and asserts each expected series exists with data. Also render each option once with ECharts' SSR (`echarts.init(null, null, {renderer:'svg', ssr:true, width, height})` then `renderToSVGString()`) using the app's `echarts` instance, which fails loudly if a chart type or component was not registered in `src/echarts.ts`. Do not start any server or browser; do not run the backend.

## Done criteria
Backend: `cd backend && /Users/paragjain/dev-works/myenv/bin/python -m pytest -q` green (175 existing + new). Frontend: tsc, vitest, vite build green. Neither agent starts a server. The coordinator then integrates (in-process API call with the real KROSS CSV, field-by-field check of request/response shapes) before anything is reported.
