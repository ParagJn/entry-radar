import { useEffect, useRef, useState } from 'react'
import { deleteScreen, getScreen, listScreens, savedScreenTradingView, screenerInfo, screenerInterpret, screenerRun, screenerTradingView } from '../api'
import { errMessage, useLoad } from '../hooks'
import { fmtPct, fmtPx } from '../lib'
import { COLUMNS, csvFileName, pastedSymbols, saveTextFile, symbolsFromCsv, toCsv, UNIVERSE_LABEL } from '../screener'
import { fmtSavedAt } from '../journal'
import type { SavedScreen, ScreenerResult, ScreenerRow, ScreenerSpec } from '../types'
import { ConfirmButton, InlineError, Notice } from './ui'

type Step = 'idle' | 'reading' | 'fetching' | 'done'
const STEPS = ['Reading your request', 'Matching each condition to a metric', 'Checking every rule', "Getting prices from Yahoo Finance and finding today's matches"]

function Cell({ id, row }: { id: keyof ScreenerRow; row: ScreenerRow }) {
  const v = row[id]
  if (id === 'symbol')
    return <><b>{row.symbol.replace(/\.NS$/, '')}</b><div className="muted tiny sc-name">{row.name}</div></>
  if (id === 'price') return <>{typeof v === 'number' ? `\u20b9${fmtPx(v)}` : '\u2013'}</>
  if (id.startsWith('change_') || id === 'vs_ma200_pct') {
    const n = v as number | null
    return <span className={n == null ? 'muted' : n >= 0 ? 'pos' : 'neg'}>{fmtPct(n, { digits: 2 })}</span>
  }
  if (id === 'from_52w_high_pct') return <>{fmtPct(v as number | null, { signed: false, digits: 1 })}</>
  if (id === 'vol_ratio') return <>{v == null ? '\u2013' : `${(v as number).toFixed(1)}x`}</>
  if (id === 'rsi14' || id === 'rs_score') return <>{v == null ? '\u2013' : Math.round(v as number)}</>
  if (id === 'market_cap_cr') return <>{v == null ? '\u2013' : Math.round(v as number).toLocaleString('en-IN')}</>
  if (id === 'sector') return <span className="sc-sector">{v == null ? '\u2013' : row.is_bank ? 'Banks' : String(v)}</span>
  return <>{v == null ? '\u2013' : String(v)}</>
}

const SHOWN: (keyof ScreenerRow)[] = ['symbol', 'price', 'change_5d_pct', 'rsi14', 'from_52w_high_pct', 'vol_ratio', 'rs_score', 'stage']
const SHOWN_NO_PRICES: (keyof ScreenerRow)[] = ['symbol', 'sector', 'market_cap_cr', 'tv_symbol']

export default function ScreenerTab({ onAnalyze }: { onAnalyze: (symbol: string) => void }) {
  const info = useLoad((s) => screenerInfo(s), [])
  const [q, setQ] = useState('')
  const [step, setStep] = useState<Step>('idle')
  const [error, setError] = useState<string | null>(null)
  const [read, setRead] = useState<{ title: string; summary: string; chips: { metric: string; text: string }[]; unsupported: string[]; spec: ScreenerSpec } | null>(null)
  const [result, setResult] = useState<ScreenerResult | null>(null)
  const [list, setList] = useState<string[] | null>(null)
  const [pasteOpen, setPasteOpen] = useState(false)
  const [paste, setPaste] = useState('')
  const [allCols, setAllCols] = useState(false)
  const [tvBusy, setTvBusy] = useState(false)
  const [asked, setAsked] = useState('')
  const saved = useLoad((sg) => listScreens(30, sg), [])
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [tvNote, setTvNote] = useState<string | null>(null)
  const abort = useRef<AbortController | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => () => abort.current?.abort(), [])

  const busy = step === 'reading' || step === 'fetching'
  const ai = info.data?.ai !== false

  const execute = async (spec: ScreenerSpec, ac: AbortController, meta?: { title?: string; source?: 'ai' | 'manual' }) => {
    setStep('fetching')
    const r = await screenerRun(spec, ac.signal, asked || q.trim(), meta)
    if (ac.signal.aborted) return
    if (r.run_id) saved.reload()
    setResult(r)
    setRead((cur) => (cur ? { ...cur, spec: r.spec, chips: r.chips, summary: r.summary } : { title: r.title, summary: r.summary, chips: r.chips, unsupported: [], spec: r.spec }))
    setStep('done')
  }

  const fail = (e: unknown) => {
    if ((e as { name?: string })?.name === 'AbortError') return
    setError(errMessage(e))
    setStep('idle')
  }

  const ask = async () => {
    const text = q.trim()
    if (text.length < 3) return setError('Type a few words about the stocks you want to find.')
    abort.current?.abort()
    const ac = new AbortController()
    abort.current = ac
    setError(null); setResult(null); setRead(null); setStep('reading'); setAsked(text)
    try {
      const i = await screenerInterpret(text, ac.signal)
      if (ac.signal.aborted) return
      const spec: ScreenerSpec = list ? { ...i.spec, universe: { kind: 'list', symbols: list } } : i.spec
      setRead({ ...i, spec })
      await execute(spec, ac, { title: i.title, source: 'ai' })
    } catch (e) {
      fail(e)
    }
  }

  const rerun = async (spec: ScreenerSpec) => {
    abort.current?.abort()
    const ac = new AbortController()
    abort.current = ac
    setError(null); setResult(null)
    try { await execute(spec, ac, { title: read?.title, source: 'manual' }) } catch (e) { fail(e) }
  }

  const loadFile = async (f: File | undefined) => {
    if (!f) return
    if (!/\.csv$|\.txt$/i.test(f.name)) return setError('Choose a .csv file (for example one exported from here, or a list of tickers).')
    if (f.size > 2_000_000) return setError('That file is too large. A list of tickers should be under 2 MB.')
    const syms = symbolsFromCsv(await f.text())
    if (!syms.length) return setError('I could not find any tickers in that file. Use a column named symbol or ticker, or one ticker per line.')
    setError(null); setList(syms)
  }
  const usePaste = () => {
    const syms = pastedSymbols(paste)
    if (!syms.length) return setError('I could not read any tickers there. Use Yahoo style (KROSS.NS) or Google style (NSE:KROSS), separated by spaces, commas or lines.')
    setError(null); setList(syms); setPasteOpen(false)
  }

  const openSaved = async (it: SavedScreen) => {
    setOpeningId(it.id); setError(null)
    try {
      const full = await getScreen(it.id)
      const r = full.response
      setResult(r); setRead({ title: r.title, summary: r.summary, chips: r.chips, unsupported: r.unsupported ?? [], spec: r.spec })
      setAsked(full.prompt ?? ''); setQ(full.prompt ?? ''); setStep('done'); setTvNote(null)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      setError(`Could not open that saved screen. ${errMessage(e)}`)
    } finally {
      setOpeningId(null)
    }
  }
  const repeatSaved = async (it: SavedScreen) => {
    setOpeningId(it.id); setError(null)
    try {
      const full = await getScreen(it.id)
      const spec = full.response.spec
      setQ(full.prompt ?? ''); setAsked(full.prompt ?? ''); setRead(null); setResult(null)
      abort.current?.abort()
      const ac = new AbortController()
      abort.current = ac
      setRead({ title: full.response.title, summary: full.response.summary, chips: full.response.chips, unsupported: full.response.unsupported ?? [], spec })
      await execute(spec, ac, { title: full.response.title, source: full.source })
    } catch (e) {
      fail(e)
    } finally {
      setOpeningId(null)
    }
  }
  const removeSaved = async (it: SavedScreen) => {
    try {
      await deleteScreen(it.id)
      saved.setData((p) => (p ? p.filter((x) => x.id !== it.id) : p))
    } catch (e) {
      setError(`Could not delete that saved screen. ${errMessage(e)}`)
    }
  }
  const downloadSavedTv = async (it: SavedScreen) => {
    setError(null)
    try {
      const f = await savedScreenTradingView(it.id)
      saveTextFile(f.text, f.fileName)
    } catch (e) {
      setError(errMessage(e))
    }
  }

  const download = () => {
    if (!result) return
    saveTextFile('\ufeff' + toCsv(result), csvFileName(result), 'text/csv;charset=utf-8')
  }

  const downloadTv = async () => {
    if (!result || !read) return
    setTvBusy(true); setTvNote(null); setError(null)
    try {
      const f = await screenerTradingView(read.spec, read.title)
      saveTextFile(f.text, f.fileName)
      setTvNote(`Saved ${f.count} symbols to ${f.fileName}.`)
    } catch (e) {
      setError(errMessage(e))
    } finally {
      setTvBusy(false)
    }
  }

  const noPrices = result?.prices_used === false
  const cols = allCols ? COLUMNS.filter((c) => c.id !== 'name').map((c) => c.id) : noPrices ? SHOWN_NO_PRICES : SHOWN
  const canTv = !!read && read.spec.universe.kind !== 'top'
  const labelOf = (id: string) => COLUMNS.find((c) => c.id === id)?.label ?? id

  return (
    <div className="sc-grid">
      <div className="sc-left">
        <section className="sc-ask" aria-labelledby="sc-ask-h">
          <h2 id="sc-ask-h" className="sc-eyebrow">Ask the screener</h2>
          <form onSubmit={(e) => { e.preventDefault(); void ask() }}>
            <label className="sr-only" htmlFor="sc-q">Describe the stocks you want to find</label>
            <textarea id="sc-q" className="sc-q" rows={3} value={q} maxLength={500} placeholder="For example: stocks in Markup with RSI between 50 and 70, strongest relative strength first"
              onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void ask() } }} disabled={busy} />
            <div className="sc-ask-foot">
              <div className="sc-list-tools">
                {list ? (
                  <span className="sc-chip-list">{list.length} stocks from your list <button type="button" className="link" onClick={() => setList(null)}>Use the largest NSE stocks instead</button></span>
                ) : (
                  <>
                    <button type="button" className="link" onClick={() => setPasteOpen((o) => !o)}>Use my own list</button>
                    <span className="muted tiny"> or </span>
                    <button type="button" className="link" onClick={() => fileRef.current?.click()}>import a CSV</button>
                    <input ref={fileRef} type="file" accept=".csv,.txt,text/csv" hidden onChange={(e) => { void loadFile(e.target.files?.[0]); e.target.value = '' }} />
                  </>
                )}
              </div>
              <button type="submit" className="btn sc-go" disabled={busy || !ai}>{busy ? 'Working' : 'Build screen'}</button>
            </div>
          </form>
          {pasteOpen && (
            <div className="sc-paste">
              <label htmlFor="sc-paste" className="tiny muted">Paste tickers (Yahoo style KROSS.NS or Google style NSE:KROSS), up to 500</label>
              <textarea id="sc-paste" rows={3} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder="RELIANCE.NS, INFY.NS, NSE:TCS" />
              <button type="button" className="btn btn-ghost btn-sm" onClick={usePaste}>Use this list</button>
            </div>
          )}
          {info.data && !ai && <p className="sc-warn">Asking in plain English needs the AI key (IBM_ICA_API_KEY in .env), which is not set.</p>}
          {info.data && ai && (
            <div className="sc-examples" aria-label="Examples">
              {info.data.examples.map((e) => <button key={e} type="button" className="sc-ex" disabled={busy} onClick={() => setQ(e)}>{e}</button>)}
            </div>
          )}
        </section>

        <SavedList items={saved.data ?? []} loading={saved.loading && !saved.data} error={saved.error} busy={busy || openingId != null} openingId={openingId}
          onOpen={(it) => void openSaved(it)} onRepeat={(it) => void repeatSaved(it)} onTv={(it) => void downloadSavedTv(it)} onDelete={(it) => void removeSaved(it)} onRetry={saved.reload} />

        {busy && (
          <section className="sc-work" role="status" aria-live="polite" aria-label="Working">
            <h3 className="sc-eyebrow sc-eyebrow-dark">The screener is working</h3>
            <ol>
              {STEPS.map((s, i) => {
                const done = step === 'fetching' ? i < 3 : false
                const now = step === 'reading' ? i === 0 : i === 3
                return <li key={s} className={done ? 'done' : now ? 'now' : ''}><span className="sc-tick" aria-hidden>{done ? '\u2713' : ''}</span>{s}</li>
              })}
            </ol>
          </section>
        )}
      </div>

      <div className="sc-right">
        {error && <InlineError title="That did not work." message={error} />}
        {read && (
          <section className="sc-read" aria-labelledby="sc-read-h">
            <div className="sc-eyebrow sc-eyebrow-dark">How I read your request</div>
            <h3 id="sc-read-h">{read.title}</h3>
            <p>{read.summary}</p>
            <div className="sc-chips">
              <span className="sc-pill"><span className="muted">Universe</span> {UNIVERSE_LABEL(read.spec.universe)}</span>
              {read.chips.map((c, i) => <span key={i} className="sc-pill"><span className="sc-dot" aria-hidden />{c.text}</span>)}
              {read.chips.length === 0 && <span className="sc-pill">No conditions: every stock, ranked</span>}
            </div>
            {read.unsupported.length > 0 && (
              <p className="sc-unsup">I left out {read.unsupported.map((u) => `"${u}"`).join(', ')} because I cannot check {read.unsupported.length === 1 ? 'that' : 'those'} from price history. The screen above does not include {read.unsupported.length === 1 ? 'it' : 'them'}.</p>
            )}
          </section>
        )}

        {result && (
          <section className="sc-results" aria-labelledby="sc-res-h">
            <div className="sc-res-head">
              <h3 id="sc-res-h">{result.matched} stock{result.matched === 1 ? '' : 's'} match{result.matched === 1 ? 'es' : ''}</h3>
              <span className="muted tiny">{result.prices_used === false ? 'Sectors from NSE, market caps from Yahoo' : `Yahoo prices, latest close ${result.as_of ?? ''}`}</span>
            </div>
            {result.universe_note?.source && (
              <p className="muted tiny sc-source">
                Stock list: {result.universe_note.label}, from {result.universe_note.source}, {result.universe_note.stale ? 'saved copy from' : 'fetched'} {result.universe_note.fetched_on}.
                {result.prices_used === false ? ' Sectors are NSE\u2019s. Market caps are from Yahoo Finance.' : ''}
              </p>
            )}
            {(result.notes ?? []).map((n) => <div key={n} className="notice notice-info sc-note" role="status">{n}</div>)}
            <p className="muted tiny sc-cover">
              Looked at {result.screened} of {result.requested} stocks{result.screened < result.requested ? ` (${result.requested - result.screened} had no usable price history)` : ''}.
              {result.matched > result.rows.length ? ` Showing the top ${result.rows.length} here; the TradingView file has all ${result.matched}.` : ''}
            </p>
            {result.rows.length === 0 ? (
              <p className="sc-none">No stock passes every rule today. Rules that are very tight, or that disagree with each other, often match nothing. Try loosening one.</p>
            ) : (
              <>
                <div className="table-scroll sc-scroll" tabIndex={0} role="region" aria-label="Screen results">
                  <table className="data sc-table">
                    <thead>
                      <tr>{cols.map((c) => <th key={c} scope="col" className={`${c === 'symbol' || c === 'stage' || c === 'as_of' ? '' : 'num'} sc-c-${c}`}>{labelOf(c)}</th>)}<th scope="col"><span className="sr-only">Open</span></th></tr>
                    </thead>
                    <tbody>
                      {result.rows.map((r) => (
                        <tr key={r.symbol}>
                          {cols.map((c) => <td key={c} className={`${c === 'symbol' || c === 'stage' || c === 'as_of' ? '' : 'num'} sc-c-${c}`}><Cell id={c} row={r} /></td>)}
                          <td className="act-cell"><button type="button" className="btn btn-ghost btn-sm" onClick={() => onAnalyze(r.symbol)}>Analyze</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="sc-actions">
                  {canTv && (
                    <button type="button" className="btn btn-primary btn-sm" disabled={tvBusy} onClick={() => void downloadTv()}
                      title="A .txt file with one NSE:SYMBOL per line, for TradingView's Import list">
                      {tvBusy ? 'Preparing' : `Download for TradingView (${result.matched})`}
                    </button>
                  )}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={download}>Download CSV</button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAllCols((a) => !a)}>{allCols ? 'Fewer columns' : 'All columns'}</button>
                  <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => { setList(result.rows.map((r) => r.symbol)); setRead(null); setResult(null); setStep('idle') }}>
                    Screen these {result.rows.length} again
                  </button>
                </div>
              </>
            )}
            {tvNote && <Notice>{tvNote} In TradingView: open the watchlist panel, choose the list menu, then Import list, and pick this file.</Notice>}
            {read && <RuleEditor key={JSON.stringify(read.spec)} spec={read.spec} info={info.data?.metrics ?? []} sectors={info.data?.sectors ?? []} indexes={info.data?.indexes ?? []} busy={busy} onRun={(s) => void rerun(s)} />}
            <p className="sc-foot muted tiny">The screener describes what the prices show. It does not recommend buying or selling. Yahoo data is delayed and can be wrong; check a stock on the Analyze tab before you rely on it.</p>
          </section>
        )}

        {!busy && !result && !error && !read && (
          <section className="sc-intro">
            <h3>Find stocks, or build a TradingView watchlist, by describing it</h3>
            <p>Type what you are looking for in plain English. The screener turns it into rules, shows you exactly how it read the request, then checks Yahoo Finance prices for the {info.data?.universe_sizes?.length ? 'largest NSE stocks' : 'stocks'} and lists the matches.</p>
            <ul>
              <li><b>Every rule is checked.</b> Rules come from a fixed menu of {info.data?.metrics.length ?? 15} metrics the app can compute from prices: price moves, RSI, the 52-week range, volume, moving averages, relative strength and market stage.</li>
              <li><b>You can export it.</b> Download the matches as a CSV, then import that file later to screen the same group again.</li>
              <li><b>Not covered:</b> P/E, dividends, sectors, news and anything that is not in the price history.</li>
            </ul>
          </section>
        )}
      </div>
    </div>
  )
}

function RuleEditor({ spec, info, sectors, indexes, busy, onRun }: { spec: ScreenerSpec; info: { id: string; label: string; kind: string; unit: string }[]; sectors: string[]; indexes: { id: string; label: string }[]; busy: boolean; onRun: (s: ScreenerSpec) => void }) {
  const [open, setOpen] = useState(false)
  const [conds, setConds] = useState(spec.conditions)
  const [size, setSize] = useState(spec.universe.kind === 'top' ? spec.universe.size : 0)
  const [index, setIndex] = useState(spec.universe.kind === 'index' ? spec.universe.index : '')
  const [lim, setLim] = useState(spec.limit)
  const nums = info.filter((m) => m.kind === 'number')
  if (!open) return <div className="sc-actions"><button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(true)}>Adjust the rules</button></div>
  const set = (i: number, patch: Partial<(typeof conds)[number]>) => setConds((c) => c.map((x, k) => (k === i ? { ...x, ...patch } : x)))
  const num = (v: string) => (v.trim() === '' || Number.isNaN(Number(v)) ? NaN : Number(v))
  return (
    <form className="sc-edit" onSubmit={(e) => { e.preventDefault(); onRun({ ...spec, conditions: conds, limit: lim, universe: spec.universe.kind === 'top' ? { kind: 'top', size } : spec.universe.kind === 'index' ? { kind: 'index', index } : spec.universe }) }}>
      <h4>Adjust the rules</h4>
      {conds.map((c, i) => {
        const m = info.find((x) => x.id === c.metric)
        const between = c.op === 'between'
        const arr = Array.isArray(c.value) ? (c.value as unknown[]) : []
        return (
          <div className="sc-rule" key={i}>
            <span className="sc-rule-name">{m?.label ?? c.metric}</span>
            {m?.kind === 'sector' ? (
              <select value={Array.isArray(c.value) ? String(c.value[0]) : String(c.value)} onChange={(e) => set(i, { op: 'eq', value: e.target.value })} aria-label="Sector">
                {sectors.map((x) => <option key={x}>{x}</option>)}
              </select>
            ) : m?.kind === 'stage' ? (
              <select value={Array.isArray(c.value) ? String(c.value[0]) : String(c.value)} onChange={(e) => set(i, { op: 'eq', value: e.target.value })} aria-label="Market stage">
                {['Markup', 'Accumulation', 'Distribution', 'Markdown'].map((s) => <option key={s}>{s}</option>)}
              </select>
            ) : (
              <>
                <select value={c.op} onChange={(e) => set(i, { op: e.target.value, value: e.target.value === 'between' ? [Number(arr[0] ?? 0), Number(arr[1] ?? 0)] : Number(arr[0] ?? c.value ?? 0) })} aria-label={`${m?.label} comparison`}>
                  <option value="gt">above</option><option value="gte">at least</option><option value="lt">below</option><option value="lte">at most</option><option value="between">between</option>
                </select>
                {between ? (
                  <>
                    <input type="number" step="any" value={String(arr[0] ?? '')} onChange={(e) => set(i, { value: [num(e.target.value), Number(arr[1])] })} aria-label="Low" />
                    <span className="muted">and</span>
                    <input type="number" step="any" value={String(arr[1] ?? '')} onChange={(e) => set(i, { value: [Number(arr[0]), num(e.target.value)] })} aria-label="High" />
                  </>
                ) : (
                  <input type="number" step="any" value={String(c.value ?? '')} onChange={(e) => set(i, { value: num(e.target.value) })} aria-label="Value" />
                )}
                <span className="muted tiny">{m?.unit}</span>
              </>
            )}
            <button type="button" className="link" onClick={() => setConds((x) => x.filter((_, k) => k !== i))} aria-label={`Remove ${m?.label}`}>Remove</button>
          </div>
        )
      })}
      <div className="sc-rule">
        <select value="" onChange={(e) => { const id = e.target.value; if (!id) return; setConds((c) => [...c, id === 'stage' ? { metric: 'stage', op: 'eq', value: 'Markup' } : id === 'sector' ? { metric: 'sector', op: 'eq', value: sectors[0] ?? 'Healthcare' } : { metric: id, op: 'gt', value: 0 }]) }} aria-label="Add a rule">
          <option value="">{'Add a rule\u2026'}</option>
          {nums.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
          <option value="stage">Market stage</option>
          <option value="sector">Sector</option>
        </select>
        {spec.universe.kind === 'index' && indexes.length > 0 && (
          <label className="tiny muted">Stocks from <select value={index} onChange={(e) => setIndex(e.target.value)}>{indexes.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</select></label>
        )}
        {spec.universe.kind === 'top' && (
          <label className="tiny muted">Look at the <select value={size} onChange={(e) => setSize(Number(e.target.value))}>{[50, 100, 250, 500].map((n) => <option key={n} value={n}>{n}</option>)}</select> largest</label>
        )}
        <label className="tiny muted">Show up to <select value={lim} onChange={(e) => setLim(Number(e.target.value))}>{[10, 25, 50, 100, 200, 500].map((n) => <option key={n} value={n}>{n}</option>)}</select></label>
      </div>
      <div className="sc-actions">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>Run again</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  )
}

function SavedList({ items, loading, error, busy, openingId, onOpen, onRepeat, onTv, onDelete, onRetry }: {
  items: SavedScreen[]; loading: boolean; error: string | null; busy: boolean; openingId: string | null
  onOpen: (s: SavedScreen) => void; onRepeat: (s: SavedScreen) => void; onTv: (s: SavedScreen) => void; onDelete: (s: SavedScreen) => void; onRetry: () => void
}) {
  return (
    <section className="sc-saved" aria-labelledby="sc-saved-h">
      <h3 id="sc-saved-h" className="sc-eyebrow">Your saved screens</h3>
      {error && <InlineError title="Could not load your saved screens." message={error} onRetry={onRetry} />}
      {loading ? <p className="muted tiny">Loading</p> : items.length === 0 && !error ? (
        <p className="muted tiny">Nothing saved yet. Every screen you run is saved here, so you can open it again or build the same TradingView list later.</p>
      ) : (
        <ul>
          {items.map((it) => (
            <li key={it.id} className="sc-saved-item">
              <button type="button" className="sc-saved-main" disabled={busy} onClick={() => onOpen(it)} aria-label={`Open the saved screen ${it.title}`}>
                <b>{it.title}</b>
                <span className="muted tiny sc-saved-prompt">{it.prompt ?? 'Built by hand'}</span>
                <span className="muted tiny">{it.universe_label} · {it.matched} match{it.matched === 1 ? '' : 'es'} · {fmtSavedAt(it.created_at)}</span>
              </button>
              <span className="sc-saved-acts">
                <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => onRepeat(it)} title="Run the same rules again on today's data">{openingId === it.id ? 'Working' : 'Run again'}</button>
                {it.n_symbols > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => onTv(it)} title="Download the saved TradingView file. Nothing is fetched.">TradingView</button>}
                <ConfirmButton icon label="Delete" confirmLabel="Yes, delete" question="Delete this saved screen?" onConfirm={() => onDelete(it)} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
