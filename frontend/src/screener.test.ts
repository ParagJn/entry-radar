import { describe, expect, it } from 'vitest'
import { COLUMNS, csvCell, csvFileName, pastedSymbols, symbolsFromCsv, toCsv, UNIVERSE_LABEL } from './screener'
import type { ScreenerResult, ScreenerRow } from './types'

const row = (o: Partial<ScreenerRow> = {}): ScreenerRow => ({
  symbol: 'RELIANCE.NS', name: 'Reliance Industries Limited', as_of: '2026-12-23', price: 1235.4, change_1d_pct: 0.5, change_5d_pct: -1.2, change_1m_pct: 3,
  change_3m_pct: 8, change_6m_pct: 12, rsi14: 56.3, from_52w_high_pct: -4.1, from_52w_low_pct: 30, vol_ratio: 1.4, vs_ma50_pct: 2, vs_ma200_pct: 5,
  rs_score: 88, market_cap_cr: 1670000, stage: 'Markup', sector: 'Oil Gas & Consumable Fuels', tv_symbol: 'NSE:RELIANCE', is_bank: false, ...o,
})
const result = (rows: ScreenerRow[]): ScreenerResult => ({
  title: 'Markup stocks with steady momentum', summary: '', spec: { universe: { kind: 'top', size: 100 }, conditions: [], sort: { metric: 'rs_score', dir: 'desc' }, limit: 50 },
  chips: [], unsupported: [], source: 'ai', matched: rows.length, screened: rows.length, requested: rows.length, as_of: '2026-12-23', rows,
})

describe('csvCell', () => {
  it('quotes commas, quotes and newlines', () => {
    expect(csvCell('Tata, Motors')).toBe('"Tata, Motors"')
    expect(csvCell('say "hi"')).toBe('"say ""hi"""')
    expect(csvCell('a\nb')).toBe('"a\nb"')
  })
  it('keeps numbers (including negatives) as they are, and blanks for missing values', () => {
    expect(csvCell(-4.1)).toBe('-4.1')
    expect(csvCell(null)).toBe('')
    expect(csvCell(undefined)).toBe('')
  })
  it('defuses text a spreadsheet would run as a formula', () => {
    for (const bad of ['=HYPERLINK("http://x")', '+1+1', '@SUM(A1)', '-cmd|calc', '\tfoo'])
      expect(csvCell(bad).replace(/^"/, '').startsWith("'")).toBe(true)
  })
})

describe('toCsv', () => {
  it('writes a header and one line per stock, with a close column the Analyze importer understands', () => {
    const lines = toCsv(result([row(), row({ symbol: 'INFY.NS', name: 'Infosys Limited', price: null })])).trim().split('\r\n')
    expect(lines).toHaveLength(3)
    expect(lines[0].split(',')).toContain('close')
    expect(lines[0].split(',')[0]).toBe('symbol')
    expect(lines[1].startsWith('RELIANCE.NS,Reliance Industries Limited,1235.4')).toBe(true)
    expect(lines[2].split(',')[2]).toBe('')
    expect(lines[1].split(',')).toHaveLength(COLUMNS.length)
  })
  it('a company name with a comma stays in one column', () => {
    const l = toCsv(result([row({ name: 'Bajaj Finance, Ltd' })])).trim().split('\r\n')[1]
    expect(l).toContain('"Bajaj Finance, Ltd"')
  })
})

describe('round trip: export then import gives the same stocks back', () => {
  it('reads the symbol column from its own export', () => {
    const rows = [row(), row({ symbol: 'INFY.NS', name: 'Infosys, Ltd' }), row({ symbol: 'TCS.NS', name: '=evil()' })]
    expect(symbolsFromCsv(toCsv(result(rows)))).toEqual(['RELIANCE.NS', 'INFY.NS', 'TCS.NS'])
  })
})

describe('symbolsFromCsv', () => {
  it('finds a ticker column by common names, ignoring case and a BOM', () => {
    expect(symbolsFromCsv('\ufeffName,Ticker,Qty\nA,infy.ns,1\nB,TCS.NS,2')).toEqual(['INFY.NS', 'TCS.NS'])
  })
  it('treats a file with no header as one ticker per line', () => {
    expect(symbolsFromCsv('RELIANCE.NS\nNSE:INFY\n\nTCS.NS\n')).toEqual(['RELIANCE.NS', 'NSE:INFY', 'TCS.NS'])
  })
  it('drops junk, duplicates and over-long cells, and caps the list', () => {
    expect(symbolsFromCsv('symbol\nA.NS\nA.NS\nnot a ticker!\n' + 'X'.repeat(40) + '\nB.NS')).toEqual(['A.NS', 'B.NS'])
    const many = 'symbol\n' + Array.from({ length: 700 }, (_, i) => `S${i}.NS`).join('\n')
    expect(symbolsFromCsv(many)).toHaveLength(500)
  })
  it('copes with empty, semicolon-separated and Windows line endings', () => {
    expect(symbolsFromCsv('')).toEqual([])
    expect(symbolsFromCsv('symbol;name\r\nA.NS;Alpha\r\nB.NS;Beta\r\n')).toEqual(['A.NS', 'B.NS'])
  })
  it('strips the apostrophe a spreadsheet export may have added', () => {
    expect(symbolsFromCsv("symbol\n'A.NS")).toEqual(['A.NS'])
  })
})

describe('pastedSymbols', () => {
  it('splits on spaces, commas, semicolons and lines', () => {
    expect(pastedSymbols('reliance.ns, infy.ns;nse:tcs\nITC.NS  itc.ns')).toEqual(['RELIANCE.NS', 'INFY.NS', 'NSE:TCS', 'ITC.NS'])
    expect(pastedSymbols('!!! ???')).toEqual([])
  })
})

describe('labels', () => {
  it('names the universe and the file', () => {
    expect(UNIVERSE_LABEL({ kind: 'top', size: 100 })).toBe('100 largest NSE stocks')
    expect(UNIVERSE_LABEL({ kind: 'top', size: 500 })).toContain('500')
    expect(UNIVERSE_LABEL({ kind: 'list', symbols: ['A.NS', 'B.NS'] })).toBe('2 stocks from your list')
    expect(csvFileName(result([]), new Date('2026-12-23T10:00:00Z'))).toBe('screen-markup-stocks-with-steady-momentum-2026-12-23.csv')
  })
})

import { INDEX_LABELS, safeFileStem } from './screener'

describe('TradingView file names and labels', () => {
  it('only ever produces letters, digits and dashes', () => {
    const d = new Date('2026-12-29T10:00:00Z')
    expect(safeFileStem('IT and banking, over 5,000 crore', d)).toBe('it-and-banking-over-5-000-crore-2026-12-29')
    expect(safeFileStem('../../etc/passwd', d)).toBe('etc-passwd-2026-12-29')
    expect(safeFileStem('', d)).toBe('watchlist-2026-12-29')
    expect(safeFileStem('\u65e5\u672c\u8a9e "x"\r\n', d)).toBe('x-2026-12-29')
    expect(safeFileStem('x'.repeat(100), d).length).toBeLessThanOrEqual(51)
  })
  it('names the official index lists', () => {
    expect(UNIVERSE_LABEL({ kind: 'index', index: 'nifty500' })).toBe('NIFTY 500')
    expect(UNIVERSE_LABEL({ kind: 'index', index: 'midcap150' })).toBe(INDEX_LABELS.midcap150)
    expect(UNIVERSE_LABEL({ kind: 'index', index: 'unknown' })).toBe('unknown')
  })
  it('puts the TradingView name in the CSV so a list can be re-imported', () => {
    const r = result([row()])
    expect(toCsv(r).split('\r\n')[0].split(',')).toContain('tradingview')
    expect(toCsv(r).split('\r\n')[1]).toContain('NSE:RELIANCE')
  })
})
