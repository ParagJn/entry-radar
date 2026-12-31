import type { Bar } from '../types'

/**
 * An ESTIMATE of buying and selling pressure from daily prices and volume.
 *
 * Yahoo has no order book and no record of who bought or sold, so true supply and demand cannot be measured. The standard
 * stand-in (the idea behind Chaikin's money flow) splits each day's volume by where the close landed inside that day's range:
 *
 *   demand = volume x (close - low)  / (high - low)     a close near the high: mostly buyers won the day
 *   supply = volume x (high - close) / (high - low)     a close near the low:  mostly sellers won the day
 *
 * The two always add back up to the day's volume. A day whose high equals its low (typically a stock locked at its circuit limit)
 * has no range to split, so it is judged by direction against the previous close instead.
 *
 * Everything here is trailing (a day uses only itself, and the day before for the locked case), so the same numbers are right
 * while the chart is being replayed.
 */
export const SD = {
  /** Sessions in the rolling "demand share". */
  window: 20,
  /** Valid days needed inside a window before a share is given. */
  minDays: 10,
  /** A change in share smaller than this many points is called steady. */
  steadyPts: 3,
} as const

export interface SupplyDemand {
  /** False when the data cannot support the estimate (no high/low, no volume, or too few usable days). */
  available: boolean
  demand: (number | null)[]
  supply: (number | null)[]
  /** Rolling demand share of volume over the last `window` sessions, in percent (50 = balanced). */
  share: (number | null)[]
  /** Why it is unavailable, in plain words. */
  reason: string | null
}

const num = (v: number | null | undefined): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

/** Split one day's volume into [demand, supply], or null when the day cannot be judged. */
export function splitDay(open: number | null, high: number | null, low: number | null, close: number | null, volume: number | null, prevClose: number | null): [number, number] | null {
  const v = num(volume), h = num(high), l = num(low), c = num(close)
  void open
  if (v == null || v < 0 || h == null || l == null || c == null || h < l) return null
  if (h > l) {
    const pos = Math.min(1, Math.max(0, (c - l) / (h - l)))      // a close outside its own range (bad data) is pulled back into it
    return [v * pos, v * (1 - pos)]
  }
  const p = num(prevClose)
  if (p == null) return [v / 2, v / 2]                           // nothing to compare with: no claim either way
  if (c > p) return [v, 0]
  if (c < p) return [0, v]
  return [v / 2, v / 2]
}

export function computeSupplyDemand(bars: Bar[], hasOhlc: boolean, hasVol: boolean): SupplyDemand {
  const n = bars.length
  const empty = (reason: string): SupplyDemand => ({ available: false, demand: new Array(n).fill(null), supply: new Array(n).fill(null), share: new Array(n).fill(null), reason })
  if (!hasOhlc) return empty('This data has no high and low prices, so each day cannot be split into buying and selling.')
  if (!hasVol) return empty('This data has no volume, so there is nothing to split into demand and supply.')
  const demand: (number | null)[] = []
  const supply: (number | null)[] = []
  let ok = 0
  for (let i = 0; i < n; i++) {
    const b = bars[i]
    const s = splitDay(b.open, b.high, b.low, b.close, b.volume, i > 0 ? bars[i - 1].close : null)
    demand.push(s ? s[0] : null)
    supply.push(s ? s[1] : null)
    if (s) ok++
  }
  if (ok < SD.minDays) return { ...empty('Too few days with a usable high, low and volume.'), demand, supply }
  const share: (number | null)[] = []
  for (let i = 0; i < n; i++) {
    let d = 0, s = 0, days = 0
    for (let j = Math.max(0, i - SD.window + 1); j <= i; j++) {
      const dj = demand[j], sj = supply[j]
      if (dj == null || sj == null) continue
      d += dj
      s += sj
      days++
    }
    share.push(days >= SD.minDays && d + s > 0 ? (d / (d + s)) * 100 : null)
  }
  return { available: true, demand, supply, share, reason: null }
}

export interface SdReading {
  /** Demand's share of the last window's volume, percent. */
  demandPct: number
  supplyPct: number
  /** Points gained or lost against the window before it, or null with no earlier window. */
  change: number | null
  trend: 'gaining' | 'fading' | 'steady' | 'unknown'
  /** Plain-English lean of the window. Describes the past 20 sessions only. */
  lean: 'demand' | 'supply' | 'balanced'
}

/** What the pane says as of bar `i`. null when there is no figure for that day. */
export function readingAt(sd: SupplyDemand, i: number): SdReading | null {
  if (!sd.available || i < 0 || i >= sd.share.length) return null
  const now = sd.share[i]
  if (now == null) return null
  const before = i - SD.window >= 0 ? sd.share[i - SD.window] : null
  const change = before == null ? null : now - before
  const trend = change == null ? 'unknown' : change > SD.steadyPts ? 'gaining' : change < -SD.steadyPts ? 'fading' : 'steady'
  const lean = now >= 55 ? 'demand' : now <= 45 ? 'supply' : 'balanced'
  return { demandPct: now, supplyPct: 100 - now, change, trend, lean }
}

export function readingText(r: SdReading): string {
  const head = `Over the last ${SD.window} sessions, about ${Math.round(r.demandPct)}% of the volume looks like buying and ${Math.round(r.supplyPct)}% like selling`
  const lean = r.lean === 'demand' ? 'Demand has the upper hand.' : r.lean === 'supply' ? 'Supply has the upper hand.' : 'Neither side is clearly ahead.'
  const trend = r.trend === 'gaining' ? ` Demand's share has risen ${Math.abs(Math.round(r.change ?? 0))} points on the 20 sessions before.`
    : r.trend === 'fading' ? ` Demand's share has fallen ${Math.abs(Math.round(r.change ?? 0))} points on the 20 sessions before.` : r.trend === 'steady' ? ' That is about the same as the 20 sessions before.' : ''
  return `${head}. ${lean}${trend}`
}
