import { useEffect, useState } from 'react'
import { addWatchlist, listWatchlist } from '../api'
import { sameSymbol } from '../journal'
import type { AnalysisResult } from '../types'

/** "Add to watchlist" for the verdict. Yahoo tickers only: a CSV label cannot be re-analysed later. */
export default function WatchButton({ result }: { result: AnalysisResult }) {
  const symbol = result.meta.symbol
  const isCsv = result.meta.source === 'csv'
  const [on, setOn] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setOn(false)
    setError(null)
    if (isCsv) return
    const ac = new AbortController()
    listWatchlist(ac.signal)
      .then((items) => { if (!ac.signal.aborted) setOn(items.some((i) => sameSymbol(i.symbol, symbol))) })
      .catch(() => { /* the button still works; adding will report any real problem */ })
    return () => ac.abort()
  }, [symbol, isCsv])

  if (isCsv)
    return (
      <span className="tip" title="Only tickers can be watched. A CSV file has no live source to re-run later.">
        <button type="button" className="btn btn-ghost btn-sm" disabled aria-label="Add to watchlist, unavailable for CSV files">Add to watchlist</button>
      </span>
    )
  if (on) return <span className="on-list" role="status"><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden><path d="M3 8.5l3.2 3.2L13 4.8" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>On watchlist</span>

  const add = async () => {
    setBusy(true)
    setError(null)
    try {
      await addWatchlist(symbol)
      setOn(true)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <span className="watch-wrap">
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => void add()} disabled={busy}>{busy ? 'Adding' : 'Add to watchlist'}</button>
      {error && <span className="ferror" role="alert">Could not add it. {error}</span>}
    </span>
  )
}
