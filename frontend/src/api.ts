import { normalizeLabResult } from './lab'
import { buildCoachBody, normalizeCoachResponse } from './coach/logic'
import type {
  HoldingsResponse, LiveBet, LiveSummary, LiveTxn, NewLiveTxnBody, PatchLiveTxnBody, PriceRefreshResult, RealizedResponse, SettingsPutBody,
  SettingsResponse, TaxResponse,
} from './live/types'
import type {
  AnalysisResult, AnalysisSummary, AnalyzeForm, CloseTradeBody, CoachKind, CoachResponse, HealthInfo, LabRequest, LabResult, NewTradeBody,
  PatchTradeBody, PracticeTrade, ResolveInfo, TradeStatus, TradeSummary, WatchlistItem, WatchlistRefreshResult, HourlyResult, PatternsResponse, ScreenerInfo, ScreenerInterpretation, ScreenerResult, ScreenerSpec, SavedScreen, SavedScreenFull, ScanResult, Ledger,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

/** FastAPI returns {detail: string} for our errors and {detail: [{msg, loc}]} for validation errors. */
export function detailToMessage(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (d && typeof d === 'object' && 'msg' in d ? String((d as { msg: unknown }).msg) : null))
      .filter((x): x is string => !!x)
    return parts.length ? parts.join('; ') : null
  }
  return null
}

async function handle<T>(res: Response): Promise<T> {
  if (res.ok) return (await res.json()) as T
  let message = `Request failed (${res.status})`
  try {
    const body = await res.json()
    const d = detailToMessage((body as { detail?: unknown }).detail)
    if (d) message = d
  } catch {
    if (res.status === 502 || res.status === 503 || res.status === 504)
      message = 'The backend is not reachable. Start it with ./start.sh and try again.'
  }
  throw new ApiError(message, res.status)
}

async function handleEmpty(res: Response): Promise<void> {
  if (res.ok) return
  await handle<never>(res)
}

function jsonInit(method: string, body: unknown, signal?: AbortSignal): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal }
}

async function request(input: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (e) {
    if ((e as { name?: string }).name === 'AbortError') throw e
    throw new ApiError('Could not reach the backend. Start it with ./start.sh and try again.', 0)
  }
}

export async function analyze(form: AnalyzeForm, signal?: AbortSignal): Promise<AnalysisResult> {
  const body = new FormData()
  if (form.file) body.append('file', form.file)
  else if (form.symbol) body.append('symbol', form.symbol.trim())
  if (form.start) body.append('start', form.start)
  if (form.end) body.append('end', form.end)
  body.append('narrate', form.narrate ? 'true' : 'false')
  body.append('save', form.save === false ? 'false' : 'true')
  return handle<AnalysisResult>(await request('/api/analyze', { method: 'POST', body, signal }))
}

export async function health(): Promise<HealthInfo> {
  return handle<HealthInfo>(await request('/api/health'))
}

export async function resolve(q: string): Promise<ResolveInfo> {
  return handle<ResolveInfo>(await request(`/api/resolve?q=${encodeURIComponent(q)}`))
}

// ---------- history ----------
export async function listAnalyses(opts: { symbol?: string; limit?: number } = {}, signal?: AbortSignal): Promise<AnalysisSummary[]> {
  const q = new URLSearchParams()
  if (opts.symbol) q.set('symbol', opts.symbol)
  q.set('limit', String(opts.limit ?? 30))
  const r = await handle<{ items: AnalysisSummary[] }>(await request(`/api/analyses?${q}`, { signal }))
  return r.items ?? []
}
export async function getAnalysis(id: string, signal?: AbortSignal): Promise<AnalysisResult> {
  const r = await handle<AnalysisResult>(await request(`/api/analyses/${encodeURIComponent(id)}`, { signal }))
  return { ...r, analysis_id: r.analysis_id ?? id }
}
export async function deleteAnalysis(id: string): Promise<void> {
  await handleEmpty(await request(`/api/analyses/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}

// ---------- watchlist ----------
export async function listWatchlist(signal?: AbortSignal): Promise<WatchlistItem[]> {
  return handle<WatchlistItem[]>(await request('/api/watchlist', { signal }))
}
export async function addWatchlist(symbol: string, note?: string): Promise<WatchlistItem> {
  return handle<WatchlistItem>(await request('/api/watchlist', jsonInit('POST', { symbol: symbol.trim(), note: note || null })))
}
export async function updateWatchlistNote(id: string, note: string | null): Promise<WatchlistItem> {
  return handle<WatchlistItem>(await request(`/api/watchlist/${encodeURIComponent(id)}`, jsonInit('PATCH', { note })))
}
export async function watchlistIntraday(signal?: AbortSignal): Promise<{ results: HourlyResult[] }> {
  return handle(await request('/api/watchlist/intraday', { signal }))
}
export async function refreshWatchlist(): Promise<{ results: WatchlistRefreshResult[]; items: WatchlistItem[] }> {
  return handle(await request('/api/watchlist/refresh', { method: 'POST' }))
}
export async function removeWatchlist(id: string): Promise<void> {
  await handleEmpty(await request(`/api/watchlist/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}

// ---------- practice journal ----------
export async function createTrade(body: NewTradeBody): Promise<PracticeTrade> {
  return handle<PracticeTrade>(await request('/api/trades', jsonInit('POST', body)))
}
export async function listTrades(status?: TradeStatus, signal?: AbortSignal): Promise<PracticeTrade[]> {
  const q = status ? `?status=${status}` : ''
  return handle<PracticeTrade[]>(await request(`/api/trades${q}`, { signal }))
}
export async function closeTrade(id: string, body: CloseTradeBody): Promise<PracticeTrade> {
  return handle<PracticeTrade>(await request(`/api/trades/${encodeURIComponent(id)}/close`, jsonInit('POST', body)))
}
export async function patchTrade(id: string, body: PatchTradeBody): Promise<PracticeTrade> {
  return handle<PracticeTrade>(await request(`/api/trades/${encodeURIComponent(id)}`, jsonInit('PATCH', body)))
}
export async function deleteTrade(id: string): Promise<void> {
  await handleEmpty(await request(`/api/trades/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}
export async function tradeSummary(signal?: AbortSignal): Promise<TradeSummary> {
  return handle<TradeSummary>(await request('/api/trades/summary', { signal }))
}

// ---------- backtest lab ----------
/** Stateless: the request carries the price rows and nothing is saved. The body is normalised so an odd response cannot blank the page. */
export async function labBacktest(body: LabRequest, signal?: AbortSignal): Promise<LabResult> {
  return normalizeLabResult(await handle<unknown>(await request('/api/backtest/lab', jsonInit('POST', body, signal))))
}

// ---------- coach (learning commentary) ----------
export const COACH_TIMEOUT_MS = 90_000

/**
 * Stateless: asks the backend for the learning notes about a result that is already on screen.
 * Callers treat any failure as "use the standard explanations", so this never needs a user-facing message.
 * A caller abort throws AbortError; hitting the timeout throws a plain error.
 */
export async function coachRequest(
  kind: CoachKind, analysis: AnalysisResult, lab?: LabResult | null, tries?: number | null, signal?: AbortSignal,
): Promise<CoachResponse> {
  const inner = new AbortController()
  const onAbort = () => inner.abort()
  if (signal?.aborted) inner.abort()
  else signal?.addEventListener('abort', onAbort, { once: true })
  let timedOut = false
  const timer = setTimeout(() => { timedOut = true; inner.abort() }, COACH_TIMEOUT_MS)
  try {
    const res = await request('/api/coach', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: buildCoachBody({ kind, analysis, lab, tries }), signal: inner.signal,
    })
    return normalizeCoachResponse(await handle<unknown>(res))
  } catch (e) {
    if (timedOut && !signal?.aborted) throw new ApiError('The coach took too long to answer.', 0)
    throw e
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', onAbort)
  }
}

// ---------- live mode (real-money records; only the app's own /api/live endpoints) ----------
export async function liveSummary(fy: number | undefined, signal?: AbortSignal): Promise<LiveSummary> {
  return handle<LiveSummary>(await request(`/api/live/summary${fy != null ? `?fy=${fy}` : ''}`, { signal }))
}
export async function liveHoldings(signal?: AbortSignal): Promise<HoldingsResponse> {
  return handle<HoldingsResponse>(await request('/api/live/holdings', { signal }))
}
export async function liveBets(status?: 'open' | 'closed', signal?: AbortSignal): Promise<LiveBet[]> {
  return handle<LiveBet[]>(await request(`/api/live/bets${status ? `?status=${status}` : ''}`, { signal }))
}
export async function liveRealized(fy: number | undefined, signal?: AbortSignal): Promise<RealizedResponse> {
  return handle<RealizedResponse>(await request(`/api/live/realized${fy != null ? `?fy=${fy}` : ''}`, { signal }))
}
export async function liveTax(fy: number | undefined, signal?: AbortSignal): Promise<TaxResponse> {
  return handle<TaxResponse>(await request(`/api/live/tax${fy != null ? `?fy=${fy}` : ''}`, { signal }))
}
export async function liveTxns(signal?: AbortSignal): Promise<LiveTxn[]> {
  return handle<LiveTxn[]>(await request('/api/live/txns', { signal }))
}
export async function createLiveTxn(body: NewLiveTxnBody): Promise<LiveTxn> {
  return handle<LiveTxn>(await request('/api/live/txns', jsonInit('POST', body)))
}
export async function patchLiveTxn(id: string, body: PatchLiveTxnBody): Promise<LiveTxn> {
  return handle<LiveTxn>(await request(`/api/live/txns/${encodeURIComponent(id)}`, jsonInit('PATCH', body)))
}
export async function deleteLiveTxn(id: string): Promise<void> {
  await handleEmpty(await request(`/api/live/txns/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}
export async function refreshLivePrices(): Promise<{ results: PriceRefreshResult[] }> {
  return handle<{ results: PriceRefreshResult[] }>(await request('/api/live/prices/refresh', { method: 'POST' }))
}
export async function setLivePrice(symbol: string, price: number): Promise<unknown> {
  return handle<unknown>(await request(`/api/live/prices/${encodeURIComponent(symbol)}`, jsonInit('PUT', { price })))
}
export async function putTaxSettings(body: SettingsPutBody): Promise<SettingsResponse> {
  return handle<SettingsResponse>(await request('/api/live/tax-settings', jsonInit('PUT', body)))
}
export async function putCarryForward(fy: number, body: { stcl: number; ltcl: number }): Promise<unknown> {
  return handle<unknown>(await request(`/api/live/carry-forward/${fy}`, jsonInit('PUT', body)))
}
/** The CSV lives behind a normal link so the browser downloads it with the server's file name. */
export const liveCsvUrl = (fy: number): string => `/api/live/export.csv?fy=${fy}`

// ---------- chart patterns ----------
export const PATTERNS_TIMEOUT_MS = 60_000

/** Stateless: sends the closing prices already on screen. Callers fall back to a plain message on any failure. */
export async function chartPatterns(analysis: AnalysisResult, narrate: boolean, signal?: AbortSignal): Promise<PatternsResponse> {
  const series = analysis.series.map((b) => ({ date: b.date, close: b.close }))
  const inner = new AbortController()
  const onAbort = () => inner.abort()
  if (signal?.aborted) inner.abort()
  else signal?.addEventListener('abort', onAbort, { once: true })
  let timedOut = false
  const timer = setTimeout(() => { timedOut = true; inner.abort() }, PATTERNS_TIMEOUT_MS)
  try {
    return await handle<PatternsResponse>(await request('/api/patterns', jsonInit('POST', { symbol: analysis.meta.symbol, series, narrate }, inner.signal)))
  } catch (e) {
    if (timedOut && !signal?.aborted) throw new ApiError('The pattern view took too long to answer.', 0)
    throw e
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', onAbort)
  }
}

// ---------- screener ----------
export const SCREENER_TIMEOUT_MS = 170_000

export async function screenerInfo(signal?: AbortSignal): Promise<ScreenerInfo> {
  return handle<ScreenerInfo>(await request('/api/screener/metrics', { signal }))
}
/** Sentence -> rules, nothing fetched yet. */
export async function screenerInterpret(question: string, signal?: AbortSignal): Promise<ScreenerInterpretation> {
  return handle<ScreenerInterpretation>(await request('/api/screener/interpret', jsonInit('POST', { question }, signal)))
}
/** Run rules (as read, or edited) over Yahoo prices. */
export async function screenerRun(spec: ScreenerSpec, signal?: AbortSignal, prompt?: string | null, meta?: { title?: string; source?: 'ai' | 'manual' }): Promise<ScreenerResult> {
  return handle<ScreenerResult>(await request('/api/screener/run', jsonInit('POST', { spec, prompt: prompt || null, title: meta?.title || null, source: meta?.source ?? 'manual' }, signal)))
}

/** The TradingView import file for a screen: the server re-runs the rules and returns only the symbols that matched. */
export async function screenerTradingView(spec: ScreenerSpec, name: string, signal?: AbortSignal): Promise<{ text: string; count: number; fileName: string }> {
  const res = await request('/api/screener/tradingview', jsonInit('POST', { spec, name }, signal))
  if (!res.ok) await handle<never>(res)
  const cd = res.headers.get('Content-Disposition') ?? ''
  const m = /filename="([a-z0-9-]+\.txt)"/.exec(cd)
  return { text: await res.text(), count: Number(res.headers.get('X-Symbol-Count') ?? 0), fileName: m ? m[1] : 'watchlist.txt' }
}

// ---------- saved screens ----------
export async function listScreens(limit = 30, signal?: AbortSignal): Promise<SavedScreen[]> {
  return (await handle<{ items: SavedScreen[] }>(await request(`/api/screener/history?limit=${limit}`, { signal }))).items
}
export async function getScreen(id: string): Promise<SavedScreenFull> {
  return handle<SavedScreenFull>(await request(`/api/screener/history/${encodeURIComponent(id)}`))
}
export async function deleteScreen(id: string): Promise<void> {
  await handleEmpty(await request(`/api/screener/history/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}
/** The TradingView file for a saved screen, from the symbols saved with it. Nothing is fetched. */
export async function savedScreenTradingView(id: string): Promise<{ text: string; count: number; fileName: string }> {
  const res = await request(`/api/screener/history/${encodeURIComponent(id)}/tradingview`)
  if (!res.ok) await handle<never>(res)
  const cd = res.headers.get('Content-Disposition') ?? ''
  const m = /filename="([a-z0-9-]+\.txt)"/.exec(cd)
  return { text: await res.text(), count: Number(res.headers.get('X-Symbol-Count') ?? 0), fileName: m ? m[1] : 'watchlist.txt' }
}

// ---------- signals ----------
export const SCAN_TIMEOUT_MS = 170_000

export async function scanSignals(scope: 'watchlist' | 'nifty100' | 'both' | 'midsmall', amount: number, signal?: AbortSignal): Promise<ScanResult> {
  return handle<ScanResult>(await request('/api/signals/scan', jsonInit('POST', { scope, amount, record: true }, signal)))
}
export async function signalLedger(status: 'all' | 'active' | 'pending' | 'open' | 'closed', amount: number, signal?: AbortSignal): Promise<Ledger> {
  return handle<Ledger>(await request(`/api/signals?status=${status}&amount=${encodeURIComponent(amount)}`, { signal }))
}
export async function refreshSignals(): Promise<{ checked: number; closed: number; failed: number }> {
  return handle(await request('/api/signals/refresh', { method: 'POST' }))
}
export async function deleteSignal(id: string): Promise<void> {
  await handleEmpty(await request(`/api/signals/${encodeURIComponent(id)}`, { method: 'DELETE' }))
}
