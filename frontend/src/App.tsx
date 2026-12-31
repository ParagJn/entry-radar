import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { analyze, health } from './api'
import { presetStart } from './lib'
import type { AnalysisResult, AnalyzeForm } from './types'
import InputPanel from './components/InputPanel'
import Verdict from './components/Verdict'
import MainChart from './components/MainChart'
import ZoneWidget from './components/ZoneWidget'
import { DeliveryDeals, RiskBreakdown, SwingMap } from './components/Secondary'
import { EntriesTable, ExitsTable, TradeLog } from './components/Tables'
import AiRead from './components/AiRead'
import ErrorBoundary from './components/ErrorBoundary'
import Glossary from './components/Glossary'
import Tabs, { NavContext, panelDomId, tabDomId, type TabId } from './components/Tabs'
import WatchlistTab from './components/WatchlistTab'
import HistoryTab from './components/HistoryTab'
import JournalTab from './components/JournalTab'
import { useJournalMode } from './live/liveStore'
import LabTab from './components/LabTab'
import PatternsTab from './components/PatternsTab'
import ScreenerTab from './components/ScreenerTab'
import SignalsTab from './components/SignalsTab'
import { CoachProvider, CoachScope } from './coach/CoachProvider'
import CoachToggle from './coach/CoachToggle'
import CoachSlot from './coach/CoachNote'
import CoachRow from './coach/CoachRow'
import ChartLegend from './coach/ChartLegend'
import { ScopedWorkedExample } from './coach/WorkedExample'

const params = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : new URLSearchParams()
const DEMO = params.get('demo')

async function loadFixture(kind: string | null): Promise<AnalysisResult> {
  const mod = kind === 'csv' ? await import('./fixtures/sample-csv.json') : await import('./fixtures/sample.json')
  return (mod.default ?? mod) as unknown as AnalysisResult
}

function Brand() {
  return (
    <div className="brand">
      <svg viewBox="0 0 32 32" width="28" height="28" aria-hidden>
        <circle cx="16" cy="16" r="14" fill="none" stroke="currentColor" strokeWidth="2.2" />
        <circle cx="16" cy="16" r="7.5" fill="none" stroke="currentColor" strokeWidth="1.6" opacity=".45" />
        <path d="M16 16 L26.5 9" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
        <circle cx="26.5" cy="9" r="2.4" fill="currentColor" />
      </svg>
      <span>Entry Radar</span>
    </div>
  )
}

/** The glossary under the Journal opens the group that matches the mode. */
function JournalGlossary() {
  const mode = useJournalMode()
  return <Glossary key={mode} openGroups={[mode === 'live' ? 'Live money and tax' : 'Practice journal']} />
}

function LoadingState() {
  return (
    <div className="loading" role="status" aria-live="polite">
      <div className="sk sk-verdict" />
      <div className="sk sk-chart"><span>Reading the price and volume history. Fetching from Yahoo can take a few seconds.</span></div>
      <div className="sk-row"><div className="sk sk-card" /><div className="sk sk-card" /></div>
    </div>
  )
}

function EmptyState({ onDemo }: { onDemo: () => void }) {
  return (
    <div className="empty">
      <h2>See where a stock has been pushed, and where it has held</h2>
      <p>
        Enter a ticker or upload a CSV. Entry Radar flags the bursts of volume, flushes and quiet stretches in the stock's own history,
        draws buy, sell and stop levels, and tests each entry rule on that same history.
      </p>
      <ul className="empty-steps">
        <li><b>Flags</b> mark ignition days, flushes, quiet bases and fades.</li>
        <li><b>Replay</b> shows how the levels moved day by day, so you can judge them fairly.</li>
        <li><b>Back-tests</b> come with their sample size. Small samples are labelled.</li>
      </ul>
      <button type="button" className="btn btn-ghost" onClick={onDemo}>Explore a sample first</button>
    </div>
  )
}

export default function App() {
  const [result, setResult] = useState<AnalysisResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [ica, setIca] = useState<boolean | null>(null)
  const [demo, setDemo] = useState(false)
  const [tab, setTab] = useState<TabId>('analyze')
  const [symbolSignal, setSymbolSignal] = useState<{ symbol: string; n: number } | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    if (DEMO) return
    health().then((h) => setIca(h.ica_configured)).catch(() => setIca(null))
  }, [])

  const showDemo = useCallback(async (kind: string | null) => {
    setError(null)
    setLoading(true)
    try {
      setResult(await loadFixture(kind))
      setDemo(true)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    if (DEMO) void showDemo(DEMO)
  }, [showDemo])

  const run = async (form: AnalyzeForm) => {
    abortRef.current?.abort()
    const ac = new AbortController()
    abortRef.current = ac
    setLoading(true)
    setError(null)
    try {
      const r = await analyze(form, ac.signal)
      setResult(r)
      setDemo(false)
    } catch (e) {
      if ((e as { name?: string }).name === 'AbortError') return
      setError(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      if (abortRef.current === ac) setLoading(false)
    }
  }

  /** A saved analysis chosen in History: show it on the Analyze tab exactly as stored. */
  const openSaved = (r: AnalysisResult) => {
    abortRef.current?.abort()
    setLoading(false)
    setError(null)
    setResult(r)
    setDemo(false)
    setTab('analyze')
  }

  /** "Analyze now" on the Watchlist: a normal default-range run for that ticker. */
  const analyzeSymbol = (symbol: string) => {
    setTab('analyze')
    setSymbolSignal((s) => ({ symbol, n: (s?.n ?? 0) + 1 }))
    void run({ symbol, start: presetStart('2Y') || undefined, narrate: ica !== false })
  }

  const nav = useMemo(() => ({ go: setTab }), [])

  return (
    <CoachProvider>
    <NavContext.Provider value={nav}>
    <div className="app">
      <header className="topbar">
        <div className="brand-group">
          <Brand />
          <CoachToggle />
        </div>
        <p className="tagline">Pattern analysis for high-risk entries</p>
      </header>
      <Tabs active={tab} onChange={setTab} enabled={{ patterns: result != null }} />
      <main>
        {tab === 'patterns' && (
          <div role="tabpanel" id={panelDomId('patterns')} aria-labelledby={tabDomId('patterns')} className="tab-panel">
            <ErrorBoundary label="Chart patterns" resetKey={result} detail="Something went wrong while showing the chart patterns. Please send this text so it can be fixed:">
              <PatternsTab analysis={result} narrate={ica !== false} />
            </ErrorBoundary>
          </div>
        )}
        {tab === 'signals' && (
          <div role="tabpanel" id={panelDomId('signals')} aria-labelledby={tabDomId('signals')} className="tab-panel">
            <ErrorBoundary label="Signals" resetKey={tab} detail="Something went wrong while showing the signals. Please send this text so it can be fixed:">
              <SignalsTab onAnalyze={analyzeSymbol} />
            </ErrorBoundary>
          </div>
        )}
        {tab === 'screener' && (
          <div role="tabpanel" id={panelDomId('screener')} aria-labelledby={tabDomId('screener')} className="tab-panel">
            <ErrorBoundary label="Screener" resetKey={tab} detail="Something went wrong while showing the screener. Please send this text so it can be fixed:">
              <ScreenerTab onAnalyze={analyzeSymbol} />
            </ErrorBoundary>
          </div>
        )}
        {tab === 'watchlist' && (
          <div role="tabpanel" id={panelDomId('watchlist')} aria-labelledby={tabDomId('watchlist')} className="tab-panel">
            <ErrorBoundary label="Watchlist" resetKey={tab} detail="Something went wrong while showing your watchlist. Please send this text so it can be fixed:">
              <WatchlistTab onAnalyze={analyzeSymbol} />
            </ErrorBoundary>
          </div>
        )}
        {tab === 'history' && (
          <div role="tabpanel" id={panelDomId('history')} aria-labelledby={tabDomId('history')} className="tab-panel">
            <ErrorBoundary label="History" resetKey={tab} detail="Something went wrong while showing your history. Please send this text so it can be fixed:">
              <HistoryTab onOpen={openSaved} />
            </ErrorBoundary>
          </div>
        )}
        {tab === 'journal' && (
          <div role="tabpanel" id={panelDomId('journal')} aria-labelledby={tabDomId('journal')} className="tab-panel">
            <ErrorBoundary label="Journal" resetKey={tab} detail="Something went wrong while showing your journal. Please send this text so it can be fixed:">
              <JournalTab />
              <JournalGlossary />
            </ErrorBoundary>
          </div>
        )}
        {/* Kept mounted (hidden) so the results and the "settings tried" counter survive a visit to another tab. */}
        <div role="tabpanel" id={panelDomId('lab')} aria-labelledby={tabDomId('lab')} className="tab-panel" hidden={tab !== 'lab'}>
          <ErrorBoundary label="Backtest Lab" detail="Something went wrong while showing the Backtest Lab. Please send this text so it can be fixed:">
            <LabTab analysis={result} />
          </ErrorBoundary>
        </div>
        <div role="tabpanel" id={panelDomId('analyze')} aria-labelledby={tabDomId('analyze')} className="tab-panel" hidden={tab !== 'analyze'}>
        <InputPanel loading={loading} error={error} icaConfigured={ica} onSubmit={run} onDemo={() => void showDemo(null)} symbolSignal={symbolSignal} />

        {loading && !result ? <LoadingState /> : null}
        {!loading && !result && !error ? <EmptyState onDemo={() => void showDemo(null)} /> : null}

        {result && (
          <CoachScope kind="analysis" analysis={result}>
          <div className={`results ${loading ? 'is-stale' : ''}`} aria-busy={loading}>
            {demo && <div className="demo-note">Sample data. This is generated for demonstration and is not a real stock history.</div>}
            <ErrorBoundary label="Verdict" resetKey={result}><Verdict result={result} /></ErrorBoundary>
            <CoachSlot id="verdict" />
            <ErrorBoundary label="Main chart" resetKey={result}><MainChart result={result} /></ErrorBoundary>
            <ErrorBoundary label="Demand and supply zones" resetKey={result}><ZoneWidget result={result} /></ErrorBoundary>
            <CoachSlot id="chart_story" />
            <CoachSlot id="chart_reading"><ChartLegend /></CoachSlot>
            {result.meta.has_delivery || result.meta.has_deals ? (
              <div className="grid-3">
                <ErrorBoundary label="Swing map" resetKey={result}><SwingMap result={result} /></ErrorBoundary>
                <ErrorBoundary label="Delivery and bulk deals" resetKey={result}><DeliveryDeals result={result} /></ErrorBoundary>
                <ErrorBoundary label="Risk breakdown" resetKey={result}><RiskBreakdown risk={result.risk} /></ErrorBoundary>
              </div>
            ) : (
              <div className="grid-wide">
                <ErrorBoundary label="Swing map" resetKey={result}><SwingMap result={result} tall /></ErrorBoundary>
                <ErrorBoundary label="Risk breakdown" resetKey={result}><RiskBreakdown risk={result.risk} /></ErrorBoundary>
              </div>
            )}
            <CoachRow>
              <CoachSlot id="swing_map" />
              <CoachSlot id="risk" />
              {result.meta.has_delivery || result.meta.has_deals ? <CoachSlot id="delivery_deals" /> : null}
            </CoachRow>
            <CoachSlot id="position_size"><ScopedWorkedExample /></CoachSlot>
            <CoachSlot id="entries" />
            <ErrorBoundary label="Entry rules" resetKey={result}><EntriesTable result={result} /></ErrorBoundary>
            <div className="grid-2">
              <ErrorBoundary label="Exit rules" resetKey={result}><ExitsTable result={result} /></ErrorBoundary>
              <ErrorBoundary label="AI read" resetKey={result}><AiRead result={result} /></ErrorBoundary>
            </div>
            <ErrorBoundary label="Trade log" resetKey={result}><TradeLog result={result} /></ErrorBoundary>
            <Glossary />
          </div>
          </CoachScope>
        )}
        </div>
      </main>
      <footer className="disclaimer" role="contentinfo">
        <strong>Pattern analysis of past data, not advice.</strong> Prices and volume cannot prove manipulation. High risk: you can lose most of what you put in.
      </footer>
    </div>
    </NavContext.Provider>
    </CoachProvider>
  )
}
