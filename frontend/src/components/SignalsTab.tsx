import { useEffect, useRef, useState } from 'react'
import { deleteSignal, refreshSignals, scanSignals, signalLedger } from '../api'
import { errMessage, useLoad } from '../hooks'
import { fmtDate, fmtPct, fmtPx } from '../lib'
import { fmtSavedAt } from '../journal'
import { saveTextFile } from '../screener'
import { EXIT_WORDS, evidence, parseAmount, readAmount, saveAmount, sheetText, winPct } from '../signals'
import type { LedgerSignal, ScanResult, ScanSignal, SignalStats } from '../types'
import { ConfirmButton, InlineError, Notice } from './ui'

type Scope = 'both' | 'watchlist' | 'nifty100' | 'midsmall'
const SCOPE_LABEL: Record<Scope, string> = {
  both: 'My watchlist and the NIFTY 100',
  watchlist: 'My watchlist only',
  nifty100: 'The NIFTY 100 (large caps)',
  midsmall: 'Mid and small caps (Midcap 150 + Smallcap 250)',
}

function Evidence({ s }: { s: { bt_n: number; bt_win_rate: number | null; bt_thin: boolean } }) {
  const e = evidence(s)
  return <span className={`sg-ev sg-ev-${e.tone}`}>{e.text}</span>
}

function Ticket({ s, onAnalyze }: { s: ScanSignal | LedgerSignal; onAnalyze: (sym: string) => void }) {
  const p = s.position
  return (
    <article className="sg-card">
      <header className="sg-card-head">
        <div>
          <h3>{s.symbol.replace(/\.NS$/, '')} <span className="sg-rule">{s.rule_id} {s.rule_name}</span></h3>
          <div className="muted tiny">{s.name || s.symbol}</div>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onAnalyze(s.symbol)}>Analyze</button>
      </header>
      <dl className="sg-ticket">
        <div><dt>Reference price</dt><dd className="tnum">{fmtPx(s.ref_price)}</dd></div>
        <div><dt>Stop-loss</dt><dd className="tnum neg">{s.stop != null ? fmtPx(s.stop) : 'none'}</dd></div>
        <div><dt>Sell targets</dt><dd className="tnum pos">{s.targets.length ? s.targets.map((t) => fmtPx(t)).join(' \u00b7 ') : 'none'}</dd></div>
        <div><dt>Time limit</dt><dd>10 sessions</dd></div>
      </dl>
      <div className="sg-size">
        {p.qty > 0 ? (
          <>
            <b className="tnum">{p.qty} share{p.qty === 1 ? '' : 's'}</b> costs about <b className="tnum">{'\u20b9'}{Math.round(p.cost).toLocaleString('en-IN')}</b>
            {p.risk_at_stop != null && <> and loses about <b className="tnum neg">{'\u20b9'}{Math.round(p.risk_at_stop).toLocaleString('en-IN')}</b> ({p.risk_pct}%) if the stop is hit</>}.
          </>
        ) : (
          <span className="muted">One share costs more than your amount, so there is nothing to size.</span>
        )}
      </div>
      <Evidence s={s} />
    </article>
  )
}

function Stats({ st }: { st: SignalStats }) {
  if (!st.n) return <p className="muted tiny">No signal has finished yet. Each one is followed with the same exit rules until it ends, and the result appears here.</p>
  return (
    <div className="sg-stats">
      <div><span className="muted tiny">Finished signals</span><b className="tnum">{st.n}</b></div>
      <div><span className="muted tiny">Made money</span><b className="tnum">{st.wins} ({winPct(st.win_rate)})</b></div>
      <div><span className="muted tiny">Average result</span><b className={`tnum ${st.avg_ret != null && st.avg_ret < 0 ? 'neg' : 'pos'}`}>{fmtPct(st.avg_ret, { digits: 2 })}</b></div>
      <div><span className="muted tiny">Worst / best</span><b className="tnum">{fmtPct(st.worst, { digits: 1 })} / {fmtPct(st.best, { digits: 1 })}</b></div>
      {!st.enough && <p className="sg-few muted tiny">Only {st.n} finished so far. At least {st.needed} are needed before these numbers say anything, so do not read them as a track record yet.</p>}
    </div>
  )
}

export default function SignalsTab({ onAnalyze }: { onAnalyze: (symbol: string) => void }) {
  const [scope, setScope] = useState<Scope>('both')
  const [amountText, setAmountText] = useState(() => readAmount().toLocaleString('en-IN'))
  const amount = parseAmount(amountText)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [scan, setScan] = useState<ScanResult | null>(null)
  const [copied, setCopied] = useState(false)
  const [view, setView] = useState<'active' | 'closed'>('active')
  const abort = useRef<AbortController | null>(null)
  const ledger = useLoad((s) => signalLedger('all', amount ?? readAmount(), s), [amount])
  useEffect(() => () => abort.current?.abort(), [])

  const run = async () => {
    if (amount == null) return setError('Enter an amount between \u20b91,000 and \u20b910 crore, for example 20,000.')
    abort.current?.abort()
    const ac = new AbortController()
    abort.current = ac
    saveAmount(amount)
    setBusy(true); setError(null); setCopied(false)
    try {
      const r = await scanSignals(scope, amount, ac.signal)
      if (ac.signal.aborted) return
      setScan(r)
      ledger.reload()
    } catch (e) {
      if ((e as { name?: string })?.name !== 'AbortError') setError(errMessage(e))
    } finally {
      if (abort.current === ac) setBusy(false)
    }
  }
  const refresh = async () => {
    setBusy(true); setError(null)
    try { await refreshSignals(); ledger.reload() } catch (e) { setError(errMessage(e)) } finally { setBusy(false) }
  }
  const copy = async () => {
    if (!scan) return
    try { await navigator.clipboard.writeText(sheetText(scan.signals, scan.as_of)); setCopied(true) } catch { saveTextFile(sheetText(scan.signals, scan.as_of), 'signals.txt') }
  }
  const remove = async (s: LedgerSignal) => {
    try { await deleteSignal(s.id); ledger.setData((p) => (p ? { ...p, items: p.items.filter((x) => x.id !== s.id) } : p)) } catch (e) { setError(errMessage(e)) }
  }

  const items = ledger.data?.items ?? []
  const active = items.filter((i) => i.status !== 'closed')
  const closed = items.filter((i) => i.status === 'closed')

  return (
    <div className="sg">
      <section className="card" aria-labelledby="sg-h">
        <h2 id="sg-h">Today&apos;s signals</h2>
        <p className="sub">
          The same rules as the Analyze tab, run over many stocks at once. Each signal shows a reference price, a stop-loss and sell targets, and how many shares a fixed
          amount buys. <b>The app places no orders.</b> You read a signal and place any order yourself at your broker.
        </p>
        <form className="sg-form" onSubmit={(e) => { e.preventDefault(); void run() }}>
          <label className="sg-field">
            <span>Look at</span>
            <select value={scope} onChange={(e) => setScope(e.target.value as Scope)} disabled={busy}>
              {(Object.keys(SCOPE_LABEL) as Scope[]).map((k) => <option key={k} value={k}>{SCOPE_LABEL[k]}</option>)}
            </select>
          </label>
          <label className="sg-field">
            <span>Amount per trade ({'\u20b9'})</span>
            <input inputMode="numeric" value={amountText} onChange={(e) => setAmountText(e.target.value)} disabled={busy} aria-invalid={amount == null}
              aria-describedby="sg-amt-h" />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || amount == null}>{busy ? 'Scanning' : 'Scan now'}</button>
          <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void refresh()} title="Check older signals against the latest prices">Update older signals</button>
        </form>
        <p id="sg-amt-h" className={`tiny ${amount == null ? 'neg' : 'muted'}`}>
          {amount == null ? 'Enter an amount between \u20b91,000 and \u20b910 crore.' : 'Shares are whole numbers, so a little of the amount is usually left over.'}
        </p>
        {error && <InlineError title="That did not work." message={error} />}
        {busy && <div className="loading" role="status" aria-live="polite"><div className="sk sk-chart"><span>{scope === 'midsmall' ? 'Reading two years of prices for about 400 stocks. This takes about 20 to 30 seconds.' : 'Reading two years of prices for each stock. This takes a few seconds.'}</span></div></div>}

        {scan && !busy && (
          <div className="sg-result">
            <div className="sg-res-head">
              <h3>{scan.signals.length === 0 ? 'No live signals' : `${scan.signals.length} live signal${scan.signals.length === 1 ? '' : 's'}`}</h3>
              <span className="muted tiny">Prices as of {fmtDate(scan.as_of)}. Looked at {scan.scanned} of {scan.requested} stocks{scan.skipped ? ` (${scan.skipped} had no usable prices)` : ''}.</span>
            </div>
            {scan.notes.map((n) => <div key={n} className="notice notice-info" role="status">{n}</div>)}
            {scan.recorded.new > 0 && <Notice>{scan.recorded.new} new signal{scan.recorded.new === 1 ? '' : 's'} saved to your list below, so you can see later how {scan.recorded.new === 1 ? 'it' : 'they'} turned out.</Notice>}
            {scan.signals.length === 0 ? (
              <p className="muted">None of the stocks looked at has a live entry rule on the latest close. That is common: most days most stocks are not at a rule&apos;s trigger. Come back after the next close.</p>
            ) : (
              <>
                <div className="sg-grid">{scan.signals.map((s) => <Ticket key={`${s.symbol}-${s.rule_id}`} s={s} onAnalyze={onAnalyze} />)}</div>
                <div className="sg-actions">
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => void copy()}>{copied ? 'Copied' : 'Copy as text'}</button>
                </div>
              </>
            )}
            <p className="sg-foot muted tiny">{scan.disclaimer}</p>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="sg-l-h">
        <div className="card-head">
          <div>
            <h2 id="sg-l-h">How past signals turned out</h2>
            <p className="sub">Every signal is saved once and then followed with the back-test&apos;s exit rules (stop-loss, 7% trailing stop, sell targets, 10-session limit), entering at the close of the session after the signal. This is the honest record.</p>
          </div>
        </div>
        {ledger.error && <InlineError title="Could not load your signals." message={ledger.error} onRetry={ledger.reload} />}
        {ledger.data && <Stats st={ledger.data.stats} />}
        <div className="seg sg-seg" role="radiogroup" aria-label="Show">
          <button type="button" role="radio" aria-checked={view === 'active'} className={view === 'active' ? 'on' : ''} onClick={() => setView('active')}>Still running ({active.length})</button>
          <button type="button" role="radio" aria-checked={view === 'closed'} className={view === 'closed' ? 'on' : ''} onClick={() => setView('closed')}>Finished ({closed.length})</button>
        </div>
        {(view === 'active' ? active : closed).length === 0 ? (
          <p className="muted sg-empty">{view === 'active' ? 'Nothing is running. Run a scan and new signals are saved here.' : 'Nothing has finished yet.'}</p>
        ) : (
          <div className="table-scroll sg-scroll" tabIndex={0} role="region" aria-label="Signal record">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">Stock</th><th scope="col">Rule</th><th scope="col">Signal day</th><th scope="col" className="num">Entry</th>
                  <th scope="col" className="num">{view === 'closed' ? 'Exit' : 'Latest'}</th><th scope="col" className="num">Result</th><th scope="col">{view === 'closed' ? 'Why it ended' : 'Status'}</th><th scope="col"><span className="sr-only">Remove</span></th>
                </tr>
              </thead>
              <tbody>
                {(view === 'active' ? active : closed).map((s) => (
                  <tr key={s.id}>
                    <td><button type="button" className="row-link" onClick={() => onAnalyze(s.symbol)}>{s.symbol.replace(/\.NS$/, '')}</button></td>
                    <td>{s.rule_id}</td>
                    <td className="muted">{fmtDate(s.signal_date)}<div className="tiny">saved {fmtSavedAt(s.created_at)}</div></td>
                    <td className="num">{s.entry_price != null ? fmtPx(s.entry_price) : <span className="muted">next close</span>}</td>
                    <td className="num">{fmtPx(view === 'closed' ? s.exit_price : s.last_close)}</td>
                    <td className={`num ${s.ret_pct == null ? 'muted' : s.ret_pct >= 0 ? 'pos' : 'neg'}`}>{fmtPct(s.ret_pct, { digits: 2 })}</td>
                    <td>{view === 'closed' ? EXIT_WORDS[s.exit_reason ?? ''] ?? s.exit_reason : s.status === 'pending' ? 'Waiting for the next close' : 'Running'}</td>
                    <td className="act-cell"><ConfirmButton icon label="Remove" confirmLabel="Yes, remove" question={`Remove this ${s.symbol.replace(/\.NS$/, '')} signal?`} onConfirm={() => void remove(s)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="sg-foot muted tiny">Each result is for one entry, with no fees, taxes or slippage. A real order can fill at a different price from the close.</p>
      </section>
    </div>
  )
}
