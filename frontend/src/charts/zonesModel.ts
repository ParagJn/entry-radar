import type { AnalysisResult } from '../types'
import type { Zone } from './zones'

/** EXPERIMENTAL chart for the demand and supply zone widget. It has its own chart and shares nothing with the main chart. */
export type ZoneWindow = '3M' | '6M' | '1Y' | 'All'
export const ZONE_WINDOWS: ZoneWindow[] = ['3M', '6M', '1Y', 'All']
/** Fewest candles a zone must span before its name is written on the chart. */
export const MIN_LABEL_BARS = 22
/** Rough width of the plot and of one character of label text, in pixels. Used to decide whether a zone is wide enough to carry its name. */
const PLOT_PX = 640
const CHAR_PX = 6.6
/** How many candles wide a zone must be to hold `text` without the label spilling out of it. */
export function barsNeededFor(text: string, shownBars: number): number {
  const pxPerBar = PLOT_PX / Math.max(1, shownBars)
  return Math.max(MIN_LABEL_BARS, Math.ceil((text.length * CHAR_PX + 24) / pxPerBar))
}
/** How far outside the candles (as a share of their own price range) a zone may sit and still be drawn. */
export const REACH = 0.6
const WINDOW_DAYS: Record<ZoneWindow, number> = { '3M': 63, '6M': 126, '1Y': 252, All: Infinity }

export const Z = {
  bg: '#ffffff', panel: '#ffffff', line: '#e4e8f0', text: '#334155', faint: '#64748b', ink: '#0f172a',
  up: '#16a34a', down: '#dc2626',
  /** darker greens and reds for text, so the labels stay readable on white */
  upInk: '#15803d', downInk: '#b91c1c',
} as const

export const zoneStart = (n: number, win: ZoneWindow): number => (win === 'All' ? 0 : Math.max(0, n - WINDOW_DAYS[win]))

/** Zones worth drawing for a window: active ones always, and (optionally) broken ones that still overlap what is on screen. */
export function visibleZones(zones: Zone[], start: number, showBroken: boolean): Zone[] {
  return zones.filter((z) => {
    const end = z.brokenIdx ?? Number.POSITIVE_INFINITY
    if (end < start) return false                    // it ended before the window began
    return z.active || showBroken
  })
}

export interface ZoneChartInput {
  bars: AnalysisResult['series']
  zones: Zone[]
  start: number
  showBroken: boolean
  /** Index of the last bar to show (the replay day), or null for all. */
  upTo?: number | null
}

const priceFmt = (v: number) => v.toLocaleString('en-IN', { maximumFractionDigits: 2 })

/** The zones a chart call actually draws, so the list beside it can say which ones are off the chart. */
export function drawnZones(bars: AnalysisResult['series'], zones: Zone[], start: number, showBroken: boolean, upTo?: number | null): Zone[] {
  const last = upTo != null ? Math.min(bars.length - 1, Math.max(0, upTo)) : bars.length - 1
  const shown = bars.slice(start, last + 1)
  if (!shown.length) return []
  const lo = Math.min(...shown.map((b) => b.low ?? b.close)), hi = Math.max(...shown.map((b) => b.high ?? b.close))
  const reach = REACH * (hi - lo || 1)
  return visibleZones(zones, start, showBroken).filter((z) => z.knownIdx <= last && z.top >= lo - reach && z.bottom <= hi + reach)
}

export function buildZoneOption(inp: ZoneChartInput) {
  const { bars, zones, start, showBroken } = inp
  const last = inp.upTo != null ? Math.min(bars.length - 1, Math.max(0, inp.upTo)) : bars.length - 1
  const shown = bars.slice(start, last + 1)
  const dates = shown.map((b) => b.date)
  const candle = shown.map((b) => [b.open ?? b.close, b.close, b.low ?? b.close, b.high ?? b.close])
  const vis = visibleZones(zones, start, showBroken).filter((z) => z.knownIdx <= last)
  let yMin = Math.min(...shown.map((b) => b.low ?? b.close)), yMax = Math.max(...shown.map((b) => b.high ?? b.close))
  // Zones far from the price would squash the candles into a thin strip. Only zones within reach (a share of the price range
  // above and below what is on screen) widen the axis; the others stay listed beside the chart, marked as off the chart.
  const span = yMax - yMin || 1
  const reach = REACH * span
  const drawn = vis.filter((z) => z.top >= yMin - reach && z.bottom <= yMax + reach)
  for (const z of drawn) { yMin = Math.min(yMin, z.bottom); yMax = Math.max(yMax, z.top) }
  const pad = (yMax - yMin) * 0.06 || 1
  yMin = Math.max(0, yMin - pad); yMax += pad

  const areas = drawn.map((z) => {
    const from = Math.max(z.startIdx, start), to = Math.min(z.brokenIdx ?? last, last)
    const demand = z.kind === 'demand'
    const col = demand ? Z.up : Z.down
    const ink = demand ? Z.upInk : Z.downInk
    const live = z.active
    // A label wider than its own zone would spill over the candles. A narrow zone is named in the list beside the chart instead.
    const text = `${demand ? 'Demand zone' : 'Supply zone'} ${priceFmt(z.bottom)} to ${priceFmt(z.top)}${live ? '' : ' (broken)'}`
    const wide = to - from >= barsNeededFor(text, shown.length)
    return [
      {
        name: `${demand ? 'Demand' : 'Supply'} zone`, xAxis: bars[from].date, yAxis: z.bottom,
        itemStyle: { color: live ? (demand ? 'rgba(22,163,74,0.14)' : 'rgba(220,38,38,0.12)') : (demand ? 'rgba(22,163,74,0.06)' : 'rgba(220,38,38,0.05)'), borderColor: col, borderWidth: live ? 1 : 1, borderType: live ? 'solid' : 'dashed', opacity: live ? 1 : 0.7 },
        label: {
          show: wide, position: demand ? 'insideBottomRight' : 'insideTopRight', color: ink, fontSize: 11, fontWeight: 600, distance: 4,
          formatter: text,
          backgroundColor: 'rgba(255,255,255,0.9)', borderColor: col, borderWidth: 1, padding: [2, 7, 2, 7], borderRadius: 6,
        },
      },
      { xAxis: bars[to].date, yAxis: z.top },
    ]
  })

  return {
    animation: false,
    backgroundColor: Z.bg,
    textStyle: { fontFamily: "'IBM Plex Sans', sans-serif" },
    grid: { left: 8, right: 64, top: 14, bottom: 30, containLabel: false },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'cross', crossStyle: { color: '#94a3b8', type: 'dashed' }, label: { backgroundColor: Z.ink, color: '#ffffff' } },
      backgroundColor: Z.panel, borderColor: Z.line, borderWidth: 1, padding: 0, confine: true, textStyle: { color: Z.ink }, extraCssText: 'box-shadow:0 8px 28px rgba(15,23,42,.12);border-radius:10px;',
      formatter: (items: { dataIndex: number }[] | { dataIndex: number }) => {
        const it = (Array.isArray(items) ? items : [items])[0]
        const b = shown[it?.dataIndex ?? -1]
        if (!b) return ''
        const row = (k: string, v: string) => `<div style="display:flex;justify-content:space-between;gap:18px"><span style="color:${Z.faint}">${k}</span><span>${v}</span></div>`
        return `<div style="padding:8px 10px;font-size:12px;line-height:1.5;color:${Z.ink}"><b>${b.date}</b>${row('Open', priceFmt(b.open ?? b.close))}${row('High', priceFmt(b.high ?? b.close))}${row('Low', priceFmt(b.low ?? b.close))}${row('Close', priceFmt(b.close))}</div>`
      },
    },
    xAxis: { type: 'category', data: dates, boundaryGap: true, axisLine: { lineStyle: { color: Z.line } }, axisTick: { show: false }, axisLabel: { color: Z.faint, fontSize: 11, hideOverlap: true } },
    yAxis: { type: 'value', position: 'right', scale: true, min: Math.floor(yMin), max: Math.ceil(yMax), axisLabel: { color: Z.faint, fontSize: 11, formatter: (v: number) => priceFmt(v) }, axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: '#eef1f6' } } },
    series: [{
      type: 'candlestick', data: candle, barMaxWidth: 9,
      itemStyle: { color: Z.up, color0: Z.down, borderColor: Z.up, borderColor0: Z.down },
      markArea: { silent: true, animation: false, data: areas, emphasis: { disabled: true } },
    }],
  }
}
