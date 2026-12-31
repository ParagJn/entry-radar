import { describe, expect, it } from 'vitest'
import { baseOption, buildModel, chartHeight, buildSeries, tooltipHtml, CHART_H } from './charts/mainModel'
import { computeSupplyDemand, readingAt, readingText, splitDay, SD } from './charts/supplyDemand'
import type { AnalysisResult, Bar } from './types'
import sample from './fixtures/sample.json'
import csv from './fixtures/sample-csv.json'

const bar = (i: number, o: Partial<Bar> = {}): Bar => ({
  date: new Date(Date.UTC(2026, 0, 1 + i)).toISOString().slice(0, 10), open: 100, high: 110, low: 90, close: 100, volume: 1000,
  delivery_pct: null, bulk_cr: null, ma20: null, ma50: null, vol_ratio: null, dd20: null, ...o,
})
const series = (n: number, f: (i: number) => Partial<Bar> = () => ({})) => Array.from({ length: n }, (_, i) => bar(i, f(i)))

describe('splitDay', () => {
  it('gives buyers the part of the range the close reached', () => {
    expect(splitDay(100, 110, 90, 110, 1000, 100)).toEqual([1000, 0])         // closed on the high: all buying
    expect(splitDay(100, 110, 90, 90, 1000, 100)).toEqual([0, 1000])          // closed on the low: all selling
    const [d, s] = splitDay(100, 110, 90, 105, 1000, 100)!                      // three quarters of the way up
    expect(d).toBeCloseTo(750)
    expect(s).toBeCloseTo(250)
  })
  it('always adds back up to the day\'s volume', () => {
    for (const c of [90, 93.3, 100, 107.1, 110]) { const [d, s] = splitDay(100, 110, 90, c, 12345, 100)!; expect(d + s).toBeCloseTo(12345, 6) }
  })
  it('pulls a close that sits outside its own range back inside rather than inventing volume', () => {
    expect(splitDay(100, 110, 90, 130, 1000, 100)).toEqual([1000, 0])
    expect(splitDay(100, 110, 90, 70, 1000, 100)).toEqual([0, 1000])
  })
  it('judges a day with no range (a locked circuit) by direction against the previous close', () => {
    expect(splitDay(105, 105, 105, 105, 500, 100)).toEqual([500, 0])           // locked up
    expect(splitDay(95, 95, 95, 95, 500, 100)).toEqual([0, 500])               // locked down
    expect(splitDay(100, 100, 100, 100, 500, 100)).toEqual([250, 250])         // unchanged
    expect(splitDay(100, 100, 100, 100, 500, null)).toEqual([250, 250])        // nothing to compare with: no claim either way
  })
  it('gives nothing for data it cannot trust', () => {
    for (const bad of [[100, 90, 110, 100, 1000], [100, null, 90, 100, 1000], [100, 110, null, 100, 1000], [100, 110, 90, null, 1000], [100, 110, 90, 100, null],
      [100, 110, 90, 100, -5], [100, NaN, 90, 100, 1000], [100, 110, 90, Infinity, 1000], [100, 110, 90, 100, NaN]] as const)
      expect(splitDay(bad[0], bad[1], bad[2], bad[3], bad[4], 100), JSON.stringify(bad)).toBeNull()
  })
  it('allows a zero-volume day (it just adds nothing)', () => {
    expect(splitDay(100, 110, 90, 105, 0, 100)).toEqual([0, 0])
  })
})

describe('computeSupplyDemand', () => {
  it('says plainly why it is not available', () => {
    expect(computeSupplyDemand(series(40), false, true)).toMatchObject({ available: false, reason: expect.stringContaining('no high and low') })
    expect(computeSupplyDemand(series(40), true, false)).toMatchObject({ available: false, reason: expect.stringContaining('no volume') })
    expect(computeSupplyDemand(series(5), true, true)).toMatchObject({ available: false, reason: expect.stringContaining('Too few') })
    expect(computeSupplyDemand([], true, true).available).toBe(false)
  })
  it('keeps every array the same length as the bars, with gaps rather than zeros where a day cannot be judged', () => {
    const bars = series(40, (i) => (i === 12 ? { volume: null } : i === 13 ? { high: null } : {}))
    const sd = computeSupplyDemand(bars, true, true)
    expect(sd.available).toBe(true)
    expect([sd.demand.length, sd.supply.length, sd.share.length]).toEqual([40, 40, 40])
    expect(sd.demand[12]).toBeNull()
    expect(sd.supply[13]).toBeNull()
    expect(sd.demand[14]).not.toBeNull()
  })
  it('gives no share until enough days are in the window', () => {
    const sd = computeSupplyDemand(series(40), true, true)
    expect(sd.share[SD.minDays - 2]).toBeNull()
    expect(sd.share[SD.minDays - 1]).not.toBeNull()
  })
  it('reads 100% when every close is on the high, 0% on the low, and 50% when balanced', () => {
    expect(computeSupplyDemand(series(40, () => ({ close: 110 })), true, true).share[39]).toBeCloseTo(100)
    expect(computeSupplyDemand(series(40, () => ({ close: 90 })), true, true).share[39]).toBeCloseTo(0)
    expect(computeSupplyDemand(series(40, () => ({ close: 100 })), true, true).share[39]).toBeCloseTo(50)
  })
  it('weights a heavy day more than a quiet one', () => {
    const bars = series(40, (i) => (i === 39 ? { close: 90, volume: 100000 } : { close: 110, volume: 1000 }))
    const share = computeSupplyDemand(bars, true, true).share[39]!
    expect(share).toBeCloseTo((19 * 1000) / (19 * 1000 + 100000) * 100, 6)      // 19,000 buying against 100,000 selling
    expect(share).toBeLessThan(20)                                                // an unweighted count of days would say 95%
  })
  it('uses only days up to the one asked about (so replay is honest)', () => {
    const bars = series(60, (i) => ({ close: 90 + (i % 21), volume: 1000 + i }))
    const full = computeSupplyDemand(bars, true, true)
    for (const n of [25, 40, 59]) {
      const cut = computeSupplyDemand(bars.slice(0, n + 1), true, true)
      expect(cut.share[n]).toBeCloseTo(full.share[n]!, 9)
      expect(cut.demand[n]).toBe(full.demand[n])
    }
  })
  it('copes with a whole run of locked-limit days', () => {
    const bars = series(40, (i) => { const p = 100 + i; return { open: p, high: p, low: p, close: p } })
    const sd = computeSupplyDemand(bars, true, true)
    expect(sd.available).toBe(true)
    expect(sd.share[39]).toBeCloseTo(100)         // every day closed above the one before
  })
})

describe('readingAt and readingText', () => {
  const bars = series(80, (i) => ({ close: i < 40 ? 108 : 92 }))                       // buyers first, then sellers
  const sd = computeSupplyDemand(bars, true, true)
  it('calls demand ahead, supply ahead or balanced, and never claims more than 20 sessions', () => {
    expect(readingAt(sd, 39)).toMatchObject({ lean: 'demand' })
    expect(readingAt(sd, 79)).toMatchObject({ lean: 'supply' })
    expect(readingAt(computeSupplyDemand(series(40, () => ({ close: 100 })), true, true), 39)).toMatchObject({ lean: 'balanced', demandPct: 50 })
  })
  it('says whether demand is gaining or fading against the 20 sessions before', () => {
    expect(readingAt(sd, 55)).toMatchObject({ trend: 'fading' })
    expect(readingAt(sd, 55)!.change!).toBeLessThan(-SD.steadyPts)
    expect(readingAt(sd, 79)).toMatchObject({ trend: 'steady' })                      // selling for 40 days running: no change on the window before
    const rise = computeSupplyDemand(series(80, (i) => ({ close: i < 40 ? 92 : 108 })), true, true)
    expect(readingAt(rise, 55)).toMatchObject({ trend: 'gaining' })
    expect(readingAt(rise, 55)!.change!).toBeGreaterThan(SD.steadyPts)
    expect(readingAt(rise, 79)).toMatchObject({ trend: 'steady' })                   // strong for 40 days running: no change on the window before
    expect(readingAt(sd, 12)!.trend).toBe('unknown')                                   // no earlier window to compare with
  })
  it('has no reading where it has no data', () => {
    expect(readingAt(sd, 3)).toBeNull()
    expect(readingAt(sd, -1)).toBeNull()
    expect(readingAt(sd, 999)).toBeNull()
    expect(readingAt(computeSupplyDemand([], true, true), 0)).toBeNull()
  })
  it('writes plain words that describe the past and never advise', () => {
    const t = readingText(readingAt(sd, 55)!)
    expect(t).toContain('Supply has the upper hand')
    expect(t).toContain('last 20 sessions')
    expect(t).toMatch(/fallen \d+ points/)
    for (const w of ['buy now', 'sell now', 'should', 'will rise', 'will fall', 'guarantee']) expect(t.toLowerCase()).not.toContain(w)
  })
})

describe('the chart with the pane', () => {
  const model = buildModel(sample as unknown as AnalysisResult)
  it('the demo data supports the pane, with a figure for most days', () => {
    expect(model.sd.available).toBe(true)
    expect(model.sd.share.filter((v) => v != null).length).toBeGreaterThan(model.dates.length - SD.minDays)
  })
  it('adds a third grid with two extra axes only when the pane is on, and grows the chart by the pane\'s height', () => {
    const off = baseOption(model, () => null) as any
    const on = baseOption(model, () => null, { sd: true }) as any
    expect(off.grid).toHaveLength(2)
    expect(on.grid).toHaveLength(3)
    expect(on.yAxis).toHaveLength(off.yAxis.length + 2)
    expect(on.xAxis).toHaveLength(off.xAxis.length + 1)
    expect(chartHeight(false)).toBe(CHART_H)
    expect(chartHeight(true)).toBeGreaterThan(CHART_H)
    const bottom = (g: any) => g.top + g.height
    expect(on.grid[2].top).toBeGreaterThan(bottom(on.grid[1]))                               // below volume with a gap, never overlapping
    expect(bottom(on.grid[2])).toBeLessThan(chartHeight(true) - 26)                          // and clear of the zoom slider at the bottom
    expect(on.grid[0]).toEqual(off.grid[0])
    expect(on.grid[1]).toEqual(off.grid[1])      // price and volume do not move
  })
  it('the zoom slider and the time axis cover all three panes so they zoom together', () => {
    const on = baseOption(model, () => null, { sd: true }) as any
    expect(on.dataZoom[0].xAxisIndex).toEqual([0, 1, 2])
    expect(on.dataZoom[1].xAxisIndex).toEqual([0, 1, 2])
    expect(on.xAxis[2].axisLabel.show).not.toBe(false)
    expect(on.xAxis[1].axisLabel.show).toBe(false)
  })
  it('formats the cross-hair labels on the pane\'s two axes instead of showing raw numbers', () => {
    const on = baseOption(model, () => null, { sd: true }) as any
    const left = on.yAxis[2].axisPointer.label.formatter, right = on.yAxis[3].axisPointer.label.formatter
    expect(left({ value: 51785746.98 })).toBe('518L')
    expect(left({ value: -2500 })).toBe('3K')
    expect(right({ value: 67.86 })).toBe('68%')
  })
  it('keeps a zoom window across a rebuild, clamped to the data', () => {
    const z = baseOption(model, () => null, { sd: true, zoom: { startValue: 120, endValue: 300 } }) as any
    expect(z.dataZoom[0]).toMatchObject({ startValue: 120, endValue: 300 })
    expect(z.dataZoom[1]).toMatchObject({ startValue: 120, endValue: 300 })
    const wild = baseOption(model, () => null, { zoom: { startValue: -50, endValue: 99999 } }) as any
    expect(wild.dataZoom[0].startValue).toBe(0)
    expect(wild.dataZoom[0].endValue).toBe(model.last)
    expect((baseOption(model, () => null, { zoom: { startValue: NaN, endValue: 5 } as any }) as any).dataZoom[0].startValue).toBeUndefined()
  })
  const ids = (n: number | null, on = true) => (buildSeries(model, { reveal: n, showMA: true, showLevels: true, showFlags: true, showBreakouts: true, showSd: on, span: ['a', 'b'] }) as any[]).map((s) => s.id)
  it('draws the three pane series only when on, and only up to the replay day', () => {
    expect(ids(null)).toEqual(expect.arrayContaining(['sd-demand', 'sd-supply', 'sd-share']))
    expect(ids(null, false)).not.toContain('sd-demand')
    const part = (buildSeries(model, { reveal: 100, showMA: true, showLevels: true, showFlags: true, showBreakouts: true, showSd: true, span: ['a', 'b'] }) as any[]).find((s) => s.id === 'sd-demand')
    expect(part.data).toHaveLength(101)
  })
  it('puts selling below zero and buying above, so the two bars of a day never cover each other', () => {
    const ser = buildSeries(model, { reveal: null, showMA: true, showLevels: true, showFlags: true, showBreakouts: true, showSd: true, span: ['a', 'b'] }) as any[]
    const dem = ser.find((s) => s.id === 'sd-demand').data, sup = ser.find((s) => s.id === 'sd-supply').data
    for (let i = 0; i < dem.length; i++) { if (dem[i] !== '-') expect(dem[i]).toBeGreaterThanOrEqual(0); if (sup[i] !== '-') expect(sup[i]).toBeLessThanOrEqual(0) }
  })
  it('adds the day\'s estimated split to the tooltip, labelled as an estimate, and omits it when off', () => {
    const html = tooltipHtml(model, model.dates[200], model.last)
    expect(html).toMatch(/Buying \/ selling \(estimate\)/)
    expect(html).toMatch(/\d+% \/ \d+%/)
    const none = buildModel({ ...(sample as unknown as AnalysisResult), series: (sample as any).series.map((b: any) => ({ ...b, volume: null })), meta: { ...(sample as any).meta, has_volume: false } })
    expect(none.sd.available).toBe(false)
    expect(tooltipHtml(none, none.dates[200], none.last)).not.toMatch(/estimate/)
  })
  it('does nothing at all for data without volume or without a high and low, and the chart still builds', () => {
    const noVol = buildModel({ ...(sample as unknown as AnalysisResult), meta: { ...(sample as any).meta, has_volume: false } })
    const line = buildModel({ ...(sample as unknown as AnalysisResult), series: (sample as any).series.map((b: any) => ({ ...b, open: null, high: null, low: null })), meta: { ...(sample as any).meta, has_ohlc: false } })
    for (const m of [noVol, line]) {
      expect(m.sd.available).toBe(false)
      expect((baseOption(m, () => null, { sd: true }) as any).grid.length).toBeLessThanOrEqual(2)       // asking for the pane on unusable data adds nothing
    }
  })
  it('works on the CSV demo too', () => {
    const m = buildModel(csv as unknown as AnalysisResult)
    expect(() => baseOption(m, () => null, { sd: m.sd.available })).not.toThrow()
  })
})
