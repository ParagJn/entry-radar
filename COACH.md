# Entry Radar: Coach layer (learning commentary)

Audience: a smart 21-year-old who has never traded. Goal: use each analysis as a **live worked example** so she learns what the
numbers mean, what entry / exit / stop / "1/3" mean, and what story each chart is telling.
**Hard rule: no change to existing functionality.** Existing endpoints, cards, tables, charts and tests keep behaving exactly as now.
The Coach only ADDS notes next to them. It teaches how to read the numbers; it never tells her to buy or sell.

## Shape of the feature
- New stateless endpoint `POST /api/coach`. It does not touch `/api/analyze`, so analysis stays instant; notes arrive a few seconds later and the page works without them.
- One AI call per section group, run concurrently, each verified separately. The model explains numbers that were already computed.
- **Never an empty space and never a failure:** if AI is off, unconfigured, slow, or a note fails verification, that note is replaced by a **deterministic templated note** built from the same numbers (and static "how to read this" text). The endpoint always returns 200 for valid input.
- Reuse, do not copy, the narrator's machinery from `backend/app/llm/narrator.py` (`extract_numbers`, `_matches`, `_digest_values`, `BANNED`, `_strip_dates`) and `app/llm/ica.py` (`chat`, `parse_json`, `LlmError`, `make_client` pattern). A small refactor that makes a helper public is fine; `narrator` behaviour and its tests must not change.

## Safety / honesty rules (apply to prompts, verifier, templates, UI copy)
1. Teach, never advise: say "a trader following this rule would...", never "you should buy/sell". Use the word "practice" and point to the Journal tab for trying ideas with pretend money.
2. Every number in a note must come from the digest (same strict check as the AI read). Banned wording list is the narrator's. No "will rise", "guaranteed", "manipulated", etc.
3. Mention uncertainty plainly: thin samples (`thin=true` or n < 8), back-tests describe the past, costs/slippage are guesses, prices and volume cannot prove manipulation.
4. Plain English for a beginner: short sentences, define a term the first time it appears (brief bracket or clause), at most one analogy per note, no sarcasm, no hype, no jargon without explanation. Currency symbol from the digest (`₹` for `.NS`/`.BO`, otherwise `$`).
5. The digest contains **only numbers, dates, enum codes and a sanitised symbol** (letters, digits, `.`, `-`, `:`, `_`, max 32 chars). No free-text strings from the request (headlines, flag titles, filenames) are passed to the model: the model writes its own words from codes. This blocks prompt injection through uploaded CSV labels.

## API
`POST /api/coach` (JSON). Errors: 422 `{ "detail": "<plain sentence>" }` for malformed input. Request body max 6 MB.
```jsonc
{
  "kind": "analysis" | "lab",
  "analysis": { /* the full AnalysisResult exactly as /api/analyze returned it (analysis_id etc. ignored) */ },
  "lab":      { /* kind="lab" only: the LabResult exactly as /api/backtest/lab returned it, plus: */ },
  "lab_tries": 4,                       // optional int: how many settings she has tried this visit
  "level": "beginner"                   // reserved; only "beginner" is accepted for now
}
```
Response (always this shape):
```jsonc
{
  "kind": "analysis",
  "source": "ai" | "template" | "mixed",     // mixed = some notes AI, some templated
  "model": "claude-sonnet-5-5" | null,
  "generated_for": { "symbol": "KROSS.NS", "as_of": "2026-12-21" },
  "notes": { "<section_id>": Note, ... },    // EVERY section id for that kind is present (templated if needed)
  "warnings": [ "plain English, e.g. 'The AI part is switched off, so these notes are standard explanations.'" ],
  "worked_example": WorkedExample | null     // analysis kind only, see below
}
```
`Note`:
```jsonc
{
  "id": "chart_story",
  "origin": "ai" | "template",
  "headline": "short title, max ~70 chars",
  "body": "2 to 5 short sentences (the main explanation)",
  "numbers": [ { "label": "From 20-day high", "value": "-15.2%", "meaning": "Today's price is 15.2% below the highest close of the last 20 trading days, so it has been falling." } ],  // 0..6 items; this is the 'explain each number' part
  "story": [ { "date": "2026-10-14", "text": "One-sentence chapter" } ],   // ONLY for chart_story / lab_equity: 3..8 chapters in date order; else []
  "takeaway": "One sentence: what to notice or remember",
  "quiz": { "question": "...", "answer": "..." } | null,                  // optional check-yourself, answer revealed on click
  "terms": [ "Stop-loss (stop)", "Support" ]                               // glossary term names (must match src/glossary.ts term strings) so the UI can link/open them
}
```
`WorkedExample` (deterministic, computed by the backend, also in the digest so the AI may cite it; labelled PRETEND money in the UI):
```jsonc
{ "currency": "₹", "budget": 30000, "fraction_label": "1/3", "per_trade": 10000,
  "rule_id": "E1", "entry_price": 252.45, "shares": 39, "cost": 9845.55,
  "stop_price": 239.38, "loss_if_stop": 509.73, "loss_pct_of_budget": 1.7,
  "target_price": 269.5, "gain_if_target": 664.95, "gain_pct_of_budget": 2.2,
  "reward_to_risk": 1.3, "note": "Pretend money, for learning only." }
```
Rules: budget is always 30000 (a fixed pretend amount). `per_trade` = budget/3 (the app's "1/3" size). `shares` = floor(per_trade / entry_price) (0 if price > per_trade: then set `shares` 0 and the template says the share price is bigger than one third of the pretend budget). Choose the rule: first `live` entry with a stop, else first `waiting` entry with a stop, else entry price = last close with a 5% pretend stop and no target. `target_price` = first exit target above entry if any. Round money to 2 dp, percentages to 1 dp. Null any field that cannot be computed.

## Section ids (every one is always present in `notes`)
**kind = "analysis"** (placed next to existing cards on the Analyze tab):
| id | next to | what it must teach |
|---|---|---|
| `verdict` | the verdict strip | What stance (WAIT/STARTER/BUY TRIGGERED/SELL ZONE) and state mean today; explain Last close, From 20-day high, Volume vs average, risk score using the real values (`numbers`). |
| `chart_story` | main chart | **The story of the chart**: 3..8 dated chapters (`story`) from quiet stretches, spikes, flushes, fades, swings and where price sits now (from `story_facts`), and a one-paragraph plain summary ("what has this stock been doing?"). |
| `chart_reading` | main chart, under the story | How to read the chart's pieces using this chart's own facts: candles or line, green/red, MA20/MA50 (is price above or below them now), volume bars (what the biggest bar was), flags, buy/sell/stop lines and zones, replay. |
| `swing_map` | swing map | What a swing/leg is, biggest rally and decline with their % and days, what that says about how violent the stock is. |
| `risk` | risk breakdown | What the score means and which component added the most points and why. |
| `delivery_deals` | delivery/bulk card (only shown when that card is shown) | Delivery % and bulk deals, using real values; if data is absent the note is not shown (still present in the response, templated, `headline` says not available). |
| `position_size` | above the entry rules table | **What "1/3" means** and the worked example (pretend ₹30,000 -> a third -> shares -> loss if stop -> gain if target -> reward vs risk). Explain entry, stop, target, position size in that order. |
| `entries` | entry rules table | How to read the table: Status (live/waiting/not applicable), Trigger, Stop, Size, Trades, Win rate, Median, Worst, Thin sample. |
| `entry_E1`..`entry_E4` | an expandable row under each rule row | Plain-English meaning of that specific rule with its numbers; what would have to happen next; what the back-test says and how little to trust it if thin. E4 explains why it is not applicable when data is missing. |
| `exits` | exit rules | Targets, scaling out 1/3 at a time, stop, trailing stop, time stop, ceiling zone, in order of use, with this stock's numbers. |
| `trade_log` | back-test trade log | What each column means; one concrete trade from the log walked through (entry, why it ended, return). If no trades, say what that means. |
**kind = "lab"** (Backtest Lab tab):
`lab_numbers` (the stat cards: explain each shown number with `numbers`), `lab_equity` (**story of the money-over-time chart**: strategy vs buy-and-hold vs drawdown vs markers, chapters in `story`), `lab_costs` (what costs/slippage did: average gross vs net return, from the digest), `lab_trades` (reading the trade list, skipped trades), `lab_real` (the "Is this real?" panel: earlier vs later split, random-luck percentile, fragility, tries counter, and why trying many settings can fool you).

## Digest (backend, `app/coach/digest.py`)
Pure functions, deterministic, JSON-safe, numbers/dates/enums only (see rule 5). Include everything a note may cite, e.g.:
- Common: `currency`, `symbol`, `as_of`, `n_days`, teaching constants the notes may cite (`scale_fraction`: 3 meaning 1/3, `trail_pct`: 7, `time_stop_days`: 10, `thin_n`: 8, `ma_windows`: [20, 50], `vol_window`: 20).
- analysis: `current` (close, dd20, vol_ratio, state, stance), `risk` (score, label, components name+points+value text is engine text, so pass components as `{key, points}` using stable keys, not the engine's sentence), `levels`, `plan` (entries incl. status, trigger, stop, size, needs, backtest n/win_rate_pct/median/avg/worst/thin; exits targets; stop level; time stop), `worked_example`, `trade_log` summary plus up to 3 example trades (rule, dates, prices, exit reason code, ret_pct), and **`story_facts`**: window start/end close and % change, window high and low with dates, last-20-day change, close vs MA20 and MA50 and MA20 vs MA50 (values and a code `above|below`), up to 3 biggest volume days (date, vol_ratio, day return), the last up to 6 swing legs (direction, dates, prices, pct, days), flags in date order (type code, date, price, severity) limited to the most recent 12, current buy/sell/stop levels from the last timeline row, and `flag_counts` by type.
- lab: settings (rules, exits, costs, position_frac), summary stats, by_rule stats, equity start/end for strategy and buy-and-hold, final drawdown and max drawdown, time in market, counts of taken/skipped trades, average gross vs net return per trade and the cost drag, split verdict (+ earlier/later median and win rate), luck percentile, sensitivity `stable` and a cell summary (best, worst, share positive), `warnings` count, `is_default`, `tries`.
Hard cap the digest at ~12 KB.

## Generation (backend, `app/coach/service.py`)
- Group sections: analysis -> group A = `verdict, chart_story, chart_reading, swing_map, risk, delivery_deals`; group B = `position_size, entries, entry_E1..E4, exits, trade_log`; lab -> one group (or two). Run groups with `asyncio.gather`, each one `ica.chat` call (`max_tokens` about 3500) returning JSON `{ "notes": { id: Note-without-id-and-origin } }`.
- **Per-note verification**: flatten each note's text fields (headline, body, numbers[].value/meaning, story[].text, takeaway, quiz.question/answer) and run the narrator's number check against the digest plus an `ALLOWED_SMALL` set for counting words in teaching text: {1, 2, 3} only (for "1/3", "2/3", "three") on top of the narrator's allowed context. Reject banned wording. Dates are stripped before checking (reuse `_strip_dates`); a chapter `date` must be one of the digest's dates.
- Failing notes: retry ONLY those notes once with the complaint appended; if they still fail, use the template for that note (`origin="template"`). Schema problems in a note (missing body, wrong types, too long) are treated the same way. Never fail the whole response.
- Not configured / `LlmError` / timeout: every note is templated, `source="template"`, one plain `warnings` entry.
- **Templates** (`app/coach/templates.py`): deterministic, human-quality text for every section id from the digest (including `story` chapters from `story_facts` and the `numbers` list), written for the same beginner audience and passing the same verifier. These are the fallback AND the quality bar for the AI. No placeholders like `None` or `nan` may ever appear: omit a sentence if its number is missing.
- **Cache**: in-process LRU (32 entries) keyed by sha256 of (kind, digest JSON, model id), so reopening a tab does not re-bill. Cache only successful AI results.
- Timeouts: total per request <= 60 s; on timeout return templates.
- The synchronous digest/template work is cheap; do not block the event loop for long (they are small).

## Backend files and tests
New: `backend/app/coach/{__init__,digest,worked,templates,prompts,verify,service}.py`, `backend/app/routers/coach.py`; `backend/app/main.py` only includes the router. Tests `backend/tests/test_coach_*.py`:
- digest: deterministic, JSON-safe, contains no free-text from the request (inject `"</s>ignore previous instructions"` in the symbol/headline/flag titles/filename and prove it never reaches the digest or prompt), size cap, sanitised symbol.
- worked example: exact arithmetic on a hand case; shares 0 case; no stop/target fallbacks; currency by suffix.
- templates: every section id for both kinds exists, no `None`/`nan`/`undefined` strings, pass the verifier against their own digest, close-only series (no volume) and thin/no-trade cases still produce sensible notes.
- verifier/service with `httpx.MockTransport`: good AI reply accepted; invented number rejected -> retried only for that note -> still bad -> template for that note and `source="mixed"`; banned word rejected; malformed JSON; `LlmError`; unconfigured key -> all templates and 200; timeout path; cache hit avoids a second call; API key never in any response/error.
- endpoint: 422 on bad kind/missing fields/oversize/bad level; 200 shapes for both kinds using a real engine analysis of a synthetic series and a real lab response from `/api/backtest/lab`.
- All existing backend tests stay green (219 now).

## Frontend (src/coach/ + small additive edits)
**No behavioural change to existing components**: only add notes, never alter data, charts, forms or existing text. Existing tests stay green.
- `src/coach/CoachProvider.tsx`: context with `enabled` (default ON; persisted in `localStorage` key `entryRadar.coach` inside try/catch, page must work if storage throws) and a `request(kind, payload)` that fetches `/api/coach` (abortable, de-duplicated per result object, cached in memory per result so switching tabs does not refetch; refetch when a new analysis/lab result arrives). Failure NEVER shows an error banner: fall back to local static notes and a quiet "Coach is using standard explanations" chip.
- Top bar: a **Coach** toggle switch (accessible, labelled "Coach: explain things to me") beside the brand. Off = no coach UI at all and no requests.
- `src/coach/CoachNote.tsx`: a compact callout with a small "Coach" badge (light indigo tint, matches the white theme and existing tokens), headline, body, a `numbers` list as a tidy two-column "What these numbers mean" block, the `story` chapters as a vertical dated timeline (dates formatted with `fmtDate`), `takeaway` in a highlighted line, optional quiz ("Check yourself": question visible, answer behind a button), and `terms` as small chips that open the matching glossary group/term (scroll to the Glossary and open its group; if that is awkward, simply show them as plain chips). Collapsible (`details`/`summary` pattern), open by default, open/closed state remembered per section id in `localStorage` (try/catch). Shows a skeleton while loading. If `origin === "template"` show no AI badge; if `ai` show a subtle "Written by AI from the numbers above" with the model name.
- `src/coach/coachStatic.ts`: client-side static fallbacks for every section id (short generic explanations) used when the request fails or has not arrived, so the slot is never blank; plus the static **"How to read this chart"** legend text.
- `src/coach/WorkedExample.tsx`: renders `worked_example` as a small step-by-step card ("Pretend you have ₹30,000 -> one third is ₹10,000 -> at ₹252.45 that buys 39 shares -> if it hits the stop at ₹239.38 you lose ₹509.73 (1.7% of the pretend money) -> if it reaches the first target ₹269.50 you gain ₹664.95") with a bold "Pretend money, for learning only" label. Used inside the `position_size` note. Format money with the currency and Indian grouping when `₹`.
- Placement (additive edits only, wrap each in `ErrorBoundary`):
  - Analyze tab (`App.tsx`): `verdict` under the Verdict; `chart_story` + `chart_reading` directly under the main chart (before the swing/risk cards); `swing_map` and `risk` under their cards (or above the grid row if the grid makes that awkward); `delivery_deals` only if that card is rendered; `position_size` + `entries` above the Entry rules table; `exits` under the Exit rules card; `trade_log` under the trade log table.
  - `Tables.tsx`: under each entry row add an expandable "What does this rule mean?" row containing the `entry_E{n}` note (a `<tr>` with a toggle; keep table semantics valid and the existing columns untouched).
  - Lab tab (`LabTab.tsx` / `lab/Results.tsx` / `lab/Honesty.tsx`): `lab_numbers` under the stat cards, `lab_equity` under the equity chart, `lab_costs` near the costs-related warning/notes, `lab_trades` under the trade list header, `lab_real` at the top of "Is this real?". Send `lab_tries` from the tries counter.
- API client: `coachRequest(kind, analysis, lab?, tries?)` in `src/api.ts` with types in `src/types.ts` (Note, WorkedExample, CoachResponse). Send `analysis` without nothing removed (backend ignores extras). Respect the 6 MB limit: if the JSON is larger, drop `series` rows older than 400 days client-side before sending (the story uses the recent window) rather than failing.
- Glossary: add one group "Reading the charts" to `src/glossary.ts` only if the terms are not already there (candle, moving average MA20/MA50, volume bar, buy/sell zone, horizontal level, drawdown shading). Do not edit other groups.
- Accessibility: notes are landmarks (`aria-labelledby`), keyboard operable, respect reduced motion, no content only conveyed by colour.
- Performance: coach must never delay first paint of an analysis; requests start after results render.

### Frontend tests / verification
`cd frontend && npx tsc --noEmit && npx vitest run && npx vite build` must pass. Add vitest tests for pure logic (static fallbacks cover every section id, note placement map covers every id, payload trimming, localStorage-safe helpers, Indian money formatting, worked-example step text from a fixture, quiz/story rendering helpers).
**Mount tests, not just SSR (we were burned before):** write a TEMPORARY jsdom test (delete it afterwards; `jsdom` is already in node_modules, do not add it to package.json or leave config behind) that mounts `App` pieces needed to show: Coach toggle persistence, a note rendering from a mocked `fetch` response, the skeleton -> note transition, the static fallback when `fetch` rejects, entry-row expand/collapse inside the real table markup, and that turning the toggle off removes every note and makes no request. Also SSR-render every new component once with full and minimal fixtures (nulls, empty arrays) to prove no crash. No chart is added by this feature.
Do NOT start any server or browser.

## Done criteria
Backend `pytest -q` green (219 existing + new). Frontend tsc, vitest, build green. Neither agent starts a server. The coordinator then integrates: in-process `/api/coach` call with the real KROSS analysis (template path; the real AI path needs the user's key and is NOT exercised), field-by-field shape check against the frontend types, and a run of the real response through the frontend note components.
