import { describe, expect, it } from 'vitest'
import { advance, alignTimeline, clampIndex, dayReadout, fmtPct, fmtPx, presetStart, replayStart, stanceFromRow } from './lib'
import type { TimelineRow } from './types'

const row = (o: Partial<TimelineRow> = {}): TimelineRow => ({
  date: '2026-01-02', buy_lo: 100, buy_hi: 105, sell_lo: 120, sell_hi: 125, stop: 95, state: 'NEUTRAL', ...o,
})

describe('formatters', () => {
  it('handles nulls', () => {
    expect(fmtPx(null)).toBe('\u2013')
    expect(fmtPct(undefined)).toBe('\u2013')
  })
  it('signs percents', () => {
    expect(fmtPct(5.12)).toBe('+5.1%')
    expect(fmtPct(-4.4)).toBe('\u22124.4%')
    expect(fmtPct(3, { signed: false })).toBe('3.0%')
  })
  it('computes preset starts', () => {
    expect(presetStart('2Y', new Date(2026, 11, 21))).toBe('2024-12-21')
    expect(presetStart('6M', new Date(2026, 11, 21))).toBe('2026-06-21')
    expect(presetStart('Max')).toBe('')
  })
})

describe('replay logic', () => {
  it('clamps indices', () => {
    expect(clampIndex(-3, 10)).toBe(0)
    expect(clampIndex(99, 10)).toBe(10)
    expect(clampIndex(4.9, 10)).toBe(4)
    expect(clampIndex(NaN, 10, 2)).toBe(2)
  })
  it('advances with speed and stops at the end', () => {
    expect(advance(0, 1000, 1, 100)).toBeCloseTo(10)
    expect(advance(0, 1000, 5, 100)).toBeCloseTo(50)
    expect(advance(99, 1000, 5, 100)).toBe(100)
  })
  it('starts replay inside short series', () => {
    expect(replayStart(10)).toBe(9)
    expect(replayStart(300)).toBe(25)
  })
  it('aligns timeline by date, not position', () => {
    const series = [{ date: 'a' }, { date: 'b' }, { date: 'c' }]
    const tl = [row({ date: 'b', stop: 1 }), row({ date: 'c', stop: 2 })]
    const aligned = alignTimeline(series, tl)
    expect(aligned[0]).toBeNull()
    expect(aligned[1]?.stop).toBe(1)
    expect(aligned[2]?.stop).toBe(2)
  })
  it('derives stance from the day row', () => {
    expect(stanceFromRow(row(), 102)).toBe('STARTER')
    expect(stanceFromRow(row(), 121)).toBe('SELL_ZONE')
    expect(stanceFromRow(row(), 110)).toBe('WAIT')
    expect(stanceFromRow(null, 110)).toBe('WAIT')
    expect(stanceFromRow(row({ buy_lo: null, buy_hi: null, sell_lo: null }), 110)).toBe('WAIT')
  })
  it('writes a readout that mentions a stop break', () => {
    expect(dayReadout(row(), 90, []).text).toMatch(/under the stop/)
    expect(dayReadout(null, 90, []).text).toMatch(/Not enough history/)
  })
})
