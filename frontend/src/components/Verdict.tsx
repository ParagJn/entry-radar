import type { AnalysisResult } from '../types'
import { fmtDate, fmtPct, fmtPx, fmtRatio } from '../lib'
import { StanceChip, StateChip } from './Chips'
import WatchButton from './WatchButton'

function Gauge({ score, label }: { score: number; label: string }) {
  const s = Math.max(0, Math.min(100, score))
  // half-circle gauge: r=52, arc length = pi*r
  const L = Math.PI * 52
  const tone = s >= 80 ? 'extreme' : s >= 60 ? 'high' : s >= 35 ? 'elevated' : 'low'
  return (
    <div className="gauge" role="img" aria-label={`Pattern risk ${s} out of 100, ${label}`}>
      <svg viewBox="0 0 128 78" width="128" height="78" aria-hidden>
        <path d="M12 68 A52 52 0 0 1 116 68" fill="none" stroke="#e8ecf3" strokeWidth="10" strokeLinecap="round" />
        <path d="M12 68 A52 52 0 0 1 116 68" fill="none" className={`gauge-arc tone-stroke-${tone}`} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${(s / 100) * L} ${L}`} />
        <text x="64" y="58" textAnchor="middle" className="gauge-num">{Math.round(s)}</text>
      </svg>
      <div className={`gauge-label tone-text-${tone}`}>{label}</div>
    </div>
  )
}

export default function Verdict({ result }: { result: AnalysisResult }) {
  const c = result.current
  const riskNote = result.risk.score >= 60 ? 'Pattern risk: pump-style behaviour is frequent here.' : 'Pattern risk'
  return (
    <section className={`verdict verdict-${c.stance.toLowerCase()}`} aria-label="Current read">
      <div className="verdict-main">
        <div className="verdict-top">
          <StanceChip stance={c.stance} />
          <StateChip state={c.state} />
          <span className="muted tiny">as of {fmtDate(c.date)}</span>
        </div>
        <p className="headline">{c.headline}</p>
        <div className="verdict-actions">
          <WatchButton result={result} />
          {result.analysis_id ? (
            <span className="save-note" title="You can reopen this run any time from the History tab.">Saved to history</span>
          ) : result.analysis_id === null ? (
            <span className="save-note save-note-quiet" title="This run was not stored, so it will not appear in History.">Not saved</span>
          ) : null}
        </div>
        {result.meta.warnings.length > 0 && (
          <ul className="warnings">
            {result.meta.warnings.map((w) => <li key={w}>{w}</li>)}
          </ul>
        )}
      </div>
      <dl className="verdict-stats">
        <div><dt>Last close</dt><dd className="big tnum">{fmtPx(c.close)}</dd></div>
        <div><dt>From 20-day high</dt><dd className="tnum">{fmtPct(c.dd20)}</dd></div>
        <div><dt>Volume vs average</dt><dd className="tnum">{fmtRatio(c.vol_ratio)}</dd></div>
      </dl>
      <div className="verdict-gauge" title={riskNote}>
        <Gauge score={result.risk.score} label={result.risk.label} />
      </div>
    </section>
  )
}
