// Pure helpers for the practice journal, history and watchlist screens. No React, no network.
import { DASH, fmtPct, isoDate } from './lib'
import { EXIT_REASON_HELP } from './glossary'
import type {
  AnalysisResult, CloseTradeBody, Entry, JournalExitReason, NewTradeBody, PatchTradeBody, PracticeTrade, TradeSummary,
} from './types'

// ---------- constants ----------
/** Fewer closed trades than this is an anecdote, not evidence. Same cut-off as the back-test. */
export const THIN_SAMPLE_N = 8
export const isThinSample = (closedN: number): boolean => closedN < THIN_SAMPLE_N

/** The back-test exit reasons plus 'manual' (the learner closed it by choice). */
export const JOURNAL_EXIT_REASONS: Record<string, { label: string; meaning: string }> = {
  ...EXIT_REASON_HELP,
  manual: {
    label: 'Closed by hand',
    meaning: 'You decided to close it yourself, not because a target, stop or timer was reached. Note why in the notes box so you can learn from it.',
  },
}
export const JOURNAL_EXIT_ORDER: JournalExitReason[] = ['target', 'stop', 'trail', 'time', 'manual']

export function exitReasonLabel(reason: string | null | undefined): string {
  if (!reason) return DASH
  return JOURNAL_EXIT_REASONS[reason]?.label ?? reason
}

// ---------- dates and times ----------
function ymd(iso: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null
}

/** Whole calendar days from one ISO date to another (negative when `to` is earlier). */
export function daysBetween(fromIso: string | null | undefined, toIso: string | null | undefined): number | null {
  if (!fromIso || !toIso) return null
  const a = ymd(fromIso)
  const b = ymd(toIso)
  if (a == null || b == null) return null
  return Math.round((b - a) / 86_400_000)
}

export function fmtDaysHeld(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return DASH
  if (n <= 0) return 'Today'
  return n === 1 ? '1 day' : `${n} days`
}

/** Days held: the API's number when present, otherwise computed (exit date, or today for an open trade). */
export function heldDays(t: Pick<PracticeTrade, 'held_days' | 'entry_date' | 'exit_date'>, today: string = isoDate(new Date())): number | null {
  if (t.held_days != null) return t.held_days
  const d = daysBetween(t.entry_date, t.exit_date ?? today)
  return d == null ? null : Math.max(0, d)
}

/**
 * Timestamps from SQLite come back without a zone (they are stored as UTC). A bare "2026-12-21T15:00:00"
 * would be read as local time by the browser, so treat a missing zone as UTC.
 */
export function parseUtc(iso: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso)
  const normal = iso.includes('T') || !/^\d{4}-\d{2}-\d{2} /.test(iso) ? iso : iso.replace(' ', 'T')
  return new Date(hasZone ? normal : `${normal}Z`)
}

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
function clock(d: Date): string {
  const h = d.getHours()
  const m = String(d.getMinutes()).padStart(2, '0')
  return `${h % 12 === 0 ? 12 : h % 12}:${m} ${h < 12 ? 'AM' : 'PM'}`
}
/** "Today, 8:31 PM", "Yesterday, 9:02 AM", or "Dec 14, 8:31 PM" (adds the year when not this year). */
export function fmtSavedAt(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return DASH
  const d = parseUtc(iso)
  if (Number.isNaN(d.getTime())) return DASH
  const days = daysBetween(isoDate(d), isoDate(now))
  if (days === 0) return `Today, ${clock(d)}`
  if (days === 1) return `Yesterday, ${clock(d)}`
  const year = d.getFullYear() === now.getFullYear() ? '' : `, ${d.getFullYear()}`
  return `${MON[d.getMonth()]} ${d.getDate()}${year}, ${clock(d)}`
}

// ---------- numbers ----------
/** Percent return of `price` against `entry`, or null when either is unusable. */
export function returnPct(entry: number, price: number | null | undefined): number | null {
  if (price == null || !(entry > 0) || Number.isNaN(price)) return null
  return ((price - entry) / entry) * 100
}

export function retClass(n: number | null | undefined): string {
  return n == null ? '' : n > 0 ? 'pos' : n < 0 ? 'neg' : ''
}

/** Share of closed trades that made money, as a fraction 0..1. Computed from counts so units can never be mixed up. */
export function winShare(s: Pick<TradeSummary, 'wins' | 'closed_n'>): number | null {
  return s.closed_n > 0 ? s.wins / s.closed_n : null
}

/** Parses a typed number: "1,234.50", " 98 " and "98.5" work; blank, junk, zero and negatives give null. */
export function parsePositive(text: string | null | undefined): number | null {
  if (text == null) return null
  const t = String(text).replace(/[,\s]/g, '')
  if (t === '') return null
  const n = Number(t)
  return Number.isFinite(n) && n > 0 ? n : null
}
const isBlank = (s: string | null | undefined) => s == null || s.trim() === ''

/** Price shown in an input: no thousands separators, at most 2 decimals, no trailing zeros noise. */
export function inputPx(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return ''
  return String(Math.round(n * 100) / 100)
}

// ---------- new trade form ----------
export interface TradeFormValues {
  symbol: string
  entry_date: string
  entry_price: string
  stop_price: string
  target_price: string
  quantity: string
  notes: string
}
export type TradeFieldErrors = Partial<Record<keyof TradeFormValues, string>>

export function emptyTradeForm(today: string = isoDate(new Date())): TradeFormValues {
  return { symbol: '', entry_date: today, entry_price: '', stop_price: '', target_price: '', quantity: '', notes: '' }
}

/** Mirrors the API's rules in plain words, so most mistakes are caught before the request is sent. */
export function validateTradeForm(
  v: TradeFormValues,
  today: string = isoDate(new Date()),
  extra: Partial<NewTradeBody> = {},
): { errors: TradeFieldErrors; body: NewTradeBody | null } {
  const errors: TradeFieldErrors = {}
  const symbol = v.symbol.trim()
  if (!symbol) errors.symbol = 'Enter the ticker you are practising with, for example KROSS.NS.'

  if (!v.entry_date) errors.entry_date = 'Pick the day you would have bought.'
  else if (v.entry_date > today) errors.entry_date = 'The entry date cannot be in the future.'

  const entry = parsePositive(v.entry_price)
  if (isBlank(v.entry_price)) errors.entry_price = 'Enter the price you would have paid.'
  else if (entry == null) errors.entry_price = 'The entry price must be a number above 0.'

  let stop: number | null = null
  if (!isBlank(v.stop_price)) {
    stop = parsePositive(v.stop_price)
    if (stop == null) errors.stop_price = 'The stop must be a number above 0, or leave it blank.'
    else if (entry != null && stop >= entry) errors.stop_price = 'The stop has to be below the entry price. It is the price where you would sell to limit the loss.'
  }
  let target: number | null = null
  if (!isBlank(v.target_price)) {
    target = parsePositive(v.target_price)
    if (target == null) errors.target_price = 'The target must be a number above 0, or leave it blank.'
    else if (entry != null && target <= entry) errors.target_price = 'The target has to be above the entry price. It is the price where you would sell to take a profit.'
  }
  let quantity: number | null = null
  if (!isBlank(v.quantity)) {
    quantity = parsePositive(v.quantity)
    if (quantity == null) errors.quantity = 'Shares must be a number above 0, or leave it blank.'
  }

  if (Object.keys(errors).length || entry == null) return { errors, body: null }
  const body: NewTradeBody = {
    ...extra,
    symbol,
    entry_date: v.entry_date,
    entry_price: entry,
    stop_price: stop,
    target_price: target,
    quantity,
    notes: v.notes.trim() ? v.notes.trim() : null,
  }
  return { errors, body }
}

// ---------- close form ----------
export interface CloseFormValues {
  exit_date: string
  exit_price: string
  exit_reason: JournalExitReason | ''
  notes: string
}
export type CloseFieldErrors = Partial<Record<keyof CloseFormValues, string>>

export function defaultCloseForm(t: Pick<PracticeTrade, 'last_close'>, today: string = isoDate(new Date())): CloseFormValues {
  return { exit_date: today, exit_price: inputPx(t.last_close), exit_reason: '', notes: '' }
}

export function validateCloseForm(
  v: CloseFormValues,
  t: Pick<PracticeTrade, 'entry_date'>,
  today: string = isoDate(new Date()),
): { errors: CloseFieldErrors; body: CloseTradeBody | null } {
  const errors: CloseFieldErrors = {}
  if (!v.exit_date) errors.exit_date = 'Pick the day you would have sold.'
  else if (v.exit_date < t.entry_date) errors.exit_date = 'The exit date cannot be before the entry date.'
  else if (v.exit_date > today) errors.exit_date = 'The exit date cannot be in the future.'

  const px = parsePositive(v.exit_price)
  if (isBlank(v.exit_price)) errors.exit_price = 'Enter the price you would have sold at.'
  else if (px == null) errors.exit_price = 'The exit price must be a number above 0.'

  if (!v.exit_reason) errors.exit_reason = 'Choose why the trade ended.'

  if (Object.keys(errors).length || px == null || !v.exit_reason) return { errors, body: null }
  const body: CloseTradeBody = { exit_date: v.exit_date, exit_price: px, exit_reason: v.exit_reason }
  if (v.notes.trim()) body.notes = v.notes.trim()
  return { errors, body }
}

// ---------- edit form (open trades) ----------
export interface EditFormValues {
  stop_price: string
  target_price: string
  notes: string
}
export type EditFieldErrors = Partial<Record<keyof EditFormValues, string>>

export function editFormFrom(t: Pick<PracticeTrade, 'stop_price' | 'target_price' | 'notes'>): EditFormValues {
  return { stop_price: inputPx(t.stop_price), target_price: inputPx(t.target_price), notes: t.notes ?? '' }
}

/**
 * Blank stop or target means "keep what it is now" (the API has no way to clear them), so only filled
 * values are sent. Notes are always sent so they can be emptied.
 */
export function validateEditForm(
  v: EditFormValues,
  t: Pick<PracticeTrade, 'entry_price'>,
): { errors: EditFieldErrors; body: PatchTradeBody | null } {
  const errors: EditFieldErrors = {}
  const body: PatchTradeBody = { notes: v.notes.trim() }
  if (!isBlank(v.stop_price)) {
    const s = parsePositive(v.stop_price)
    if (s == null) errors.stop_price = 'The stop must be a number above 0.'
    else if (s >= t.entry_price) errors.stop_price = 'The stop has to be below the entry price.'
    else body.stop_price = s
  }
  if (!isBlank(v.target_price)) {
    const g = parsePositive(v.target_price)
    if (g == null) errors.target_price = 'The target must be a number above 0.'
    else if (g <= t.entry_price) errors.target_price = 'The target has to be above the entry price.'
    else body.target_price = g
  }
  return Object.keys(errors).length ? { errors, body: null } : { errors, body }
}

// ---------- "Practice this" prefill ----------
export interface PracticePrefill {
  values: TradeFormValues
  extra: Pick<NewTradeBody, 'rule_id' | 'analysis_id' | 'setup'>
}

/**
 * Builds the starting values for a practice trade from an entry-rule row of an analysis:
 * entry date = last date, entry price = last close, stop = the row's stop, target = the first exit target
 * above the entry price. A stop at or above the entry, or a target at or below it, would be rejected by
 * the API, so those fields start blank instead of pre-filling a mistake.
 */
export function buildPracticePrefill(entry: Entry, result: AnalysisResult): PracticePrefill {
  const close = result.current.close
  const stop = entry.stop != null && entry.stop > 0 && entry.stop < close ? entry.stop : null
  const targets = result.plan.exits.flatMap((x) => x.targets).filter((t) => Number.isFinite(t))
  const target = targets.find((t) => t > close) ?? null
  const lv = result.levels
  return {
    values: {
      symbol: result.meta.symbol,
      entry_date: result.current.date,
      entry_price: inputPx(close),
      stop_price: inputPx(stop),
      target_price: inputPx(target),
      quantity: '',
      notes: '',
    },
    extra: {
      rule_id: entry.id,
      analysis_id: result.analysis_id ?? null,
      setup: {
        rule_name: entry.name,
        rule_text: entry.rule,
        trigger_price: entry.trigger_price,
        size: entry.size,
        stance: result.current.stance,
        state: result.current.state,
        as_of: result.current.date,
        levels: {
          support: lv.support.map((l) => l.price),
          resistance: lv.resistance.map((l) => l.price),
          ceiling: lv.ceiling?.price ?? null,
        },
        exit_targets: targets,
      },
    },
  }
}

// ---------- display helpers ----------
export function fmtRet(n: number | null | undefined): string {
  return fmtPct(n)
}

/** One line describing where a trade's latest price came from. */
export function latestPriceNote(t: Pick<PracticeTrade, 'last_close' | 'last_close_as_of'>): string {
  if (t.last_close == null) return 'No saved analysis for this ticker yet. Analyze it to see a latest price.'
  return `Close from your last saved analysis${t.last_close_as_of ? ` (as of ${t.last_close_as_of})` : ''}. Not a live price.`
}

/** Case-insensitive match between a typed ticker and a stored Yahoo symbol. */
export function sameSymbol(a: string, b: string): boolean {
  return a.trim().toUpperCase() === b.trim().toUpperCase()
}
