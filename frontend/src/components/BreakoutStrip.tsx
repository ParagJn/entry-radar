import { BREAKOUT, summarize, type Breakout } from '../charts/breakouts'
import { fmtDate, fmtPx } from '../lib'
import type { Bar } from '../types'

type Check = { ok: boolean | null; label: string; hint: string }

function checks(b: Breakout): Check[] {
  return [
    { ok: true, label: `Above resistance ${fmtPx(b.level)}`, hint: `The close of ${fmtPx(b.close)} finished ${b.clearPct.toFixed(1)}% above the highest close of the ${BREAKOUT.window}-day range.` },
    {
      ok: b.volOk,
      label: b.volRatio == null ? 'Volume not available' : `Volume ${b.volRatio.toFixed(1)}x average`,
      hint: b.volRatio == null ? 'This data has no volume, so the volume check cannot be made.' : `A breakout on at least ${BREAKOUT.volRatio}x the 20-day average volume is usually taken more seriously than one on thin trading.`,
    },
    {
      ok: b.trendOk,
      label: b.trendOk == null ? 'Trend not enough history' : b.trendOk ? 'Rising trend' : 'Not a rising trend',
      hint: 'Rising trend here means the 20-day average price is above the 50-day average price.',
    },
  ]
}

/** A short, plain read of the latest breakout as of the day being shown, with the same checks as the chart picture. */
export default function BreakoutStrip({ bars, breakouts, day }: { bars: Bar[]; breakouts: Breakout[]; day: number }) {
  const s = summarize(breakouts, bars, day)
  if (!s.latest || !s.outcome) {
    return (
      <div className="bo-strip bo-none" role="status">
        <b>Breakouts</b>
        <span className="muted">No breakout in this stretch. A breakout is a close that clears the top of a tight {BREAKOUT.window}-day range by at least {BREAKOUT.minClearPct}%.</span>
      </div>
    )
  }
  const b = s.latest
  const o = s.outcome
  const state =
    o.state === 'failed' ? `Failed: it closed back under the range top on ${fmtDate(o.failedOn)}.`
    : o.state === 'held' ? `Held: it has stayed above the range top for ${o.sessions} sessions.`
    : `Too soon to tell: ${o.sessions} session${o.sessions === 1 ? '' : 's'} since.`
  const e = s.earlier
  const all = e.held + e.failed + e.pending
  return (
    <div className={`bo-strip bo-${o.state}`} role="status" aria-live="polite">
      <div className="bo-top">
        <b>Latest breakout, {fmtDate(b.date)}</b>
        <span className={`bo-state bo-state-${o.state}`}>{state}</span>
        <span className="muted tnum">{o.movePct >= 0 ? '+' : ''}{o.movePct.toFixed(1)}% since</span>
      </div>
      <ul className="bo-checks" aria-label="Breakout checks">
        {checks(b).map((c) => (
          <li key={c.label} title={c.hint} className={c.ok === true ? 'ok' : c.ok === false ? 'no' : 'na'}>
            <span className="bo-mark" aria-hidden>{c.ok === true ? '\u2713' : c.ok === false ? '\u2717' : '\u2013'}</span>
            {c.label}
          </li>
        ))}
      </ul>
      {all > 0 && (
        <p className="muted tiny">
          Earlier in this stretch: {all} more breakout{all === 1 ? '' : 's'}, {e.held} held, {e.failed} failed{e.pending ? `, ${e.pending} too recent to judge` : ''}.
          Many breakouts fail, so a tick under a check is a reason to look closer, not a signal.
        </p>
      )}
    </div>
  )
}

