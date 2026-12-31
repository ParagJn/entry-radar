import { useMemo, useState } from 'react'
import { buildZoneOption, drawnZones, visibleZones, zoneStart, ZONE_WINDOWS, type ZoneWindow } from '../charts/zonesModel'
import { findZones, readZones, type Zone } from '../charts/zones'
import type { AnalysisResult } from '../types'
import EChart from './EChart'

const OPEN_KEY = 'entry-radar.zones-open'
const read = (): boolean => { try { return localStorage.getItem(OPEN_KEY) === '1' } catch { return false } }
const write = (v: boolean) => { try { localStorage.setItem(OPEN_KEY, v ? '1' : '0') } catch { /* private window: just not remembered */ } }

function ZoneRow({ z, dates, off }: { z: Zone; dates: string[]; off: boolean }) {
  const demand = z.kind === 'demand'
  return (
    <li className={`zw-row zw-${z.kind}${z.active ? '' : ' zw-broken'}`} title={off ? 'Too far from the price to fit on the chart without squashing the candles' : undefined}>
      <span className="zw-swatch" aria-hidden />
      <span className="zw-row-main">
        <b>{demand ? 'Demand' : 'Supply'} {z.bottom.toLocaleString('en-IN', { maximumFractionDigits: 2 })} to {z.top.toLocaleString('en-IN', { maximumFractionDigits: 2 })}</b>
        <span className="zw-row-sub">
          formed {dates[z.knownIdx]} &middot; {z.active ? (z.tests === 0 ? 'not revisited' : z.tests === 1 ? 'revisited once' : `revisited ${z.tests} times`) : `broken ${dates[z.brokenIdx ?? z.knownIdx]}`}{off ? ' \u00b7 off the chart' : ''}
        </span>
      </span>
    </li>
  )
}

/**
 * EXPERIMENTAL: a separate widget under the main chart that draws demand and supply zones on its own candles. The main chart is not
 * touched. It starts collapsed. Zones come from price alone (a quiet base followed by a strong move away), so they describe where price
 * reacted before and say nothing about what it will do next.
 */
export default function ZoneWidget({ result }: { result: AnalysisResult }) {
  const [open, setOpen] = useState(read)
  const [win, setWin] = useState<ZoneWindow>('6M')
  const [broken, setBroken] = useState(false)
  const bars = result.series
  const dates = useMemo(() => bars.map((b) => b.date), [bars])
  const hasOhlc = result.meta.has_ohlc && bars.some((b) => b.open != null && b.high != null && b.low != null)
  const zr = useMemo(() => findZones(bars, hasOhlc), [bars, hasOhlc])
  const reading = useMemo(() => readZones(zr.zones, bars, dates), [zr.zones, bars, dates])
  const start = zoneStart(bars.length, win)
  const option = useMemo(() => (zr.available ? buildZoneOption({ bars, zones: zr.zones, start, showBroken: broken }) : null), [zr, bars, start, broken])
  const listed = useMemo(() => visibleZones(zr.zones, start, broken).sort((a, b) => b.knownIdx - a.knownIdx), [zr.zones, start, broken])
  const onChart = useMemo(() => new Set(drawnZones(bars, zr.zones, start, broken)), [bars, zr.zones, start, broken])
  const activeN = zr.zones.filter((z) => z.active).length
  const toggle = () => { const v = !open; setOpen(v); write(v) }

  return (
    <section className="zw" aria-labelledby="zw-h">
      <button type="button" className="zw-head" aria-expanded={open} aria-controls="zw-body" onClick={toggle}>
        <span className="zw-title"><span id="zw-h">Demand and supply zones</span> <span className="zw-tag">experiment</span></span>
        <span className="zw-sum">{zr.available ? `${activeN} active zone${activeN === 1 ? '' : 's'}` : 'not available for this data'}</span>
        <span className="zw-chev" aria-hidden>{open ? '\u2212' : '+'}</span>
      </button>
      {open && (
        <div id="zw-body" className="zw-body">
          {!zr.available || !option ? (
            <p className="zw-none">{zr.reason}</p>
          ) : (
            <>
              <div className="zw-bar">
                <span className="zw-sym"><span className="zw-dot" aria-hidden />{result.meta.symbol} &middot; daily</span>
                <div className="zw-ctrls">
                  <div className="zw-seg" role="group" aria-label="Window">
                    {ZONE_WINDOWS.map((w) => <button key={w} type="button" className={win === w ? 'on' : ''} aria-pressed={win === w} onClick={() => setWin(w)}>{w}</button>)}
                  </div>
                  <label className="zw-check"><input type="checkbox" checked={broken} onChange={(e) => setBroken(e.target.checked)} /> Show broken zones</label>
                </div>
              </div>
              <div className="zw-grid">
                <EChart option={option} style={{ height: 380, width: '100%' }} ariaLabel="Candles with demand and supply zones drawn behind them" />
                <aside className="zw-side">
                  <div className={`zw-callout${reading.inside ? ` zw-in-${reading.inside.kind}` : ''}`} role="status">
                    <b>{reading.headline}</b>
                    <p>{reading.body}</p>
                  </div>
                  {listed.length > 0 && <ul className="zw-list" aria-label="Zones">{listed.map((z) => <ZoneRow key={`${z.kind}-${z.knownIdx}`} z={z} dates={dates} off={!onChart.has(z)} />)}</ul>}
                  {listed.length === 0 && <p className="zw-none">No zones to show in this window.</p>}
                </aside>
              </div>
              <p className="zw-foot">
                Experimental. A <b>demand zone</b> is a quiet stretch of a few candles that price then left sharply upward, so buyers took control there. A <b>supply zone</b> is the same
                with a sharp move down. Zones are found from price alone, in units of the stock&apos;s own typical move, and a zone ends when a close goes through its far edge. They describe
                where price reacted before. They do not say it will react again, and many zones fail.
              </p>
            </>
          )}
        </div>
      )}
    </section>
  )
}
