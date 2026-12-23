import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { describe, expect, it, vi } from 'vitest'
import { GLOSSARY } from '../glossary'
import sample from '../fixtures/sample.json'
import type { AnalysisResult, Note, WorkedExample as WE } from '../types'
import { CHART_LEGEND, staticNote } from './coachStatic'
import { CoachNote } from './CoachNote'
import ChartLegend from './ChartLegend'
import CoachToggle from './CoachToggle'
import CoachSlot from './CoachNote'
import CoachRow from './CoachRow'
import EntryCoachRow from './EntryCoachRow'
import WorkedExample from './WorkedExample'
import { CoachProvider, CoachScope } from './CoachProvider'
import {
  attribution, buildCoachBody, COACH_KEY, dateMinusDays, fmtMoney, hasDetails, loadEnabled, loadOpen, normalizeCoachResponse, normalizeNote,
  OPEN_KEY_PREFIX, saveEnabled, saveOpen, sortStory, trimAnalysis, workedExampleSteps,
} from './logic'
import { ALL_IDS, ANALYSIS_IDS, isSectionId, kindOfId, LAB_IDS, PLACEMENT } from './sections'
import { subscribe } from './coachStore'

const analysis = sample as unknown as AnalysisResult

const memory = () => {
  const m = new Map<string, string>()
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m }
}
const throwing = {
  getItem: () => { throw new Error('blocked') },
  setItem: () => { throw new Error('blocked') },
}

const example: WE = {
  currency: '\u20b9', budget: 30000, fraction_label: '1/3', per_trade: 10000, rule_id: 'E1', entry_price: 252.45, shares: 39, cost: 9845.55,
  stop_price: 239.38, loss_if_stop: 509.73, loss_pct_of_budget: 1.7, target_price: 269.5, gain_if_target: 664.95, gain_pct_of_budget: 2.2,
  reward_to_risk: 1.3, note: 'Pretend money, for learning only.',
}
const fullNote: Note = {
  id: 'chart_story', origin: 'ai', headline: 'A story', body: 'Body text.', takeaway: 'Remember this.',
  numbers: [{ label: 'From 20-day high', value: '-15.2%', meaning: 'Below the recent peak.' }],
  story: [{ date: '2026-10-14', text: 'Chapter two' }, { date: '2026-09-01', text: 'Chapter one' }],
  quiz: { question: 'Why?', answer: 'Because.' }, terms: ['Support', 'Not a glossary term'],
}
const minimalNote: Note = { id: 'x', origin: 'template', headline: '', body: '', numbers: [], story: [], takeaway: '', quiz: null, terms: [] }

describe('section ids and static fallbacks', () => {
  it('has a static note for every section id, complete and number-free of placeholders', () => {
    expect(ALL_IDS).toHaveLength(ANALYSIS_IDS.length + LAB_IDS.length)
    for (const id of ALL_IDS) {
      const n = staticNote(id)
      expect(n.id).toBe(id)
      expect(n.origin).toBe('template')
      expect(n.headline.length, id).toBeGreaterThan(5)
      expect(n.body.length, id).toBeGreaterThan(40)
      expect(n.takeaway.length, id).toBeGreaterThan(5)
      expect([n.headline, n.body, n.takeaway, n.quiz?.question, n.quiz?.answer, ...n.numbers.map((x) => x.meaning)].join(' '), id).not.toMatch(/\b(undefined|null|NaN|None)\b/)
    }
  })
  it('every static glossary term exists in the glossary (so chips can open it)', () => {
    const all = new Set(GLOSSARY.flatMap((g) => g.terms.map((t) => t.term)))
    for (const id of ALL_IDS) for (const t of staticNote(id).terms) expect(all.has(t), `${id}: ${t}`).toBe(true)
  })
  it('placement map covers every id exactly once', () => {
    expect(Object.keys(PLACEMENT).sort()).toEqual([...ALL_IDS].sort())
    expect(kindOfId('lab_real')).toBe('lab')
    expect(kindOfId('entry_E1')).toBe('analysis')
    expect(isSectionId('verdict')).toBe(true)
    expect(isSectionId('nope')).toBe(false)
  })
  it('adds the Reading the charts glossary group without touching the others', () => {
    expect(GLOSSARY.map((g) => g.title).slice(0, 5)).toEqual(['The basics', 'Protecting your money', 'Patterns the app looks for', 'What the app is telling you', 'Reading the back-test'])
    expect(GLOSSARY.filter((g) => g.title === 'Reading the charts')).toHaveLength(1)
  })
  it('has a chart legend', () => {
    expect(CHART_LEGEND.length).toBeGreaterThanOrEqual(6)
    expect(renderToString(createElement(ChartLegend))).toContain('How to read this chart')
  })
})

describe('safe storage', () => {
  it('defaults to ON and round-trips', () => {
    const s = memory()
    expect(loadEnabled(s)).toBe(true)
    saveEnabled(false, s)
    expect(s.m.get(COACH_KEY)).toBe('0')
    expect(loadEnabled(s)).toBe(false)
    saveEnabled(true, s)
    expect(loadEnabled(s)).toBe(true)
  })
  it('never throws when storage throws, and stays ON / open', () => {
    expect(loadEnabled(throwing)).toBe(true)
    expect(() => saveEnabled(false, throwing)).not.toThrow()
    expect(loadOpen('verdict', throwing)).toBe(true)
    expect(() => saveOpen('verdict', false, throwing)).not.toThrow()
    expect(loadEnabled(null)).toBe(true)
  })
  it('remembers open state per section id', () => {
    const s = memory()
    saveOpen('risk', false, s)
    expect(s.m.get(OPEN_KEY_PREFIX + 'risk')).toBe('0')
    expect(loadOpen('risk', s)).toBe(false)
    expect(loadOpen('exits', s)).toBe(true)
  })
})

describe('request body and trimming', () => {
  it('builds the analysis and lab bodies', () => {
    const a = JSON.parse(buildCoachBody({ kind: 'analysis', analysis }))
    expect(a.kind).toBe('analysis')
    expect(a.level).toBe('beginner')
    expect(a.lab).toBeUndefined()
    expect(a.analysis.series).toHaveLength(analysis.series.length)
    const lab = { summary: {} } as never
    const l = JSON.parse(buildCoachBody({ kind: 'lab', analysis, lab, tries: 4.7 }))
    expect(l.kind).toBe('lab')
    expect(l.lab).toEqual({ summary: {} })
    expect(l.lab_tries).toBe(4)
  })
  it('leaves a body under the limit untouched and drops old rows only when over it', () => {
    const under = JSON.parse(buildCoachBody({ kind: 'analysis', analysis }, 10_000_000))
    expect(under.analysis.series).toHaveLength(analysis.series.length)
    const over = JSON.parse(buildCoachBody({ kind: 'analysis', analysis }, 1000))
    expect(over.analysis.series.length).toBeLessThan(analysis.series.length)
    const last = analysis.series[analysis.series.length - 1].date
    const cutoff = dateMinusDays(last, 400)!
    expect(over.analysis.series.every((r: { date: string }) => r.date >= cutoff)).toBe(true)
    expect(over.analysis.timeline.every((r: { date: string }) => r.date >= cutoff)).toBe(true)
    expect(over.analysis.plan).toEqual(analysis.plan)
  })
  it('trimAnalysis is pure and handles an empty series', () => {
    const t = trimAnalysis({ ...analysis, series: [], timeline: [] })
    expect(t.series).toEqual([])
    const before = analysis.series.length
    trimAnalysis(analysis, 30)
    expect(analysis.series).toHaveLength(before)
    expect(dateMinusDays('2026-03-01', 1)).toBe('2026-02-28')
    expect(dateMinusDays('nope', 1)).toBeNull()
  })
})

describe('response guards', () => {
  it('normalizes a note and drops junk', () => {
    const n = normalizeNote({ ...fullNote, story: [{ date: '2026-10-14', text: 'b' }, { date: '2026-09-01', text: 'a' }, { text: '' }], numbers: [{ label: 1 }, ...fullNote.numbers] }, 'chart_story')!
    expect(n.story.map((c) => c.text)).toEqual(['a', 'b'])
    expect(n.numbers).toHaveLength(1)
    expect(normalizeNote({ headline: '', body: '' }, 'x')).toBeNull()
    expect(normalizeNote('nope', 'x')).toBeNull()
    expect(normalizeNote({ headline: 'h', body: 'b', quiz: { question: 'q' }, origin: 'weird' }, 'x')).toMatchObject({ quiz: null, origin: 'template' })
  })
  it('normalizes a whole response and rejects a non-response', () => {
    const r = normalizeCoachResponse({ kind: 'analysis', source: 'ai', model: 'm', notes: { verdict: fullNote, bad: 5 }, warnings: ['w', 3], worked_example: example })
    expect(Object.keys(r.notes)).toEqual(['verdict'])
    expect(r.warnings).toEqual(['w'])
    expect(r.worked_example?.shares).toBe(39)
    expect(normalizeCoachResponse({ notes: {} }).source).toBe('template')
    expect(() => normalizeCoachResponse(null)).toThrow()
    expect(() => normalizeCoachResponse({ notes: [] })).toThrow()
  })
  it('sorts story chapters by date and keeps undated ones in place', () => {
    expect(sortStory([{ date: '2026-02-01', text: 'b' }, { date: '2026-01-01', text: 'a' }]).map((c) => c.text)).toEqual(['a', 'b'])
    expect(sortStory([{ date: '', text: 'x' }, { date: '2026-01-01', text: 'y' }]).map((c) => c.text)).toEqual(['x', 'y'])
  })
  it('attribution only for AI notes', () => {
    expect(attribution({ origin: 'template' }, 'm')).toBeNull()
    expect(attribution({ origin: 'ai' }, 'claude-x')).toContain('claude-x')
    expect(attribution({ origin: 'ai' }, null)).toContain('Written by AI')
    expect(hasDetails(minimalNote)).toBe(false)
    expect(hasDetails(fullNote)).toBe(true)
  })
})

describe('money and worked example', () => {
  it('uses Indian grouping for rupees only', () => {
    expect(fmtMoney(30000, '\u20b9')).toBe('\u20b930,000')
    expect(fmtMoney(1234567, '\u20b9')).toBe('\u20b912,34,567')
    expect(fmtMoney(1234567, '$')).toBe('$1,234,567')
    expect(fmtMoney(252.45, '\u20b9')).toBe('\u20b9252.45')
    expect(fmtMoney(null)).toBe('')
    expect(fmtMoney(-5.5, '$')).toBe('\u2212$5.50')
  })
  it('writes the steps from the fixture', () => {
    const steps = workedExampleSteps(example)
    expect(steps.map((s) => s.key)).toEqual(['budget', 'slice', 'shares', 'stop', 'target', 'ratio'])
    expect(steps[0].figure).toBe('\u20b930,000')
    expect(steps[1].figure).toBe('\u20b910,000')
    expect(steps[2].text).toBe('At \u20b9252.45 a share, that buys 39 shares, costing \u20b99,845.55.')
    expect(steps[3].figure).toBe('\u2212\u20b9509.73')
    expect(steps[3].text).toContain('\u20b9239.38')
    expect(steps[3].text).toContain('1.7% of the pretend money')
    expect(steps[4].figure).toBe('+\u20b9664.95')
    expect(steps[5].figure).toBe('1.3 to 1')
  })
  it('handles zero shares and missing fields', () => {
    const none = workedExampleSteps({ ...example, shares: 0, entry_price: 5000 })
    expect(none.map((s) => s.key)).toEqual(['budget', 'slice', 'shares'])
    expect(none[2].text).toContain('more than a third')
    const noTarget = workedExampleSteps({ ...example, target_price: null, gain_if_target: null, gain_pct_of_budget: null, reward_to_risk: null })
    expect(noTarget.map((s) => s.key)).toEqual(['budget', 'slice', 'shares', 'stop'])
    expect(workedExampleSteps({ ...example, budget: null, per_trade: null, entry_price: null, shares: null, stop_price: null, target_price: null, reward_to_risk: null })).toEqual([])
  })
})

describe('coach store', () => {
  it('shares one request per key and aborts when the last listener leaves', async () => {
    vi.useFakeTimers()
    const key = {}
    const load = vi.fn(() => new Promise<never>(() => {}))
    const seen: string[] = []
    const off1 = subscribe(key, load, (s) => seen.push(s.state))
    const off2 = subscribe(key, load, () => {})
    await vi.advanceTimersByTimeAsync(500)
    expect(load).toHaveBeenCalledTimes(1)
    const signal = (load.mock.calls[0] as unknown as [AbortSignal])[0]
    off1()
    expect(signal.aborted).toBe(false)
    off2()
    expect(signal.aborted).toBe(true)
    vi.useRealTimers()
  })
  it('reports failed on rejection and ready on success, then serves the cache', async () => {
    vi.useFakeTimers()
    const bad = {}
    const states: string[] = []
    subscribe(bad, () => Promise.reject(new Error('x')), (s) => states.push(s.state))
    await vi.advanceTimersByTimeAsync(500)
    expect(states).toEqual(['loading', 'failed'])
    const good = {}
    const resp = normalizeCoachResponse({ notes: { verdict: fullNote } })
    const load = vi.fn(() => Promise.resolve(resp))
    const off = subscribe(good, load, () => {})
    await vi.advanceTimersByTimeAsync(500)
    off()
    const again: string[] = []
    subscribe(good, load, (s) => again.push(s.state))
    expect(again).toEqual(['ready'])
    expect(load).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })
})

describe('SSR render of every new component (full and minimal)', () => {
  it('CoachNote', () => {
    for (const note of [fullNote, minimalNote, { ...fullNote, origin: 'template' as const, story: [], quiz: null, numbers: [] }]) {
      const html = renderToString(createElement(CoachNote, { id: 'chart_story', note, model: 'claude-x' }))
      expect(html).toContain('coach')
    }
    const html = renderToString(createElement(CoachNote, { id: 'chart_story', note: fullNote, model: 'claude-x' }))
    expect(html).toContain('What these numbers mean')
    expect(html).toContain('Check yourself')
    expect(html).toContain('Written by AI')
    expect(html.indexOf('Chapter one')).toBeLessThan(html.indexOf('Chapter two'))
    expect(renderToString(createElement(CoachNote, { id: 'x', note: staticNote('verdict'), bare: true }))).not.toContain('Written by AI')
  })
  it('WorkedExample', () => {
    expect(renderToString(createElement(WorkedExample, { example }))).toContain('Pretend money, for learning only')
    expect(renderToString(createElement(WorkedExample, { example: null }))).toBe('')
    expect(renderToString(createElement(WorkedExample, { example: { ...example, budget: null, per_trade: null, entry_price: null, shares: null, stop_price: null, target_price: null, reward_to_risk: null } }))).toBe('')
  })
  it('provider pieces render safely with and without a provider', () => {
    expect(renderToString(createElement(CoachToggle))).toContain('Coach: explain things to me')
    expect(renderToString(createElement(CoachSlot, { id: 'verdict' }))).toBe('')
    expect(renderToString(createElement(CoachRow, null, 'x'))).toBe('')
    expect(renderToString(createElement('table', null, createElement('tbody', null, createElement(EntryCoachRow, { ruleId: 'E1', colSpan: 11 }))))).not.toContain('coach-more')
    const on = renderToString(createElement(CoachProvider, { initialEnabled: true }, createElement(CoachToggle), createElement(CoachScope, { kind: 'analysis', analysis }, createElement(CoachSlot, { id: 'verdict' }))))
    expect(on).toContain('aria-checked="true"')
    expect(on).toContain('coach-loading')
    const off = renderToString(createElement(CoachProvider, { initialEnabled: false }, createElement(CoachToggle), createElement(CoachScope, { kind: 'analysis', analysis }, createElement(CoachSlot, { id: 'verdict' }))))
    expect(off).toContain('aria-checked="false"')
    expect(off).not.toContain('coach-loading')
    const none = renderToString(createElement(CoachProvider, { initialEnabled: true }, createElement(CoachScope, { kind: 'lab', analysis: null, lab: null }, createElement(CoachSlot, { id: 'lab_real' }))))
    expect(none).not.toContain('coach')
  })
})
