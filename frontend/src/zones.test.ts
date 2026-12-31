import { describe, expect, it } from 'vitest'
import { findZones, readZones, ZONE } from './charts/zones'
import { barsNeededFor, buildZoneOption, drawnZones, MIN_LABEL_BARS, REACH, visibleZones, zoneStart } from './charts/zonesModel'
import type { Bar } from './types'

const day = (i: number) => new Date(Date.UTC(2026, 0, 1 + i)).toISOString().slice(0, 10)
const mk = (i: number, o: number, h: number, l: number, c: number): Bar => ({ date: day(i), open: o, high: h, low: l, close: c, volume: 1000, delivery_pct: null, bulk_cr: null, ma20: null, ma50: null, vol_ratio: null, dd20: null })

/** 20 quiet candles around 100 (each about 2 wide, so ATR is about 2). */
const quiet = (n = 20, start = 0): Bar[] => Array.from({ length: n }, (_, k) => mk(start + k, 100, 101, 99, 100))
const seq = (...parts: Bar[][]): Bar[] => parts.flat().map((b, i) => ({ ...b, date: day(i) }))

// a base of two tight candles 99.6 to 100.6, then a big up candle (body 8 = 4 ATR) closing near its high
const upMove = (): Bar[] => [mk(0, 100, 100.6, 99.8, 100.2), mk(0, 100.1, 100.5, 99.6, 100.3), mk(0, 100.2, 109, 100, 108.5)]
const downMove = (): Bar[] => [mk(0, 100, 100.6, 99.8, 100.2), mk(0, 100.1, 100.5, 99.6, 100.3), mk(0, 100.2, 100.4, 91, 91.5)]

describe('findZones', () => {
  it('is unavailable without candles, and with too little history', () => {
    expect(findZones(quiet(40), false)).toMatchObject({ available: false, zones: [] })
    expect(findZones(quiet(40), false).reason).toContain('no open, high and low')
    expect(findZones(quiet(10), true)).toMatchObject({ available: false })
    expect(findZones([], true).available).toBe(false)
  })
  it('finds a demand zone where a quiet base is followed by a strong close up', () => {
    const r = findZones(seq(quiet(), upMove()), true)
    expect(r.available).toBe(true)
    expect(r.zones).toHaveLength(1)
    const z = r.zones[0]
    expect(z.kind).toBe('demand')
    expect(z.bottom).toBeCloseTo(99.6)
    expect(z.top).toBeCloseTo(100.6)
    expect(z.startIdx).toBe(20)
    expect(z.knownIdx).toBe(22)
    expect(z.active).toBe(true)
    expect(z.brokenIdx).toBeNull()
    expect(z.strength).toBeGreaterThan(ZONE.strongBodyAtr)
  })
  it('finds a supply zone for a strong close down', () => {
    const z = findZones(seq(quiet(), downMove()), true).zones[0]
    expect(z.kind).toBe('supply')
    expect(z.active).toBe(true)
  })
  it('ignores a move that is not strong enough, or does not close near its extreme, or has no quiet base before it', () => {
    const weak = seq(quiet(), [mk(0, 100, 100.6, 99.8, 100.2), mk(0, 100.1, 100.5, 99.6, 100.3), mk(0, 100.2, 102.5, 100, 102)])      // body 1.8 = under 1.5 ATR? ATR ~2 so body 1.8 < 3
    expect(findZones(weak, true).zones).toHaveLength(0)
    const wick = seq(quiet(), [mk(0, 100, 100.6, 99.8, 100.2), mk(0, 100.1, 100.5, 99.6, 100.3), mk(0, 100.2, 112, 100, 105)])        // big range but closes low in it
    expect(findZones(wick, true).zones).toHaveLength(0)
    const wide = seq(quiet(), [mk(0, 100, 106, 94, 101), mk(0, 101, 107, 95, 100), mk(0, 100.2, 109, 100, 108.5)])                      // the candles before it are wide, not a base
    expect(findZones(wide, true).zones).toHaveLength(0)
  })
  it('does not call a strong candle a zone when it closes back inside its own base', () => {
    const r = seq(quiet(), [mk(0, 100, 100.6, 99.8, 100.2), mk(0, 100.1, 100.5, 99.6, 100.3), mk(0, 100.4, 104, 96, 100.5)])
    expect(findZones(r, true).zones).toHaveLength(0)
  })
  it('ends a demand zone when a close goes under its bottom, and a supply zone when a close goes over its top', () => {
    const broken = seq(quiet(), upMove(), [mk(0, 108, 108.5, 106, 107), mk(0, 107, 107.5, 98, 98.5)])
    const z = findZones(broken, true).zones.find((q) => q.kind === 'demand')!
    expect(z.active).toBe(false)
    expect(z.brokenIdx).toBe(24)
    const wickOnly = seq(quiet(), upMove(), [mk(0, 108, 108.5, 106, 107), mk(0, 107, 107.5, 97, 100.2)])                                  // a wick under the bottom is not a break, only a close is
    expect(findZones(wickOnly, true).zones.find((q) => q.kind === 'demand')!.active).toBe(true)
    const sup = seq(quiet(), downMove(), [mk(0, 92, 93, 91.5, 92.5), mk(0, 92.5, 101.5, 92, 101)])
    expect(findZones(sup, true).zones.find((q) => q.kind === 'supply')!.active).toBe(false)
  })
  it('counts separate returns into a zone, not every candle that stays in it', () => {
    const base = seq(quiet(), upMove())
    const away = (n: number) => Array.from({ length: n }, () => mk(0, 108, 109, 106, 108))
    const dip = () => [mk(0, 106, 106.5, 100.4, 101), mk(0, 101, 101.5, 100.2, 100.8)]            // two candles inside the zone = ONE visit
    const r = findZones(seq(base, away(2), dip(), away(3), dip(), away(2)), true).zones[0]
    expect(r.tests).toBe(2)
    expect(r.active).toBe(true)
    expect(findZones(seq(base, away(4)), true).zones[0].tests).toBe(0)
  })
  it('does not draw a second zone on top of an older one that is still alive', () => {
    const again = seq(quiet(), upMove(), Array.from({ length: 3 }, () => mk(0, 108, 109, 107, 108)), [mk(0, 100.2, 100.6, 99.9, 100.3), mk(0, 100.3, 100.7, 99.8, 100.4)], [mk(0, 100.4, 110, 100.2, 109.5)])
    expect(findZones(again, true).zones.filter((z) => z.kind === 'demand')).toHaveLength(1)
  })
  it('uses only information up to the strong candle (no look-ahead): cutting the data after it changes nothing about the zone', () => {
    const full = seq(quiet(), upMove(), quiet(15, 23).map((b) => ({ ...b, open: 108, high: 109, low: 107, close: 108 })))
    const cut = full.slice(0, 23)
    const a = findZones(full, true).zones[0], b = findZones(cut, true).zones[0]
    expect([a.kind, a.bottom, a.top, a.startIdx, a.knownIdx]).toEqual([b.kind, b.bottom, b.top, b.startIdx, b.knownIdx])
  })
  it('scales with the stock: the same shape at 1000 times the price gives the same zone', () => {
    const big = seq(quiet(), upMove()).map((b) => ({ ...b, open: b.open! * 1000, high: b.high! * 1000, low: b.low! * 1000, close: b.close * 1000 }))
    const a = findZones(seq(quiet(), upMove()), true).zones, b = findZones(big, true).zones
    expect(b).toHaveLength(a.length)
    expect(b[0].bottom).toBeCloseTo(a[0].bottom * 1000, 4)
  })
  it('survives missing prices, flat candles and junk without throwing', () => {
    const holes = seq(quiet(), upMove()).map((b, i) => (i === 5 ? { ...b, high: null } : i === 8 ? { ...b, close: Number.NaN } : i === 10 ? { ...b, low: b.high } : b))
    expect(() => findZones(holes as Bar[], true)).not.toThrow()
    const flat = seq(Array.from({ length: 40 }, () => mk(0, 100, 100, 100, 100)))
    expect(findZones(flat, true).zones).toEqual([])
    const missing = seq(quiet(), upMove()).map((b) => ({ ...b, open: null }))
    expect(() => findZones(missing as Bar[], true)).not.toThrow()
  })
})

describe('readZones', () => {
  const bars = seq(quiet(), upMove(), Array.from({ length: 6 }, () => mk(0, 108, 109, 107, 108)))
  const dates = bars.map((b) => b.date)
  const zones = findZones(bars, true).zones
  it('names the nearest active demand zone under the close and says how far it is', () => {
    const r = readZones(zones, bars, dates)
    expect(r.headline).toBe('A demand zone below, no supply zone above')
    expect(r.demand).not.toBeNull()
    expect(r.supply).toBeNull()
    expect(r.inside).toBeNull()
    expect(r.body).toMatch(/Demand zone 99\.6 to 100\.6/)
    expect(r.body).toMatch(/under the close/)
    expect(r.body).toContain('not revisited')
  })
  it('says when price is inside a zone', () => {
    const inside = seq(quiet(), upMove(), [mk(0, 106, 106.5, 100.2, 100.4)])
    const r = readZones(findZones(inside, true).zones, inside, inside.map((b) => b.date))
    expect(r.inside?.kind).toBe('demand')
    expect(r.headline).toBe('Price is inside a demand zone')
  })
  it('says plainly when there is nothing active', () => {
    const none = readZones([], bars, dates)
    expect(none.headline).toBe('No active zones in this history')
    expect(none.body).toContain('That is common')
    expect(readZones([], [], []).headline).toBe('No prices to read')
  })
  it('only ever describes, never advises', () => {
    const t = (readZones(zones, bars, dates).body + readZones(zones, bars, dates).headline).toLowerCase()
    for (const w of ['buy', 'sell now', 'should', 'will ', 'guarantee', 'entry']) expect(t, w).not.toContain(w)
  })
})

describe('the zone chart', () => {
  const bars = seq(quiet(60), upMove(), Array.from({ length: 30 }, () => mk(0, 108, 109, 107, 108)))
  const zones = findZones(bars, true).zones
  it('draws one rectangle per visible zone, behind its own candles, in green for demand', () => {
    const o = buildZoneOption({ bars, zones, start: 0, showBroken: false }) as any
    expect(o.series[0].type).toBe('candlestick')
    expect(o.series[0].data).toHaveLength(bars.length)
    const areas = o.series[0].markArea.data
    expect(areas).toHaveLength(1)
    expect(areas[0]).toHaveLength(2)
    expect(areas[0][0].yAxis).toBeCloseTo(99.6)
    expect(areas[0][1].yAxis).toBeCloseTo(100.6)
    expect(areas[0][0].label.formatter).toContain('Demand zone')
    expect(o.yAxis.min).toBeLessThanOrEqual(99.6)
    expect(o.yAxis.max).toBeGreaterThanOrEqual(109)
  })
  it('hides broken zones unless asked, and marks them as broken when shown', () => {
    const b2 = seq(quiet(60), upMove(), [mk(0, 108, 108.5, 106, 107), mk(0, 107, 107.5, 98, 98.5)], Array.from({ length: 5 }, () => mk(0, 98.5, 99, 97, 98)))
    const z2 = findZones(b2, true).zones
    expect(buildZoneOption({ bars: b2, zones: z2, start: 0, showBroken: false }).series[0].markArea.data).toHaveLength(0)
    const shown = buildZoneOption({ bars: b2, zones: z2, start: 0, showBroken: true }).series[0].markArea.data as any[]
    expect(shown).toHaveLength(1)
    expect(shown[0][0].label.formatter).toContain('(broken)')
  })
  it('does not draw a zone that ended before the window starts, but keeps one still alive', () => {
    const b2 = seq(quiet(60), upMove(), [mk(0, 108, 108.5, 106, 107), mk(0, 107, 107.5, 98, 98.5)], Array.from({ length: 40 }, () => mk(0, 98.5, 99, 97, 98)))
    const z2 = findZones(b2, true).zones
    expect(visibleZones(z2, 70, true)).toHaveLength(0)                           // broke at bar 64, the window starts at 70
    expect(visibleZones(findZones(bars, true).zones, 80, false)).toHaveLength(1) // an active zone is shown whenever it is in range
  })
  it('replays: a zone is not drawn before the strong candle that made it known', () => {
    const early = buildZoneOption({ bars, zones, start: 0, showBroken: false, upTo: 61 }) as any
    expect(early.series[0].markArea.data).toHaveLength(0)
    expect(early.series[0].data).toHaveLength(62)
    expect((buildZoneOption({ bars, zones, start: 0, showBroken: false, upTo: 62 }) as any).series[0].markArea.data).toHaveLength(1)
  })
  it('writes a zone\'s name on the chart only when the zone is wide enough to hold it', () => {
    const wideBars = seq(quiet(60), upMove(), Array.from({ length: 30 }, () => mk(0, 108, 109, 107, 108)))      // the zone runs about 33 candles
    const narrowBars = seq(quiet(60), upMove(), Array.from({ length: 4 }, () => mk(0, 108, 109, 107, 108)))     // about 7 candles
    const lab = (b: Bar[]) => (buildZoneOption({ bars: b, zones: findZones(b, true).zones, start: 0, showBroken: false }) as any).series[0].markArea.data[0][0].label
    expect(lab(wideBars).show).toBe(true)
    expect(lab(narrowBars).show).toBe(false)
  })
  it('keeps a far-off zone from squashing the candles: it is left off the chart but still reported', () => {
    const far = seq(quiet(60).map((b) => ({ ...b, open: 400, high: 401, low: 399, close: 400 })), [mk(0, 400, 400.6, 399.8, 400.2), mk(0, 400.1, 400.5, 399.6, 400.3), mk(0, 400.2, 409, 400, 408.5)], Array.from({ length: 30 }, () => mk(0, 408, 409, 407, 408)))
    const zs = findZones(far, true).zones
    const bottomRows = far.slice(0, 40)
    expect(zs.length).toBeGreaterThan(0)
    // a pretend extra supply zone far above the price
    const farZone = { ...zs[0], kind: 'supply' as const, bottom: 900, top: 920 }
    const withFar = [...zs, farZone]
    expect(drawnZones(far, withFar, 0, false)).not.toContain(farZone)
    const o = buildZoneOption({ bars: far, zones: withFar, start: 0, showBroken: false }) as any
    expect(o.yAxis.max).toBeLessThan(900)                                         // the axis was not stretched to 920
    expect(o.series[0].markArea.data).toHaveLength(drawnZones(far, withFar, 0, false).length)
    expect(REACH).toBeGreaterThan(0)
    expect(bottomRows.length).toBe(40)
  })
  it('a longer label (a broken zone says so) needs a wider zone than a short one, and more candles on screen need more width per label', () => {
    const short = 'Demand zone 99.6 to 100.6', long = 'Demand zone 263.94 to 269.91 (broken)'
    expect(barsNeededFor(long, 126)).toBeGreaterThan(barsNeededFor(short, 126))
    expect(barsNeededFor(short, 500)).toBeGreaterThan(barsNeededFor(short, 60))
    expect(barsNeededFor('x', 1)).toBe(MIN_LABEL_BARS)
    expect(barsNeededFor(long, 0)).toBeGreaterThan(0)
  })
  it('a broken zone too narrow for its long label is drawn without the label', () => {
    const b2 = seq(quiet(60), upMove(), [mk(0, 108, 108.5, 106, 107), mk(0, 107, 107.5, 98, 98.5)], Array.from({ length: 5 }, () => mk(0, 98.5, 99, 97, 98)))
    const z2 = findZones(b2, true).zones
    const lab = (buildZoneOption({ bars: b2, zones: z2, start: 0, showBroken: true }) as any).series[0].markArea.data[0][0].label
    expect(lab.formatter).toContain('(broken)')
    expect(lab.show).toBe(false)                    // the zone is only a few candles wide: the list beside the chart names it instead
  })
  it('windows count back from the last bar and never go negative', () => {
    expect(zoneStart(500, '3M')).toBe(437)
    expect(zoneStart(500, 'All')).toBe(0)
    expect(zoneStart(20, '1Y')).toBe(0)
  })
  it('builds for any amount of data without throwing', () => {
    for (const n of [20, 33, 100]) expect(() => buildZoneOption({ bars: seq(quiet(n)), zones: findZones(seq(quiet(n)), true).zones, start: 0, showBroken: true })).not.toThrow()
  })
})
