import type { AnalysisResult, Bar, Flag, FlagType, Levels, TimelineRow } from '../types'
import { alignTimeline, FLAG_META } from '../lib'
import { ACCENT, BODY, DOWN, FAINT, INK, MUTED, UP } from '../echarts'
import { findBreakouts, outcomeOf, upTo as breakoutsUpTo, type Breakout } from './breakouts'
import { computeSupplyDemand, type SupplyDemand } from './supplyDemand'

export interface ScatterPt {
  idx: number
  value: [string, number]
  symbolOffset: [number, number]
  flag: Flag
}

export interface ChartModel {
  key: string
  dates: string[]
  index: Map<string, number>
  bars: Bar[]
  hasOhlc: boolean
  hasVol: boolean
  candle: number[][]
  closes: number[]
  ma20: (number | null)[]
  ma50: (number | null)[]
  vol: { value: number; itemStyle: Record<string, unknown> }[]
  flagPts: Record<FlagType, ScatterPt[]>
  flagsByIdx: Map<number, Flag[]>
  timeline: (TimelineRow | null)[]
  breakouts: Breakout[]
  /** Estimated buying and selling pressure per day (see supplyDemand.ts). */
  sd: SupplyDemand
  levels: Levels
  yMin: number
  yMax: number
  last: number
}

export const FLAG_TYPES = Object.keys(FLAG_META) as FlagType[]

const rgba = (hex: string, a: number) => {
  const n = parseInt(hex.slice(1), 16)
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`
}

export function buildModel(r: AnalysisResult): ChartModel {
  const bars = r.series
  const dates = bars.map((b) => b.date)
  const index = new Map(dates.map((d, i) => [d, i]))
  const hasOhlc = r.meta.has_ohlc && bars.some((b) => b.open != null && b.high != null && b.low != null)
  const hasVol = r.meta.has_volume && bars.some((b) => b.volume != null)

  const flagsByIdx = new Map<number, Flag[]>()
  for (const f of r.flags) {
    const i = index.get(f.date)
    if (i == null) continue
    flagsByIdx.set(i, [...(flagsByIdx.get(i) ?? []), f])
  }

  const candle = bars.map((b) => [b.open ?? b.close, b.close, b.low ?? b.close, b.high ?? b.close])
  const flagPts = Object.fromEntries(FLAG_TYPES.map((t) => [t, [] as ScatterPt[]])) as Record<FlagType, ScatterPt[]>
  const above = new Map<number, number>()
  const below = new Map<number, number>()
  for (const f of r.flags) {
    const i = index.get(f.date)
    if (i == null) continue
    const meta = FLAG_META[f.type]
    if (!meta) continue
    const b = bars[i]
    const m = meta.above ? above : below
    const k = m.get(i) ?? 0
    m.set(i, k + 1)
    const y = meta.above ? (b.high ?? b.close) : (b.low ?? b.close)
    const off = meta.above ? -13 - 15 * k : 13 + 15 * k
    flagPts[f.type].push({ idx: i, value: [f.date, y], symbolOffset: [0, off], flag: f })
  }
  for (const t of FLAG_TYPES) flagPts[t].sort((a, b) => a.idx - b.idx)

  const vol = bars.map((b, i) => {
    const up = hasOhlc && b.open != null ? b.close >= b.open : i === 0 || b.close >= bars[i - 1].close
    const base = up ? UP : DOWN
    const fl = flagsByIdx.get(i)
    const hit = fl && fl.length ? FLAG_META[fl[0].type]?.color ?? ACCENT : null
    return {
      value: b.volume ?? 0,
      itemStyle: hit
        ? { color: rgba(base, 0.95), borderColor: hit, borderWidth: 2, borderRadius: [2, 2, 0, 0] }
        : { color: rgba(base, 0.4), borderRadius: [2, 2, 0, 0] },
    }
  })

  const lows = bars.map((b) => b.low ?? b.close)
  const highs = bars.map((b) => b.high ?? b.close)
  let yMin = Math.min(...lows)
  let yMax = Math.max(...highs)
  if (r.levels.ceiling) yMax = Math.max(yMax, r.levels.ceiling.price)
  const pad = (yMax - yMin) * 0.06 || 1
  yMin = Math.max(0, Math.floor(yMin - pad))
  yMax = Math.ceil(yMax + pad)

  return {
    key: `${r.meta.symbol}|${r.meta.start}|${r.meta.end}|${r.meta.n_days}|${r.meta.source}`,
    dates, index, bars, hasOhlc, hasVol, candle,
    closes: bars.map((b) => b.close),
    ma20: bars.map((b) => b.ma20),
    ma50: bars.map((b) => b.ma50),
    vol, flagPts, flagsByIdx,
    timeline: alignTimeline(bars, r.timeline),
    breakouts: findBreakouts(bars),
    sd: computeSupplyDemand(bars, hasOhlc, hasVol),
    levels: r.levels,
    yMin, yMax,
    last: bars.length - 1,
  }
}

export interface DynState {
  /** null = full chart (not replaying) */
  reveal: number | null
  showMA: boolean
  showLevels: boolean
  showFlags: boolean
  showBreakouts: boolean
  /** The supply and demand pane is on (and available). */
  showSd: boolean
  /** visible span (dates) used to size the shaded bands */
  span: [string, string]
}

const slice = <T,>(a: T[], n: number) => a.slice(0, n + 1)

/** Fixed chart height (px). The label layout below needs it to turn prices into pixel rows. */
export const CHART_H = 560
/** The supply and demand pane sits under the volume pane: a gap, then the pane. Price and volume keep their pixel positions either way. */
const SD_GAP = 18
const SD_PANE_H = 112
export const chartHeight = (sd: boolean): number => CHART_H + (sd ? SD_GAP + SD_PANE_H : 0)
const GRID_TOP = 14
const GRID_BOTTOM_NO_VOL = 64
export const GRID_LEFT = 58
/** Room on the right for the level tags, so they sit outside the plot and never cover the candles. */
export const GRID_RIGHT_MIN = 112
const TAG_CHAR_PX = 6.1
const TAG_EXTRA_PX = 20

/** Right margin wide enough for the longest level tag (prices in the thousands need more than prices in the hundreds). */
export function rightMargin(levels: Levels, stopPrice?: number | null): number {
  const texts = [
    ...levels.support.slice(0, 3).map((l) => `Support ${l.price}`),
    ...levels.resistance.slice(0, 3).map((l) => `Resistance ${l.price}`),
    ...(levels.ceiling ? [`Ceiling ${levels.ceiling.price}`] : []),
    ...(stopPrice != null ? [`STOP ${stopPrice}`] : []),
  ]
  const longest = texts.reduce((n, t) => Math.max(n, t.length), 0)
  return Math.max(GRID_RIGHT_MIN, Math.ceil(longest * TAG_CHAR_PX) + TAG_EXTRA_PX)
}
const LABEL_GAP = 16

/** Pixel top and height of the price grid, matching baseOption(). */
export function priceGrid(hasVol: boolean): { top: number; height: number } {
  return { top: GRID_TOP, height: hasVol ? CHART_H * 0.58 : CHART_H - GRID_TOP - GRID_BOTTOM_NO_VOL }
}

/**
 * Spread rows so neighbours are at least `gap` apart, keeping them inside [lo, hi] and as close to where
 * they started as possible. Input and output are in the same order.
 */
export function spreadRows(ys: number[], gap: number, lo: number, hi: number): number[] {
  const n = ys.length
  if (n === 0) return []
  const order = ys.map((_, i) => i).sort((a, b) => ys[a] - ys[b])
  const want = order.map((i) => Math.min(hi, Math.max(lo, ys[i])))
  // Pool-adjacent-violators on (position - k*gap): the closest arrangement to `want` where neighbours keep `gap`.
  // A cluster of crowded labels ends up centred on the lines it belongs to instead of sliding off one side.
  const t = want.map((y, k) => y - k * gap)
  const blocks: { sum: number; count: number }[] = []
  for (const v of t) {
    blocks.push({ sum: v, count: 1 })
    while (blocks.length > 1) {
      const b = blocks[blocks.length - 1], a = blocks[blocks.length - 2]
      if (a.sum / a.count <= b.sum / b.count) break
      blocks.splice(blocks.length - 2, 2, { sum: a.sum + b.sum, count: a.count + b.count })
    }
  }
  const pos: number[] = []
  for (const b of blocks) for (let c = 0; c < b.count; c++) pos.push(b.sum / b.count + pos.length * gap)
  // Keep the stack inside [lo, hi] by shifting it as a whole where needed.
  if (pos[n - 1] > hi) {
    pos[n - 1] = hi
    for (let k = n - 2; k >= 0; k--) if (pos[k] > pos[k + 1] - gap) pos[k] = pos[k + 1] - gap
  }
  if (pos[0] < lo) {
    pos[0] = lo
    for (let k = 1; k < n; k++) if (pos[k] < pos[k - 1] + gap) pos[k] = pos[k - 1] + gap
  }
  const out = new Array<number>(n)
  order.forEach((i, k) => { out[i] = pos[k] })
  return out
}

/** A small tag in the right margin: tinted to match its line, with a white backing so it stays readable. */
function levelLabel(text: string, ink: string, edge: string, dy: number) {
  return {
    show: true,
    formatter: text,
    position: 'end' as const,
    offset: [3, dy],
    color: ink,
    backgroundColor: '#ffffff',
    borderColor: edge,
    borderWidth: 1,
    borderRadius: 4,
    padding: [1, 5, 1, 5],
    fontSize: 10.5,
    fontFamily: "'IBM Plex Sans', sans-serif",
    fontWeight: 600,
  }
}

interface LevelItem {
  price: number
  text: string
  ink: string
  edge: string
  line: Record<string, unknown>
}

function markers(m: ChartModel, s: DynState) {
  const replaying = s.reveal != null && s.reveal < m.last
  const idx = s.reveal ?? m.last
  const row = m.timeline[idx]
  const lines: unknown[] = []
  const areas: unknown[] = []

  const items: LevelItem[] = []
  if (s.showLevels && !replaying) {
    for (const l of m.levels.support.slice(0, 3))
      items.push({ price: l.price, text: `Support ${l.price}`, ink: '#15803d', edge: rgba(UP, 0.55), line: { color: rgba(UP, 0.7), type: [5, 4], width: 1 } })
    for (const l of m.levels.resistance.slice(0, 3))
      items.push({ price: l.price, text: `Resistance ${l.price}`, ink: '#b91c1c', edge: rgba(DOWN, 0.5), line: { color: rgba(DOWN, 0.55), type: [5, 4], width: 1 } })
    if (m.levels.ceiling)
      items.push({ price: m.levels.ceiling.price, text: `Ceiling ${m.levels.ceiling.price}`, ink: INK, edge: 'rgba(15,23,42,0.55)', line: { color: INK, type: 'solid', width: 1.6 } })
  }
  if (row && row.stop != null)
    items.push({ price: row.stop, text: `STOP ${row.stop}`, ink: '#b91c1c', edge: rgba(DOWN, 0.7), line: { color: DOWN, type: [2, 3], width: 1.6 } })

  // Lines outside the price axis are not on the chart, so they get no tag either.
  const visible = items.filter((it) => it.price >= m.yMin && it.price <= m.yMax)
  const g = priceGrid(m.hasVol)
  const rowOf = (price: number) => g.top + ((m.yMax - price) / (m.yMax - m.yMin)) * g.height
  const natural = visible.map((it) => rowOf(it.price))
  const placed = spreadRows(natural, LABEL_GAP, g.top + 8, g.top + g.height - 8)
  visible.forEach((it, i) => {
    lines.push({ yAxis: it.price, lineStyle: it.line, label: levelLabel(it.text, it.ink, it.edge, placed[i] - natural[i]) })
  })
  if (row) {
    if (row.buy_lo != null && row.buy_hi != null)
      areas.push([
        {
          name: 'BUY ZONE', yAxis: row.buy_lo, xAxis: s.span[0],
          itemStyle: { color: rgba(UP, 0.11), borderColor: rgba(UP, 0.5), borderWidth: 1, borderType: 'dashed' },
          label: { show: true, position: 'insideTopLeft', color: '#15803d', fontWeight: 700, fontSize: 11, fontFamily: "'IBM Plex Sans', sans-serif" },
        },
        { yAxis: row.buy_hi, xAxis: s.span[1] },
      ])
    if (row.sell_lo != null && row.sell_hi != null)
      areas.push([
        {
          name: 'SELL ZONE', yAxis: row.sell_lo, xAxis: s.span[0],
          itemStyle: { color: rgba(DOWN, 0.09), borderColor: rgba(DOWN, 0.45), borderWidth: 1, borderType: 'dashed' },
          label: { show: true, position: 'insideTopLeft', color: '#b91c1c', fontWeight: 700, fontSize: 11, fontFamily: "'IBM Plex Sans', sans-serif" },
        },
        { yAxis: row.sell_hi, xAxis: s.span[1] },
      ])
  }
  if (s.showBreakouts) {
    const known = breakoutsUpTo(m.breakouts, idx)
    const b = known[known.length - 1]
    if (b) {
      const fmt = b.level.toLocaleString('en-IN', { maximumFractionDigits: 2 })
      areas.push([
        { name: 'Range', xAxis: m.dates[b.startIdx], yAxis: b.low, itemStyle: { color: 'rgba(100,116,139,0.10)', borderColor: 'rgba(100,116,139,0.35)', borderWidth: 1, borderType: 'dashed' },
          label: { show: true, position: 'insideBottomLeft', color: MUTED, backgroundColor: 'rgba(255,255,255,0.85)', padding: [0, 4, 0, 4], borderRadius: 3, fontSize: 10.5, fontWeight: 600, fontFamily: "'IBM Plex Sans', sans-serif" } },
        { xAxis: m.dates[b.idx], yAxis: b.level },
      ])
      lines.push([
        { coord: [b.startIdx, b.level], lineStyle: { color: INK, type: [5, 4], width: 1.4 }, symbol: 'none', label: { show: false } },
        { coord: [idx, b.level], symbol: 'none' },
      ])
      // The text sits at the breakout end of the range box, so it stays in view when the chart is zoomed in.
      areas.push([
        { xAxis: m.dates[b.startIdx], yAxis: b.level, itemStyle: { color: 'rgba(0,0,0,0)' },
          label: { show: true, formatter: `Resistance ${fmt}`, position: 'insideBottomRight', distance: 3, color: INK, backgroundColor: '#ffffff', borderColor: 'rgba(15,23,42,0.45)', borderWidth: 1, padding: [1, 5, 1, 5], borderRadius: 4, fontSize: 10.5, fontWeight: 600, fontFamily: "'IBM Plex Sans', sans-serif" } },
        { xAxis: m.dates[b.idx], yAxis: b.level * 1.035 },
      ])
    }
  }
  if (s.reveal != null)
    lines.push({ xAxis: m.dates[idx], lineStyle: { color: ACCENT, type: 'solid', width: 1.2, opacity: 0.8 }, label: { show: false } })
  return { lines, areas }
}

/** Series that change with replay / toggles / zoom. Merged into the chart by id, so only these are touched. */
export function buildSeries(m: ChartModel, s: DynState) {
  const n = s.reveal ?? m.last
  const { lines, areas } = markers(m, s)
  const price = m.hasOhlc
    ? {
        id: 'price', type: 'candlestick', data: slice(m.candle, n),
        itemStyle: { color: UP, color0: DOWN, borderColor: UP, borderColor0: DOWN, borderWidth: 1 },
        barMaxWidth: 12,
      }
    : {
        id: 'price', type: 'line', data: slice(m.closes, n), showSymbol: false, smooth: false,
        lineStyle: { width: 2, color: INK },
        areaStyle: { color: 'rgba(58,79,215,0.05)' },
      }
  const out: Record<string, unknown>[] = [
    {
      ...price,
      markLine: { silent: true, symbol: 'none', animation: false, data: lines, emphasis: { disabled: true } },
      markArea: { silent: true, animation: false, data: areas, emphasis: { disabled: true } },
    },
    { id: 'ma20', type: 'line', data: s.showMA ? slice(m.ma20, n) : [], showSymbol: false, lineStyle: { width: 1.4, color: ACCENT }, silent: true },
    { id: 'ma50', type: 'line', data: s.showMA ? slice(m.ma50, n) : [], showSymbol: false, lineStyle: { width: 1.4, color: MUTED, type: [6, 3] }, silent: true },
  ]
  if (m.hasVol) out.push({ id: 'vol', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: slice(m.vol, n), barMaxWidth: 10 })
  {
    const known = s.showBreakouts ? breakoutsUpTo(m.breakouts, n) : []
    const lastIdx = known.length ? known[known.length - 1].idx : -1
    out.push({
      id: 'breakouts', type: 'scatter', z: 7, symbol: 'circle',
      data: known.map((b) => {
        const st = outcomeOf(b, m.bars, n).state
        const col = st === 'failed' ? DOWN : st === 'held' ? UP : ACCENT
        const bar = m.bars[b.idx]
        const isLast = b.idx === lastIdx
        return {
          value: [b.date, bar.high ?? bar.close], symbolSize: isLast ? 11 : 8, symbolOffset: [0, isLast ? -8 : -6],
          itemStyle: { color: col, borderColor: '#fff', borderWidth: 1.5 },
          label: isLast
            ? { show: true, position: 'top', distance: 10, formatter: 'Breakout', color: '#fff', backgroundColor: INK, borderRadius: 6, padding: [4, 9, 4, 9], fontSize: 12, fontWeight: 600, fontFamily: "'IBM Plex Sans', sans-serif" }
            : { show: false },
        }
      }),
    })
  }
  if (s.showSd && m.sd.available) {
    const dem = slice(m.sd.demand, n)
    const sup = slice(m.sd.supply, n)
    const share = slice(m.sd.share, n)
    out.push(
      { id: 'sd-demand', type: 'bar', xAxisIndex: 2, yAxisIndex: 2, stack: 'sd', barMaxWidth: 10, silent: true, data: dem.map((v) => (v == null ? '-' : v)),
        itemStyle: { color: rgba(UP, 0.55), borderRadius: [2, 2, 0, 0] },
        markLine: { silent: true, symbol: 'none', animation: false, data: [{ yAxis: 0 }], lineStyle: { color: '#94a3b8', width: 1 }, label: { show: false } } },
      { id: 'sd-supply', type: 'bar', xAxisIndex: 2, yAxisIndex: 2, stack: 'sd', barMaxWidth: 10, silent: true, data: sup.map((v) => (v == null ? '-' : -v)),
        itemStyle: { color: rgba(DOWN, 0.55), borderRadius: [0, 0, 2, 2] } },
      { id: 'sd-share', type: 'line', xAxisIndex: 2, yAxisIndex: 3, showSymbol: false, silent: true, connectNulls: false, z: 5, data: share.map((v) => (v == null ? '-' : Math.round(v * 10) / 10)),
        lineStyle: { width: 1.8, color: INK },
        markLine: { silent: true, symbol: 'none', animation: false, data: [{ yAxis: 50 }], lineStyle: { color: '#475569', width: 1, type: [4, 4] }, label: { show: false } } },
    )
  }
  for (const t of FLAG_TYPES) {
    const meta = FLAG_META[t]
    out.push({
      id: `flag-${t}`, type: 'scatter', data: s.showFlags ? m.flagPts[t].filter((p) => p.idx <= n) : [],
      symbol: meta.symbol, symbolSize: (_v: unknown, p: { data?: ScatterPt }) => 10 + 2 * (p.data?.flag.severity ?? 1),
      symbolRotate: t === 'CEILING_REJECT' ? 180 : 0,
      itemStyle: { color: meta.color, borderColor: '#fff', borderWidth: 1 }, z: 6,
    })
  }
  return out
}

const fx = (n: number | null | undefined, d = 2) => (n == null ? '\u2013' : n.toFixed(d))

export function tooltipHtml(m: ChartModel, date: string, upTo: number): string {
  const i = m.index.get(date)
  if (i == null || i > upTo) return ''
  const b = m.bars[i]
  const prev = i > 0 ? m.bars[i - 1].close : null
  const chg = prev ? (b.close / prev - 1) * 100 : null
  const col = chg == null ? MUTED : chg >= 0 ? '#15803d' : '#b91c1c'
  const row = (k: string, v: string, c = INK) =>
    `<div style="display:flex;justify-content:space-between;gap:18px"><span style="color:${MUTED}">${k}</span><span style="color:${c};font-variant-numeric:tabular-nums;font-weight:500">${v}</span></div>`
  const flags = (m.flagsByIdx.get(i) ?? [])
    .map((f) => {
      const c = FLAG_META[f.type]?.color ?? ACCENT
      return `<div style="margin-top:6px;padding-top:6px;border-top:1px solid #eef1f6"><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${c};margin-right:6px"></span><b style="color:${INK}">${esc(f.title)}</b><div style="color:${BODY};font-size:11.5px;line-height:1.4;max-width:230px;white-space:normal;margin-top:2px">${esc(f.detail)}</div></div>`
    })
    .join('')
  return `<div style="padding:10px 12px;min-width:200px;font-size:12px;line-height:1.55">
    <div style="font-weight:600;color:${INK};margin-bottom:4px;font-size:12.5px">${date}${chg != null ? `<span style="color:${col};margin-left:8px;font-weight:600">${chg >= 0 ? '+' : '\u2212'}${Math.abs(chg).toFixed(2)}%</span>` : ''}</div>
    ${m.hasOhlc ? row('Open', fx(b.open)) + row('High', fx(b.high)) + row('Low', fx(b.low)) : ''}
    ${row('Close', fx(b.close))}
    ${b.volume != null ? row('Volume', b.volume.toLocaleString('en-IN')) : ''}
    ${sdTipRow(m, i, row)}
    ${b.vol_ratio != null ? row('Volume vs 20-day avg', `${b.vol_ratio.toFixed(2)}x`, b.vol_ratio >= 3 ? ACCENT : INK) : ''}
    ${b.delivery_pct != null ? row('Delivery', `${b.delivery_pct.toFixed(1)}%`) : ''}
    ${b.bulk_cr != null && b.bulk_cr > 0 ? row('Bulk buying', `Rs ${b.bulk_cr} cr`, '#0f766e') : ''}
    ${flags}${breakoutTip(m, i, upTo)}</div>`
}

function sdTipRow(m: ChartModel, i: number, row: (k: string, v: string, c?: string) => string): string {
  const d = m.sd.demand[i], u = m.sd.supply[i]
  if (!m.sd.available || d == null || u == null || d + u <= 0) return ''
  const dp = Math.round((d / (d + u)) * 100)
  return row('Buying / selling (estimate)', `${dp}% / ${100 - dp}%`)
}

function breakoutTip(m: ChartModel, i: number, n: number): string {
  const b = m.breakouts.find((x) => x.idx === i)
  if (!b) return ''
  const o = outcomeOf(b, m.bars, n)
  const word = o.state === 'failed' ? `slipped back under the range top on ${o.failedOn}` : o.state === 'held' ? 'has held above the range top' : 'too soon to tell'
  const bits = [`closed ${b.clearPct.toFixed(1)}% above the ${b.level.toLocaleString('en-IN', { maximumFractionDigits: 2 })} range top`]
  if (b.volRatio != null) bits.push(`volume ${b.volRatio.toFixed(1)}x average`)
  return `<div style="margin-top:6px;padding-top:6px;border-top:1px solid #eef1f6"><b style="color:${INK}">Breakout</b><div style="color:${BODY};font-size:11.5px;line-height:1.4;max-width:230px;white-space:normal;margin-top:2px">${bits.join(', ')}. ${word}.</div></div>`
}

function esc(s: string) {
  return s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] as string)
}

export interface BaseOptions {
  /** Add the supply and demand pane (only honoured when the data supports it). */
  sd?: boolean
  /** Keep this zoom window (category indexes) when the option is rebuilt, for example after the pane is switched on or off. */
  zoom?: { startValue: number; endValue: number } | null
}

export function baseOption(m: ChartModel, getReveal: () => number | null, opts: BaseOptions = {}) {
  const sdOn = !!opts.sd && m.sd.available && m.hasVol
  const zoom = opts.zoom && Number.isFinite(opts.zoom.startValue) && Number.isFinite(opts.zoom.endValue) ? { startValue: Math.max(0, Math.round(opts.zoom.startValue)), endValue: Math.min(m.last, Math.round(opts.zoom.endValue)) } : null
  const hasVol = m.hasVol
  const gp = priceGrid(hasVol)
  const GRID_RIGHT = rightMargin(m.levels, m.timeline.reduce<number | null>((acc, r) => (r && r.stop != null ? r.stop : acc), null))
  const volTop = CHART_H * 0.74, volH = CHART_H * 0.12
  const grids = hasVol
    ? [
        { left: GRID_LEFT, right: GRID_RIGHT, top: gp.top, height: gp.height },
        { left: GRID_LEFT, right: GRID_RIGHT, top: volTop, height: volH },
        ...(sdOn ? [{ left: GRID_LEFT, right: GRID_RIGHT, top: volTop + volH + SD_GAP, height: SD_PANE_H }] : []),
      ]
    : [{ left: GRID_LEFT, right: GRID_RIGHT, top: gp.top, height: gp.height }]
  const axisLabel = { color: MUTED, fontSize: 11, fontFamily: "'IBM Plex Sans', sans-serif" }
  const xAxes = grids.map((_, gi) => ({
    type: 'category', data: m.dates, gridIndex: gi, boundaryGap: true,
    axisLine: { lineStyle: { color: '#cbd5e1' } }, axisTick: { show: false },
    axisLabel: gi === grids.length - 1 ? { ...axisLabel, hideOverlap: true } : { show: false },
    splitLine: { show: false },
    axisPointer: { label: { show: gi === grids.length - 1 } },
  }))
  const yAxes: Record<string, unknown>[] = [
    {
      type: 'value', gridIndex: 0, position: 'left', min: m.yMin, max: m.yMax, scale: true,
      axisLabel: { ...axisLabel, formatter: (v: number) => String(Math.round(v)) },
      axisLine: { show: false }, axisTick: { show: false },
      splitLine: { lineStyle: { color: '#eef1f6' } },
    },
  ]
  if (hasVol)
    yAxes.push({
      type: 'value', gridIndex: 1, position: 'left', splitNumber: 2,
      axisLabel: { ...axisLabel, formatter: (v: number) => (v >= 1e5 ? `${(v / 1e5).toFixed(0)}L` : v >= 1e3 ? `${(v / 1e3).toFixed(0)}K` : String(v)) },
      axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
    })
  if (sdOn) {
    const big = (v: number) => { const a = Math.abs(v); return a >= 1e5 ? `${(a / 1e5).toFixed(0)}L` : a >= 1e3 ? `${(a / 1e3).toFixed(0)}K` : String(Math.round(a)) }
    yAxes.push(
      // left: estimated buying (up) and selling (down), in shares
      { type: 'value', gridIndex: 2, position: 'left', splitNumber: 2, axisLabel: { ...axisLabel, formatter: big }, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisPointer: { label: { formatter: (p: { value: number | string }) => big(Number(p.value)) } } },
      // right: demand's share of volume over the last 20 sessions, 0 to 100
      { type: 'value', gridIndex: 2, position: 'right', min: 0, max: 100, interval: 50, axisLabel: { ...axisLabel, formatter: (v: number) => `${v}%` }, axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false },
        axisPointer: { label: { formatter: (p: { value: number | string }) => `${Math.round(Number(p.value))}%` } } },
    )
  }
  const xi = grids.map((_, i) => i)
  return {
    animation: false,
    backgroundColor: '#ffffff',
    textStyle: { fontFamily: "'IBM Plex Sans', sans-serif" },
    grid: grids,
    xAxis: xAxes,
    yAxis: yAxes,
    axisPointer: { link: [{ xAxisIndex: 'all' }], snap: true, lineStyle: { color: FAINT, type: 'dashed' }, label: { backgroundColor: INK, color: '#fff', fontSize: 11 } },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#ffffff', borderColor: '#e2e8f0', borderWidth: 1, padding: 0, confine: true,
      extraCssText: 'box-shadow:0 8px 28px rgba(15,23,42,.12);border-radius:10px;',
      axisPointer: { type: 'cross', crossStyle: { color: FAINT, type: 'dashed' } },
      formatter: (params: unknown) => {
        const arr = (Array.isArray(params) ? params : [params]) as { axisValue?: string }[]
        const date = arr[0]?.axisValue
        if (!date) return ''
        const rev = getReveal()
        return tooltipHtml(m, date, rev == null ? m.last : rev)
      },
    },
    dataZoom: [
      { type: 'inside', xAxisIndex: xi, zoomOnMouseWheel: true, moveOnMouseMove: true, minValueSpan: 15, ...(zoom ?? {}) },
      {
        type: 'slider', xAxisIndex: xi, height: 26, bottom: 8, left: GRID_LEFT, right: GRID_RIGHT, brushSelect: false, ...(zoom ?? {}),
        borderColor: '#e2e8f0', backgroundColor: '#f8fafc', fillerColor: 'rgba(58,79,215,0.12)',
        dataBackground: { lineStyle: { color: '#cbd5e1' }, areaStyle: { color: 'rgba(148,163,184,0.18)' } },
        selectedDataBackground: { lineStyle: { color: ACCENT }, areaStyle: { color: 'rgba(58,79,215,0.15)' } },
        handleStyle: { color: '#fff', borderColor: ACCENT }, moveHandleStyle: { color: ACCENT }, textStyle: { color: MUTED, fontSize: 11 },
      },
    ],
    series: buildSeries(m, { reveal: null, showMA: true, showLevels: true, showFlags: true, showBreakouts: true, showSd: sdOn, span: [m.dates[0], m.dates[m.last]] }),
  }
}
