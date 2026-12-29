import type { AnalysisResult, ChartPattern, PatternStatus } from '../types'
import { DOWN, FAINT, INK, MUTED, UP, ACCENT, FONT, tooltipBase } from '../echarts'

/** Window choices for the chart. A pattern is always drawn in full, so the window is widened to include it. */
export type Window = '3M' | '6M' | '1Y' | '2Y' | 'All'
export const WINDOWS: Window[] = ['3M', '6M', '1Y', '2Y', 'All']
const WINDOW_DAYS: Record<Window, number> = { '3M': 63, '6M': 126, '1Y': 252, '2Y': 504, All: Infinity }

/** First bar index to show: the chosen window, pulled earlier if the pattern starts before it, with a little lead-in. */
export function windowStart(dates: string[], win: Window, pattern: ChartPattern | null): number {
  const last = dates.length - 1
  let start = win === 'All' ? 0 : Math.max(0, last - WINDOW_DAYS[win] + 1)
  if (pattern) {
    const i = dates.indexOf(pattern.start_date)
    if (i >= 0) start = Math.min(start, Math.max(0, i - 5))
  }
  return start
}

export const STATUS_TONE: Record<PatternStatus, 'ok' | 'bad' | 'neutral'> = {
  forming: 'neutral', broke_up: 'ok', broke_down: 'bad', confirmed: 'bad',
}

/** Shaded band between the two lines of a trend pattern, as a closed polygon for a custom series. */
export function bandPolygon(p: ChartPattern): [string, number][] | null {
  if (!p.band) return null
  const up = p.lines.find((l) => l.role === 'upper')
  const lo = p.lines.find((l) => l.role === 'lower')
  if (!up || !lo) return null
  return [
    [up.start.date, up.start.price], [up.end.date, up.end.price],
    [lo.end.date, lo.end.price], [lo.start.date, lo.start.price],
  ]
}

const rgba = (hex: string, a: number) => {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`
}
const colorOf = (s: PatternStatus) => (s === 'broke_up' ? UP : s === 'forming' ? ACCENT : DOWN)

export interface PatternChartOptions {
  dates: string[]
  candle: number[][]
  closes: number[]
  volume: (number | null)[]
  ups: boolean[]
  hasOhlc: boolean
  hasVol: boolean
  pattern: ChartPattern | null
  start: number
  /** Compact: smaller fonts and a shorter plot. */
  small?: boolean
}

export function buildPatternOption(o: PatternChartOptions) {
  const { dates, pattern: p, start } = o
  const d = dates.slice(start)
  const px = o.hasOhlc ? o.candle.slice(start) : o.closes.slice(start)
  const lows = o.hasOhlc ? o.candle.slice(start).map((c) => c[2]) : (px as number[])
  const highs = o.hasOhlc ? o.candle.slice(start).map((c) => c[3]) : (px as number[])
  let yMin = Math.min(...lows), yMax = Math.max(...highs)
  if (p) for (const l of p.lines) for (const e of [l.start, l.end]) { yMin = Math.min(yMin, e.price); yMax = Math.max(yMax, e.price) }
  const pad = (yMax - yMin) * 0.08 || 1
  yMin = Math.max(0, Math.floor(yMin - pad)); yMax = Math.ceil(yMax + pad)
  const color = p ? colorOf(p.status) : ACCENT
  const volGrid = o.hasVol
  const axisFont = { color: MUTED, fontSize: 11, fontFamily: FONT }

  const lineSeries: Record<string, unknown>[] = []
  if (p) {
    for (const l of p.lines) {
      lineSeries.push({
        type: 'line', silent: true, symbol: 'none', animation: false, z: 6,
        data: [[l.start.date, l.start.price], [l.end.date, l.end.price]],
        lineStyle: { color, width: 2, type: l.role === 'neckline' ? [6, 4] : 'solid' },
        endLabel: { show: true, formatter: `${l.label} ${l.end.price.toLocaleString('en-IN', { maximumFractionDigits: 2 })}`, color, fontSize: 10.5, fontFamily: FONT, fontWeight: 600, distance: 6 },
      })
    }
    const poly = bandPolygon(p)
    if (poly) {
      lineSeries.push({
        type: 'custom', silent: true, z: 1, animation: false,
        renderItem: (_params: unknown, api: { coord: (v: [string, number]) => number[] }) => ({
          type: 'polygon', shape: { points: poly.map((pt) => api.coord(pt)) },
          style: { fill: rgba(color, 0.08), stroke: 'none' },
        }),
        data: [[poly[0][0], poly[0][1]]], tooltip: { show: false },
      })
    }
    const pts = [...p.touch_points, ...p.markers]
    if (pts.length)
      lineSeries.push({
        type: 'scatter', silent: false, z: 7, symbolSize: 9, animation: false,
        itemStyle: { color: '#fff', borderColor: color, borderWidth: 2 },
        data: pts.map((m) => ({ value: [m.date, m.price], label: 'label' in m ? (m as { label: string }).label : '' })),
        label: { show: p.markers.length > 0, position: 'top', formatter: (q: { data: { label: string } }) => q.data.label, color: INK, fontSize: 10.5, fontFamily: FONT, fontWeight: 600 },
        tooltip: { show: false },
      })
  }

  return {
    animation: false,
    axisPointer: { link: [{ xAxisIndex: 'all' }] },
    tooltip: {
      ...tooltipBase, trigger: 'axis', axisPointer: { type: 'cross', label: { show: false } },
      formatter: (items: { dataIndex: number; seriesType: string }[]) => {
        const it = items.find((x) => x.seriesType === 'candlestick' || x.seriesType === 'line')
        if (!it) return ''
        const i = it.dataIndex + start
        const row = o.hasOhlc ? o.candle[i] : null
        const f = (n: number) => n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
        const body = row ? `O ${f(row[0])}  H ${f(row[3])}  L ${f(row[2])}  C ${f(row[1])}` : `Close ${f(o.closes[i])}`
        return `<div style="padding:8px 10px;font-size:12px"><b>${dates[i]}</b><div style="color:${MUTED}">${body}</div></div>`
      },
    },
    grid: [
      { left: 8, right: 150, top: 12, height: volGrid ? '62%' : '78%', containLabel: true },
      ...(volGrid ? [{ left: 8, right: 150, top: '78%', height: '14%', containLabel: true }] : []),
    ],
    xAxis: [
      { type: 'category', data: d, gridIndex: 0, boundaryGap: true, axisTick: { show: false }, axisLine: { lineStyle: { color: '#cbd5e1' } }, axisLabel: { ...axisFont, show: !volGrid, hideOverlap: true } },
      ...(volGrid ? [{ type: 'category', data: d, gridIndex: 1, boundaryGap: true, axisTick: { show: false }, axisLine: { lineStyle: { color: '#cbd5e1' } }, axisLabel: { ...axisFont, hideOverlap: true } }] : []),
    ],
    yAxis: [
      { type: 'value', gridIndex: 0, scale: true, min: yMin, max: yMax, axisLabel: axisFont, splitLine: { lineStyle: { color: '#eef1f6' } } },
      ...(volGrid ? [{ type: 'value', gridIndex: 1, axisLabel: { show: false }, splitLine: { show: false }, axisTick: { show: false } }] : []),
    ],
    series: [
      o.hasOhlc
        ? { id: 'price', type: 'candlestick', xAxisIndex: 0, yAxisIndex: 0, data: px, barMaxWidth: 12, itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN, borderWidth: 1 } }
        : { id: 'price', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: px, showSymbol: false, lineStyle: { width: 2, color: INK } },
      ...lineSeries.map((s) => ({ ...s, xAxisIndex: 0, yAxisIndex: 0 })),
      ...(volGrid
        ? [{ type: 'bar', xAxisIndex: 1, yAxisIndex: 1, silent: true, barMaxWidth: 10,
            data: o.volume.slice(start).map((v, i) => ({ value: v ?? 0, itemStyle: { color: rgba(o.ups[i + start] ? UP : DOWN, 0.35) } })) }]
        : []),
    ],
  }
}

/** Ready-made inputs from an analysis, shared by the chart and its tests. */
export function chartInputs(r: AnalysisResult) {
  const bars = r.series
  const hasOhlc = r.meta.has_ohlc && bars.some((b) => b.open != null && b.high != null && b.low != null)
  const hasVol = r.meta.has_volume && bars.some((b) => b.volume != null)
  return {
    dates: bars.map((b) => b.date),
    candle: bars.map((b) => [b.open ?? b.close, b.close, b.low ?? b.close, b.high ?? b.close]),
    closes: bars.map((b) => b.close),
    volume: bars.map((b) => b.volume),
    ups: bars.map((b, i) => (hasOhlc && b.open != null ? b.close >= b.open : i === 0 || b.close >= bars[i - 1].close)),
    hasOhlc, hasVol,
  }
}

export { FAINT }
