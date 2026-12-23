import { describe, expect, it } from 'vitest'
import {
  buildPracticePrefill, daysBetween, defaultCloseForm, editFormFrom, emptyTradeForm, exitReasonLabel, fmtDaysHeld, fmtSavedAt, heldDays,
  inputPx, isThinSample, parsePositive, parseUtc, returnPct, validateCloseForm, validateEditForm, validateTradeForm, winShare,
} from './journal'
import { detailToMessage } from './api'
import { GLOSSARY } from './glossary'
import type { AnalysisResult, Entry } from './types'

const TODAY = '2026-12-21'

describe('dates and durations', () => {
  it('counts calendar days', () => {
    expect(daysBetween('2026-12-01', '2026-12-21')).toBe(20)
    expect(daysBetween('2026-12-21', '2026-12-21')).toBe(0)
    expect(daysBetween('2026-12-22', '2026-12-21')).toBe(-1)
    expect(daysBetween(null, '2026-12-21')).toBeNull()
    expect(daysBetween('nope', '2026-12-21')).toBeNull()
  })
  it('formats days held', () => {
    expect(fmtDaysHeld(0)).toBe('Today')
    expect(fmtDaysHeld(1)).toBe('1 day')
    expect(fmtDaysHeld(12)).toBe('12 days')
    expect(fmtDaysHeld(null)).toBe('\u2013')
  })
  it('prefers the API days held and falls back to a computed value', () => {
    expect(heldDays({ held_days: 5, entry_date: '2026-12-01', exit_date: null }, TODAY)).toBe(5)
    expect(heldDays({ held_days: null, entry_date: '2026-12-01', exit_date: null }, TODAY)).toBe(20)
    expect(heldDays({ held_days: null, entry_date: '2026-12-01', exit_date: '2026-12-04' }, TODAY)).toBe(3)
  })
  it('treats zone-less timestamps as UTC', () => {
    expect(parseUtc('2026-12-21T10:00:00').toISOString()).toBe('2026-12-21T10:00:00.000Z')
    expect(parseUtc('2026-12-21T10:00:00Z').toISOString()).toBe('2026-12-21T10:00:00.000Z')
    expect(parseUtc('2026-12-21T15:30:00+05:30').toISOString()).toBe('2026-12-21T10:00:00.000Z')
    expect(parseUtc('2026-12-21 10:00:00').toISOString()).toBe('2026-12-21T10:00:00.000Z')
  })
  it('formats saved times relative to now', () => {
    const now = new Date(2026, 11, 21, 12, 0)
    expect(fmtSavedAt(new Date(2026, 11, 21, 8, 5).toISOString(), now)).toBe('Today, 8:05 AM')
    expect(fmtSavedAt(new Date(2026, 11, 20, 21, 30).toISOString(), now)).toBe('Yesterday, 9:30 PM')
    expect(fmtSavedAt(new Date(2026, 11, 10, 0, 0).toISOString(), now)).toBe('Dec 10, 12:00 AM')
    expect(fmtSavedAt(new Date(2025, 5, 1, 13, 0).toISOString(), now)).toBe('Jun 1, 2025, 1:00 PM')
    expect(fmtSavedAt(null)).toBe('\u2013')
  })
})

describe('numbers', () => {
  it('computes returns', () => {
    expect(returnPct(100, 108)).toBeCloseTo(8)
    expect(returnPct(100, 94)).toBeCloseTo(-6)
    expect(returnPct(100, null)).toBeNull()
    expect(returnPct(0, 5)).toBeNull()
  })
  it('parses typed prices', () => {
    expect(parsePositive('1,234.50')).toBe(1234.5)
    expect(parsePositive(' 98 ')).toBe(98)
    expect(parsePositive('')).toBeNull()
    expect(parsePositive('abc')).toBeNull()
    expect(parsePositive('0')).toBeNull()
    expect(parsePositive('-3')).toBeNull()
  })
  it('formats input prices without separators', () => {
    expect(inputPx(1234.5678)).toBe('1234.57')
    expect(inputPx(100)).toBe('100')
    expect(inputPx(null)).toBe('')
  })
  it('knows a thin sample and the win share', () => {
    expect(isThinSample(7)).toBe(true)
    expect(isThinSample(8)).toBe(false)
    expect(winShare({ wins: 3, closed_n: 4 })).toBe(0.75)
    expect(winShare({ wins: 0, closed_n: 0 })).toBeNull()
  })
  it('labels exit reasons, including manual', () => {
    expect(exitReasonLabel('target')).toBe('Target')
    expect(exitReasonLabel('manual')).toBe('Closed by hand')
    expect(exitReasonLabel(null)).toBe('\u2013')
  })
})

describe('new trade validation', () => {
  const ok = { ...emptyTradeForm(TODAY), symbol: 'KROSS.NS', entry_price: '100', stop_price: '94', target_price: '110', quantity: '10' }
  it('builds a body from valid input', () => {
    const r = validateTradeForm(ok, TODAY, { rule_id: 'E1' })
    expect(r.errors).toEqual({})
    expect(r.body).toMatchObject({ symbol: 'KROSS.NS', entry_price: 100, stop_price: 94, target_price: 110, quantity: 10, rule_id: 'E1', notes: null })
  })
  it('allows blank optional fields', () => {
    const r = validateTradeForm({ ...ok, stop_price: '', target_price: '', quantity: '' }, TODAY)
    expect(r.body).toMatchObject({ stop_price: null, target_price: null, quantity: null })
  })
  it('explains each mistake in plain words', () => {
    const r = validateTradeForm({ ...ok, symbol: ' ', entry_price: 'x', entry_date: '2027-01-01' }, TODAY)
    expect(r.body).toBeNull()
    expect(r.errors.symbol).toMatch(/ticker/)
    expect(r.errors.entry_price).toMatch(/number above 0/)
    expect(r.errors.entry_date).toMatch(/future/)
  })
  it('requires stop below and target above entry', () => {
    const r = validateTradeForm({ ...ok, stop_price: '100', target_price: '99' }, TODAY)
    expect(r.errors.stop_price).toMatch(/below the entry/)
    expect(r.errors.target_price).toMatch(/above the entry/)
    expect(r.body).toBeNull()
  })
  it('flags a missing entry price', () => {
    expect(validateTradeForm({ ...ok, entry_price: '' }, TODAY).errors.entry_price).toMatch(/Enter the price/)
  })
})

describe('close and edit validation', () => {
  const t = { entry_date: '2026-12-01', entry_price: 100, last_close: 103.456, stop_price: 94, target_price: null, notes: null }
  it('prefills the exit price from the last close', () => {
    expect(defaultCloseForm(t, TODAY)).toMatchObject({ exit_date: TODAY, exit_price: '103.46', exit_reason: '' })
  })
  it('needs a reason, and a date that is not before entry', () => {
    const f = { ...defaultCloseForm(t, TODAY), exit_date: '2026-11-30' }
    const r = validateCloseForm(f, t, TODAY)
    expect(r.body).toBeNull()
    expect(r.errors.exit_date).toMatch(/before the entry/)
    expect(r.errors.exit_reason).toMatch(/Choose why/)
  })
  it('builds a close body', () => {
    const r = validateCloseForm({ exit_date: '2026-12-10', exit_price: '108', exit_reason: 'manual', notes: ' sold early ' }, t, TODAY)
    expect(r.body).toEqual({ exit_date: '2026-12-10', exit_price: 108, exit_reason: 'manual', notes: 'sold early' })
  })
  it('only sends the stop and target that were filled in', () => {
    const r = validateEditForm({ stop_price: '96', target_price: '', notes: '' }, t)
    expect(r.body).toEqual({ stop_price: 96, notes: '' })
    expect(validateEditForm({ stop_price: '100', target_price: '90', notes: '' }, t).body).toBeNull()
    expect(editFormFrom(t)).toEqual({ stop_price: '94', target_price: '', notes: '' })
  })
})

describe('practice prefill from an entry row', () => {
  const entry = { id: 'E2', name: 'Support bounce', rule: 'Buy near support', trigger_price: 98, stop: 94, size: '1/3', status: 'live', needs: [], backtest: null } as Entry
  const result = {
    meta: { symbol: 'KROSS.NS' },
    current: { date: '2026-12-19', close: 100, stance: 'STARTER', state: 'QUIET_BASE' },
    plan: { entries: [entry], exits: [{ id: 'X1', name: 'a', rule: 'r', targets: [97, 110, 120] }, { id: 'X2', name: 'b', rule: 'r', targets: [] }] },
    levels: { support: [{ price: 95, touches: 3, label: 's' }], resistance: [{ price: 110, touches: 2, label: 'r' }], ceiling: { price: 125, label: 'c' } },
    analysis_id: 'abc',
  } as unknown as AnalysisResult

  it('uses the last date, last close, row stop and first target above the close', () => {
    const p = buildPracticePrefill(entry, result)
    expect(p.values).toMatchObject({ symbol: 'KROSS.NS', entry_date: '2026-12-19', entry_price: '100', stop_price: '94', target_price: '110' })
    expect(p.extra).toMatchObject({ rule_id: 'E2', analysis_id: 'abc' })
    expect(p.extra.setup).toMatchObject({ rule_text: 'Buy near support', stance: 'STARTER', levels: { support: [95], resistance: [110], ceiling: 125 } })
  })
  it('leaves a field blank rather than prefilling a value the API would reject', () => {
    const p = buildPracticePrefill({ ...entry, stop: 105 }, { ...result, plan: { ...result.plan, exits: [] } } as AnalysisResult)
    expect(p.values.stop_price).toBe('')
    expect(p.values.target_price).toBe('')
    const q = buildPracticePrefill({ ...entry, stop: null }, { ...result, analysis_id: undefined } as AnalysisResult)
    expect(q.values.stop_price).toBe('')
    expect(q.extra.analysis_id).toBeNull()
  })
})

describe('api error text and glossary', () => {
  it('reads FastAPI detail shapes', () => {
    expect(detailToMessage('Stop must be below entry')).toBe('Stop must be below entry')
    expect(detailToMessage([{ msg: 'a' }, { msg: 'b' }])).toBe('a; b')
  })
  it('adds exactly one Practice journal group and keeps the others', () => {
    expect(GLOSSARY.filter((g) => g.title === 'Practice journal')).toHaveLength(1)
    expect(GLOSSARY.map((g) => g.title).slice(0, 5)).toEqual(['The basics', 'Protecting your money', 'Patterns the app looks for', 'What the app is telling you', 'Reading the back-test'])
    const terms = GLOSSARY.find((g) => g.title === 'Practice journal')!.terms.map((t) => t.term.toLowerCase())
    for (const k of ['paper trade', 'entry', 'exit', 'return', 'open trade', 'closed trade']) expect(terms).toContain(k)
  })
})
