import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it } from 'vitest'
import Tabs from './components/Tabs'
import { EntriesTable } from './components/Tables'
import Verdict from './components/Verdict'
import HistoryTab from './components/HistoryTab'
import WatchlistTab from './components/WatchlistTab'
import JournalTab from './components/JournalTab'
import sample from './fixtures/sample.json'
import csv from './fixtures/sample-csv.json'

describe('smoke', () => {
  it('renders', () => {
    const r = sample as never
    const html = renderToString(createElement(Tabs, { active: 'history', onChange: () => {} }))
    expect(html).toContain('role="tablist"')
    expect(renderToString(createElement(EntriesTable, { result: r }))).toContain('Practice this')
    expect(renderToString(createElement(Verdict, { result: { ...(r as object), analysis_id: 'x' } as never }))).toContain('Saved to history')
    expect(renderToString(createElement(Verdict, { result: { ...(r as object), analysis_id: null } as never }))).toContain('Not saved')
    expect(renderToString(createElement(Verdict, { result: csv as never }))).toContain('disabled')
    for (const c of [HistoryTab, WatchlistTab, JournalTab]) expect(renderToString(createElement(c as never, { onOpen: () => {}, onAnalyze: () => {} }))).toContain('<')
  })
})
