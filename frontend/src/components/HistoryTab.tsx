import { useState } from 'react'
import { deleteAnalysis, getAnalysis, listAnalyses } from '../api'
import { useLoad, errMessage } from '../hooks'
import { fmtDate, fmtPx } from '../lib'
import { fmtSavedAt } from '../journal'
import type { AnalysisResult, AnalysisSummary } from '../types'
import { StanceChip } from './Chips'
import { ConfirmButton, InlineError, SkeletonRows } from './ui'

export default function HistoryTab({ onOpen }: { onOpen: (r: AnalysisResult) => void }) {
  const [query, setQuery] = useState('')
  const symbol = query.trim().toUpperCase()
  const list = useLoad((s) => listAnalyses({ symbol: symbol || undefined, limit: 30 }, s), [symbol])
  const [openingId, setOpeningId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const items = list.data ?? []

  const open = async (it: AnalysisSummary) => {
    setOpeningId(it.id)
    setActionError(null)
    try {
      onOpen(await getAnalysis(it.id))
    } catch (e) {
      setActionError(`Could not open the saved ${it.symbol} analysis. ${errMessage(e)}`)
    } finally {
      setOpeningId(null)
    }
  }
  const remove = async (it: AnalysisSummary) => {
    setActionError(null)
    try {
      await deleteAnalysis(it.id)
      list.setData((p) => (p ? p.filter((x) => x.id !== it.id) : p))
    } catch (e) {
      setActionError(`Could not delete the ${it.symbol} analysis. ${errMessage(e)}`)
    }
  }
  const shown = items

  return (
    <section className="card" aria-labelledby="hist-h">
      <div className="card-head">
        <div>
          <h2 id="hist-h">History</h2>
          <p className="sub">Every analysis you run is saved here, newest first. Open one to see the chart and rules exactly as they were that day.</p>
        </div>
        <label className="filter">
          <span className="sr-only">Filter by ticker</span>
          <input className="text-input small" type="search" placeholder="Filter by ticker" value={query} onChange={(e) => setQuery(e.target.value)} autoComplete="off" spellCheck={false} />
        </label>
      </div>

      {list.error && <InlineError title="Could not load your history." message={list.error} onRetry={list.reload} />}
      {actionError && <InlineError title="That did not work." message={actionError} />}

      {list.loading && !list.data ? (
        <SkeletonRows label="Loading your history" />
      ) : !list.error && shown.length === 0 ? (
        <div className="empty-inline">
          {symbol ? (
            <p>No saved analyses for {symbol}. Check the spelling, or clear the filter.</p>
          ) : (
            <p>Nothing saved yet. Run an analysis on the Analyze tab and it will appear here automatically.</p>
          )}
        </div>
      ) : shown.length > 0 ? (
        <div className={`table-scroll ${list.loading ? 'is-stale' : ''}`} tabIndex={0} role="region" aria-label="Saved analyses">
          <table className="data">
            <thead>
              <tr>
                <th scope="col">Ticker</th>
                <th scope="col" title="The last trading day in the data that was analysed.">As of</th>
                <th scope="col">Stance</th>
                <th scope="col" title="How often this stock has behaved in pump-style ways. Higher means riskier.">Risk</th>
                <th scope="col" className="num">Last close</th>
                <th scope="col">Saved</th>
                <th scope="col"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {shown.map((it) => (
                <tr key={it.id}>
                  <td>
                    <button type="button" className="row-link" onClick={() => void open(it)} disabled={openingId != null} aria-label={`Open the saved ${it.symbol} analysis from ${fmtDate(it.range_end)}`}>
                      {it.symbol}
                    </button>
                    {it.source === 'csv' && <span className="chip chip-quiet chip-tiny">CSV</span>}
                  </td>
                  <td>{fmtDate(it.range_end)}</td>
                  <td><StanceChip stance={it.stance} small /></td>
                  <td><span className="risk-cell">{it.risk_score} <span className="muted">{it.risk_label}</span></span></td>
                  <td className="num">{fmtPx(it.last_close)}</td>
                  <td className="muted">{fmtSavedAt(it.created_at)}</td>
                  <td className="act-cell">
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => void open(it)} disabled={openingId != null}>
                      {openingId === it.id ? 'Opening' : 'Open'}
                    </button>
                    <ConfirmButton label="Delete" question={`Delete the ${it.symbol} analysis?`} onConfirm={() => void remove(it)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {shown.length > 0 && <p className="muted tiny foot">Showing up to 30. Old analyses are tidied away automatically, so delete what you do not need.</p>}
    </section>
  )
}
