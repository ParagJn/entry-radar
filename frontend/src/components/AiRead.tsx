import type { AnalysisResult } from '../types'

export default function AiRead({ result }: { result: AnalysisResult }) {
  const n = result.narrative
  if (!n)
    return (
      <section className="card card-muted" aria-labelledby="ai-h">
        <h3 id="ai-h">AI read</h3>
        <p className="muted">No AI read for this run. Turn on "Narrate with AI" and make sure the IBM ICA credentials are filled in the .env file.</p>
      </section>
    )
  return (
    <section className="card ai" aria-labelledby="ai-h">
      <div className="card-head">
        <h3 id="ai-h">AI read</h3>
        {n.verified ? (
          <span className="verified" title="Every number in this text was checked against the computed results">
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden><path d="M3 8.5l3.2 3.2L13 4.8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
            Numbers verified
          </span>
        ) : (
          <span className="chip chip-warn" title="The checker could not match every number to the results. Rely on the tables instead.">Not verified</span>
        )}
      </div>
      <p className="ai-summary">{n.summary}</p>
      {n.bullets.length > 0 && <ul className="ai-bullets">{n.bullets.map((b, i) => <li key={i}>{b}</li>)}</ul>}
      {n.caveats.length > 0 && (
        <div className="caveats">
          <div className="caveats-title">Keep in mind</div>
          <ul>{n.caveats.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </div>
      )}
      {n.model && <div className="muted tiny">Written by {n.model}. It only restates the computed numbers.</div>}
    </section>
  )
}
