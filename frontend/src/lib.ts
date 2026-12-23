import type { Bar, Flag, FlagType, MarketState, Stance, TimelineRow } from './types'

// ---------- formatters ----------
const nf2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const nf0 = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })

export const DASH = '\u2013'

export function fmtPx(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? DASH : nf2.format(n)
}
export function fmtInt(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? DASH : nf0.format(n)
}
/** Signed percent from a value that is already in percent units, e.g. 5.1 -> "+5.1%". */
export function fmtPct(n: number | null | undefined, opts: { signed?: boolean; digits?: number } = {}): string {
  if (n == null || Number.isNaN(n)) return DASH
  const { signed = true, digits = 1 } = opts
  const s = Math.abs(n).toFixed(digits)
  const sign = n < 0 ? '\u2212' : signed && n > 0 ? '+' : ''
  return `${sign}${s}%`
}
/** Fraction (0.67) -> "67%". */
export function fmtShare(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? DASH : `${Math.round(n * 100)}%`
}
export function fmtRatio(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? DASH : `${n.toFixed(2)}x`
}
export function fmtCompact(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return DASH
  const a = Math.abs(n)
  if (a >= 1e7) return `${(n / 1e7).toFixed(2)} Cr`
  if (a >= 1e5) return `${(n / 1e5).toFixed(2)} L`
  if (a >= 1e3) return `${(n / 1e3).toFixed(1)}K`
  return nf0.format(n)
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
function parts(iso: string): [number, number, number] | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  return m ? [Number(m[1]), Number(m[2]), Number(m[3])] : null
}
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return DASH
  const p = parts(iso)
  return p ? `${MONTHS[p[1] - 1]} ${p[2]}, ${p[0]}` : iso
}
export function fmtDateShort(iso: string | null | undefined): string {
  if (!iso) return DASH
  const p = parts(iso)
  return p ? `${MONTHS[p[1] - 1]} ${p[2]}` : iso
}
export function fmtMonthYear(iso: string): string {
  const p = parts(iso)
  return p ? `${MONTHS[p[1] - 1]} ${String(p[0]).slice(2)}` : iso
}

export function isoDate(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

export type RangePreset = '6M' | '1Y' | '2Y' | 'Max' | 'Custom'
/** Start date for a preset, relative to `today`. Empty string means "no lower bound". */
export function presetStart(preset: RangePreset, today: Date = new Date()): string {
  const d = new Date(today)
  if (preset === '6M') d.setMonth(d.getMonth() - 6)
  else if (preset === '1Y') d.setFullYear(d.getFullYear() - 1)
  else if (preset === '2Y') d.setFullYear(d.getFullYear() - 2)
  else return ''
  return isoDate(d)
}

export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] as string)
}

// ---------- labels ----------
export const STANCE_LABEL: Record<Stance, string> = {
  WAIT: 'WAIT',
  STARTER: 'STARTER',
  BUY_TRIGGERED: 'BUY TRIGGERED',
  SELL_ZONE: 'SELL ZONE',
}
export const STATE_LABEL: Record<MarketState, string> = {
  NEUTRAL: 'Neutral',
  QUIET_BASE: 'Quiet base',
  FLUSH: 'Flush',
  IGNITION: 'Ignition',
  FADING: 'Fading',
  CAMPAIGN: 'Campaign',
}
export const FLAG_META: Record<FlagType, { label: string; letter: string; color: string; symbol: string; above: boolean }> = {
  IGNITION: { label: 'Ignition', letter: 'I', color: '#3a4fd7', symbol: 'triangle', above: true },
  FLUSH: { label: 'Flush', letter: 'F', color: '#b45309', symbol: 'diamond', above: false },
  QUIET_BASE: { label: 'Quiet base', letter: 'Q', color: '#64748b', symbol: 'roundRect', above: false },
  LOW_DELIVERY_SPIKE: { label: 'Low-delivery spike', letter: 'D', color: '#7c3aed', symbol: 'circle', above: true },
  BULK_BUY: { label: 'Bulk buy', letter: 'B', color: '#0f766e', symbol: 'rect', above: true },
  PUMP_FADE: { label: 'Pump fade', letter: 'P', color: '#be185d', symbol: 'pin', above: true },
  CEILING_REJECT: { label: 'Ceiling rejection', letter: 'C', color: '#0f172a', symbol: 'arrow', above: true },
}

// ---------- replay logic (pure) ----------
export const SPEEDS = [1, 2, 5] as const
export const BASE_DAYS_PER_SEC = 10

export function clampIndex(i: number, last: number, min = 0): number {
  if (!Number.isFinite(i)) return min
  return Math.max(min, Math.min(last, Math.floor(i)))
}

/** First day shown when replay restarts: enough history for the 20-day features to exist. */
export function replayStart(n: number): number {
  return Math.max(0, Math.min(n - 1, 25))
}

/** Advance a fractional replay position by dtMs at the given speed; never past `last`. */
export function advance(pos: number, dtMs: number, speed: number, last: number): number {
  const next = pos + (dtMs / 1000) * BASE_DAYS_PER_SEC * speed
  return Math.min(last, next)
}

/** One timeline row per series row, matched by date (so a length mismatch cannot shift the lines). */
export function alignTimeline(series: Pick<Bar, 'date'>[], timeline: TimelineRow[]): (TimelineRow | null)[] {
  const byDate = new Map<string, TimelineRow>()
  for (const t of timeline) byDate.set(t.date, t)
  return series.map((b) => byDate.get(b.date) ?? null)
}

export function stanceFromRow(row: TimelineRow | null, close: number): Stance {
  if (!row) return 'WAIT'
  if (row.sell_lo != null && close >= row.sell_lo) return 'SELL_ZONE'
  if (row.buy_lo != null && row.buy_hi != null && close >= row.buy_lo && close <= row.buy_hi) return 'STARTER'
  return 'WAIT'
}

export interface DayReadout {
  stance: Stance
  state: MarketState
  text: string
}

/** The "what the model would say on this day" line, derived only from that day's timeline row. */
export function dayReadout(row: TimelineRow | null, close: number, flags: Flag[]): DayReadout {
  if (!row || row.buy_lo == null) {
    return { stance: 'WAIT', state: row?.state ?? 'NEUTRAL', text: 'Not enough history yet. The model needs about 20 sessions before it draws levels.' }
  }
  const stance = stanceFromRow(row, close)
  const buy = `${fmtPx(row.buy_lo)} to ${fmtPx(row.buy_hi)}`
  const sell = `${fmtPx(row.sell_lo)} to ${fmtPx(row.sell_hi)}`
  const stop = row.stop != null ? ` Stop sits at ${fmtPx(row.stop)}.` : ''
  let text: string
  if (row.stop != null && close < row.stop) text = `Close is under the stop (${fmtPx(row.stop)}). Support has failed; stay out.`
  else if (stance === 'SELL_ZONE') text = `Close ${fmtPx(close)} is in the sell zone (${sell}). Past rallies stalled here.`
  else if (stance === 'STARTER') text = `Close ${fmtPx(close)} is inside the buy zone (${buy}). Only a small starter fits.${stop}`
  else if (row.buy_hi != null && close > row.buy_hi) text = `Close ${fmtPx(close)} is above the buy zone (${buy}). Do not chase; wait for a pullback.`
  else text = `Close ${fmtPx(close)} is below the buy zone (${buy}). Wait for it to stabilise.`
  if (flags.length) text += ` Flag today: ${flags.map((f) => f.title).join(', ')}.`
  return { stance, state: row.state, text }
}

/** Index of the first series row on/after `date`, or -1. */
export function indexOfDate(series: Pick<Bar, 'date'>[], date: string): number {
  for (let i = 0; i < series.length; i++) if (series[i].date >= date) return i
  return -1
}
