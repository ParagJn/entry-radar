import type { Bar } from '../types'

/**
 * EXPERIMENTAL: demand and supply zones from price alone.
 *
 * The idea traders use: a stock sits quietly for a few candles (a "base"), then one strong candle leaves it. The quiet area is
 * where buyers (up and away) or sellers (down and away) took control, so price often reacts there when it comes back.
 *
 *   demand zone = a base followed by a strong candle that closes UP out of it    (where buyers stepped in)
 *   supply zone = a base followed by a strong candle that closes DOWN out of it  (where sellers stepped in)
 *
 * Everything is measured in ATR (the stock's typical daily move), so the same rule suits a Rs 40 stock and a Rs 40,000 one.
 * A zone is known only at the close of the strong candle (no look-ahead), and it stays "active" until a later close goes
 * through its far edge. This describes where price reacted before. It does not say what price will do next.
 */
export const ZONE = {
  atrLen: 14,
  /** Candles that can make up the base (the last 1 to 3 candles before the strong one). */
  baseMax: 3,
  /** Each base candle's range, in ATRs, at most. */
  baseCandleAtr: 1.0,
  /** The whole base's height, in ATRs, at most. */
  baseHeightAtr: 1.5,
  /** The strong candle's body, in ATRs, at least. */
  strongBodyAtr: 1.5,
  /** The strong candle must close in the top (demand) or bottom (supply) 40% of its own range. */
  strongCloseFrac: 0.6,
  /** A new zone that overlaps an older still-active zone of the same kind by at least this share of its height is dropped as a repeat. */
  overlapFrac: 0.5,
  /** Re-entries must be separate visits: price has to leave the zone's far side in between. */
} as const

export type ZoneKind = 'demand' | 'supply'

export interface Zone {
  kind: ZoneKind
  /** Price edges of the base. */
  bottom: number
  top: number
  /** First candle of the base, and the strong candle that made it known. */
  startIdx: number
  knownIdx: number
  /** The close that went through the far edge, or null while the zone is still active. */
  brokenIdx: number | null
  active: boolean
  /** How many separate times price has come back into the zone since it formed. */
  tests: number
  /** Body of the strong candle in ATRs, as a rough measure of how decisive the move away was. */
  strength: number
}

export interface ZoneResult {
  available: boolean
  reason: string | null
  zones: Zone[]
}

const fin = (v: number | null | undefined): v is number => typeof v === 'number' && Number.isFinite(v)

/** Mean true range over the last `len` candles ending at i, or null with too little history or a missing price. */
function atrAt(bars: Bar[], i: number, len: number): number | null {
  if (i < len) return null
  let sum = 0
  for (let k = i - len + 1; k <= i; k++) {
    const b = bars[k], p = bars[k - 1]
    if (!fin(b.high) || !fin(b.low) || !fin(p.close)) return null
    sum += Math.max(b.high - b.low, Math.abs(b.high - p.close), Math.abs(b.low - p.close))
  }
  const a = sum / len
  return a > 0 ? a : null
}

export function findZones(bars: Bar[], hasOhlc: boolean): ZoneResult {
  if (!hasOhlc) return { available: false, reason: 'This data has no open, high and low prices, so candles and their bases cannot be read.', zones: [] }
  if (bars.length < ZONE.atrLen + ZONE.baseMax + 2) return { available: false, reason: 'Too few trading days to find a base and a move away from it.', zones: [] }
  const zones: Zone[] = []
  for (let j = ZONE.atrLen + 1; j < bars.length; j++) {
    const c = bars[j]
    if (!fin(c.open) || !fin(c.high) || !fin(c.low) || !fin(c.close)) continue
    const atr = atrAt(bars, j - 1, ZONE.atrLen)
    if (atr == null) continue
    const body = Math.abs(c.close - c.open)
    const range = c.high - c.low
    if (range <= 0 || body < ZONE.strongBodyAtr * atr) continue
    const up = c.close > c.open && (c.close - c.low) / range >= ZONE.strongCloseFrac
    const down = c.close < c.open && (c.high - c.close) / range >= ZONE.strongCloseFrac
    if (!up && !down) continue

    // the base: the longest run (up to baseMax) of compact candles right before the strong one
    let top = -Infinity, bottom = Infinity, len = 0
    for (let b = 1; b <= ZONE.baseMax; b++) {
      const k = bars[j - b]
      if (!fin(k.high) || !fin(k.low) || k.high - k.low > ZONE.baseCandleAtr * atr) break
      const t = Math.max(top, k.high), lo = Math.min(bottom, k.low)
      if (t - lo > ZONE.baseHeightAtr * atr) break
      top = t; bottom = lo; len = b
    }
    if (len === 0) continue
    // it must really leave the base: the close ends beyond the base's far edge
    if (up ? c.close <= top : c.close >= bottom) continue

    const kind: ZoneKind = up ? 'demand' : 'supply'
    const height = top - bottom
    const repeat = zones.some((z) => {
      if (z.kind !== kind || !isActiveAt(z, bars, j)) return false
      const overlap = Math.min(top, z.top) - Math.max(bottom, z.bottom)
      return overlap >= ZONE.overlapFrac * Math.min(height > 0 ? height : Infinity, z.top - z.bottom || Infinity)
    })
    if (repeat) continue
    zones.push(finish({ kind, bottom, top, startIdx: j - len, knownIdx: j, brokenIdx: null, active: true, tests: 0, strength: body / atr }, bars))
  }
  return { available: true, reason: null, zones }
}

/** Was the zone still unbroken at the close of bar j? */
function isActiveAt(z: Zone, bars: Bar[], j: number): boolean {
  for (let k = z.knownIdx + 1; k <= j; k++) {
    const cl = bars[k].close
    if (z.kind === 'demand' ? cl < z.bottom : cl > z.top) return false
  }
  return true
}

/** Walk forward from the strong candle: find where the zone broke, and count the separate visits back into it. */
function finish(z: Zone, bars: Bar[]): Zone {
  let tests = 0
  let inside = false
  for (let k = z.knownIdx + 1; k < bars.length; k++) {
    const b = bars[k]
    if (z.kind === 'demand' ? b.close < z.bottom : b.close > z.top) return { ...z, brokenIdx: k, active: false, tests }
    const touching = fin(b.low) && fin(b.high) && (z.kind === 'demand' ? b.low <= z.top : b.high >= z.bottom)
    if (touching && !inside) tests++
    inside = !!touching
  }
  return { ...z, tests }
}

export interface ZoneReading {
  headline: string
  body: string
  demand: Zone | null
  supply: Zone | null
  /** The zone the close is inside, if any. */
  inside: Zone | null
}

const pct = (a: number, b: number) => Math.abs((a / b - 1) * 100)
const px = (v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 2 })

/** The nearest active demand zone (at or below the close) and supply zone (at or above it), and what they say in plain words. */
export function readZones(zones: Zone[], bars: Bar[], dates: (string | undefined)[] = []): ZoneReading {
  const last = bars.length ? bars[bars.length - 1].close : NaN
  const act = zones.filter((z) => z.active)
  const inside = act.find((z) => last >= z.bottom && last <= z.top) ?? null
  const demand = [...act].filter((z) => z.kind === 'demand' && z.bottom <= last).sort((a, b) => b.top - a.top)[0] ?? null
  const supply = [...act].filter((z) => z.kind === 'supply' && z.top >= last).sort((a, b) => a.bottom - b.bottom)[0] ?? null
  const when = (z: Zone) => (dates[z.knownIdx] ? ` formed ${dates[z.knownIdx]}` : '')
  const tested = (z: Zone) => (z.tests === 0 ? 'not revisited since' : z.tests === 1 ? 'revisited once' : `revisited ${z.tests} times`)
  const line = (z: Zone) => `${z.kind === 'demand' ? 'Demand' : 'Supply'} zone ${px(z.bottom)} to ${px(z.top)},${when(z)}, ${tested(z)}`
  const parts: string[] = []
  if (demand) parts.push(`${line(demand)} (${inside === demand ? 'price is inside it' : `its top is ${pct(last, demand.top).toFixed(1)}% under the close`}).`)
  if (supply) parts.push(`${line(supply)} (${inside === supply ? 'price is inside it' : `its bottom is ${pct(supply.bottom, last).toFixed(1)}% over the close`}).`)
  let headline: string
  if (!Number.isFinite(last)) headline = 'No prices to read'
  else if (inside) headline = inside.kind === 'demand' ? 'Price is inside a demand zone' : 'Price is inside a supply zone'
  else if (demand && supply) headline = 'Between a demand zone and a supply zone'
  else if (demand) headline = 'A demand zone below, no supply zone above'
  else if (supply) headline = 'A supply zone above, no demand zone below'
  else headline = 'No active zones in this history'
  const body = parts.length
    ? parts.join(' ')
    : 'No base followed by a strong move away is still unbroken here. That is common: zones are only drawn where price paused and then left decisively.'
  return { headline, body, demand, supply, inside }
}
