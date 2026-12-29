import { describe, expect, it } from 'vitest'
import { bandPolygon, buildPatternOption, chartInputs, windowStart } from './charts/patternModel'
import type { AnalysisResult, ChartPattern } from './types'

const dates = Array.from({ length: 400 }, (_, i) => {
  const d = new Date(Date.UTC(2025, 0, 1 + i))
  return d.toISOString().slice(0, 10)
})

const tri: ChartPattern = {
  id: 'ascending_triangle', name: 'Ascending triangle', status: 'forming', status_label: 'Forming', family: 'trend', band: true, converging: true,
  start_date: dates[300], end_date: dates[399], sessions: 60, touches: 7,
  lines: [
    { role: 'upper', label: 'Resistance', start: { date: dates[300], price: 100 }, end: { date: dates[399], price: 100 } },
    { role: 'lower', label: 'Support line', start: { date: dates[300], price: 80 }, end: { date: dates[399], price: 97.5 } },
  ],
  markers: [], touch_points: [{ date: dates[310], price: 100 }], levels: { upper_now: 100, lower_now: 97.5 },
}

function analysis(n = 400, ohlc = true, vol = true): AnalysisResult {
  const series = dates.slice(0, n).map((date, i) => ({
    date, open: ohlc ? 90 + (i % 5) : null, high: ohlc ? 95 + (i % 5) : null, low: ohlc ? 85 + (i % 5) : null, close: 92 + (i % 5),
    volume: vol ? 1000 + i : null, delivery_pct: null, bulk_cr: null, ma20: null, ma50: null, vol_ratio: null, dd20: null,
  }))
  return { series, meta: { has_ohlc: ohlc, has_volume: vol, symbol: 'T.NS' } } as unknown as AnalysisResult
}

describe('windowStart', () => {
  it('uses the chosen window when the pattern fits inside it', () => {
    expect(windowStart(dates, '6M', null)).toBe(399 - 126 + 1)
    expect(windowStart(dates, 'All', null)).toBe(0)
  })
  it('widens the window so the whole pattern is visible, with a little lead-in', () => {
    const p = { ...tri, start_date: dates[100] }
    expect(windowStart(dates, '3M', p)).toBe(95)
  })
  it('never goes below zero and ignores a start date it cannot find', () => {
    expect(windowStart(dates, '3M', { ...tri, start_date: dates[2] })).toBe(0)
    expect(windowStart(dates, '3M', { ...tri, start_date: '1999-01-01' })).toBe(399 - 63 + 1)
  })
})

describe('bandPolygon', () => {
  it('closes the band between the two lines for a trend pattern', () => {
    const poly = bandPolygon(tri)!
    expect(poly).toHaveLength(4)
    expect(poly[0]).toEqual([dates[300], 100])
    expect(poly[3]).toEqual([dates[300], 80])
  })
  it('has no band for a reversal pattern', () => {
    expect(bandPolygon({ ...tri, band: false })).toBeNull()
  })
})

describe('buildPatternOption', () => {
  it('draws the lines, widens the y axis to include them and keeps the dates on the x axis', () => {
    const a = analysis()
    const inp = chartInputs(a)
    const start = windowStart(inp.dates, '3M', tri)
    const o = buildPatternOption({ ...inp, pattern: tri, start }) as any
    expect(o.xAxis[0].data[0]).toBe(dates[start])
    expect(o.xAxis[0].data.at(-1)).toBe(dates[399])
    const lines = o.series.filter((s: any) => s.type === 'line')
    expect(lines).toHaveLength(2)
    expect(o.series.some((s: any) => s.type === 'custom')).toBe(true)
    expect(o.yAxis[0].min).toBeLessThanOrEqual(80)
    expect(o.yAxis[0].max).toBeGreaterThanOrEqual(100)
  })
  it('works with no pattern, with no volume and with a line-only series', () => {
    const inp = chartInputs(analysis(120, false, false))
    expect(inp.hasOhlc).toBe(false)
    const o = buildPatternOption({ ...inp, pattern: null, start: 0 }) as any
    expect(o.series).toHaveLength(1)
    expect(o.series[0].type).toBe('line')
    expect(o.grid).toHaveLength(1)
  })
  it('colours a break up green and a break down red', () => {
    const inp = chartInputs(analysis())
    const up = buildPatternOption({ ...inp, pattern: { ...tri, status: 'broke_up' }, start: 300 }) as any
    const down = buildPatternOption({ ...inp, pattern: { ...tri, status: 'broke_down' }, start: 300 }) as any
    expect(up.series[1].lineStyle.color).not.toBe(down.series[1].lineStyle.color)
  })
})
