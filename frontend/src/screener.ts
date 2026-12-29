import type { ScreenerResult, ScreenerRow, ScreenerSpec } from './types'

/** Columns shown in the table and written to the CSV, in order. */
export const COLUMNS: { id: keyof ScreenerRow; label: string; csv: string }[] = [
  { id: 'symbol', label: 'Stock', csv: 'symbol' },
  { id: 'name', label: 'Name', csv: 'name' },
  { id: 'price', label: 'Price', csv: 'close' },
  { id: 'change_1d_pct', label: '1D', csv: 'change_1d_pct' },
  { id: 'change_5d_pct', label: '5D', csv: 'change_5d_pct' },
  { id: 'change_1m_pct', label: '1M', csv: 'change_1m_pct' },
  { id: 'change_3m_pct', label: '3M', csv: 'change_3m_pct' },
  { id: 'rsi14', label: 'RSI', csv: 'rsi14' },
  { id: 'from_52w_high_pct', label: 'From 52w high', csv: 'from_52w_high_pct' },
  { id: 'vol_ratio', label: 'Volume', csv: 'vol_ratio' },
  { id: 'vs_ma200_pct', label: 'Vs 200-day', csv: 'vs_ma200_pct' },
  { id: 'rs_score', label: 'RS', csv: 'rs_score' },
  { id: 'stage', label: 'Stage', csv: 'stage' },
  { id: 'sector', label: 'Sector', csv: 'sector' },
  { id: 'market_cap_cr', label: 'Mkt cap (Cr)', csv: 'market_cap_cr' },
  { id: 'tv_symbol', label: 'TradingView', csv: 'tradingview' },
  { id: 'as_of', label: 'As of', csv: 'as_of' },
]

/** A cell safe to open in a spreadsheet: quoted when needed, and never starting with a character a spreadsheet treats as a formula. */
export function csvCell(v: unknown): string {
  if (v == null) return ''
  let s = String(v)
  if (/^[=+@\t\r]/.test(s) || (/^-/.test(s) && !/^-?\d+(\.\d+)?$/.test(s))) s = `'${s}`
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}

/** The result as CSV text. The first columns (symbol, name, close) match what the Analyze tab reads, and the rest are the metrics. */
export function toCsv(r: ScreenerResult): string {
  const head = COLUMNS.map((c) => c.csv).join(',')
  const lines = r.rows.map((row) => COLUMNS.map((c) => csvCell(row[c.id])).join(','))
  return [head, ...lines].join('\r\n') + '\r\n'
}

export function csvFileName(r: ScreenerResult, today: Date = new Date()): string {
  const slug = r.title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'screen'
  return `screen-${slug}-${today.toISOString().slice(0, 10)}.csv`
}

/** Read symbols back from a CSV (this app's export, or any file with a symbol / ticker / name column, or one ticker per line). */
export function symbolsFromCsv(text: string, max = 500): string[] {
  const rows = text.replace(/^\ufeff/, '').split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  if (!rows.length) return []
  const split = (l: string) => { const out: string[] = []; let cur = ''; let q = false; for (let i = 0; i < l.length; i++) { const ch = l[i]; if (ch === '"') { if (q && l[i + 1] === '"') { cur += '"'; i++ } else q = !q } else if ((ch === ',' || ch === ';' || ch === '\t') && !q) { out.push(cur); cur = '' } else cur += ch } out.push(cur); return out.map((x) => x.trim()) }
  const head = split(rows[0]).map((h) => h.toLowerCase())
  const col = head.findIndex((h) => ['symbol', 'ticker', 'stock', 'scrip', 'code', 'yahoo_symbol'].includes(h))
  const body = col >= 0 ? rows.slice(1) : rows
  const idx = col >= 0 ? col : 0
  const out: string[] = []
  const seen = new Set<string>()
  for (const l of body) {
    const raw = (split(l)[idx] ?? '').replace(/^'/, '').trim().toUpperCase()
    if (!/^[A-Z0-9&.\-:^_]{1,25}$/.test(raw) || seen.has(raw)) continue
    seen.add(raw)
    out.push(raw)
    if (out.length >= max) break
  }
  return out
}

export function pastedSymbols(text: string, max = 500): string[] {
  const out: string[] = []
  const seen = new Set<string>()
  for (const t of text.toUpperCase().split(/[\s,;]+/)) {
    if (!/^[A-Z0-9&.\-:^_]{1,25}$/.test(t) || seen.has(t)) continue
    seen.add(t)
    out.push(t)
    if (out.length >= max) break
  }
  return out
}

export const INDEX_LABELS: Record<string, string> = {
  nifty50: 'NIFTY 50', nifty100: 'NIFTY 100', nifty200: 'NIFTY 200', nifty500: 'NIFTY 500', midcap150: 'NIFTY Midcap 150',
  smallcap250: 'NIFTY Smallcap 250', totalmarket: 'NIFTY Total Market',
}

export const UNIVERSE_LABEL = (u: ScreenerSpec['universe']): string =>
  u.kind === 'list' ? `${u.symbols.length} stocks from your list` : u.kind === 'index' ? (INDEX_LABELS[u.index] ?? u.index) : `${u.size} largest NSE stocks`

/** A file name that cannot hold anything but letters, digits and dashes. */
export function safeFileStem(name: string, today: Date = new Date()): string {
  const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'watchlist'
  return `${slug}-${today.toISOString().slice(0, 10)}`
}

/** Hand text to the browser as a download. */
export function saveTextFile(text: string, fileName: string, type = 'text/plain;charset=utf-8'): void {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = fileName
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
