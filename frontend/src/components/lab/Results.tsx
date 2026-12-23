import { useMemo, useState } from 'react'
import EChart from '../EChart'
import Help from './Help'
import { EXIT_REASON_HELP } from '../../glossary'
import { equityOption, EXIT_COLOR } from '../../charts/labModel'
import { DASH, fmtDate, fmtPct, fmtShare } from '../../lib'
import { retTone, sortTrades, statCards, tradeCounts, type StatCard } from '../../lab'
import type { LabResult, LabStats } from '../../types'
import CoachSlot from '../../coach/CoachNote'

export function Warnings({ warnings, notes, firstVisit }: { warnings: string[]; notes: string[]; firstVisit: boolean }) {
  return (
    <div className="lab-flags">
      {warnings.length > 0 && (
        <div className="lab-warn" role="status">
          <strong>Be careful with these results</strong>
          <ul>{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </div>
      )}
      {notes.length > 0 && (
        <details className="lab-notes" open={firstVisit}>
          <summary>Read this first</summary>
          <ul>{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </details>
      )}
    </div>
  )
}

function Card({ c, thin }: { c: StatCard; thin: boolean }) {
  return (
    <div className="stat lab-stat">
      <div className="stat-k">{c.label} <Help term={c.term} /></div>
      <div className={`stat-v tnum ${c.tone}`}>{c.value}</div>
      <div className="stat-n">{c.note}</div>
      {thin && c.key === 'n' && <span className="thin lab-thin" title="Fewer than 8 trades. The numbers are anecdotes, not evidence.">Thin sample</span>}
    </div>
  )
}

export function StatCards({ result }: { result: LabResult }) {
  const s = result.summary
  const cards = useMemo(() => statCards(s, result.equity), [s, result.equity])
  return (
    <section className="card" aria-labelledby="lab-stats-h">
      <h2 id="lab-stats-h">The numbers</h2>
      <p className="sub">
        {s.n === 0
          ? 'No trades were taken with these settings, so there is nothing to measure.'
          : `Results over the ${s.n} ${s.n === 1 ? 'trade' : 'trades'} that were taken, after costs. Green is a gain, red is a loss.`}
      </p>
      <div className="lab-stats" role="group" aria-label="Back-test results">
        {cards.map((c) => <Card key={c.key} c={c} thin={s.thin} />)}
      </div>
      {s.thin && s.n > 0 && <p className="lab-thin-note">Fewer than 8 trades is a thin sample. A few lucky or unlucky trades can swing every number above.</p>}
    </section>
  )
}

export function EquityPanel({ result }: { result: LabResult }) {
  const option = useMemo(() => equityOption(result.equity, result.trades), [result.equity, result.trades])
  if (result.equity.length < 2) {
    return (
      <section className="card card-muted"><h2>Money over time</h2><p className="muted">The server did not send a price curve for this run.</p></section>
    )
  }
  return (
    <section className="card" aria-labelledby="lab-eq-h">
      <h2 id="lab-eq-h">Money over time</h2>
      <p className="sub">
        If you had put the chosen share of your money into each signal. Buy-and-hold is always fully invested, the strategy is often in cash,
        so compare risk as well as return.
      </p>
      <EChart option={option} style={{ height: 460 }} ariaLabel="Strategy and buy-and-hold growth of 100, with the drop from the peak underneath" />
      <p className="fhint lab-legend-note">
        Green triangles are buys. Round dots are sells, coloured by why the trade ended. The pink area is how far the strategy sat below its best level.
      </p>
    </section>
  )
}

function RuleRow({ id, s }: { id: string; s: LabStats }) {
  return (
    <tr>
      <td><span className="id-pill">{id}</span></td>
      <td className="num">{s.n}{s.thin && s.n > 0 && <span className="thin">Thin sample</span>}</td>
      <td className="num">{fmtShare(s.win_rate)}</td>
      <td className={`num ${retTone(s.median_ret)}`}>{fmtPct(s.median_ret)}</td>
      <td className={`num ${retTone(s.worst)}`}>{fmtPct(s.worst)}</td>
    </tr>
  )
}

export function RuleTable({ result }: { result: LabResult }) {
  const entries = Object.entries(result.by_rule)
  return (
    <section className="card" aria-labelledby="lab-rules-h">
      <h2 id="lab-rules-h">Rule by rule</h2>
      <p className="sub">The same results, split by which rule gave the signal.</p>
      {entries.length === 0 ? (
        <p className="muted">No rule produced a trade.</p>
      ) : (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Results by rule">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Rule</th>
                <th scope="col" className="num">Trades</th>
                <th scope="col" className="num">Win rate</th>
                <th scope="col" className="num">Median</th>
                <th scope="col" className="num">Worst</th>
              </tr>
            </thead>
            <tbody>{entries.map(([id, s]) => <RuleRow key={id} id={id} s={s} />)}</tbody>
          </table>
        </div>
      )}
      {result.unavailable.length > 0 && (
        <ul className="lab-unavail">
          {result.unavailable.map((u) => (
            <li key={u.rule}><span className="id-pill">{u.rule}</span> was not tested. It needs {u.needs.length ? u.needs.join(' and ') : 'data this stock does not have'}.</li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function TradeList({ result }: { result: LabResult }) {
  const [dir, setDir] = useState<'asc' | 'desc'>('asc')
  const trades = useMemo(() => sortTrades(result.trades, dir), [result.trades, dir])
  const { taken, skipped } = tradeCounts(result.trades)
  return (
    <section className="card" aria-labelledby="lab-trades-h">
      <h2 id="lab-trades-h">Every trade</h2>
      <p className="sub">
        {result.trades.length === 0
          ? 'No trades were triggered in this window.'
          : `${taken} ${taken === 1 ? 'trade was' : 'trades were'} taken.${skipped ? ` ${skipped} ${skipped === 1 ? 'was' : 'were'} skipped, shown in grey, so nothing is hidden.` : ''} Returns are after costs.`}
      </p>
      <CoachSlot id="lab_trades" />
      {trades.length > 0 && (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Back-test trades">
          <table className="data lab-trades">
            <thead>
              <tr>
                <th scope="col">Rule</th>
                <th scope="col" aria-sort={dir === 'asc' ? 'ascending' : 'descending'}>
                  <button type="button" className="th-sort" onClick={() => setDir((d) => (d === 'asc' ? 'desc' : 'asc'))} aria-label="Sort by buy date, switch direction">
                    Bought {dir === 'asc' ? '\u2191' : '\u2193'}
                  </button>
                </th>
                <th scope="col" className="num">Buy price</th>
                <th scope="col">Sold</th>
                <th scope="col" className="num">Sell price</th>
                <th scope="col">Why it ended</th>
                <th scope="col" className="num">Days</th>
                <th scope="col" className="num">Return</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((t, i) => {
                const help = EXIT_REASON_HELP[t.exit_reason]
                return (
                  <tr key={`${t.rule}-${t.entry_date}-${i}`} className={t.taken ? '' : 'row-skipped'}>
                    <td><span className="id-pill">{t.rule}</span></td>
                    <td>{fmtDate(t.entry_date)}</td>
                    <td className="num">{t.entry_px == null ? DASH : t.entry_px.toFixed(2)}</td>
                    <td>{fmtDate(t.exit_date)}</td>
                    <td className="num">{t.exit_px == null ? DASH : t.exit_px.toFixed(2)}</td>
                    <td title={help?.meaning}>
                      {t.taken ? (
                        <><span className="reason-dot" style={{ background: EXIT_COLOR[t.exit_reason] ?? '#94a3b8' }} aria-hidden /> {help?.label ?? (t.exit_reason || DASH)}</>
                      ) : (
                        <span className="skip-why">Skipped. {t.skipped_reason ?? 'Not enough free money.'}</span>
                      )}
                    </td>
                    <td className="num">{t.taken && t.days_held != null ? t.days_held : DASH}</td>
                    <td className={`num strong ${t.taken ? retTone(t.ret_pct) : ''}`}>{t.taken ? fmtPct(t.ret_pct) : 'Not taken'}</td>
                  </tr>
                )
              })}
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
    </section>
  )
}
