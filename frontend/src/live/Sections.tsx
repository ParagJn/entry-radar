import { Fragment, useEffect, useMemo, useState } from 'react'
import {
  deleteLiveTxn, liveBets, liveCsvUrl, liveRealized, liveSummary, liveTax, putCarryForward, putTaxSettings,
  refreshLivePrices, setLivePrice,
} from '../api'
import { errMessage, useLoad, type LoadState } from '../hooks'
import { DASH, fmtDate, fmtDateShort } from '../lib'
import { ConfirmButton, Field, InlineError, Notice, SkeletonRows } from '../components/ui'
import Help from '../components/lab/Help'
import { EditTxnForm } from './Forms'
import { Collapsible, FySelect, Term } from './parts'
import type { HoldingsResponse, LiveHolding, LiveTxn, PriceRefreshResult, TaxSettings } from './types'
import {
  betStatusLabel, classLabel, classTone, fmtPctSigned, fmtRs, fmtRsSigned, holdingLongTerm, longTermText, NOT_HANDLED_FALLBACK, outcomeText, outcomeTone,
  parseMoneyText, planChipTone, planChips, planStatusText, priceSourceText, settingsFormFrom, taxSteps, tone, validateCarryForm,
  validateSettingsForm, type CarryFormValues, type SettingsFormValues,
} from './live'

// ---------------------------------------------------------------- summary cards
export function SummaryCards({ fy, fyLabelText, reloadKey }: { fy: number; fyLabelText: string; reloadKey: number }) {
  const s = useLoad((sig) => liveSummary(fy, sig), [fy, reloadKey])
  if (s.error && !s.data) return <InlineError title="Could not load your totals." message={s.error} onRetry={s.reload} />
  if (!s.data) return <SkeletonRows rows={1} label="Loading your totals" />
  const d = s.data
  const hint = !d.value_known ? 'Set a price' : null
  // Colour is only ever "up" or "down" (plus a neutral/amber for the tax cards), and the number's sign is always printed too,
  // so nothing depends on colour alone.
  const unrealT = d.value_known ? tone(d.unrealized) : ''
  const realT = tone(d.realized_fy)
  const netT = tone(d.net_after_tax_fy)
  const taxOwed = d.est_tax_fy != null && d.est_tax_fy > 0
  const card = (kind: string, t: string) => `stat stat-${kind} ${t ? `stat-${t}` : 'stat-flat'}`
  return (
    <div className="journal-stats live-stats" role="group" aria-label="Your real-money totals">
      <div className={card('invested', '')}><div className="stat-k">Invested</div><div className="stat-v tnum">{fmtRs(d.invested)}</div><div className="stat-n">cost of shares you hold</div></div>
      <div className={card('value', '')}>
        <div className="stat-k">Current value</div>
        <div className="stat-v tnum">{d.value_known ? fmtRs(d.value) : DASH}</div>
        <div className="stat-n">{hint ?? 'at the latest price you have'}</div>
      </div>
      <div className={`${card('unrealized', unrealT)} stat-key`}>
        <div className="stat-k"><Term term="Realized vs unrealized">Unrealized P&amp;L</Term></div>
        <div className={`stat-v tnum ${unrealT}`}>{d.value_known ? fmtRsSigned(d.unrealized) : DASH}</div>
        <div className={`stat-n ${unrealT}`}>{d.value_known ? fmtPctSigned(d.unrealized_pct) : hint}</div>
      </div>
      <div className={card('realized', realT)}>
        <div className="stat-k"><Term term="Net cash P&L">Realized this year</Term></div>
        <div className={`stat-v tnum ${realT}`}>{fmtRsSigned(d.realized_fy)}</div>
        <div className="stat-n">{fyLabelText}, after fees and STT</div>
      </div>
      <div className={`stat stat-tax ${taxOwed ? 'stat-amber' : 'stat-flat'}`}>
        <div className="stat-k"><Term term="STCG">Estimated tax</Term></div>
        <div className={`stat-v tnum ${taxOwed ? 'amber' : ''}`}>{fmtRs(d.est_tax_fy)}</div>
        <div className="stat-n">{fyLabelText}, an estimate</div>
      </div>
      <div className={card('net', netT)}>
        <div className="stat-k">Net after tax</div>
        <div className={`stat-v tnum ${netT}`}>{fmtRsSigned(d.net_after_tax_fy)}</div>
        <div className="stat-n">{d.open_bets} open, {d.closed_bets} closed bets</div>
      </div>
      {!d.rates_confirmed && (
        <div className="stat-badge"><span className="thin thin-first" title="The built-in rates were not checked for this year. Open the Tax section and press I have checked these.">Tax rates not confirmed for this year</span></div>
      )}
    </div>
  )
}

// ---------------------------------------------------------------- holdings
function SetPrice({ symbol, onDone, onCancel }: { symbol: string; onDone: () => void; onCancel: () => void }) {
  const [text, setText] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    const m = parseMoneyText(text)
    if (m.problem || m.value == null || m.value <= 0) {
      setErr(m.problem === 'decimals' ? 'A price can have at most 2 decimal places, for example 252.45.' : 'Type a price above 0, for example 252.45.')
      return
    }
    setBusy(true)
    setErr(null)
    try {
      await setLivePrice(symbol, m.value)
      onDone()
    } catch (e2) {
      setErr(errMessage(e2))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="set-price" onSubmit={(e) => void save(e)} noValidate aria-label={`Set a price for ${symbol}`}>
      <label className="sr-only" htmlFor={`sp-${symbol}`}>{`Price for ${symbol}`}</label>
      <input id={`sp-${symbol}`} className="text-input small" inputMode="decimal" value={text} placeholder="Rs" onChange={(e) => setText(e.target.value)} autoComplete="off" aria-invalid={err ? true : undefined} />
      <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving' : 'Save price'}</button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
      {err && <span className="ferror" role="alert">{err}</span>}
    </form>
  )
}

/** How a holding is taxed today, shown with two custom icons that live in public/icons: a mountain path to a flag = long-term, a stopwatch
 *  with candles = still short-term (with the days left). The shapes differ as well as the colours, and the words stay in the tooltip and for screen readers. */
export const TERM_ICON = { long: '/icons/term-long.svg', short: '/icons/term-short.svg' } as const

function TermIcon({ lt, daysToGo }: { lt: { text: string; now: boolean; note: string | null }; daysToGo: number | null }) {
  const long = lt.now
  const label = long ? 'Long-term: held long enough for the lower long-term tax rate' : `Short-term: ${lt.text.toLowerCase()}`
  return (
    <span className={`term term-${long ? 'long' : 'short'}`} title={`${lt.text}${lt.note ? `. ${lt.note}` : ''}`} role="img" aria-label={`${label}${lt.note ? `. ${lt.note}` : ''}`}>
      <img className="term-img" src={long ? TERM_ICON.long : TERM_ICON.short} width={28} height={28} alt="" aria-hidden="true" draggable={false} />
      {!long && daysToGo != null && <span className="term-days tnum">{daysToGo}d</span>}
    </span>
  )
}

function PriceCell({ h, onChanged }: { h: LiveHolding; onChanged: () => void }) {
  const [editing, setEditing] = useState(false)
  if (editing) return <SetPrice symbol={h.symbol} onCancel={() => setEditing(false)} onDone={() => { setEditing(false); onChanged() }} />
  return (
    <div className="price-cell">
      {h.price != null ? (
        <>
          <span className="tnum">{fmtRs(h.price)}</span>
          <div className="tiny muted">
            {h.price_as_of ? `as of ${fmtDate(h.price_as_of)}` : ''} {h.price_source && <span className={`chip chip-tiny chip-src chip-src-${h.price_source}`}>{priceSourceText(h.price_source)}</span>}
          </div>
        </>
      ) : <span className="muted">No price yet</span>}
      <button type="button" className="link-btn tiny" onClick={() => setEditing(true)}>{h.price != null ? 'Set price' : 'Set a price'}</button>
    </div>
  )
}

export function HoldingsCard({ hold, onChanged, onSell }: { hold: LoadState<HoldingsResponse>; onChanged: () => void; onSell: (h: LiveHolding) => void }) {
  const [open, setOpen] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [results, setResults] = useState<PriceRefreshResult[] | null>(null)
  const [refreshError, setRefreshError] = useState<string | null>(null)
  const rows = hold.data?.holdings ?? []
  const refresh = async () => {
    setRefreshing(true)
    setRefreshError(null)
    try {
      const r = await refreshLivePrices()
      setResults(r.results ?? [])
      onChanged()
    } catch (e) {
      setRefreshError(errMessage(e))
    } finally {
      setRefreshing(false)
    }
  }
  const failed = (results ?? []).filter((r) => !r.ok)
  const tot = hold.data?.totals
  return (
    <section className="card" aria-labelledby="lh-h">
      <div className="card-head">
        <div>
          <h2 id="lh-h">What you hold</h2>
          <p className="sub">Shares you have bought and not yet sold. Prices are not live: refresh them, or set one yourself. <Help term="Why prices need refreshing" /></p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" disabled={refreshing || rows.length === 0} onClick={() => void refresh()}>{refreshing ? 'Refreshing' : 'Refresh prices'}</button>
      </div>
      {rows.length > 0 && tot && (
        <p className={`day-line ${tot.day_known ? tone(tot.day_change) : ''}`} aria-live="polite">
          {tot.day_known && tot.day_change != null ? (
            <><b>Since yesterday&rsquo;s close:</b> <span className="tnum">{fmtRsSigned(tot.day_change)}</span> <span className="tnum">({fmtPctSigned(tot.day_change_pct)})</span> <span className="muted tiny">across all your holdings</span></>
          ) : (
            <span className="muted"><b>Since yesterday&rsquo;s close:</b> {DASH} <span className="tiny">Press Refresh prices. A price you typed in, or a share with no previous close, has no yesterday, so no total is shown.</span></span>
          )}
        </p>
      )}
      {refreshError && <InlineError title="Could not refresh prices." message={refreshError} onRetry={() => void refresh()} />}
      {failed.length > 0 && (
        <div className="notice notice-info" role="status">
          {failed.map((r) => <div key={r.symbol}>{r.symbol}: {r.message || 'no price came back'}. You can set a price yourself.</div>)}
        </div>
      )}
      {results && failed.length === 0 && results.length > 0 && <Notice>Prices refreshed.</Notice>}
      {hold.error && !hold.data ? (
        <InlineError title="Could not load your holdings." message={hold.error} onRetry={hold.reload} />
      ) : !hold.data ? (
        <SkeletonRows rows={3} label="Loading your holdings" />
      ) : rows.length === 0 ? (
        <div className="empty-inline"><p>You do not hold any shares yet. Press Record a buy above after you buy something at your broker.</p></div>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Your holdings">
          <table className="data live-table">
            <thead>
              <tr>
                <th scope="col">Share</th>
                <th scope="col" className="num">Shares</th>
                <th scope="col" className="num" title="What each share cost you on average, fees included.">Average cost</th>
                <th scope="col" className="num">Price</th>
                <th scope="col" className="num">Value</th>
                <th scope="col" className="num" title="What this holding gained or lost between the close before the latest one and the latest close, on the shares you hold now. Needs a Yahoo price: a price you typed in has no yesterday.">Since yesterday</th>
                <th scope="col" className="num">Unrealized</th>
                <th scope="col" title="How much of the unrealized result is on shares held 12 months or less (short) and more (long).">Short / long</th>
                <th scope="col" title="Mountain and flag = long-term (held more than the holding period). Stopwatch = still short-term, with the days left until it turns long-term.">Term</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((h) => {
                const lt = holdingLongTerm(h)
                const chips = planChips(h)
                const isOpen = open === h.symbol
                return (
                  <Fragment key={h.symbol}>
                    <tr>
                      <td className="name">
                        <button type="button" className="expander" aria-expanded={isOpen} aria-label={`${isOpen ? 'Hide' : 'Show'} the lots of ${h.symbol}`} onClick={() => setOpen(isOpen ? null : h.symbol)}>
                          <span aria-hidden>{isOpen ? '\u2212' : '+'}</span>
                        </button>
                        {h.symbol}
                        {chips.length > 0 && (
                          <div className="chip-row">
                            {chips.map((c) => <span key={c} className={`chip chip-tiny ${planChipTone(c)}`}>{planStatusText(c)}</span>)}
                          </div>
                        )}
                      </td>
                      <td className="num">{h.quantity}</td>
                      <td className="num">{fmtRs(h.avg_cost)}</td>
                      <td className="num"><PriceCell h={h} onChanged={onChanged} /></td>
                      <td className="num">{h.value != null ? fmtRs(h.value) : DASH}</td>
                      <td className={`num ${tone(h.day_change)}`}>
                        {h.day_change != null ? (
                          <>
                            {fmtRsSigned(h.day_change)}
                            <div className="tiny">{fmtPctSigned(h.day_change_pct)}</div>
                            <div className="tiny muted" title={`Latest close ${fmtDate(h.price_as_of)} against ${fmtDate(h.prev_close_as_of)}`}>vs {fmtRs(h.prev_close)} on {fmtDateShort(h.prev_close_as_of).replace(' ', '\u00a0')}</div>
                          </>
                        ) : <span className="muted" title={h.price_source === 'manual' ? 'A price you typed in has no previous close.' : 'Press Refresh prices to get yesterday\u2019s close.'}>{DASH}</span>}
                      </td>
                      <td className={`num strong ${tone(h.unrealized)}`}>
                        {h.unrealized != null ? fmtRs(h.unrealized) : DASH}
                        <div className="tiny">{h.unrealized_pct != null ? fmtPctSigned(h.unrealized_pct) : ''}</div>
                      </td>
                      <td className="tnum split-cell">
                        {h.unrealized_short == null && h.unrealized_long == null ? <span className="muted">{DASH}</span> : (
                          <>
                            <div><span className="muted tiny">short</span> <span className={tone(h.unrealized_short)}>{fmtRs(h.unrealized_short)}</span></div>
                            <div><span className="muted tiny">long</span> <span className={tone(h.unrealized_long)}>{fmtRs(h.unrealized_long)}</span></div>
                          </>
                        )}
                      </td>
                      <td className="term-cell">
                        <TermIcon lt={lt} daysToGo={h.lots.length ? [...h.lots].sort((a, b) => (a.buy_date < b.buy_date ? -1 : 1))[0].days_to_long_term : null} />
                        {lt.note && <div className="tiny muted">{lt.note}</div>}
                      </td>
                      <td className="act-cell"><button type="button" className="btn btn-ghost btn-sm" onClick={() => onSell(h)}>Record a sale</button></td>
                    </tr>
                    {isOpen && (
                      <tr className="lots-row">
                        <td colSpan={10}>
                          <table className="data lots-table" aria-label={`Lots of ${h.symbol}`}>
                            <thead>
                              <tr>
                                <th scope="col">Bought</th><th scope="col" className="num">Shares left</th><th scope="col" className="num">Unit cost</th>
                                <th scope="col" className="num">Days held</th><th scope="col">Long-term from</th><th scope="col" className="num">Stop</th><th scope="col" className="num">Target</th><th scope="col">Plan</th>
                              </tr>
                            </thead>
                            <tbody>
                              {h.lots.map((l) => (
                                <tr key={l.txn_id}>
                                  <td>{fmtDate(l.buy_date)}{l.rule_id && <> <span className="id-pill">{l.rule_id}</span></>}</td>
                                  <td className="num">{l.qty_remaining}{l.qty_bought != null && l.qty_bought !== l.qty_remaining ? <span className="muted tiny"> of {l.qty_bought}</span> : null}</td>
                                  <td className="num">{fmtRs(l.unit_cost)}</td>
                                  <td className="num">{l.days_held ?? DASH}</td>
                                  <td>{fmtDate(l.long_term_on)} <span className="muted tiny">{longTermText(l.is_long_term_now, l.days_to_long_term)}</span></td>
                                  <td className="num">{fmtRs(l.stop ?? l.stop_price)}</td>
                                  <td className="num">{fmtRs(l.target ?? l.target_price)}</td>
                                  <td className="tiny">{planStatusText(l.plan_status)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- bets
export function BetsCard({ reloadKey }: { reloadKey: number }) {
  const [filter, setFilter] = useState<'all' | 'open' | 'closed'>('all')
  const bets = useLoad((s) => liveBets(filter === 'all' ? undefined : filter, s), [filter, reloadKey])
  const rows = bets.data ?? []
  return (
    <section className="card" aria-labelledby="lb-h">
      <div className="card-head">
        <div>
          <h2 id="lb-h">Your bets</h2>
          <p className="sub">One row per buy: how it has gone so far. Realized is money from shares already sold, unrealized is the paper result on shares still held. <Help term="Realized vs unrealized" /></p>
        </div>
        <div className="seg" role="group" aria-label="Filter bets">
          {(['all', 'open', 'closed'] as const).map((f) => (
            <button key={f} type="button" className={filter === f ? 'on' : ''} aria-pressed={filter === f} onClick={() => setFilter(f)}>{f === 'all' ? 'All' : f === 'open' ? 'Open' : 'Closed'}</button>
          ))}
        </div>
      </div>
      {bets.error && !bets.data ? (
        <InlineError title="Could not load your bets." message={bets.error} onRetry={bets.reload} />
      ) : !bets.data ? (
        <SkeletonRows rows={3} label="Loading your bets" />
      ) : rows.length === 0 ? (
        <div className="empty-inline"><p>{filter === 'all' ? 'No bets yet. Each buy you record becomes a bet you can look back on.' : `No ${filter} bets.`}</p></div>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Your bets">
          <table className="data live-table">
            <thead>
              <tr>
                <th scope="col">Bought</th>
                <th scope="col" className="num">Shares</th>
                <th scope="col">Status</th>
                <th scope="col">Rule</th>
                <th scope="col" className="num">Stop / target</th>
                <th scope="col" className="num">Realized</th>
                <th scope="col" className="num">Unrealized</th>
                <th scope="col" className="num">Total</th>
                <th scope="col" className="num">Days</th>
                <th scope="col">How it is going</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.txn_id}>
                  <td className="name">{b.symbol}<div className="tiny muted tnum">{fmtDate(b.buy_date)} at {fmtRs(b.buy_price)}</div></td>
                  <td className="num">{b.qty_bought}{b.status === 'partly_sold' && <div className="tiny muted">{b.qty_remaining} left</div>}</td>
                  <td><span className={`status status-bet-${b.status}`}>{betStatusLabel(b.status)}</span></td>
                  <td>{b.rule_id && b.rule_id !== 'manual' ? <span className="id-pill">{b.rule_id}</span> : <span className="muted">Own idea</span>}</td>
                  <td className="num tiny">{b.plan?.stop != null || b.plan?.target != null ? `${fmtRs(b.plan?.stop)} / ${fmtRs(b.plan?.target)}` : DASH}</td>
                  <td className={`num ${tone(b.realized_gain)}`}>{fmtRs(b.realized_gain)}</td>
                  <td className={`num ${tone(b.unrealized_gain)}`}>{b.unrealized_gain != null ? fmtRs(b.unrealized_gain) : <span className="muted">Needs a price</span>}</td>
                  <td className={`num strong ${tone(b.total_gain)}`}>
                    {fmtRs(b.total_gain)}
                    <div className="tiny">{fmtPctSigned(b.total_return_pct)}</div>
                  </td>
                  <td className="num">{b.days_held ?? DASH}</td>
                  <td><span className={`chip ${outcomeTone(b.outcome_label)}`}>{outcomeText(b.outcome_label)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- realized
export function RealizedCard({ fy, fyOptionsList, onFy, reloadKey }: { fy: number; fyOptionsList: number[]; onFy: (y: number) => void; reloadKey: number }) {
  const r = useLoad((s) => liveRealized(fy, s), [fy, reloadKey])
  const rows = r.data?.pieces ?? []
  const t = r.data?.totals
  return (
    <Collapsible id="realized" title="Realized sales" hint={r.data ? `${rows.length} ${rows.length === 1 ? 'match' : 'matches'} in ${r.data.fy_label}` : 'Shares you have sold, and the profit on each'}>
      <div className="card-head">
        <div>
          <p className="sub">Each sale matched to the shares it used, oldest first. <Help term="FIFO" /> A sale belongs to the financial year of the day you sold. <Help term="Financial year" /></p>
        </div>
        <div className="head-actions">
          <FySelect value={fy} options={fyOptionsList} onChange={onFy} />
          <a className="btn btn-ghost btn-sm" href={liveCsvUrl(fy)} download>Download CSV for my CA</a>
        </div>
      </div>
      {r.error && !r.data ? (
        <InlineError title="Could not load your sales." message={r.error} onRetry={r.reload} />
      ) : !r.data ? (
        <SkeletonRows rows={3} label="Loading your sales" />
      ) : rows.length === 0 ? (
        <div className="empty-inline"><p>No sales in {r.data.fy_label}. When you record a sale, it appears here with its profit or loss.</p></div>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Realized sales">
          <table className="data live-table">
            <thead>
              <tr>
                <th scope="col">Share</th>
                <th scope="col">Bought</th>
                <th scope="col">Sold</th>
                <th scope="col" className="num">Shares</th>
                <th scope="col" className="num">Days held</th>
                <th scope="col">Type</th>
                <th scope="col" className="num">Cost</th>
                <th scope="col" className="num">Received</th>
                <th scope="col" className="num">Gain</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p, i) => (
                <tr key={`${p.sell_txn_id}-${p.buy_txn_id}-${i}`}>
                  <td className="name">{p.symbol}</td>
                  <td>{fmtDate(p.buy_date)}<div className="tiny muted tnum">at {fmtRs(p.buy_price)}</div></td>
                  <td>{fmtDate(p.sell_date)}<div className="tiny muted tnum">at {fmtRs(p.sell_price)}</div></td>
                  <td className="num">{p.qty}</td>
                  <td className="num">{p.days_held ?? DASH}</td>
                  <td><span className={`chip ${classTone(p.class)}`}>{classLabel(p.class)}</span></td>
                  <td className="num">{fmtRs(p.cost)}</td>
                  <td className="num">{fmtRs(p.proceeds)}</td>
                  <td className={`num strong ${tone(p.gain)}`}>{fmtRs(p.gain)}</td>
                </tr>
              ))}
            </tbody>
            {t && (
              <tfoot>
                <tr>
                  <th scope="row" colSpan={6}>Totals for {r.data.fy_label}</th>
                  <td colSpan={2} className="num tiny muted">
                    short {fmtRs(t.short_gain)}<br />long {fmtRs(t.long_gain)}<br />same-day {fmtRs(t.intraday_gain)}
                  </td>
                  <td className={`num strong ${tone(t.gross_gain)}`}>{fmtRs(t.gross_gain)}</td>
                </tr>
                <tr>
                  <td colSpan={6} className="tiny muted">Fees paid {fmtRs(t.fees_paid)} and STT paid {fmtRs(t.stt_paid)} <Help term="STT" /></td>
                  <td colSpan={2} className="num tiny muted">Net cash P&amp;L <Help term="Net cash P&L" /></td>
                  <td className={`num strong ${tone(t.net_cash_pnl)}`}>{fmtRs(t.net_cash_pnl)}</td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
    </Collapsible>
  )
}

// ---------------------------------------------------------------- tax
function RatesPanel({ settingsKey, current, rates, onSaved }: {
  settingsKey: string
  current: TaxSettings
  rates: boolean
  onSaved: () => void
}) {
  const [v, setV] = useState<SettingsFormValues>(settingsFormFrom(current))
  const [errors, setErrors] = useState<Partial<Record<keyof SettingsFormValues, string>>>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState<'save' | 'confirm' | null>(null)
  const [saved, setSaved] = useState<string | null>(null)
  useEffect(() => { setV(settingsFormFrom(current)) }, [settingsKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: keyof SettingsFormValues) => (e: { target: { value: string } }) => { setSaved(null); setV((p) => ({ ...p, [k]: e.target.value })) }
  const submit = async (confirm: boolean) => {
    setApiError(null)
    const { errors: errs, body } = validateSettingsForm(v, current)
    setErrors(errs)
    if (!body) return
    setBusy(confirm ? 'confirm' : 'save')
    try {
      await putTaxSettings(confirm ? { ...body, confirm: true } : body)
      setSaved(confirm ? 'Saved. These rates are marked as checked.' : 'Saved. Editing a rate clears the "checked" mark until you confirm again.')
      onSaved()
    } catch (e) {
      setApiError(errMessage(e))
    } finally {
      setBusy(null)
    }
  }
  return (
    <div className="rates-panel">
      <h3>Rates used <span className={`chip chip-tiny ${rates ? 'chip-up' : 'chip-warn'}`}>{rates ? `Checked on ${fmtDate(current.confirmed_on)}` : 'Rates not confirmed for this year'}</span></h3>
      <p className="sub">The built-in numbers are the rules as the author knew them from 23 July 2024. They were not checked for this year. Compare them with the current rules, change what is different, then press I have checked these.</p>
      <form onSubmit={(e) => { e.preventDefault(); void submit(false) }} noValidate aria-label="Tax rates used">
        <div className="form-grid">
          <Field label="Short-term rate (%)" error={errors.stcg}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stcg} onChange={set('stcg')} />}</Field>
          <Field label="Long-term rate (%)" error={errors.ltcg}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.ltcg} onChange={set('ltcg')} />}</Field>
          <Field label="Yearly tax-free long-term gain (Rs)" error={errors.exemption}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.exemption} onChange={set('exemption')} />}</Field>
          <Field label="Cess (%)" error={errors.cess}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.cess} onChange={set('cess')} />}</Field>
          <Field label="Surcharge (%)" error={errors.surcharge} hint="Depends on your total income. 0 if unsure.">{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.surcharge} onChange={set('surcharge')} />}</Field>
          <Field label="Long-term after (months)" error={errors.holding_months}>{(p) => <input {...p} className="text-input small" inputMode="numeric" value={v.holding_months} onChange={set('holding_months')} />}</Field>
        </div>
        {apiError && <div className="error" role="alert"><strong>Could not save the rates.</strong> {apiError}</div>}
        {saved && <Notice>{saved}</Notice>}
        <div className="form-actions">
          <button type="submit" className="btn btn-ghost btn-sm" disabled={busy != null}>{busy === 'save' ? 'Saving' : 'Save rates'}</button>
          <button type="button" className="btn btn-primary btn-sm" disabled={busy != null} onClick={() => void submit(true)}>{busy === 'confirm' ? 'Saving' : 'I have checked these'}</button>
        </div>
      </form>
    </div>
  )
}

function CarryEditor({ fy, opening, onSaved }: { fy: number; opening: { stcl: number; ltcl: number }; onSaved: () => void }) {
  const [v, setV] = useState<CarryFormValues>({ stcl: opening.stcl ? String(opening.stcl) : '', ltcl: opening.ltcl ? String(opening.ltcl) : '' })
  const [errors, setErrors] = useState<Partial<Record<keyof CarryFormValues, string>>>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState(false)
  useEffect(() => { setV({ stcl: opening.stcl ? String(opening.stcl) : '', ltcl: opening.ltcl ? String(opening.ltcl) : '' }) }, [fy, opening.stcl, opening.ltcl])
  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)
    setDone(false)
    const { errors: errs, body } = validateCarryForm(v)
    setErrors(errs)
    if (!body) return
    setBusy(true)
    try {
      await putCarryForward(fy, body)
      setDone(true)
      onSaved()
    } catch (err) {
      setApiError(errMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="carry-editor" onSubmit={(e) => void save(e)} noValidate aria-label="Losses carried in from earlier years">
      <h3>Losses carried in <Help term="Carry-forward" /></h3>
      <p className="sub">Losses from earlier years that you are allowed to use in this year (check with your CA). Leave blank if none.</p>
      <div className="form-grid">
        <Field label="Short-term loss carried in (Rs)" error={errors.stcl}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stcl} onChange={(e) => { setDone(false); setV((q) => ({ ...q, stcl: e.target.value })) }} />}</Field>
        <Field label="Long-term loss carried in (Rs)" error={errors.ltcl}>{(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.ltcl} onChange={(e) => { setDone(false); setV((q) => ({ ...q, ltcl: e.target.value })) }} />}</Field>
      </div>
      {apiError && <div className="error" role="alert"><strong>Could not save.</strong> {apiError}</div>}
      {done && <Notice>Saved. The tax working above now uses these.</Notice>}
      <div className="form-actions"><button type="submit" className="btn btn-ghost btn-sm" disabled={busy}>{busy ? 'Saving' : 'Save carried-in losses'}</button></div>
    </form>
  )
}

export function TaxCard({ fy, fyOptionsList, onFy, reloadKey, onChanged }: { fy: number; fyOptionsList: number[]; onFy: (y: number) => void; reloadKey: number; onChanged: () => void }) {
  const tax = useLoad((s) => liveTax(fy, s), [fy, reloadKey])
  const t = tax.data
  const steps = useMemo(() => (t ? taxSteps(t) : []), [t])
  const notHandled = t?.not_handled?.length ? t.not_handled : NOT_HANDLED_FALLBACK
  return (
    <Collapsible id="tax" title="Tax estimate" hint={t ? `${fmtRs(t.working.total_tax)} for ${t.fy_label}. Estimates only, not tax advice.${t.rates_confirmed ? '' : ' Tax rates not confirmed.'}` : 'Estimates only, not tax advice.'}>
      <div className="card-head">
        <div>
          <p className="sub">Worked out step by step from your sales, so you can follow each number. <strong>Estimates only, not tax advice.</strong></p>
        </div>
        <FySelect value={fy} options={fyOptionsList} onChange={onFy} />
      </div>
      {tax.error && !t ? (
        <InlineError title="Could not work out the tax." message={tax.error} onRetry={tax.reload} />
      ) : !t ? (
        <SkeletonRows rows={4} label="Working out the tax" />
      ) : (
        <>
          {!t.rates_confirmed && <div className="notice notice-warn" role="status">Tax rates not confirmed for this year. Check them in Rates used below before relying on any number here.</div>}
          <ol className="tax-steps" aria-label={`How the estimate for ${t.fy_label} is worked out`}>
            {steps.map((s, i) => (
              <li key={s.key} className="tax-step">
                <div className="tax-step-n" aria-hidden>{i + 1}</div>
                <div className="tax-step-body">
                  <h3>{s.title} {s.term && <Help term={s.term} />}</h3>
                  <p className="tax-plain">{s.plain}</p>
                  <dl className="tax-rows">
                    {s.rows.map((r) => (
                      <div key={r.label} className={r.strong ? 'is-strong' : ''}><dt>{r.label}</dt><dd className="tnum">{r.value}</dd></div>
                    ))}
                  </dl>
                </div>
              </li>
            ))}
          </ol>
          <div className="tax-total" role="group" aria-label="Estimated tax total">
            <span>Estimated tax for {t.fy_label}</span>
            <strong className="tnum">{fmtRs(t.working.total_tax)}</strong>
          </div>
          {t.intraday_excluded > 0 && (
            <p className="notice notice-info" role="status">{t.intraday_excluded === 1 ? '1 same-day trade is' : `${t.intraday_excluded} same-day trades are`} left out of this estimate (gain {fmtRs(t.intraday_gain)}). They are taxed differently. <Help term="Intraday vs delivery" /></p>
          )}
          <div className="tax-split">
            <CarryEditor fy={fy} opening={{ stcl: t.working.opening_stcl, ltcl: t.working.opening_ltcl }} onSaved={tax.reload} />
            <RatesPanel settingsKey={JSON.stringify(t.settings)} current={t.settings} rates={t.rates_confirmed} onSaved={() => { tax.reload(); onChanged() }} />
          </div>
          {t.notes?.length > 0 && <ul className="tax-notes">{t.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
        </>
      )}
      <div className="not-handled" role="note" aria-label="What this estimate does not handle">
        <div className="reason-key-title">Not handled by this estimate</div>
        <ul>{notHandled.map((n) => <li key={n}>{n}</li>)}</ul>
      </div>
    </Collapsible>
  )
}

// ---------------------------------------------------------------- transactions
export function TransactionsCard({ txns, onChanged }: { txns: LoadState<LiveTxn[]>; onChanged: () => void }) {
  const [editing, setEditing] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const rows = txns.data ?? []
  const remove = async (t: LiveTxn) => {
    setActionError(null)
    try {
      await deleteLiveTxn(t.id)
      onChanged()
    } catch (e) {
      setActionError(`Could not delete this ${t.side === 'buy' ? 'buy' : 'sale'} of ${t.symbol}. ${errMessage(e)}`)
    }
  }
  return (
    <Collapsible id="transactions" title="Transactions" hint={txns.data ? `${rows.length} ${rows.length === 1 ? 'record' : 'records'}` : 'Everything you have recorded'}>
      <p className="sub">Everything you have recorded, newest first. Fix a typo by editing a row. The app re-checks that your sales still add up.</p>
      {actionError && <InlineError title="That did not work." message={actionError} />}
      {txns.error && !txns.data ? (
        <InlineError title="Could not load your transactions." message={txns.error} onRetry={txns.reload} />
      ) : !txns.data ? (
        <SkeletonRows rows={3} label="Loading your transactions" />
      ) : rows.length === 0 ? (
        <div className="empty-inline"><p>No transactions yet.</p></div>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Your transactions">
          <table className="data live-table">
            <thead>
              <tr>
                <th scope="col">Date</th><th scope="col">Share</th><th scope="col">Type</th><th scope="col" className="num">Shares</th>
                <th scope="col" className="num">Price</th><th scope="col" className="num">Amount</th><th scope="col" className="num">Fees</th><th scope="col" className="num">STT</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <Fragment key={t.id}>
                  <tr>
                    <td>{fmtDate(t.txn_date)}</td>
                    <td className="name">{t.symbol}</td>
                    <td><span className={`chip chip-tiny ${t.side === 'buy' ? 'chip-info' : ''}`}>{t.side === 'buy' ? 'Bought' : 'Sold'}</span></td>
                    <td className="num">{t.quantity}</td>
                    <td className="num">{fmtRs(t.price)}</td>
                    <td className="num">{fmtRs(t.amount)}</td>
                    <td className="num">{fmtRs(t.fees)}</td>
                    <td className="num">{fmtRs(t.stt)}</td>
                    <td className="act-cell">
                      <button type="button" className="btn btn-ghost btn-sm" aria-expanded={editing === t.id} onClick={() => setEditing(editing === t.id ? null : t.id)}>Edit</button>
                      <ConfirmButton label="Delete" question={`Delete this ${t.side === 'buy' ? 'buy' : 'sale'} of ${t.symbol}?`} onConfirm={() => void remove(t)} />
                    </td>
                  </tr>
                  {t.notes && editing !== t.id && <tr className="note-row"><td colSpan={9} className="muted tiny">Note: {t.notes}</td></tr>}
                  {editing === t.id && (
                    <tr className="form-row"><td colSpan={10}><EditTxnForm t={t} onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); onChanged() }} /></td></tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Collapsible>
  )
}
