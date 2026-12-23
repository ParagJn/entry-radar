import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import { labBacktest } from '../api'
import { errMessage } from '../hooks'
import { fmtDate } from '../lib'
import {
  buildLabRequest, defaultLabForm, defaultRulesFor, recordTry, ruleAvailability, seriesProblem, validateLabForm,
  type LabErrors, type LabForm, type LabTry,
} from '../lab'
import type { AnalysisResult, LabResult } from '../types'
import { NavContext } from './Tabs'
import ErrorBoundary from './ErrorBoundary'
import Glossary from './Glossary'
import Controls from './lab/Controls'
import { EquityPanel, RuleTable, StatCards, TradeList, Warnings } from './lab/Results'
import { IsThisReal } from './lab/Honesty'
import { CoachScope } from '../coach/CoachProvider'
import CoachSlot from '../coach/CoachNote'

function Disclaimer() {
  return (
    <div className="lab-disclaimer" role="note">
      <strong>A back-test looks at the past.</strong> It cannot tell you what will happen next. A rule that did well before can fail tomorrow.
    </div>
  )
}

function NeedAnalysis() {
  const nav = useContext(NavContext)
  return (
    <section className="card card-muted lab-empty">
      <h2>Run an analysis first</h2>
      <p>The lab replays the rules on that stock's prices.</p>
      <button type="button" className="btn btn-primary" onClick={() => nav.go('analyze')}>Go to Analyze</button>
    </section>
  )
}

function ResultsSkeleton({ slow }: { slow: boolean }) {
  return (
    <div className="loading" role="status" aria-live="polite">
      <div className="sk sk-verdict" />
      <div className="sk sk-chart"><span>{slow ? 'Checking how fragile the settings are. This takes a little longer.' : 'Replaying the rules on the price history.'}</span></div>
      <div className="sk-row"><div className="sk sk-card" /><div className="sk sk-card" /></div>
    </div>
  )
}

function LabBody({ analysis }: { analysis: AnalysisResult }) {
  const rules = useMemo(() => ruleAvailability(analysis), [analysis])
  const [form, setForm] = useState<LabForm>(() => defaultLabForm(defaultRulesFor(analysis)))
  const [errors, setErrors] = useState<LabErrors>({})
  const [result, setResult] = useState<LabResult | null>(null)
  const [apiError, setApiError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [tries, setTries] = useState<LabTry[]>([])
  const [asked, setAsked] = useState({ luck: true, sens: false })
  const [visited, setVisited] = useState(false)
  const abortRef = useRef<AbortController | null>(null)
  const problem = seriesProblem(analysis.series?.length ?? 0)

  // A different stock or date range is a different experiment: start fresh.
  const seriesKey = `${analysis.meta?.symbol}|${analysis.meta?.start}|${analysis.meta?.end}|${analysis.series?.length}`
  useEffect(() => {
    abortRef.current?.abort()
    setForm(defaultLabForm(defaultRulesFor(analysis)))
    setErrors({})
    setResult(null)
    setApiError(null)
    setLoading(false)
    setTries([])
    setVisited(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seriesKey])
  useEffect(() => () => abortRef.current?.abort(), [])

  const change = (next: LabForm) => {
    setForm(next)
    if (Object.keys(errors).length) setErrors(validateLabForm(next).errors)
  }

  const run = async () => {
    setApiError(null)
    if (problem) return setApiError(problem)
    const v = validateLabForm(form)
    setErrors(v.errors)
    if (!v.settings) return
    abortRef.current?.abort()
    const ac = new AbortController()
    abortRef.current = ac
    setLoading(true)
    try {
      const r = await labBacktest(buildLabRequest(analysis, v.settings), ac.signal)
      if (ac.signal.aborted) return
      setResult(r)
      setAsked({ luck: v.settings.include_luck_check, sens: v.settings.include_sensitivity })
      setTries((t) => recordTry(t, v.settings!, r.summary))
    } catch (e) {
      if ((e as { name?: string }).name === 'AbortError') return
      setApiError(errMessage(e))
    } finally {
      if (abortRef.current === ac) setLoading(false)
    }
  }

  const m = analysis.meta
  return (
    <div className="stack lab">
      <Disclaimer />
      <section className="card lab-target" aria-label="Stock being tested">
        <div>
          <div className="stat-k">Testing</div>
          <h2>{m?.symbol ?? 'This stock'}</h2>
        </div>
        <div className="lab-target-r">
          {fmtDate(m?.start)} to {fmtDate(m?.end)}
          <span className="muted"> &middot; {analysis.series?.length ?? 0} trading days</span>
        </div>
      </section>

      <Controls
        form={form} errors={errors} rules={rules} loading={loading} onChange={change}
        onReset={() => { setForm(defaultLabForm(defaultRulesFor(analysis))); setErrors({}) }}
        onRun={() => { setVisited(true); void run() }}
      />

      {problem && <div className="error" role="alert"><strong>Cannot run.</strong> {problem}</div>}
      {apiError && !problem && <div className="error" role="alert"><strong>Could not run the back-test.</strong> {apiError}</div>}

      {loading && !result ? <ResultsSkeleton slow={form.sensitivity} /> : null}
      {!loading && !result && !apiError ? (
        <div className="empty-inline">Choose your settings and press <strong>Run back-test</strong>. Nothing has been run yet.</div>
      ) : null}

      {result && (
        <CoachScope kind="lab" analysis={analysis} lab={result} tries={tries.length}>
        <div className={`results lab-results ${loading ? 'is-stale' : ''}`} aria-busy={loading}>
          <ErrorBoundary label="Warnings" resetKey={result} detail="Something went wrong while drawing this part of the lab. Please send this text so it can be fixed:">
            <Warnings warnings={result.warnings} notes={result.notes} firstVisit={visited} />
          </ErrorBoundary>
          <CoachSlot id="lab_costs" />
          {result.is_default && (
            <div className="notice notice-info" role="status">
              These numbers match the Entry rules table on the Analyze tab because the settings are the defaults and costs are zero.
            </div>
          )}
          <ErrorBoundary label="Numbers" resetKey={result} detail="Something went wrong while drawing this part of the lab. Please send this text so it can be fixed:"><StatCards result={result} /></ErrorBoundary>
          <CoachSlot id="lab_numbers" />
          <ErrorBoundary label="Money over time" resetKey={result} detail="Something went wrong while drawing this chart. Please send this text so it can be fixed:"><EquityPanel result={result} /></ErrorBoundary>
          <CoachSlot id="lab_equity" />
            <ErrorBoundary label="Rule by rule" resetKey={result} detail="Something went wrong while drawing this table. Please send this text so it can be fixed:"><RuleTable result={result} /></ErrorBoundary>
          <ErrorBoundary label="Trades" resetKey={result} detail="Something went wrong while drawing this table. Please send this text so it can be fixed:"><TradeList result={result} /></ErrorBoundary>
          <ErrorBoundary label="Is this real" resetKey={result} detail="Something went wrong while drawing this part of the lab. Please send this text so it can be fixed:"><IsThisReal result={result} tries={tries} lucked={asked.luck} sensed={asked.sens} /></ErrorBoundary>
        </div>
        </CoachScope>
      )}
    </div>
  )
}

/** The Backtest Lab tab. Needs a loaded analysis (its price rows are what the lab replays). */
export default function LabTab({ analysis }: { analysis: AnalysisResult | null }) {
  return (
    <>
      {analysis ? <LabBody analysis={analysis} /> : <><Disclaimer /><NeedAnalysis /></>}
      <Glossary openGroups={['Back-testing']} />
    </>
  )
}
