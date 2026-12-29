import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import EChart, { type EChartHandle } from './EChart'
import type { AnalysisResult, FlagType } from '../types'
import { advance, clampIndex, dayReadout, fmtDate, fmtPx, replayStart, SPEEDS, STANCE_LABEL, STATE_LABEL, FLAG_META } from '../lib'
import { baseOption, buildModel, buildSeries, CHART_H, FLAG_TYPES, type DynState } from '../charts/mainModel'
import { StateChip, StanceChip } from './Chips'
import BreakoutStrip from './BreakoutStrip'

interface Props {
  result: AnalysisResult
}

type EChartsInstance = { setOption: (o: unknown, opts?: unknown) => void; getOption: () => { dataZoom?: { startValue?: number; endValue?: number }[] } }

export default function MainChart({ result }: Props) {
  const model = useMemo(() => buildModel(result), [result])
  const chartRef = useRef<EChartHandle>(null)
  const revealRef = useRef<number | null>(null)
  const [reveal, setReveal] = useState<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(2)
  const [showMA, setShowMA] = useState(true)
  const [showLevels, setShowLevels] = useState(true)
  const [showFlags, setShowFlags] = useState(true)
  const [showBreakouts, setShowBreakouts] = useState(true)
  // Latest replay/toggle state, so it can be re-applied whenever the chart reapplies its base option.
  const dynRef = useRef<Omit<DynState, 'span'>>({ reveal: null, showMA: true, showLevels: true, showFlags: true, showBreakouts: true })

  // Static option: built once per dataset. Everything that changes is merged by series id.
  const option = useMemo(() => baseOption(model, () => revealRef.current), [model])
  const first = replayStart(model.bars.length)
  const last = model.last

  const inst = () => chartRef.current?.instance() as unknown as EChartsInstance | undefined

  const apply = useCallback(
    (dyn: Omit<DynState, 'span'>) => {
      const c = inst()
      if (!c) return
      // Series are merged by id (notMerge false); axes, zoom and tooltip are never rebuilt.
      c.setOption({ series: buildSeries(model, { ...dyn, span: [model.dates[0], model.dates[last]] }) }, { notMerge: false, lazyUpdate: true })
    },
    [model, last],
  )

  // Push dynamic state to the chart whenever it changes (integer index, toggles).
  useEffect(() => {
    revealRef.current = reveal
    dynRef.current = { reveal, showMA, showLevels, showFlags, showBreakouts }
    apply(dynRef.current)
  }, [reveal, showMA, showLevels, showFlags, showBreakouts, apply])
  // The chart calls this each time it (re)applies the base option, so toggles and replay survive it.
  const onApplied = useCallback(() => apply(dynRef.current), [apply])

  // Reset when a new dataset arrives.
  useEffect(() => {
    setReveal(null)
    setPlaying(false)
  }, [model])

  // Replay loop: fractional position advanced by wall-clock time; state updates only when the day changes.
  const posRef = useRef(0)
  useEffect(() => {
    if (!playing) return
    let raf = 0
    let prev = performance.now()
    const tick = (now: number) => {
      const dt = Math.min(100, now - prev)
      prev = now
      posRef.current = advance(posRef.current, dt, speed, last)
      const idx = clampIndex(posRef.current, last, first)
      setReveal((cur) => (cur === idx ? cur : idx))
      if (posRef.current >= last) {
        setPlaying(false)
        return
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, speed, last, first])

  const reduceMotion = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

  const start = () => {
    posRef.current = first
    setReveal(first)
    setPlaying(true)
  }
  const toggle = () => {
    if (reveal == null) return start()
    if (!playing && reveal >= last) return start()
    if (!playing) posRef.current = reveal
    setPlaying((p) => !p)
  }
  const exit = () => {
    setPlaying(false)
    setReveal(null)
  }
  const scrub = (v: number) => {
    setPlaying(false)
    posRef.current = v
    setReveal(clampIndex(v, last, first))
  }

  // Keep the revealed day in view while replaying with a zoomed window.
  useEffect(() => {
    if (reveal == null) return
    const c = inst()
    const dz = c?.getOption().dataZoom?.[0]
    if (!c || !dz || dz.endValue == null || dz.startValue == null) return
    if (reveal > dz.endValue || reveal < dz.startValue) {
      const span = Math.max(30, dz.endValue - dz.startValue)
      const end = Math.min(last, Math.max(reveal + Math.round(span * 0.1), span))
      c.setOption({ dataZoom: [{ startValue: end - span, endValue: end }, {}] }, { lazyUpdate: true })
    }
  }, [reveal, last])

  const idx = reveal ?? last
  const bar = model.bars[idx]
  const row = model.timeline[idx]
  const dayFlags = result.flags.filter((f) => f.date === bar.date)
  const readout = dayReadout(row, bar.close, dayFlags)
  const replaying = reveal != null

  const counts = useMemo(() => {
    const c = new Map<FlagType, number>()
    for (const f of result.flags) c.set(f.type, (c.get(f.type) ?? 0) + 1)
    return c
  }, [result.flags])

  return (
    <section className="card chart-card" aria-labelledby="chart-h">
      <div className="card-head">
        <div>
          <h2 id="chart-h">Price, volume and the levels that matter</h2>
          <p className="sub">
            {result.meta.symbol}, {fmtDate(result.meta.start)} to {fmtDate(result.meta.end)}. Drag the strip below to zoom, or scroll over the chart.
          </p>
        </div>
        <div className="toggles" role="group" aria-label="Chart layers">
          <Toggle label="Moving averages" on={showMA} set={setShowMA} />
          <Toggle label="Levels" on={showLevels} set={setShowLevels} />
          <Toggle label="Flags" on={showFlags} set={setShowFlags} />
          <Toggle label="Breakouts" on={showBreakouts} set={setShowBreakouts} />
        </div>
      </div>

      <div className="chart-wrap">
        <EChart ref={chartRef} option={option} onApplied={onApplied} style={{ height: CHART_H, width: '100%' }} ariaLabel="Price chart" />
        {!model.hasOhlc && <span className="chip chip-quiet chart-note">Close prices only, so this is a line rather than candles</span>}
      </div>

      <ul className="flag-legend" aria-label="Flag legend">
        {FLAG_TYPES.filter((t) => counts.has(t)).map((t) => (
          <li key={t}>
            <span className="flag-dot" style={{ background: FLAG_META[t].color }} aria-hidden />
            {FLAG_META[t].label} <span className="muted">{counts.get(t)}</span>
          </li>
        ))}
        <li><span className="swatch swatch-buy" aria-hidden />Buy zone</li>
        <li><span className="swatch swatch-sell" aria-hidden />Sell zone</li>
        <li><span className="swatch swatch-stop" aria-hidden />Stop</li>
        {showBreakouts && (
          <>
            <li><span className="swatch swatch-range" aria-hidden />Range before a breakout</li>
            <li><span className="bo-dot" style={{ background: '#16a34a' }} aria-hidden />Breakout held</li>
            <li><span className="bo-dot" style={{ background: '#dc2626' }} aria-hidden />Breakout failed</li>
            <li><span className="bo-dot" style={{ background: '#3a4fd7' }} aria-hidden />Too soon to tell</li>
          </>
        )}
      </ul>

      {showBreakouts && <BreakoutStrip bars={model.bars} breakouts={model.breakouts} day={idx} />}

      <div className={`replay ${replaying ? 'is-on' : ''}`} role="group" aria-label="Replay controls">
        <div className="replay-controls">
          <button type="button" className="btn btn-primary btn-sm" onClick={toggle} aria-pressed={playing}>
            {playing ? 'Pause' : replaying && reveal < last ? 'Resume' : 'Replay history'}
          </button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={start} disabled={!replaying}>Restart</button>
          <div className="seg" role="radiogroup" aria-label="Replay speed">
            {SPEEDS.map((s) => (
              <button key={s} type="button" role="radio" aria-checked={speed === s} className={speed === s ? 'on' : ''} onClick={() => setSpeed(s)}>
                {s}x
              </button>
            ))}
          </div>
          <input
            className="scrubber"
            type="range"
            min={first}
            max={last}
            step={1}
            value={reveal ?? last}
            onChange={(e) => scrub(Number(e.target.value))}
            aria-label="Replay day"
            aria-valuetext={`${fmtDate(bar.date)}`}
          />
          <span className="replay-date tnum">{fmtDate(bar.date)}</span>
          {replaying && <button type="button" className="btn btn-ghost btn-sm" onClick={exit}>Show all</button>}
        </div>
        <div className="readout" aria-live={playing ? 'off' : 'polite'}>
          <div className="readout-chips">
            <StateChip state={readout.state} />
            <StanceChip stance={readout.stance} small />
            <span className="muted tnum">Close {fmtPx(bar.close)}</span>
          </div>
          <p>
            <span className="readout-lead">{replaying ? 'On this day the model would say: ' : 'Latest session, the model says: '}</span>
            {readout.text}
          </p>
          {!reduceMotion && replaying && <p className="muted tiny">{STANCE_LABEL[readout.stance]} / {STATE_LABEL[readout.state]}. Levels use only data up to this day.</p>}
        </div>
      </div>
    </section>
  )
}

function Toggle({ label, on, set }: { label: string; on: boolean; set: (v: boolean) => void }) {
  return (
    <label className={`toggle ${on ? 'on' : ''}`}>
      <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} />
      <span>{label}</span>
    </label>
  )
}
