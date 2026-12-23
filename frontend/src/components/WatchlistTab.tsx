import { useState } from 'react'
import { addWatchlist, listWatchlist, refreshWatchlist, removeWatchlist, watchlistIntraday, updateWatchlistNote } from '../api'
import { errMessage, useLoad } from '../hooks'
import { DASH, fmtDate, fmtPx } from '../lib'
import { fmtSavedAt } from '../journal'
import type { HourlyResult, WatchlistItem, WatchlistRefreshResult } from '../types'
import { StanceChip } from './Chips'
import { ConfirmButton, Field, InlineError, Notice, SkeletonRows } from './ui'

function NoteCell({ item, onSaved }: { item: WatchlistItem; onSaved: (i: WatchlistItem) => void }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(item.note ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      onSaved(await updateWatchlistNote(item.id, text.trim() ? text.trim() : null))
      setEditing(false)
    } catch (e) {
      setError(errMessage(e))
    } finally {
      setBusy(false)
    }
  }
  if (!editing)
    return (
      <div className="note-cell">
        <span className={item.note ? '' : 'muted'}>{item.note || 'No note'}</span>
        <button type="button" className="link" onClick={() => { setText(item.note ?? ''); setEditing(true) }} aria-label={`Edit note for ${item.symbol}`}>
          {item.note ? 'Edit' : 'Add note'}
        </button>
      </div>
    )
  return (
    <form className="note-edit" onSubmit={(e) => { e.preventDefault(); void save() }}>
      <input className="text-input small" value={text} onChange={(e) => setText(e.target.value)} aria-label={`Note for ${item.symbol}`} placeholder="Why are you watching it?" autoFocus
        onKeyDown={(e) => { if (e.key === 'Escape') setEditing(false) }} />
      <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving' : 'Save'}</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setEditing(false)} disabled={busy}>Cancel</button>
      {error && <div className="ferror" role="alert">{error}</div>}
    </form>
  )
}

/** Six dots (10 am to the 3:30 pm close) joined by a line, coloured by whether the day is up or down from the open. */
function HourlySwing({ res, loading }: { res: HourlyResult | undefined; loading: boolean }) {
  if (!res) return <span className="muted tiny">{loading ? 'Loading' : DASH}</span>
  if (!res.ok || !res.data) return <span className="muted tiny" title={res.message}>No hourly data</span>
  const { points, open, change_pct: chg, session } = res.data
  const W = 176, H = 58, PX = 12, TOP = 8, BOT = 18
  const vals = points.map((p) => p.price).filter((v): v is number => v != null)
  if (vals.length === 0) return <span className="muted tiny">Not traded yet</span>
  const lo = Math.min(open, ...vals), hi = Math.max(open, ...vals)
  const span = hi - lo || 1
  const x = (i: number) => PX + (i * (W - 2 * PX)) / (points.length - 1)
  const y = (v: number) => TOP + (1 - (v - lo) / span) * (H - TOP - BOT)
  const pts = points.map((p, i) => (p.price == null ? null : { i, v: p.price, x: x(i), y: y(p.price) })).filter((p): p is NonNullable<typeof p> => p != null)
  // Green above the day's open, red below. A segment that crosses the open is split where it crosses.
  const side = (v: number) => (v >= open ? 'sw-up' : 'sw-down')
  const segs: { x1: number; y1: number; x2: number; y2: number; cls: string }[] = []
  for (let k = 1; k < pts.length; k++) {
    const a = pts[k - 1], b = pts[k]
    if (side(a.v) === side(b.v)) {
      segs.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y, cls: side(a.v) })
    } else {
      const t = (open - a.v) / (b.v - a.v)
      const cx = a.x + t * (b.x - a.x), cy = y(open)
      segs.push({ x1: a.x, y1: a.y, x2: cx, y2: cy, cls: side(a.v) }, { x1: cx, y1: cy, x2: b.x, y2: b.y, cls: side(b.v) })
    }
  }
  const alt = `Hourly prices on ${fmtDate(session)}: ` + points.map((p) => `${p.label} ${p.price == null ? 'no price yet' : fmtPx(p.price)}`).join(', ')
  return (
    <div className="swing">
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="img" aria-label={alt}>
        <line x1={PX} x2={W - PX} y1={y(open)} y2={y(open)} className="sw-open" />
        {segs.map((g, k) => <line key={k} x1={g.x1} y1={g.y1} x2={g.x2} y2={g.y2} className={`sw-line ${g.cls}`} />)}
        {pts.map((p) => (
          <circle key={p.i} cx={p.x} cy={p.y} r={3} className={`sw-dot ${side(p.v)}`}><title>{`${points[p.i].label}: ${fmtPx(p.v)}`}</title></circle>
        ))}
        {points.map((p, i) => <text key={p.label} x={x(i)} y={H - 4} textAnchor="middle" className="sw-tick">{p.label.replace(' am', '').replace(' pm', '')}</text>)}
      </svg>
      <div className={`tiny ${chg == null ? 'muted' : chg >= 0 ? 'pos' : 'neg'}`} title={`Change since the day's open (${fmtPx(open)}). Dashed line = open.`}>
        {chg == null ? DASH : `${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%`} <span className="muted">{fmtDate(session)}</span>
      </div>
    </div>
  )
}

/** Prefer the freshly refreshed close when it is newer than the saved analysis. */
function closeCell(it: WatchlistItem) {
  const q = it.quote
  const saved = it.latest
  if (q && (!saved || q.as_of >= saved.as_of)) {
    return <>{fmtPx(q.price)}<div className="tiny muted">as of {fmtDate(q.as_of)}</div></>
  }
  return saved ? fmtPx(saved.last_close) : fmtPx(null)
}

export default function WatchlistTab({ onAnalyze }: { onAnalyze: (symbol: string) => void }) {
  const list = useLoad((s) => listWatchlist(s), [])
  const [symbol, setSymbol] = useState('')
  const [note, setNote] = useState('')
  const [adding, setAdding] = useState(false)
  const [addError, setAddError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const hourly = useLoad((s) => watchlistIntraday(s), [])
  const hourlyBySymbol = new Map((hourly.data?.results ?? []).map((r) => [r.symbol, r]))
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<string | null>(null)
  const [refreshed, setRefreshed] = useState<WatchlistRefreshResult[] | null>(null)
  const items = list.data ?? []

  const refreshAll = async () => {
    setRefreshing(true)
    setRefreshError(null)
    try {
      const r = await refreshWatchlist()
      list.setData(() => r.items)
      setRefreshed(r.results)
      hourly.reload()
    } catch (e) {
      setRefreshError(errMessage(e))
    } finally {
      setRefreshing(false)
    }
  }
  const refreshFailed = (refreshed ?? []).filter((r) => !r.ok)

  const add = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!symbol.trim()) return setAddError('Enter a ticker such as KROSS.NS or NSE:KROSS.')
    setAdding(true)
    setAddError(null)
    try {
      const it = await addWatchlist(symbol, note.trim())
      list.setData((p) => (p && p.some((x) => x.id === it.id) ? p.map((x) => (x.id === it.id ? it : x)) : [it, ...(p ?? [])]))
      setSymbol('')
      setNote('')
    } catch (err) {
      setAddError(errMessage(err))
    } finally {
      setAdding(false)
    }
  }
  const remove = async (it: WatchlistItem) => {
    setActionError(null)
    try {
      await removeWatchlist(it.id)
      list.setData((p) => (p ? p.filter((x) => x.id !== it.id) : p))
    } catch (e) {
      setActionError(`Could not remove ${it.symbol}. ${errMessage(e)}`)
    }
  }

  return (
    <section className="card" aria-labelledby="watch-h">
      <h2 id="watch-h">Watchlist</h2>
      <p className="sub">Stocks you want to keep an eye on. Add one, press Analyze now, and the latest read is saved next to it.</p>

      <form className="add-row" onSubmit={(e) => void add(e)} noValidate aria-label="Add a stock to the watchlist">
        <Field label="Ticker" error={addError ?? undefined} hint="Yahoo: KROSS.NS   Google: NSE:KROSS" className="grow-1">
          {(p) => <input {...p} className="text-input small" value={symbol} onChange={(e) => setSymbol(e.target.value)} placeholder="KROSS.NS" autoComplete="off" spellCheck={false} />}
        </Field>
        <Field label="Note (optional)" className="grow-2">
          {(p) => <input {...p} className="text-input small" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why are you watching it?" />}
        </Field>
        <button type="submit" className="btn btn-primary btn-sm add-btn" disabled={adding}>{adding ? 'Adding' : 'Add to watchlist'}</button>
      </form>

      {list.error && <InlineError title="Could not load your watchlist." message={list.error} onRetry={list.reload} />}
      {actionError && <InlineError title="That did not work." message={actionError} />}
      {refreshError && <InlineError title="Could not refresh prices." message={refreshError} onRetry={() => void refreshAll()} />}
      {refreshFailed.length > 0 && (
        <div className="notice notice-info" role="status">
          {refreshFailed.map((r) => <div key={r.symbol}>{r.symbol}: {r.message || 'no price came back'}</div>)}
        </div>
      )}
      {refreshed && refreshFailed.length === 0 && refreshed.length > 0 && <Notice>Latest closes updated.</Notice>}

      {items.length > 0 && (
        <div className="refresh-row">
          <button type="button" className="btn btn-ghost btn-sm" disabled={refreshing} onClick={() => void refreshAll()}>
            {refreshing ? 'Refreshing' : 'Refresh all'}
          </button>
        </div>
      )}

      {list.loading && !list.data ? (
        <SkeletonRows label="Loading your watchlist" rows={3} />
      ) : !list.error && items.length === 0 ? (
        <div className="empty-inline"><p>Your watchlist is empty. Add a ticker above, or press Add to watchlist on any analysis.</p></div>
      ) : items.length > 0 ? (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Watchlist table">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Ticker</th>
                <th scope="col">Note</th>
                <th scope="col">Stance</th>
                <th scope="col" title="Price at 10 am, 11 am, 12 pm, 1 pm, 2 pm and the 3:30 pm close for the latest trading day, from Yahoo 15-minute bars. Delayed, and not live.">Hourly swing</th>
                <th scope="col" className="num" title="The latest close from Yahoo Finance when you press Refresh all. Otherwise the close from the last saved analysis.">Last close</th>
                <th scope="col">Risk</th>
                <th scope="col" title="When the latest saved analysis was run, and the last trading day it covers.">Analysed</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => {
                const swingCell = <td className="swing-td"><HourlySwing res={hourlyBySymbol.get(it.symbol)} loading={hourly.loading} /></td>
                return (
                <tr key={it.id}>
                  <td className="name">{it.symbol}</td>
                  <td className="note-td"><NoteCell item={it} onSaved={(n) => list.setData((p) => (p ? p.map((x) => (x.id === n.id ? n : x)) : p))} /></td>
                  {it.latest ? (
                    <>
                      <td><StanceChip stance={it.latest.stance} small /></td>
                      {swingCell}
                      <td className="num">{closeCell(it)}</td>
                      <td><span className="risk-cell">{it.latest.risk_score} <span className="muted">{it.latest.risk_label}</span></span></td>
                      <td className="muted nowrap-td">{fmtSavedAt(it.latest.analyzed_at)}<div className="tiny">as of {fmtDate(it.latest.as_of)}</div></td>
                    </>
                  ) : (
                    <>
                      <td className="muted">Not analysed yet</td>
                      {swingCell}
                      <td className="num">{closeCell(it)}</td>
                      <td colSpan={2} />
                    </>
                  )}
                  <td className="act-cell">
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => onAnalyze(it.symbol)}>Analyze now</button>
                    <ConfirmButton icon label="Remove" confirmLabel="Yes, remove" question={`Remove ${it.symbol}?`} onConfirm={() => void remove(it)} />
                  </td>
                </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  )
}
