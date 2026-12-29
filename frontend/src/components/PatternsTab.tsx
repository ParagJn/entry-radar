import { useMemo, useState } from 'react'
import { chartPatterns } from '../api'
import { buildPatternOption, chartInputs, STATUS_TONE, windowStart, WINDOWS, type Window } from '../charts/patternModel'
import { useLoad } from '../hooks'
import { fmtDate, fmtPct, fmtPx } from '../lib'
import type { AnalysisResult, ChartPattern, PatternGuideItem, PatternsResponse, RecentBreak } from '../types'
import EChart from './EChart'
import { InlineError } from './ui'

/** The last answer per analysis, so leaving the tab and coming back does not ask the AI again. */
const cache = new WeakMap<AnalysisResult, PatternsResponse>()

// ---------- small diagrams for the guide and the list ----------
type Pt = [number, number]
interface Diagram { path: Pt[]; lines: [number, number, number, number][]; dots?: Pt[]; flip?: boolean }

const D_ASC: Diagram = { path: [[4, 40], [14, 10], [24, 30], [34, 10], [44, 24], [54, 10], [64, 18], [76, 10]], lines: [[14, 10, 90, 10], [24, 30, 86, 12]] }
const D_RW: Diagram = { path: [[4, 44], [14, 30], [20, 36], [34, 20], [40, 26], [54, 12], [58, 16], [70, 8]], lines: [[14, 30, 82, 3], [20, 36, 82, 10]] }
const D_CH: Diagram = { path: [[4, 40], [14, 28], [20, 34], [32, 22], [38, 28], [50, 16], [56, 22], [70, 10]], lines: [[14, 28, 82, 7], [20, 34, 86, 13]] }
const D_DT: Diagram = { path: [[4, 44], [22, 10], [36, 30], [50, 10], [64, 34], [80, 44]], lines: [[22, 30, 90, 30]], dots: [[22, 10], [50, 10]] }
const D_HS: Diagram = { path: [[4, 42], [14, 22], [24, 34], [38, 8], [52, 34], [62, 22], [72, 42]], lines: [[24, 34, 82, 34]], dots: [[14, 22], [38, 8], [62, 22]] }

const DIAGRAMS: Record<string, Diagram> = {
  ascending_triangle: D_ASC,
  descending_triangle: { ...D_ASC, flip: true },
  symmetrical_triangle: { path: [[4, 24], [12, 6], [22, 40], [32, 12], [42, 34], [52, 18], [62, 30], [72, 24]], lines: [[12, 6, 86, 25], [22, 40, 86, 25]] },
  rising_wedge: D_RW,
  falling_wedge: { ...D_RW, flip: true },
  rising_channel: D_CH,
  falling_channel: { ...D_CH, flip: true },
  sideways_range: { path: [[4, 24], [12, 8], [22, 38], [32, 8], [42, 38], [52, 8], [62, 38], [74, 8]], lines: [[4, 8, 90, 8], [4, 38, 90, 38]] },
  double_top: D_DT,
  double_bottom: { ...D_DT, flip: true },
  head_and_shoulders: D_HS,
  inverse_head_and_shoulders: { ...D_HS, flip: true },
}

function PatternDiagram({ id, size = 'md' }: { id: string; size?: 'sm' | 'md' }) {
  const d = DIAGRAMS[id]
  if (!d) return null
  const y = (v: number) => (d.flip ? 48 - v : v)
  const w = size === 'sm' ? 64 : 112
  return (
    <svg className="pat-diagram" viewBox="0 0 96 48" width={w} height={w / 2} aria-hidden="true" focusable="false">
      {d.lines.map((l, i) => <line key={i} x1={l[0]} y1={y(l[1])} x2={l[2]} y2={y(l[3])} className="pd-line" />)}
      <polyline points={d.path.map(([px, py]) => `${px},${y(py)}`).join(' ')} className="pd-path" fill="none" />
      {(d.dots ?? []).map(([px, py], i) => <circle key={i} cx={px} cy={y(py)} r={2.6} className="pd-dot" />)}
    </svg>
  )
}

function StatusChip({ p }: { p: ChartPattern }) {
  return <span className={`pat-status pat-${STATUS_TONE[p.status]}`}>{p.status_label}</span>
}

function levelLines(p: ChartPattern): string[] {
  const l = p.levels
  if (p.family === 'trend')
    return [`${p.lines[0]?.label ?? 'Top'} ${fmtPx(l.upper_now)}`, `${p.lines[1]?.label ?? 'Bottom'} ${fmtPx(l.lower_now)}`]
  if (l.head != null) return [`Neckline ${fmtPx(l.neckline)}`, `Head ${fmtPx(l.head)}`]
  return [`Neckline ${fmtPx(l.neckline)}`, `Peaks / lows ${fmtPx(l.peak)}`]
}

function breakLine(rb: RecentBreak): string {
  const when = rb.sessions_ago <= 0 ? 'today' : rb.sessions_ago === 1 ? '1 session ago' : `${rb.sessions_ago} sessions ago`
  return `Broke ${rb.direction === 'up' ? 'up' : 'down'} ${when}${rb.back_inside ? ', now back inside' : ''}. ${fmtPct(rb.move_since_pct)} since.`
}

function describe(p: ChartPattern): string {
  const what = p.family === 'trend' ? 'turning points' : 'swings'
  return `${p.touches} ${what} over ${p.sessions} sessions.`
}

// ---------- the view ----------
function PatternsView({ analysis, data }: { analysis: AnalysisResult; data: PatternsResponse }) {
  const [sel, setSel] = useState(0)
  const [win, setWin] = useState<Window>('6M')
  const inputs = useMemo(() => chartInputs(analysis), [analysis])
  const rb = data.recent_break ?? null
  // The pattern that just broke is listed after the current ones, so it can be drawn and read like the others.
  const items: ChartPattern[] = rb ? [...data.patterns, rb.pattern] : data.patterns
  const pattern = items[sel] ?? null
  const start = windowStart(inputs.dates, win, pattern)
  const option = useMemo(() => buildPatternOption({ ...inputs, pattern, start }), [inputs, pattern, start])
  const shown = new Set(items.map((p) => p.id))
  const c = data.commentary
  const last = analysis.series[analysis.series.length - 1]
  const prev = analysis.series[analysis.series.length - 2]
  const chg = last && prev ? ((last.close / prev.close - 1) * 100) : null

  return (
    <>
      {data.warnings.length > 0 && <div className="notice notice-info" role="status">{data.warnings.join(' ')}</div>}
      <div className="pat-grid">
        <div className="pat-chart-card">
          <div className="pat-toolbar">
            <div className="pat-windows" role="group" aria-label="Chart window">
              {WINDOWS.map((w) => (
                <button key={w} type="button" className={`pat-win${win === w ? ' on' : ''}`} aria-pressed={win === w} onClick={() => setWin(w)}>{w}</button>
              ))}
            </div>
            <span className="muted tiny">
              {data.symbol ?? analysis.meta.symbol} · {fmtPx(last?.close)}{' '}
              {chg != null && <span className={chg >= 0 ? 'pos' : 'neg'}>{chg >= 0 ? '+' : ''}{chg.toFixed(2)}%</span>} · as of {fmtDate(data.as_of)}
            </span>
          </div>
          <EChart option={option} style={{ height: 440 }} ariaLabel={pattern ? `${pattern.name} drawn on the price chart` : 'Price chart with no pattern detected'} />
          {!pattern && <p className="pat-nochart muted">No pattern is drawn because none fits the recent prices clearly.</p>}
        </div>

        <div className="pat-side">
          <section className="pat-ai" aria-label="Commentary">
            <div className="pat-ai-tag">{data.source === 'ai' ? 'AI analysis' : 'Plain-English read'}</div>
            <h3>{c.headline}</h3>
            <p>{c.body}</p>
            {c.watch.length > 0 && (
              <ul>
                {c.watch.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            )}
          </section>

          <section className="pat-list" aria-label="Detected patterns">
            <h3>Patterns <span className="pat-count">{items.length}</span></h3>
            {items.length === 0 ? (
              <p className="muted pat-empty">Nothing clear shows right now. That is normal, and the view updates each time you analyse.</p>
            ) : (
              <ul>
                {items.map((p, i) => (
                  <li key={`${p.id}-${i}`}>
                    <button type="button" className={`pat-item${i === sel ? ' on' : ''}`} aria-pressed={i === sel} onClick={() => setSel(i)}>
                      <PatternDiagram id={p.id} size="sm" />
                      <span className="pat-item-main">
                        <span className="pat-item-head"><b>{p.name}</b><StatusChip p={p} /></span>
                        <span className="muted tiny">{rb && p === rb.pattern ? breakLine(rb) : describe(p)}</span>
                        <span className="pat-levels tiny">{levelLines(p).map((t) => <span key={t}>{t}</span>)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
      <p className="pat-foot muted tiny">{c.caveat}</p>

      <Guide guide={data.guide} shown={shown} />
    </>
  )
}

function Guide({ guide, shown }: { guide: PatternGuideItem[]; shown: Set<string> }) {
  return (
    <section className="pat-guide" aria-labelledby="pat-guide-h">
      <h3 id="pat-guide-h">Common patterns, in plain words</h3>
      <p className="sub">What each shape looks like, what it is traditionally taken to mean, and what would change it. These are conventions traders use to describe a chart. They are not predictions.</p>
      <div className="pat-guide-grid">
        {guide.map((g) => (
          <article key={g.id} className={`pat-gcard${shown.has(g.id) ? ' on' : ''}`}>
            <div className="pat-gcard-top">
              <PatternDiagram id={g.id} />
              {shown.has(g.id) && <span className="pat-here">On your chart</span>}
            </div>
            <h4>{g.headline}</h4>
            <div className="pat-gname muted tiny">{g.id.replace(/_/g, ' ')}</div>
            <p><b>Shape.</b> {g.shape}</p>
            <p><b>Reading.</b> {g.reading}</p>
            <p><b>What changes it.</b> {g.change}</p>
            <span className={`pat-lean pat-lean-${g.lean}`}>{g.lean_label}</span>
          </article>
        ))}
      </div>
    </section>
  )
}

export default function PatternsTab({ analysis, narrate }: { analysis: AnalysisResult | null; narrate: boolean }) {
  if (!analysis) return <PatternsLocked />
  return <PatternsLoader key={analysis.analysis_id ?? `${analysis.meta.symbol}|${analysis.meta.end}|${analysis.series.length}`} analysis={analysis} narrate={narrate} />
}

function PatternsLocked() {
  return (
    <section className="card">
      <h2>Chart patterns</h2>
      <p className="sub">Analyze a stock first. This tab then shows the chart patterns in its price history, with a plain-English read.</p>
    </section>
  )
}

function PatternsLoader({ analysis, narrate }: { analysis: AnalysisResult; narrate: boolean }) {
  const load = useLoad(async (signal) => {
    const hit = cache.get(analysis)
    if (hit) return hit
    const r = await chartPatterns(analysis, narrate, signal)
    cache.set(analysis, r)
    return r
  }, [analysis, narrate])
  const data = load.data

  return (
    <section className="card pat-card" aria-labelledby="pat-h" aria-busy={load.loading}>
      <h2 id="pat-h">Chart patterns</h2>
      <p className="sub">
        Common chart shapes found in <b>{analysis.meta.symbol}</b> by fixed rules, drawn on the chart and explained in plain words. It refreshes every time you analyse.
        This describes what the chart looks like. It does not tell you what to do.
      </p>
      {load.error && <InlineError title="Could not read the chart patterns." message={load.error} onRetry={load.reload} />}
      {!data && load.loading && (
        <div className="loading" role="status" aria-live="polite">
          <div className="sk sk-chart"><span>Looking for chart patterns in {analysis.series.length} trading days.</span></div>
        </div>
      )}
      {data && (
        <div className={load.loading ? 'is-stale' : undefined}>
          <PatternsView key={`${data.symbol}|${data.as_of}|${data.patterns.map((p) => p.id).join(',')}|${data.recent_break?.id ?? ''}`} analysis={analysis} data={data} />
        </div>
      )}
    </section>
  )
}
