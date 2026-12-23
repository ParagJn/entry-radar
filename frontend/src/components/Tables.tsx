import { Fragment, useContext, useState } from 'react'
import type { AnalysisResult, Entry, EntryStatus } from '../types'
import { buildPracticePrefill } from '../journal'
import { buildLiveBuyPrefill } from '../live/live'
import { requestLiveBuy } from '../live/liveStore'
import { NavContext } from './Tabs'
import TradeForm from './TradeForm'
import { DASH, fmtDate, fmtPct, fmtPx, fmtShare } from '../lib'
import { EXIT_REASON_HELP } from '../glossary'
import CoachSlot from '../coach/CoachNote'
import EntryCoachRow from '../coach/EntryCoachRow'

const STATUS: Record<EntryStatus, string> = { live: 'Live now', waiting: 'Waiting', not_applicable: 'Not applicable' }
const NEEDS: Record<string, string> = { delivery: 'Needs delivery %', deals: 'Needs bulk deals' }

function retClass(n: number | null | undefined) {
  return n == null ? '' : n > 0 ? 'pos' : n < 0 ? 'neg' : ''
}

function EntryRow({ e, open, onPractice, onBought }: { e: Entry; open: boolean; onPractice: (id: string | null) => void; onBought?: (e: Entry) => void }) {
  const b = e.backtest
  return (
    <tr className={e.status === 'not_applicable' ? 'row-muted' : ''}>
      <td className="id-cell"><span className="id-pill">{e.id}</span></td>
      <td className="name-cell">
        <div className="name">{e.name}</div>
        <div className="rule">{e.rule}</div>
        {e.needs.length > 0 && (
          <div className="needs">
            {e.needs.map((n) => <span key={n} className="chip chip-quiet">{NEEDS[n] ?? `Needs ${n}`}</span>)}
          </div>
        )}
      </td>
      <td className="num">{fmtPx(e.trigger_price)}</td>
      <td className="num">{fmtPx(e.stop)}</td>
      <td className="num">{e.size || DASH}</td>
      <td><span className={`status status-${e.status}`}>{STATUS[e.status]}</span></td>
      {b ? (
        <>
          <td className="num">
            {b.n}
            {b.thin && <span className="thin" title="Fewer than 8 trades. Treat these numbers as anecdotes, not evidence.">Thin sample</span>}
          </td>
          <td className="num">{fmtShare(b.win_rate)}</td>
          <td className={`num ${retClass(b.median_ret)}`}>{fmtPct(b.median_ret)}</td>
          <td className={`num ${retClass(b.worst)}`}>{fmtPct(b.worst)}</td>
        </>
      ) : (
        <td colSpan={4} className="muted center">{e.status === 'not_applicable' ? 'Cannot be tested without the data it needs' : 'No back-tested trades'}</td>
      )}
      <td className="act-cell">
        {e.status !== 'not_applicable' && (
          <button
            type="button" className="btn btn-ghost btn-sm" aria-expanded={open}
            aria-label={`Practice rule ${e.id}: ${e.name}`}
            onClick={() => onPractice(open ? null : e.id)}
          >
            Practice this
          </button>
        )}
        {e.status !== 'not_applicable' && onBought && (
          <button
            type="button" className="btn btn-ghost btn-sm btn-bought"
            aria-label={`I bought this: rule ${e.id}, ${e.name}. Opens Live mode to record a real purchase.`}
            title="Record a real purchase in Live mode. The price is never filled in for you."
            onClick={() => onBought(e)}
          >
            I bought this
          </button>
        )}
      </td>
    </tr>
  )
}

export function EntriesTable({ result }: { result: AnalysisResult }) {
  const entries = result.plan.entries
  const nav = useContext(NavContext)
  const [practiceId, setPracticeId] = useState<string | null>(null)
  const [madeFor, setMadeFor] = useState<string | null>(null)
  const prefill = practiceId ? entries.find((x) => x.id === practiceId) : undefined
  return (
    <section className="card" aria-labelledby="entries-h">
      <h2 id="entries-h">Entry rules</h2>
      <p className="sub">
        Each rule was tested on this stock's own past, using only data available on the day. Entry at the next session's close, one position at a time, {entries.find((e) => e.backtest)?.backtest?.horizon_days ?? 10}-session horizon.
      </p>
      {entries.length === 0 ? (
        <p className="muted">No entry rules were returned.</p>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Entry rules table">
          <table className="data">
            <thead>
              <tr>
                <th scope="col"></th>
                <th scope="col">Rule</th>
                <th scope="col" className="num" title="The price level that starts the entry rule.">Trigger</th>
                <th scope="col" className="num" title="Stop-loss: sell here to limit the loss.">Stop</th>
                <th scope="col" className="num" title="How much of your planned money to use. 1/3 means a third.">Size</th>
                <th scope="col">Status</th>
                <th scope="col" className="num" title="How many times this rule would have triggered in the past.">Trades</th>
                <th scope="col" className="num" title="Share of those trades that ended in profit.">Win rate</th>
                <th scope="col" className="num" title="The middle result of the trades, from worst to best.">Median</th>
                <th scope="col" className="num" title="The biggest loss among the trades.">Worst</th>
                <th scope="col"><span className="sr-only">Practice</span></th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <Fragment key={e.id}>
                  <EntryRow
                    e={e} open={practiceId === e.id} onPractice={(id) => { setPracticeId(id); setMadeFor(null) }}
                    onBought={(x) => { requestLiveBuy(buildLiveBuyPrefill(x, result)); nav.go('journal') }}
                  />
                  <EntryCoachRow ruleId={e.id} colSpan={11} />
                  {practiceId === e.id && prefill && (
                    <tr className="form-row">
                      <td colSpan={11}>
                        {(() => {
                          const pf = buildPracticePrefill(prefill, result)
                          return (
                            <TradeForm
                              heading={`Practice rule ${prefill.id}: ${prefill.name}`}
                              initial={pf.values}
                              extra={pf.extra}
                              lockSymbol
                              onCancel={() => setPracticeId(null)}
                              onCreated={() => { setPracticeId(null); setMadeFor(prefill.id) }}
                            />
                          )
                        })()}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {madeFor && (
        <div className="notice notice-ok" role="status">
          Practice trade saved for rule {madeFor}. It is pretend, so no real money moved.{' '}
          <button type="button" className="link" onClick={() => nav.go('journal')}>Open the Journal</button>
        </div>
      )}
    </section>
  )
}

export function ExitsTable({ result }: { result: AnalysisResult }) {
  const { exits, stop_rule, time_stop_days } = result.plan
  return (
    <section className="card" aria-labelledby="exits-h">
      <h2 id="exits-h">Exit rules</h2>
      <p className="sub">Decide these before you buy. The stop is not negotiable once the price reaches it.</p>
      {exits.length === 0 ? (
        <p className="muted">No exit rules were returned.</p>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Exit rules table">
          <table className="data">
            <thead>
              <tr>
                <th scope="col"></th>
                <th scope="col">Rule</th>
                <th scope="col" className="num">Targets</th>
              </tr>
            </thead>
            <tbody>
              {exits.map((x) => (
                <tr key={x.id}>
                  <td className="id-cell"><span className="id-pill">{x.id}</span></td>
                  <td className="name-cell"><div className="name">{x.name}</div><div className="rule">{x.rule}</div></td>
                  <td className="num">{x.targets.length ? x.targets.map((t) => fmtPx(t)).join('  /  ') : DASH}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <dl className="stop-facts">
        <div><dt>Hard stop</dt><dd>{stop_rule ?? DASH}</dd></div>
        <div><dt>Time stop</dt><dd>{time_stop_days != null ? `Leave after ${time_stop_days} sessions if nothing has happened` : DASH}</dd></div>
      </dl>
      <CoachSlot id="exits" />
    </section>
  )
}

export function TradeLog({ result }: { result: AnalysisResult }) {
  const trades = result.backtest.trades
  const rets = trades.map((t) => t.ret_pct)
  const wins = rets.filter((r) => r > 0).length
  return (
    <section className="card" aria-labelledby="log-h">
      <h2 id="log-h">Back-test trade log</h2>
      <p className="sub">
        {trades.length ? `${trades.length} simulated trades, ${wins} winners.` : 'No trades were triggered in this window.'} Costs and slippage are not included, and a stock like this can be hard to exit.
      </p>
      {trades.length > 0 && (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Trade log table">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Rule</th>
                <th scope="col">Entry</th>
                <th scope="col" className="num">Entry price</th>
                <th scope="col">Exit</th>
                <th scope="col" className="num">Exit price</th>
                <th scope="col" title="Why the simulated trade was closed. See the key below the table.">Why it ended</th>
                <th scope="col" className="num">Return</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((t, i) => (
                <tr key={`${t.rule}-${t.entry_date}-${i}`}>
                  <td><span className="id-pill">{t.rule}</span></td>
                  <td>{fmtDate(t.entry_date)}</td>
                  <td className="num">{fmtPx(t.entry_px)}</td>
                  <td>{fmtDate(t.exit_date)}</td>
                  <td className="num">{fmtPx(t.exit_px)}</td>
                  <td title={EXIT_REASON_HELP[t.exit_reason]?.meaning}>{EXIT_REASON_HELP[t.exit_reason]?.label ?? t.exit_reason}</td>
                  <td className={`num strong ${retClass(t.ret_pct)}`}>{fmtPct(t.ret_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {trades.length > 0 && (
        <dl className="reason-key" aria-label="What the Why it ended labels mean">
          <div className="reason-key-title">Why a trade ended</div>
          {Object.entries(EXIT_REASON_HELP).map(([k, v]) => (
            <div key={k}><dt>{v.label}</dt><dd>{v.meaning}</dd></div>
          ))}
        </dl>
      )}
      <CoachSlot id="trade_log" />
    </section>
  )
}
