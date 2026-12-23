import { useState } from 'react'
import { closeTrade, deleteTrade, listTrades, patchTrade, tradeSummary } from '../api'
import { errMessage, useLoad } from '../hooks'
import { DASH, fmtDate, fmtPct, fmtPx, fmtShare, isoDate } from '../lib'
import {
  defaultCloseForm, editFormFrom, emptyTradeForm, exitReasonLabel, fmtDaysHeld, heldDays, isThinSample,
  JOURNAL_EXIT_ORDER, JOURNAL_EXIT_REASONS, latestPriceNote, retClass, validateCloseForm, validateEditForm, winShare,
  type CloseFieldErrors, type CloseFormValues, type EditFieldErrors, type EditFormValues,
} from '../journal'
import type { JournalExitReason, PracticeTrade, TradeSummary } from '../types'
import TradeForm from './TradeForm'
import { ConfirmButton, Field, InlineError, Notice, SkeletonRows } from './ui'
import ErrorBoundary from './ErrorBoundary'
import LiveMode from '../live/LiveMode'
import { setMode, useJournalMode } from '../live/liveStore'

function SummaryCards({ s }: { s: TradeSummary }) {
  const thin = isThinSample(s.closed_n)
  const share = winShare(s)
  return (
    <div className="journal-stats" role="group" aria-label="Practice results so far">
      <div className="stat"><div className="stat-k">Open</div><div className="stat-v tnum">{s.open_n}</div><div className="stat-n">still running</div></div>
      <div className="stat"><div className="stat-k">Closed</div><div className="stat-v tnum">{s.closed_n}</div><div className="stat-n">finished</div></div>
      <div className="stat"><div className="stat-k">Win rate</div><div className="stat-v tnum">{share == null ? DASH : fmtShare(share)}</div><div className="stat-n">{s.closed_n ? `${s.wins} of ${s.closed_n} made money` : 'no closed trades yet'}</div></div>
      <div className="stat"><div className="stat-k">Median return</div><div className={`stat-v tnum ${retClass(s.median_ret)}`}>{fmtPct(s.median_ret)}</div><div className="stat-n">the middle result</div></div>
      <div className="stat"><div className="stat-k">Worst trade</div><div className={`stat-v tnum ${retClass(s.worst)}`}>{fmtPct(s.worst)}</div><div className="stat-n">biggest loss</div></div>
      {thin && s.closed_n > 0 && (
        <div className="stat-badge"><span className="thin" title="Fewer than 8 closed trades. A few results can be luck, so treat these numbers as hints, not proof.">Thin sample</span></div>
      )}
    </div>
  )
}

function CloseForm({ t, onDone, onCancel }: { t: PracticeTrade; onDone: () => void; onCancel: () => void }) {
  const today = isoDate(new Date())
  const [v, setV] = useState<CloseFormValues>(defaultCloseForm(t, today))
  const [errors, setErrors] = useState<CloseFieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (k: keyof CloseFormValues) => (e: { target: { value: string } }) => setV((p) => ({ ...p, [k]: e.target.value }))
  const help = v.exit_reason ? JOURNAL_EXIT_REASONS[v.exit_reason]?.meaning : 'Pick the reason that matches what really happened. It is how you learn which of your rules work.'

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)
    const { errors: errs, body } = validateCloseForm(v, t, today)
    setErrors(errs)
    if (!body) return
    setBusy(true)
    try {
      await closeTrade(t.id, body)
      onDone()
    } catch (err) {
      setApiError(errMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="trade-form" onSubmit={(e) => void submit(e)} noValidate aria-label={`Close the ${t.symbol} practice trade`}>
      <div className="trade-form-head"><h3>Close {t.symbol}</h3><span className="practice-tag">Practice only. No real money.</span></div>
      <div className="form-grid">
        <Field label="Exit date" error={errors.exit_date} hint="The day you would have sold.">
          {(p) => <input {...p} type="date" value={v.exit_date} min={t.entry_date} max={today} onChange={set('exit_date')} />}
        </Field>
        <Field label="Exit price" error={errors.exit_price} hint={t.last_close != null ? 'Starts at your last saved close.' : 'What you would have sold at.'}>
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.exit_price} onChange={set('exit_price')} />}
        </Field>
        <Field label="Why did it end?" error={errors.exit_reason} hint={help}>
          {(p) => (
            <select {...p} className="select" value={v.exit_reason} onChange={set('exit_reason')}>
              <option value="">Choose a reason</option>
              {JOURNAL_EXIT_ORDER.map((r) => <option key={r} value={r}>{JOURNAL_EXIT_REASONS[r].label}</option>)}
            </select>
          )}
        </Field>
      </div>
      <Field label="What did you learn? (optional)">
        {(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} />}
      </Field>
      {apiError && <div className="error" role="alert"><strong>Could not close the trade.</strong> {apiError}</div>}
      <div className="form-actions">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Closing' : 'Close trade'}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  )
}

function EditForm({ t, onDone, onCancel }: { t: PracticeTrade; onDone: () => void; onCancel: () => void }) {
  const [v, setV] = useState<EditFormValues>(editFormFrom(t))
  const [errors, setErrors] = useState<EditFieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = (k: keyof EditFormValues) => (e: { target: { value: string } }) => setV((p) => ({ ...p, [k]: e.target.value }))
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)
    const { errors: errs, body } = validateEditForm(v, t)
    setErrors(errs)
    if (!body) return
    setBusy(true)
    try {
      await patchTrade(t.id, body)
      onDone()
    } catch (err) {
      setApiError(errMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="trade-form" onSubmit={(e) => void submit(e)} noValidate aria-label={`Edit the ${t.symbol} practice trade`}>
      <div className="trade-form-head"><h3>Edit {t.symbol}</h3></div>
      <div className="form-grid">
        <Field label="Stop" error={errors.stop_price} hint="Move it up to protect a gain. It must stay below the entry price.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stop_price} onChange={set('stop_price')} />}
        </Field>
        <Field label="Target" error={errors.target_price} hint="Must stay above the entry price.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.target_price} onChange={set('target_price')} />}
        </Field>
      </div>
      <Field label="Notes">{(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} />}</Field>
      {apiError && <div className="error" role="alert"><strong>Could not save the changes.</strong> {apiError}</div>}
      <div className="form-actions">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving' : 'Save changes'}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  )
}

type Panel = { id: string; kind: 'close' | 'edit' } | null

function OpenTrades({ trades, onChanged, onError }: { trades: PracticeTrade[]; onChanged: () => void; onError: (m: string) => void }) {
  const [panel, setPanel] = useState<Panel>(null)
  const finish = () => { setPanel(null); onChanged() }
  const remove = async (t: PracticeTrade) => {
    try { await deleteTrade(t.id); onChanged() } catch (e) { onError(`Could not delete the ${t.symbol} trade. ${errMessage(e)}`) }
  }
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Open practice trades">
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Ticker</th>
            <th scope="col">Rule</th>
            <th scope="col">Entry</th>
            <th scope="col" className="num">Stop</th>
            <th scope="col" className="num">Target</th>
            <th scope="col" className="num" title="The close from your last saved analysis of this ticker. It is not a live price.">Latest close</th>
            <th scope="col" className="num" title="Gain or loss so far, against your entry price.">Return so far</th>
            <th scope="col" className="num">Held</th>
            <th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <FragmentRows key={t.id} t={t} panel={panel} setPanel={setPanel} finish={finish} remove={remove} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

function FragmentRows({ t, panel, setPanel, finish, remove }: {
  t: PracticeTrade; panel: Panel; setPanel: (p: Panel) => void; finish: () => void; remove: (t: PracticeTrade) => Promise<void>
}) {
  const active = panel?.id === t.id ? panel.kind : null
  return (
    <>
      <tr>
        <td className="name">{t.symbol}</td>
        <td>{t.rule_id && t.rule_id !== 'manual' ? <span className="id-pill">{t.rule_id}</span> : <span className="muted">Own idea</span>}</td>
        <td>{fmtDate(t.entry_date)}<div className="tiny muted tnum">at {fmtPx(t.entry_price)}</div></td>
        <td className="num">{fmtPx(t.stop_price)}</td>
        <td className="num">{fmtPx(t.target_price)}</td>
        <td className="num" title={latestPriceNote(t)}>
          {fmtPx(t.last_close)}
          {t.last_close_as_of && <div className="tiny muted">as of {fmtDate(t.last_close_as_of)}</div>}
        </td>
        <td className={`num strong ${retClass(t.ret_pct)}`}>{fmtPct(t.ret_pct)}</td>
        <td className="num">{fmtDaysHeld(heldDays(t))}</td>
        <td className="act-cell">
          <button type="button" className="btn btn-primary btn-sm" aria-expanded={active === 'close'} onClick={() => setPanel(active === 'close' ? null : { id: t.id, kind: 'close' })}>Close trade</button>
          <button type="button" className="btn btn-ghost btn-sm" aria-expanded={active === 'edit'} onClick={() => setPanel(active === 'edit' ? null : { id: t.id, kind: 'edit' })}>Edit</button>
          <ConfirmButton label="Delete" question={`Delete the ${t.symbol} trade?`} onConfirm={() => void remove(t)} />
        </td>
      </tr>
      {t.notes && active == null && <tr className="note-row"><td colSpan={9} className="muted tiny">Note: {t.notes}</td></tr>}
      {active && (
        <tr className="form-row">
          <td colSpan={9}>
            {active === 'close' ? <CloseForm t={t} onDone={finish} onCancel={() => setPanel(null)} /> : <EditForm t={t} onDone={finish} onCancel={() => setPanel(null)} />}
          </td>
        </tr>
      )}
    </>
  )
}

function ClosedTrades({ trades, onChanged, onError }: { trades: PracticeTrade[]; onChanged: () => void; onError: (m: string) => void }) {
  const remove = async (t: PracticeTrade) => {
    try { await deleteTrade(t.id); onChanged() } catch (e) { onError(`Could not delete the ${t.symbol} trade. ${errMessage(e)}`) }
  }
  return (
    <div className="table-scroll" tabIndex={0} role="region" aria-label="Closed practice trades">
      <table className="data">
        <thead>
          <tr>
            <th scope="col">Ticker</th>
            <th scope="col">Rule</th>
            <th scope="col">Entry</th>
            <th scope="col">Exit</th>
            <th scope="col" title="Why the trade ended.">Why it ended</th>
            <th scope="col" className="num">Held</th>
            <th scope="col" className="num">Return</th>
            <th scope="col"><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <tr key={t.id}>
              <td className="name">{t.symbol}</td>
              <td>{t.rule_id && t.rule_id !== 'manual' ? <span className="id-pill">{t.rule_id}</span> : <span className="muted">Own idea</span>}</td>
              <td>{fmtDate(t.entry_date)}<div className="tiny muted tnum">at {fmtPx(t.entry_price)}</div></td>
              <td>{fmtDate(t.exit_date)}<div className="tiny muted tnum">at {fmtPx(t.exit_price)}</div></td>
              <td title={t.exit_reason ? JOURNAL_EXIT_REASONS[t.exit_reason as JournalExitReason]?.meaning : undefined}>
                {exitReasonLabel(t.exit_reason)}
                {t.notes && <div className="tiny muted note-clip">{t.notes}</div>}
              </td>
              <td className="num">{fmtDaysHeld(heldDays(t))}</td>
              <td className={`num strong ${retClass(t.ret_pct)}`}>{fmtPct(t.ret_pct)}</td>
              <td className="act-cell"><ConfirmButton label="Delete" question={`Delete the ${t.symbol} trade?`} onConfirm={() => void remove(t)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function PracticeJournal() {
  const trades = useLoad((s) => listTrades(undefined, s), [])
  const summary = useLoad((s) => tradeSummary(s), [])
  const [showNew, setShowNew] = useState(false)
  const [created, setCreated] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const all = trades.data ?? []
  const open = all.filter((t) => t.status === 'open')
  const closed = all.filter((t) => t.status === 'closed')
  const refresh = () => { trades.reload(); summary.reload() }
  const loadingFirst = trades.loading && !trades.data

  return (
    <div className="stack">
      <div className="practice-banner" role="note">
        <strong>Practice only. No real money.</strong>
        <span>These are pretend trades for learning. Nothing here buys or sells a real share.</span>
      </div>

      <section className="card" aria-labelledby="jsum-h">
        <h2 id="jsum-h">Your practice results</h2>
        <p className="sub">Only closed trades count towards win rate and returns. Open trades are still running.</p>
        {summary.error ? (
          <InlineError title="Could not load your results." message={summary.error} onRetry={summary.reload} />
        ) : summary.data ? (
          <SummaryCards s={summary.data} />
        ) : (
          <SkeletonRows rows={1} label="Loading your results" />
        )}
      </section>

      {actionError && <InlineError title="That did not work." message={actionError} />}
      {trades.error && <InlineError title="Could not load your journal." message={trades.error} onRetry={trades.reload} />}

      <section className="card" aria-labelledby="jopen-h">
        <div className="card-head">
          <div>
            <h2 id="jopen-h">Open trades</h2>
            <p className="sub">Latest close comes from your last saved analysis of the ticker, not a live price. Analyze it again to refresh.</p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showNew} onClick={() => { setShowNew((v) => !v); setCreated(null) }}>New practice trade</button>
        </div>
        {created && <Notice>Saved your practice trade for {created}.</Notice>}
        {showNew && (
          <TradeForm
            heading="New practice trade"
            initial={emptyTradeForm()}
            extra={{ rule_id: 'manual' }}
            onCancel={() => setShowNew(false)}
            onCreated={(t) => { setShowNew(false); setCreated(t.symbol); refresh() }}
          />
        )}
        {loadingFirst ? (
          <SkeletonRows rows={3} label="Loading your open trades" />
        ) : !trades.error && open.length === 0 ? (
          <div className="empty-inline"><p>No open practice trades. Press Practice this on an entry rule in the Analyze tab, or add your own above.</p></div>
        ) : open.length > 0 ? (
          <OpenTrades trades={open} onChanged={refresh} onError={setActionError} />
        ) : null}
      </section>

      <section className="card" aria-labelledby="jclosed-h">
        <h2 id="jclosed-h">Closed trades</h2>
        <p className="sub">Look for patterns. Which rules ended at the target, and which ended at the stop?</p>
        {loadingFirst ? (
          <SkeletonRows rows={2} label="Loading your closed trades" />
        ) : !trades.error && closed.length === 0 ? (
          <div className="empty-inline"><p>Nothing closed yet. When you close an open trade, the result lands here.</p></div>
        ) : closed.length > 0 ? (
          <ClosedTrades trades={closed} onChanged={refresh} onError={setActionError} />
        ) : null}
        {closed.length > 0 && (
          <dl className="reason-key" aria-label="What the Why it ended labels mean">
            <div className="reason-key-title">Why a trade ended</div>
            {JOURNAL_EXIT_ORDER.map((k) => (
              <div key={k}><dt>{JOURNAL_EXIT_REASONS[k].label}</dt><dd>{JOURNAL_EXIT_REASONS[k].meaning}</dd></div>
            ))}
          </dl>
        )}
      </section>
    </div>
  )
}

/** Practice (pretend money, the original journal) or Live (real money). The choice is remembered. */
export default function JournalTab() {
  const mode = useJournalMode()
  return (
    <div className="stack journal-modes">
      <div className="mode-bar">
        <div className="seg seg-wide mode-seg" role="group" aria-label="Journal mode">
          <button type="button" className={mode === 'practice' ? 'on' : ''} aria-pressed={mode === 'practice'} onClick={() => setMode('practice')}>Practice</button>
          <button type="button" className={mode === 'live' ? 'on mode-live' : ''} aria-pressed={mode === 'live'} onClick={() => setMode('live')}>Live</button>
        </div>
        <span className="mode-note">{mode === 'live' ? 'Real money you spent at your broker' : 'Pretend money, for learning'}</span>
      </div>
      {mode === 'live' ? (
        <ErrorBoundary label="Live mode" detail="Something went wrong while showing Live mode. Your records are safe. Please send this text so it can be fixed:">
          <LiveMode />
        </ErrorBoundary>
      ) : (
        <PracticeJournal />
      )}
    </div>
  )
}
