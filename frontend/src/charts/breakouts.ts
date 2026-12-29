import type { Bar } from '../types'

/**
 * Breakouts: a close that pushes through the top of a recent trading range.
 *
 * Every number here looks only at days up to the day being judged (no look-ahead), so the same list is right
 * while the chart is being replayed. It describes what happened. It does not say what happens next.
 */
export const BREAKOUT = {
  /** Sessions that make up "the recent range". */
  window: 20,
  /** The range must be this tight (highest close vs lowest close, in %). A wide, trending range is not a base to break out of. */
  maxRangePct: 12,
  /** The close must clear the range top by at least this much (%), so a one-paisa poke does not count. */
  minClearPct: 1.5,
  /** Volume this many times its 20-day average counts as "on volume". */
  volRatio: 1.5,
  /** After a breakout, skip this many sessions so one push is not counted several times. */
  cooldown: 15,
  /** A close back below the old range top within this many sessions means the breakout failed. */
  holdDays: 10,
} as const

export interface Breakout {
  idx: number
  date: string
  close: number
  /** Resistance: the highest close of the range. */
  level: number
  /** Floor of the range: the lowest close of the range. */
  low: number
  startIdx: number
  startDate: string
  rangePct: number
  /** How far the breakout close sits above the resistance (%). */
  clearPct: number
  volRatio: number | null
  /** null = no volume data to judge by. */
  volOk: boolean | null
  /** null = not enough history for the 50-day average. */
  trendOk: boolean | null
}

export function findBreakouts(bars: Bar[]): Breakout[] {
  const out: Breakout[] = []
  const W = BREAKOUT.window
  let skipUntil = -1
  for (let i = W; i < bars.length; i++) {
    if (i <= skipUntil) continue
    let hi = -Infinity
    let lo = Infinity
    for (let j = i - W; j < i; j++) {
      const c = bars[j].close
      if (c > hi) hi = c
      if (c < lo) lo = c
    }
    if (!(lo > 0) || !Number.isFinite(hi)) continue
    const rangePct = (hi / lo - 1) * 100
    if (rangePct > BREAKOUT.maxRangePct) continue
    const b = bars[i]
    const clearPct = (b.close / hi - 1) * 100
    if (clearPct < BREAKOUT.minClearPct) continue
    out.push({
      idx: i, date: b.date, close: b.close, level: hi, low: lo, startIdx: i - W, startDate: bars[i - W].date,
      rangePct, clearPct,
      volRatio: b.vol_ratio,
      volOk: b.vol_ratio == null ? null : b.vol_ratio >= BREAKOUT.volRatio,
      trendOk: b.ma20 != null && b.ma50 != null ? b.ma20 > b.ma50 : null,
    })
    skipUntil = i + BREAKOUT.cooldown
  }
  return out
}

export type OutcomeState = 'new' | 'held' | 'failed'
export interface Outcome {
  state: OutcomeState
  /** Sessions since the breakout, as of day `n`. */
  sessions: number
  /** Close on day `n` vs the breakout close (%). */
  movePct: number
  failedOn: string | null
}

/** What happened after the breakout, using only days up to `n`. */
export function outcomeOf(b: Breakout, bars: Bar[], n: number): Outcome {
  const sessions = Math.max(0, n - b.idx)
  const movePct = (bars[n].close / b.close - 1) * 100
  const stop = Math.min(n, b.idx + BREAKOUT.holdDays)
  for (let j = b.idx + 1; j <= stop; j++) {
    if (bars[j].close < b.level) return { state: 'failed', sessions, movePct, failedOn: bars[j].date }
  }
  return { state: sessions >= BREAKOUT.holdDays ? 'held' : 'new', sessions, movePct, failedOn: null }
}

/** Breakouts known on day `n` (replay-safe). */
export const upTo = (list: Breakout[], n: number): Breakout[] => list.filter((b) => b.idx <= n)

export interface BreakoutSummary {
  latest: Breakout | null
  outcome: Outcome | null
  /** Earlier breakouts (before the latest one) by what happened. */
  earlier: { held: number; failed: number; pending: number }
}

/** What to say about the breakouts as of day `n`. */
export function summarize(list: Breakout[], bars: Bar[], n: number): BreakoutSummary {
  const known = upTo(list, n)
  const latest = known.length ? known[known.length - 1] : null
  const earlier = { held: 0, failed: 0, pending: 0 }
  for (const b of known.slice(0, -1)) {
    const s = outcomeOf(b, bars, n).state
    if (s === 'held') earlier.held++
    else if (s === 'failed') earlier.failed++
    else earlier.pending++
  }
  return { latest, outcome: latest ? outcomeOf(latest, bars, n) : null, earlier }
}
