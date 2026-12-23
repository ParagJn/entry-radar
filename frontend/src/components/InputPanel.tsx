import { useEffect, useRef, useState } from 'react'
import { isoDate, presetStart, type RangePreset } from '../lib'
import type { AnalyzeForm } from '../types'

interface Props {
  loading: boolean
  error: string | null
  icaConfigured: boolean | null
  onSubmit: (f: AnalyzeForm) => void
  onDemo: () => void
  initialSymbol?: string
  /** Put a ticker into the box from outside (e.g. "Analyze now" on the Watchlist). A new `n` re-applies it. */
  symbolSignal?: { symbol: string; n: number } | null
}

const PRESETS: RangePreset[] = ['6M', '1Y', '2Y', 'Max']

export default function InputPanel({ loading, error, icaConfigured, onSubmit, onDemo, initialSymbol = '', symbolSignal = null }: Props) {
  const [mode, setMode] = useState<'ticker' | 'csv'>('ticker')
  const [symbol, setSymbol] = useState(initialSymbol)
  const [file, setFile] = useState<File | null>(null)
  const [preset, setPreset] = useState<RangePreset>('2Y')
  const [start, setStart] = useState(presetStart('2Y'))
  const [end, setEnd] = useState('')
  const [narrate, setNarrate] = useState(true)
  const [drag, setDrag] = useState(false)
  const [localErr, setLocalErr] = useState<string | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (!symbolSignal) return
    setMode('ticker')
    setSymbol(symbolSignal.symbol)
    setLocalErr(null)
  }, [symbolSignal])

  useEffect(() => {
    if (icaConfigured === false) setNarrate(false)
  }, [icaConfigured])

  const pick = (p: RangePreset) => {
    setPreset(p)
    setStart(presetStart(p))
    setEnd('')
  }
  const takeFile = (f: File | undefined | null) => {
    if (!f) return
    if (!/\.csv$/i.test(f.name) && f.type !== 'text/csv') {
      setLocalErr('That is not a CSV file. Choose a .csv with at least date and close columns.')
      return
    }
    setLocalErr(null)
    setFile(f)
  }
  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    setLocalErr(null)
    if (mode === 'ticker' && !symbol.trim()) return setLocalErr('Enter a ticker such as KROSS.NS or NSE:KROSS, or switch to CSV.')
    if (mode === 'csv' && !file) return setLocalErr('Choose a CSV file first, or switch to a ticker.')
    if (start && end && start > end) return setLocalErr('The start date is after the end date.')
    onSubmit({ symbol: mode === 'ticker' ? symbol : undefined, file: mode === 'csv' ? file : null, start: start || undefined, end: end || undefined, narrate })
  }
  const shownErr = localErr ?? error

  return (
    <form className="input-panel" onSubmit={submit} aria-label="Analyze a stock">
      <div className="input-grid">
        <div className="field source">
          <div className="seg seg-wide" role="tablist" aria-label="Data source">
            <button type="button" role="tab" aria-selected={mode === 'ticker'} className={mode === 'ticker' ? 'on' : ''} onClick={() => setMode('ticker')}>Ticker</button>
            <button type="button" role="tab" aria-selected={mode === 'csv'} className={mode === 'csv' ? 'on' : ''} onClick={() => setMode('csv')}>CSV file</button>
          </div>
          {mode === 'ticker' ? (
            <>
              <input
                className="text-input" type="text" value={symbol} onChange={(e) => setSymbol(e.target.value)}
                placeholder="KROSS.NS" aria-label="Equity code" aria-describedby="sym-hint" autoComplete="off" spellCheck={false}
              />
              <div id="sym-hint" className="hint">Yahoo: KROSS.NS &nbsp;&middot;&nbsp; Google: NSE:KROSS</div>
            </>
          ) : (
            <>
              <div
                className={`drop ${drag ? 'drag' : ''} ${file ? 'has-file' : ''}`}
                onDragOver={(e) => { e.preventDefault(); setDrag(true) }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); takeFile(e.dataTransfer.files?.[0]) }}
              >
                <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => takeFile(e.target.files?.[0])} />
                {file ? (
                  <div className="file-row">
                    <span className="file-name" title={file.name}>{file.name}</span>
                    <span className="muted tiny">{(file.size / 1024).toFixed(0)} KB</span>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setFile(null); if (fileRef.current) fileRef.current.value = '' }}>Clear</button>
                  </div>
                ) : (
                  <button type="button" className="drop-btn" onClick={() => fileRef.current?.click()}>
                    <strong>Drop a CSV here</strong> or choose a file
                  </button>
                )}
              </div>
              <div className="hint">Needs date and close. Optional: open, high, low, volume, delivery_pct, bulk_block_bought_cr. Blank cells are fine.</div>
            </>
          )}
        </div>

        <div className="field range">
          <div className="label" id="range-l">Date range</div>
          <div className="seg" role="radiogroup" aria-labelledby="range-l">
            {PRESETS.map((p) => (
              <button key={p} type="button" role="radio" aria-checked={preset === p} className={preset === p ? 'on' : ''} onClick={() => pick(p)}>{p}</button>
            ))}
          </div>
          <div className="dates">
            <label>
              <span className="tiny muted">From</span>
              <input type="date" value={start} max={end || isoDate(new Date())} onChange={(e) => { setStart(e.target.value); setPreset('Custom') }} />
            </label>
            <label>
              <span className="tiny muted">To</span>
              <input type="date" value={end} min={start || undefined} max={isoDate(new Date())} onChange={(e) => { setEnd(e.target.value); setPreset('Custom') }} />
            </label>
          </div>
        </div>

        <div className="field go">
          <label className={`switch ${icaConfigured === false ? 'disabled' : ''}`} title={icaConfigured === false ? 'IBM ICA is not configured in .env' : undefined}>
            <input type="checkbox" checked={narrate} disabled={icaConfigured === false} onChange={(e) => setNarrate(e.target.checked)} />
            <span className="track" aria-hidden><span className="thumb" /></span>
            <span>Narrate with AI</span>
          </label>
          <button type="submit" className="btn btn-primary btn-lg" disabled={loading}>
            {loading ? (<><span className="spinner" aria-hidden /> Analyzing</>) : 'Analyze'}
          </button>
          <button type="button" className="link" onClick={onDemo}>or view a sample</button>
        </div>
      </div>
      {shownErr && <div className="error" role="alert"><strong>Could not analyze.</strong> {shownErr}</div>}
    </form>
  )
}
