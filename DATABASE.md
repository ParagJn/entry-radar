# Entry Radar: persistence design

Local now (SQLite file), Vercel later (Postgres). **Same code, same schema, same migrations**; only `DATABASE_URL` changes.
Scope: analysis **history**, **watchlist**, **practice journal** (paper trades). No price cache yet.

## Stack
- SQLAlchemy 2.0 **Core** (sync; FastAPI runs plain `def` endpoints in its threadpool) + **Alembic** migrations. Both are already in the shared venv; psycopg 3 is there for Postgres.
- No ORM sessions, no raw SQL strings, nothing dialect-specific in app code. Repository functions take a `Connection`.

## Config (`.env`)
| Var | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | blank = `sqlite:///<project>/data/entry_radar.db` | Any SQLAlchemy URL. `postgres://` and `postgresql://` are rewritten to `postgresql+psycopg://`. |
| `DB_AUTO_MIGRATE` | `true` | Run `alembic upgrade head` at app start. Set `false` on Vercel and run `python -m app.db upgrade` as a deploy step (never migrate on a serverless cold start). |
| `HISTORY_LIMIT` | `50` | Max saved analyses per owner (oldest pruned, except ones an open practice trade points at). |
| `SCREEN_HISTORY_LIMIT` | `50` | Max saved screens per owner on the Screener tab (oldest pruned). |
`data/` is gitignored. `.env.example` documents all three.

## Portability rules (tests enforce them)
1. **IDs are app-generated UUID strings** (`String(36)`), never autoincrement. Works unchanged on Vercel/Neon, safe to create in parallel serverless instances, no `lastrowid` anywhere.
2. **No native ENUMs.** Use `String` + `CheckConstraint(... IN (...))`. (Postgres enums make migrations painful.)
3. **JSON columns**: `sa.JSON().with_variant(JSONB(), "postgresql")` so it is TEXT-JSON on SQLite and JSONB on Postgres.
4. **Timestamps**: `DateTime(timezone=True)`, always written as UTC by the app (`datetime.now(timezone.utc)`), never `server_default=now()`. Trading dates are `Date`.
5. **Prices/quantities are `Float`** (SQLite has no Decimal; avoids the SQLAlchemy Decimal warning). Round at the edges.
6. **Booleans** are `Boolean`; never 0/1 literals in SQL.
7. **Foreign keys** are real, with explicit `ondelete`. SQLite needs `PRAGMA foreign_keys=ON`; the engine factory sets it on every connect.
8. **Constraint/index naming convention** is set on `MetaData` so Alembic batch mode (SQLite `ALTER`) and Postgres agree on names.
9. **Pooling**: SQLite default; Postgres uses `NullPool` (serverless-safe; use Neon's pooled URL).
10. **Every table has `owner_id`** (`String(64)`, app default `"local"`). Today a single dependency `current_owner()` returns `"local"`; when login arrives, only that function changes. All queries filter on `owner_id`.
11. Large blobs live in their own table so list queries stay cheap.

## Schema
`analyses` (one row per saved run, light columns only)
| column | type | notes |
|---|---|---|
| id | String(36) PK | uuid4 |
| owner_id | String(64) NOT NULL | |
| symbol | String(32) NOT NULL | Yahoo symbol, or the CSV label |
| source | String(8) NOT NULL | check in (`yahoo`,`csv`) |
| range_start, range_end | Date NOT NULL | the data window actually analysed; `range_end` is "as of" |
| n_days | Integer NOT NULL | |
| last_close | Float NOT NULL | |
| stance | String(16) NOT NULL | WAIT/STARTER/BUY_TRIGGERED/SELL_ZONE |
| state | String(16) NOT NULL | |
| risk_score | Integer NOT NULL, risk_label String(16) NOT NULL | |
| has_delivery, has_deals, narrated | Boolean NOT NULL | |
| created_at | DateTime(tz) NOT NULL | |
Indexes: `(owner_id, created_at)`, `(owner_id, symbol, created_at)`.

`analysis_payloads` (the full result, 1:1)
| analysis_id | String(36) PK, FK -> analyses.id **ON DELETE CASCADE** |
| schema_version | Integer NOT NULL (starts at 1; bump when the result shape changes so old rows can be handled) |
| result | JSON/JSONB NOT NULL (the full `AnalysisResult`) |

`screen_runs` (one row per saved Screener run, light columns for the list; migration 0003)
| column | type | notes |
|---|---|---|
| id | String(36) PK | uuid4 |
| owner_id | String(64) NOT NULL | |
| prompt | Text NULL | what was typed (max 500 chars); NULL for a screen built by hand |
| title | String(80) NOT NULL | the AI's short title, or "Your screen" |
| source | String(8) NOT NULL | check in (`ai`,`manual`) |
| universe_label | String(80) NOT NULL | for example "NIFTY 500" |
| matched, screened, requested, n_symbols | Integer NOT NULL | n_symbols = how many TradingView symbols were saved |
| prices_used | Boolean NOT NULL | false for sector / market-cap only screens |
| as_of | Date NULL | latest price date, when prices were used |
| created_at | DateTime(tz) NOT NULL | |
Index: `(owner_id, created_at)`.

`screen_run_payloads` (the full response, 1:1)
| run_id | String(36) PK, FK -> screen_runs.id **ON DELETE CASCADE** |
| schema_version | Integer NOT NULL |
| response | JSON/JSONB NOT NULL | exactly what the page was shown: rules, chips, summary, table rows, notes, source line |
| tv_symbols | JSON/JSONB NOT NULL | every matched `NSE:SYMBOL` (not just the rows shown), so the TradingView file can be re-made without fetching anything |

`watchlist_items`
| id | String(36) PK |
| owner_id, symbol | symbol = Yahoo symbol (resolved by `data.symbols.resolve`) |
| note | Text NULL |
| created_at | DateTime(tz) |
Unique `(owner_id, symbol)`.

`paper_trades` (the practice journal: pretend trades, no real money)
| column | type | notes |
|---|---|---|
| id | String(36) PK | |
| owner_id, symbol | | |
| analysis_id | String(36) NULL FK -> analyses.id **ON DELETE SET NULL** | which run suggested it |
| rule_id | String(16) NULL | `E1`..`E4`, or `manual` |
| setup | JSON/JSONB NULL | snapshot at entry: rule text, levels, stance (so history still makes sense after the analysis is pruned) |
| entry_date | Date NOT NULL, entry_price Float NOT NULL | |
| stop_price, target_price, quantity | Float NULL | |
| status | String(8) NOT NULL | check in (`open`,`closed`) |
| exit_date | Date NULL, exit_price Float NULL | |
| exit_reason | String(16) NULL | check in (`target`,`stop`,`trail`,`time`,`manual`) |
| notes | Text NULL | |
| created_at, updated_at | DateTime(tz) NOT NULL | |
Constraints: `status='open' OR (exit_date IS NOT NULL AND exit_price IS NOT NULL AND exit_reason IS NOT NULL)`; `entry_price > 0`; `exit_price IS NULL OR exit_price > 0`.
Indexes: `(owner_id, status)`, `(owner_id, symbol)`.

Migrations: `backend/alembic/` with baseline `0001_initial`. `env.py` takes the URL from `app.config`, uses `render_as_batch=True` for SQLite, and `target_metadata` from `app.db.schema`.

## Code layout (backend)
```
backend/app/db/__init__.py     exports: get_engine, init_db, upgrade, session helper
backend/app/db/engine.py       URL normalisation, engine factory, sqlite FK pragma, NullPool for PG
backend/app/db/schema.py       MetaData(naming_convention), the 4 tables
backend/app/db/repo.py         all queries (Core). functions take (conn, owner_id, ...)
backend/app/db/__main__.py     `python -m app.db upgrade|current|check`
backend/app/deps.py            current_owner() -> "local"; get_conn() dependency (one transaction per request)
backend/app/routers/history.py, watchlist.py, trades.py
backend/alembic.ini, backend/alembic/env.py, backend/alembic/versions/0001_initial.py
```

## API (all JSON; errors are `{ "detail": str }`)
**Analyze (existing, extended)**: `POST /api/analyze` gains form field `save` (bool, default `true`). Response gains `analysis_id: string | null`. A database failure must NEVER fail the analysis: return the result with `analysis_id: null` and a warning in `meta.warnings`.

**History**
- `GET /api/analyses?symbol=&limit=30` (limit 1..100) -> `{ "items": [AnalysisSummary] }`, newest first.
- `GET /api/analyses/{id}` -> the stored `AnalysisResult` plus `analysis_id`. 404 if missing or another owner's.
- `GET /api/screener/history?limit=30`, `GET /api/screener/history/{id}`, `GET /api/screener/history/{id}/tradingview`, `DELETE /api/screener/history/{id}` -> saved Screener runs (see `screen_runs`). Opening or re-downloading a saved run fetches nothing.
- `DELETE /api/analyses/{id}` -> 204. (Trades that referenced it keep their `setup` snapshot; `analysis_id` becomes null.)
`AnalysisSummary` = the light columns of `analyses` (id, symbol, source, range_start, range_end, n_days, last_close, stance, state, risk_score, risk_label, has_delivery, has_deals, narrated, created_at).

**Watchlist**
- `GET /api/watchlist` -> `[ { id, symbol, note, created_at, latest: { analysis_id, as_of, last_close, stance, state, risk_score, risk_label, analyzed_at } | null } ]` (latest = newest saved analysis for that symbol).
- `POST /api/watchlist` `{ symbol, note? }` -> the item. Symbol is resolved with `symbols.resolve`; adding an existing one is idempotent (returns it, 200).
- `PATCH /api/watchlist/{id}` `{ note }` -> item. `DELETE /api/watchlist/{id}` -> 204.

**Practice journal**
- `POST /api/trades` `{ symbol, entry_date, entry_price, stop_price?, target_price?, quantity?, rule_id?, analysis_id?, setup?, notes? }` -> `Trade`. Validation (422 with a plain message): prices > 0; `stop_price < entry_price`; `target_price > entry_price`; `entry_date` not in the future. If `analysis_id` is given and belongs to the owner, keep it; otherwise store null.
- `GET /api/trades?status=open|closed` (omit for all, open first then newest closed) -> `[Trade]`.
- `POST /api/trades/{id}/close` `{ exit_date, exit_price, exit_reason, notes? }` -> `Trade`. 409 if already closed; 422 if `exit_date < entry_date`.
- `PATCH /api/trades/{id}` `{ stop_price?, target_price?, notes? }` (open trades only). `DELETE /api/trades/{id}` -> 204.
- `GET /api/trades/summary` -> `{ open_n, closed_n, wins, win_rate, median_ret, avg_ret, worst }` (percent units like the back-test; null when no closed trades).
`Trade` = stored columns + computed: `ret_pct` (closed: from exit price; open: from `last_close` if known else null), `pnl` (`(price - entry) * quantity` when quantity set), `last_close` and `last_close_as_of` (from the newest saved analysis of that symbol, best-effort, may be null), `held_days`.

## Frontend additions
- Top nav tabs: **Analyze** (current page) | **Watchlist** | **History** | **Journal**. Keep the light white theme and existing design tokens.
- Verdict: "Add to watchlist" button (Yahoo source only; shows "On watchlist" when present). After each analysis the saved id is kept in state; a small "Saved to history" note.
- Entry rules table: a "Practice this" button per row (not for `not_applicable`). Opens an inline form prefilled from the row (entry price = last close, stop = row stop, target = first resistance target if any, rule id, setup snapshot) and posts to `/api/trades`.
- History tab: list of AnalysisSummary (symbol, as-of, stance chip, risk, close), click opens the stored analysis in the Analyze view (`GET /api/analyses/{id}`), delete button.
- Watchlist tab: items with note editing, latest snapshot (stance, close, risk, analysed-at), "Analyze now" (runs a normal analysis for that symbol with the default range), remove.
- Journal tab: summary card (win rate, median, worst, counts, "practice only" label), Open trades (with live-ish return from the last saved close, stop/target, "Close trade" form), Closed trades table (exit reason uses the existing `EXIT_REASON_HELP` key). Always label it **practice, no real money**.
- Add a "Practice journal" group to the glossary (paper trade, entry, exit, return, open vs closed). Do not touch the other glossary groups.
- API errors and the database being unavailable show inline, never blank the page. Wrap each tab in `ErrorBoundary`.

## Tests (backend)
- Repository + routers against a temp SQLite file (fresh `alembic upgrade head` per test module).
- **Portability tests**: (a) every table's `CREATE TABLE` compiles for the `postgresql` dialect; (b) no `Integer` primary keys / autoincrement; no native `Enum`; (c) `alembic` autogenerate diff against the migrated database is empty (migrations match `schema.py`); (d) if `TEST_DATABASE_URL` is set, run the repo tests against it too (skipped otherwise).
- Owner isolation: owner A cannot read/delete owner B's rows.
- Pruning keeps analyses referenced by open trades; cascade deletes payloads; deleting an analysis nulls `paper_trades.analysis_id`.
- `/api/analyze` still succeeds when the database is broken (monkeypatch repo to raise) and reports `analysis_id: null` plus a warning.

## Done criteria
`pytest` green; `tsc --noEmit`, `vite build` and vitest green; nothing started or served by the agents. The user tests with `./start.sh` (it must create `data/` and migrate on first start).
