// ECharts option builders for the Backtest Lab. Pure functions of the (normalised) response, no React.
import { ACCENT, BODY, DOWN, FAINT, INK, LINE, MUTED, UP, tooltipBase } from '../echarts'
import { escapeHtml, fmtDate, fmtPct } from '../lib'
import { cleanLabel, EXIT_ORDER, fmtAxisValue, SOLD_LABEL } from '../lab'
import type { LabEquityRow, LabSensitivity, LabTrade } from '../types'

const FONT = "'IBM Plex Sans', sans-serif"
const axisLabel = { color: MUTED, fontSize: 11, fontFamily: FONT }

/** Colours for why a trade ended. Green and red are kept for up and down, so the other two reasons get their own hues. */
export const EXIT_COLOR: Record<string, string> = { target: UP, stop: DOWN, trail: '#b45309', time: '#64748b' }
export const BOUGHT_COLOR = '#15803d'

const dec = (n: number | null | undefined, d = 1) => (n == null || !Number.isFinite(n) ? '\u2013' : n.toFixed(d))

export interface EquityModel {
  dates: string[]
  strategy: (number | null)[]
  hold: (number | null)[]
  drop: (number | null)[]
  /** Names of the legend entries that have data. */
  legend: string[]
}

export function equityModel(equity: LabEquityRow[], trades: LabTrade[]): EquityModel & {
  entries: [string, number][]
  exits: Record<string, [string, number][]>
  byDate: Map<string, string[]>
} {
  const dates = equity.map((e) => e.date)
  const index = new Map(dates.map((d, i) => [d, i]))
  const strategy = equity.map((e) => e.strategy)
  const hold = equity.map((e) => e.buy_hold)
  const drop = equity.map((e) => (e.drawdown_pct == null ? null : -Math.abs(e.drawdown_pct)))
  const entries: [string, number][] = []
  const exits: Record<string, [string, number][]> = {}
  const byDate = new Map<string, string[]>()
  const note = (d: string, s: string) => byDate.set(d, [...(byDate.get(d) ?? []), s])
  for (const t of trades) {
    if (!t.taken) continue
    const ei = index.get(t.entry_date)
    const xi = index.get(t.exit_date)
    if (ei != null && strategy[ei] != null) {
      entries.push([t.entry_date, strategy[ei] as number])
      note(t.entry_date, `Bought ${escapeHtml(t.rule)}`)
    }
    if (xi != null && strategy[xi] != null) {
      const k = t.exit_reason in SOLD_LABEL ? t.exit_reason : 'time'
      ;(exits[k] ??= []).push([t.exit_date, strategy[xi] as number])
      note(t.exit_date, `${SOLD_LABEL[k]} ${escapeHtml(t.rule)} (${fmtPct(t.ret_pct)})`)
    }
  }
  const legend = ['Strategy', 'Buy and hold', 'Drop from peak']
  if (entries.length) legend.push('Bought')
  for (const k of EXIT_ORDER) if (exits[k]?.length) legend.push(SOLD_LABEL[k])
  return { dates, strategy, hold, drop, legend, entries, exits, byDate }
}

/** Strategy vs buy and hold (top), drop from peak (small grid below), trade markers, zoom slider. */
export function equityOption(equity: LabEquityRow[], trades: LabTrade[]) {
  const m = equityModel(equity, trades)
  const scatter = (name: string, data: [string, number][], symbol: string, color: string, size: number, rotate = 0) => ({
    name, type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data, symbol, symbolSize: size, symbolRotate: rotate,
    itemStyle: { color, borderColor: '#ffffff', borderWidth: 1.5 }, z: 5, silent: true,
  })
  const markers = [
    ...(m.entries.length ? [scatter('Bought', m.entries, 'triangle', BOUGHT_COLOR, 11)] : []),
    ...EXIT_ORDER.filter((k) => m.exits[k]?.length).map((k) => scatter(SOLD_LABEL[k], m.exits[k], 'circle', EXIT_COLOR[k], 9)),
  ]
  const xAxis = (gi: number, show: boolean) => ({
    type: 'category', data: m.dates, gridIndex: gi, boundaryGap: false,
    axisLine: { lineStyle: { color: '#cbd5e1' } }, axisTick: { show: false }, splitLine: { show: false },
    axisLabel: show ? { ...axisLabel, hideOverlap: true } : { show: false },
    axisPointer: { label: { show: show } },
  })
  return {
    animation: false,
    backgroundColor: '#ffffff',
    textStyle: { fontFamily: FONT },
    legend: {
      type: 'plain', top: 0, left: 8, itemWidth: 16, itemHeight: 8, itemGap: 14,
      textStyle: { color: BODY, fontSize: 12, fontFamily: FONT }, data: m.legend,
      selected: { 'Drop from peak': true },
    },
    grid: [
      { left: 52, right: 16, top: 40, height: '50%' },
      { left: 52, right: 16, top: '72%', height: '12%' },
    ],
    xAxis: [xAxis(0, false), xAxis(1, true)],
    yAxis: [
      {
        type: 'value', gridIndex: 0, scale: true, axisLabel: { ...axisLabel, formatter: (v: number) => String(Math.round(v)) },
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: '#eef1f6' } },
      },
      {
        type: 'value', gridIndex: 1, max: 0, splitNumber: 2, axisLabel: { ...axisLabel, formatter: (v: number) => `${Math.round(v)}%` },
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { lineStyle: { color: '#eef1f6' } },
      },
    ],
    axisPointer: { link: [{ xAxisIndex: 'all' }], snap: true, lineStyle: { color: FAINT, type: 'dashed' }, label: { backgroundColor: INK, color: '#fff', fontSize: 11 } },
    tooltip: {
      ...tooltipBase,
      trigger: 'axis',
      axisPointer: { type: 'line' },
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as { axisValue?: string; dataIndex?: number; seriesName?: string }[]
        const date = arr[0]?.axisValue
        if (!date) return ''
        const i = m.dates.indexOf(date)
        if (i < 0) return ''
        const row = (k: string, v: string, c: string) =>
          `<div style="display:flex;justify-content:space-between;gap:18px"><span style="color:${MUTED}">${k}</span><span style="color:${c};font-variant-numeric:tabular-nums;font-weight:600">${v}</span></div>`
        const events = (m.byDate.get(date) ?? [])
          .map((s) => `<div style="margin-top:2px;color:${BODY}">${s}</div>`)
          .join('')
        return `<div style="padding:9px 11px;font-size:12px;line-height:1.5;min-width:190px">
          <div style="font-weight:600;color:${INK};margin-bottom:4px">${escapeHtml(fmtDate(date))}</div>
          ${row('Strategy', dec(m.strategy[i]), ACCENT)}
          ${row('Buy and hold', dec(m.hold[i]), INK)}
          ${row('Drop from peak', m.drop[i] == null ? '\u2013' : `${dec(m.drop[i])}%`, DOWN)}
          ${events ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid ${LINE}">${events}</div>` : ''}
        </div>`
      },
    },
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], zoomOnMouseWheel: true, moveOnMouseMove: true, minValueSpan: 15 },
      {
        type: 'slider', xAxisIndex: [0, 1], height: 24, bottom: 6, left: 52, right: 16, brushSelect: false,
        borderColor: LINE, backgroundColor: '#f8fafc', fillerColor: 'rgba(58,79,215,0.12)',
        dataBackground: { lineStyle: { color: '#cbd5e1' }, areaStyle: { color: 'rgba(148,163,184,0.18)' } },
        selectedDataBackground: { lineStyle: { color: ACCENT }, areaStyle: { color: 'rgba(58,79,215,0.15)' } },
        handleStyle: { color: '#fff', borderColor: ACCENT }, moveHandleStyle: { color: ACCENT }, textStyle: { color: MUTED, fontSize: 11 },
      },
    ],
    series: [
      { name: 'Buy and hold', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: m.hold, showSymbol: false, connectNulls: true, lineStyle: { width: 1.6, color: '#64748b', type: [6, 3] }, itemStyle: { color: '#64748b' }, z: 2 },
      { name: 'Strategy', type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: m.strategy, showSymbol: false, connectNulls: true, lineStyle: { width: 2, color: ACCENT }, itemStyle: { color: ACCENT }, z: 3 },
      {
        name: 'Drop from peak', type: 'line', xAxisIndex: 1, yAxisIndex: 1, data: m.drop, showSymbol: false, connectNulls: true,
        lineStyle: { width: 1, color: 'rgba(220,38,38,0.55)' }, itemStyle: { color: 'rgba(220,38,38,0.55)' }, areaStyle: { color: 'rgba(220,38,38,0.14)' },
      },
      ...markers,
    ],
  }
}

/** Trailing stop (x) by time stop (y). Green is a positive median, red a negative one, grey about zero. */
export function heatmapOption(s: LabSensitivity) {
  const xi = new Map(s.x_values.map((v, i) => [v, i]))
  const yi = new Map(s.y_values.map((v, i) => [v, i]))
  const data: { value: [number, number, number]; n: number; win: number | null; thin: boolean }[] = []
  let maxAbs = 1
  for (const c of s.cells) {
    const x = xi.get(c.x)
    const y = yi.get(c.y)
    if (x == null || y == null || c.median_ret == null) continue
    maxAbs = Math.max(maxAbs, Math.abs(c.median_ret))
    data.push({ value: [x, y, c.median_ret], n: c.n, win: c.win_rate, thin: c.n < 3 })
  }
  const lim = Math.ceil(maxAbs)
  return {
    animation: false,
    backgroundColor: '#ffffff',
    textStyle: { fontFamily: FONT },
    grid: { left: 78, right: 16, top: 12, bottom: 96 },
    tooltip: {
      ...tooltipBase,
      trigger: 'item',
      formatter: (p: { data?: { value: [number, number, number]; n: number; win: number | null; thin: boolean } }) => {
        const d = p.data
        if (!d) return ''
        const [x, y, v] = d.value
        const line = (k: string, val: string) =>
          `<div style="display:flex;justify-content:space-between;gap:16px"><span style="color:${MUTED}">${k}</span><span style="font-variant-numeric:tabular-nums;font-weight:600;color:${INK}">${val}</span></div>`
        return `<div style="padding:9px 11px;font-size:12px;line-height:1.5;min-width:180px">
          <div style="font-weight:600;color:${INK};margin-bottom:4px">${escapeHtml(cleanLabel(s.x_label))} ${escapeHtml(fmtAxisValue(s.x_label, s.x_values[x]))}, ${escapeHtml(cleanLabel(s.y_label))} ${escapeHtml(fmtAxisValue(s.y_label, s.y_values[y]))}</div>
          ${line('Median return', fmtPct(v))}
          ${line('Win rate', d.win == null ? '\u2013' : `${Math.round(d.win * 100)}%`)}
          ${line('Trades', String(d.n))}
          ${d.thin ? `<div style="margin-top:4px;color:#92400e">Very few trades. Do not trust this cell.</div>` : ''}
        </div>`
      },
    },
    xAxis: {
      type: 'category', data: s.x_values.map((v) => fmtAxisValue(s.x_label, v)), splitArea: { show: false },
      name: s.x_label, nameLocation: 'middle', nameGap: 30, nameTextStyle: { color: BODY, fontSize: 12, fontFamily: FONT },
      axisLine: { lineStyle: { color: '#cbd5e1' } }, axisTick: { show: false }, axisLabel: { ...axisLabel, fontSize: 12 },
    },
    yAxis: {
      type: 'category', data: s.y_values.map((v) => fmtAxisValue(s.y_label, v)), splitArea: { show: false },
      name: s.y_label, nameLocation: 'middle', nameGap: 52, nameTextStyle: { color: BODY, fontSize: 12, fontFamily: FONT },
      axisLine: { lineStyle: { color: '#cbd5e1' } }, axisTick: { show: false }, axisLabel: { ...axisLabel, fontSize: 12 },
    },
    visualMap: {
      type: 'continuous', min: -lim, max: lim, dimension: 2, calculable: false, orient: 'horizontal',
      left: 'center', bottom: 6, itemWidth: 14, itemHeight: 200, precision: 1,
      text: ['Gains', 'Losses'], textStyle: { color: BODY, fontSize: 12, fontFamily: FONT },
      formatter: (v: number) => `${v > 0 ? '+' : ''}${Number(v).toFixed(0)}%`,
      inRange: { color: ['#f2a7a7', '#f1f5f9', '#8fd3a8'] },
    },
    series: [
      {
        name: 'Median return', type: 'heatmap', data,
        itemStyle: { borderColor: '#ffffff', borderWidth: 3, borderRadius: 4 },
        label: {
          show: true, color: INK, fontSize: 12, fontWeight: 600, fontFamily: FONT,
          formatter: (p: { data?: { value: [number, number, number]; thin: boolean } }) => {
            const v = p.data?.value?.[2]
            return v == null ? '' : `${v > 0 ? '+' : ''}${v.toFixed(1)}%`
          },
        },
        emphasis: { itemStyle: { borderColor: INK, borderWidth: 2 } },
      },
    ],
  }
}
