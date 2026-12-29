import { useMemo } from 'react'
import EChart from './EChart'
import { ACCENT, DOWN, FAINT, INK, LINE, MUTED, UP, tooltipBase } from '../echarts'
import type { AnalysisResult, Risk } from '../types'
import { fmtDate, fmtDateShort, fmtPct, fmtPx, fmtMonthYear } from '../lib'

const axisLabel = { color: MUTED, fontSize: 11, fontFamily: "'IBM Plex Sans', sans-serif" }

function Unavailable({ title, why }: { title: string; why: string }) {
  return (
    <section className="card card-muted">
      <h3>{title}</h3>
      <p className="muted">{why}</p>
    </section>
  )
}

export function SwingMap({ result, tall = false }: { result: AnalysisResult; tall?: boolean }) {
  const swings = result.swings
  const option = useMemo(
    () => ({
      animation: false,
      grid: { left: 8, right: 12, top: 44, bottom: tall ? 44 : 34, containLabel: true },
      tooltip: {
        ...tooltipBase,
        trigger: 'item',
        formatter: (p: { dataIndex: number }) => {
          const s = swings[p.dataIndex]
          return `<div style="padding:9px 11px;font-size:12px;line-height:1.5"><b>${s.direction === 'up' ? 'Rally' : 'Decline'} ${fmtPct(s.pct)}</b><div style="color:${MUTED}">${fmtDateShort(s.start_date)} (${fmtPx(s.start_px)}) to ${fmtDateShort(s.end_date)} (${fmtPx(s.end_px)})<br/>${s.days} sessions</div></div>`
        },
      },
      xAxis: {
        type: 'category',
        data: swings.map((s) => fmtMonthYear(s.start_date)),
        axisTick: { show: false }, axisLine: { lineStyle: { color: '#cbd5e1' } }, axisLabel: { ...axisLabel, hideOverlap: true, fontSize: tall ? 12 : 11 },
      },
      yAxis: { type: 'value', axisLabel: { ...axisLabel, formatter: '{value}%' }, splitLine: { lineStyle: { color: '#eef1f6' } } },
      series: [{
        type: 'bar', barMaxWidth: 44,
        data: swings.map((s) => ({ value: s.pct, itemStyle: { color: s.direction === 'up' ? UP : DOWN, borderRadius: s.pct >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4] } })),
        label: {
          show: true, position: 'top', color: INK, fontSize: 11, lineHeight: 14,
          formatter: (p: { dataIndex: number }) => `{pct|${fmtPct(swings[p.dataIndex].pct, { digits: 0 })}}\n{days|${swings[p.dataIndex].days}d}`,
          rich: { pct: { fontWeight: 600, fontSize: 11, color: INK, align: 'center' }, days: { fontSize: 10, color: MUTED, align: 'center' } },
        },
        markLine: { silent: true, symbol: 'none', data: [{ yAxis: 0 }], lineStyle: { color: '#94a3b8', width: 1 }, label: { show: false } },
      }],
    }),
    [swings, tall],
  )
  if (!swings.length) return <Unavailable title="Swing map" why="No clear up or down legs in this window. The stock moved in a narrow band." />
  return (
    <section className="card">
      <h3>Swing map</h3>
      <p className="sub">Each bar is one leg of the price path: green bars are rallies, red bars are declines. The label under a bar is the month the leg began, the percentage is how far it moved, and the small number under it is how many trading days the leg took (for example 38d). Hover a bar for the exact dates and prices.</p>
      <EChart option={option} style={{ height: tall ? 400 : 230 }} ariaLabel="Swing legs" />
    </section>
  )
}

export function DeliveryDeals({ result }: { result: AnalysisResult }) {
  const { meta, series } = result
  const show = meta.has_delivery || meta.has_deals
  const option = useMemo(() => {
    const dates = series.map((b) => b.date)
    const grids = [
      { left: 8, right: 8, top: 14, height: 120, containLabel: true },
      { left: 8, right: 8, top: 168, height: 70, containLabel: true },
    ]
    const x = (gi: number, showLabels: boolean) => ({
      type: 'category', data: dates, gridIndex: gi, axisTick: { show: false }, axisLine: { lineStyle: { color: '#cbd5e1' } },
      axisLabel: showLabels ? { ...axisLabel, hideOverlap: true, formatter: (v: string) => fmtMonthYear(v) } : { show: false },
    })
    return {
      animation: false,
      grid: grids,
      axisPointer: { link: [{ xAxisIndex: 'all' }], lineStyle: { color: FAINT, type: 'dashed' } },
      tooltip: {
        ...tooltipBase, trigger: 'axis',
        formatter: (p: unknown) => {
          const a = (Array.isArray(p) ? p : [p]) as { axisValue: string; dataIndex: number }[]
          const b = series[a[0].dataIndex]
          return `<div style="padding:9px 11px;font-size:12px;line-height:1.6"><b>${fmtDate(b.date)}</b><div style="color:${MUTED}">Delivery <b style="color:${INK}">${b.delivery_pct != null ? b.delivery_pct.toFixed(1) + '%' : '\u2013'}</b><br/>Bulk buying <b style="color:${INK}">${b.bulk_cr ? 'Rs ' + b.bulk_cr + ' cr' : 'none'}</b></div></div>`
        },
      },
      xAxis: [x(0, false), x(1, true)],
      yAxis: [
        { type: 'value', gridIndex: 0, min: 0, max: 80, splitNumber: 4, axisLabel: { ...axisLabel, formatter: '{value}%' }, splitLine: { lineStyle: { color: '#eef1f6' } } },
        { type: 'value', gridIndex: 1, splitNumber: 2, axisLabel: { ...axisLabel, formatter: (v: number) => `${v} cr` }, splitLine: { lineStyle: { color: '#eef1f6' } } },
      ],
      series: [
        {
          type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: series.map((b) => b.delivery_pct), showSymbol: false, connectNulls: false,
          lineStyle: { width: 1.6, color: ACCENT },
          markLine: { silent: true, symbol: 'none', data: [{ yAxis: 20, label: { formatter: '20% = thin delivery', color: MUTED, fontSize: 10, position: 'insideEndTop' } }], lineStyle: { color: DOWN, type: [4, 4], width: 1 } },
        },
        { type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: series.map((b) => b.bulk_cr), barMaxWidth: 6, itemStyle: { color: '#0f766e', borderRadius: [2, 2, 0, 0] } },
      ],
    }
  }, [series])

  if (!show) return null
  return (
    <section className="card">
      <h3>Delivery and bulk deals</h3>
      <p className="sub">Delivery % shows how much traded volume was actually taken home. Bulk bars show large disclosed buying.</p>
      <EChart option={option} style={{ height: 260 }} ariaLabel="Delivery percentage and bulk deals" />
    </section>
  )
}

const riskTone = (s: number) => (s >= 80 ? 'extreme' : s >= 60 ? 'high' : s >= 35 ? 'elevated' : 'low')

export function RiskBreakdown({ risk }: { risk: Risk }) {
  const max = Math.max(20, ...risk.components.map((c) => c.points))
  return (
    <section className="card">
      <h3>Why the risk score is {risk.score}</h3>
      <p className="sub">Points added by each pattern. More points, more pump-style behaviour in this stock's history.</p>
      {risk.components.length === 0 ? (
        <p className="muted">No risk components were returned.</p>
      ) : (
        <ul className="risk-list">
          {risk.components.map((c) => (
            <li key={c.name}>
              <div className="risk-row">
                <span className="risk-name">{c.name}</span>
                <span className="tnum risk-pts">{c.points} pts</span>
              </div>
              <div className="bar-track" role="img" aria-label={`${c.name}: ${c.points} points`}>
                <div className={`bar-fill tone-${riskTone(risk.score)}`} style={{ width: `${Math.max(2, (c.points / max) * 100)}%` }} />
              </div>
              <div className="muted tiny">{c.value}</div>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export { LINE }
