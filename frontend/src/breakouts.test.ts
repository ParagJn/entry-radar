import { describe, expect, it } from 'vitest'
import { BREAKOUT, findBreakouts, outcomeOf, summarize, upTo } from './charts/breakouts'
import type { Bar } from './types'

function bar(i: number, close: number, extra: Partial<Bar> = {}): Bar {
  const d = new Date(Date.UTC(2026, 0, 1 + i)).toISOString().slice(0, 10)
  return { date: d, open: close, high: close, low: close, close, volume: 1000, delivery_pct: null, bulk_cr: null, ma20: 100, ma50: 95, vol_ratio: 2, dd20: null, ...extra }
}
/** 20 quiet days between 98 and 100, then the given closes. */
function base(after: number[], extra: (i: number) => Partial<Bar> = () => ({})): Bar[] {
  const quiet = Array.from({ length: 20 }, (_, i) => (i % 2 ? 98 : 100))
  return [...quiet, ...after].map((c, i) => bar(i, c, extra(i)))
}

describe('findBreakouts', () => {
  it('finds a close that clears a tight range', () => {
    const b = findBreakouts(base([103]))
    expect(b).toHaveLength(1)
    expect(b[0]).toMatchObject({ idx: 20, level: 100, low: 98, startIdx: 0 })
    expect(b[0].clearPct).toBeCloseTo(3, 5)
    expect(b[0].volOk).toBe(true)
    expect(b[0].trendOk).toBe(true)
  })
  it('ignores a poke that is too small, and a range that is too wide', () => {
    expect(findBreakouts(base([100.5]))).toHaveLength(0)
    const wide = Array.from({ length: 20 }, (_, i) => bar(i, i % 2 ? 80 : 100))
    expect(findBreakouts([...wide, bar(20, 105)])).toHaveLength(0)
  })
  it('counts one push once, not on every day of it', () => {
    const b = findBreakouts(base([103, 104, 105, 106, 107]))
    expect(b).toHaveLength(1)
  })
  it('reports the volume and trend checks, including when the data is missing', () => {
    const quiet = base([103], (i) => (i === 20 ? { vol_ratio: 0.9, ma20: 90, ma50: 95 } : {}))
    expect(findBreakouts(quiet)[0]).toMatchObject({ volOk: false, trendOk: false })
    const none = base([103], (i) => (i === 20 ? { vol_ratio: null, ma20: null, ma50: null } : {}))
    expect(findBreakouts(none)[0]).toMatchObject({ volOk: null, trendOk: null })
  })
  it('needs a full window of history', () => {
    expect(findBreakouts(base([103]).slice(10))).toHaveLength(0)
    expect(findBreakouts([])).toEqual([])
  })
})

describe('no look-ahead (so replay is honest)', () => {
  it('the breakouts found for the first n days are the same as the ones found on the full series up to n', () => {
    const bars = base([103, 104, 99, 98, 97, 96, 101, 98, 99, 100, 99, 98, 99, 100, 99, 98, 99, 100, 99, 98, 99, 100, 99, 98, 99, 100, 99, 99, 112])
    const full = findBreakouts(bars)
    for (let n = 20; n < bars.length; n++) {
      expect(findBreakouts(bars.slice(0, n + 1)).map((b) => b.idx)).toEqual(upTo(full, n).map((b) => b.idx))
    }
  })
})

describe('outcomeOf', () => {
  const held = base([103, 104, 105, 104, 106, 105, 107, 106, 108, 107, 109, 110])
  it('is too early to tell at first, then held once it has stayed above the range top', () => {
    const b = findBreakouts(held)[0]
    expect(outcomeOf(b, held, 22).state).toBe('new')
    expect(outcomeOf(b, held, 31).state).toBe('held')
    expect(outcomeOf(b, held, 31).sessions).toBe(11)
  })
  it('is failed the day a close drops back under the range top, and stays failed', () => {
    const bars = base([103, 104, 99, 105, 106, 107, 108, 109, 110, 111, 112, 113])
    const b = findBreakouts(bars)[0]
    const o = outcomeOf(b, bars, bars.length - 1)
    expect(o.state).toBe('failed')
    expect(o.failedOn).toBe(bars[22].date)
    expect(outcomeOf(b, bars, 21).state).toBe('new') // before the drop it was not failed yet
  })
  it('measures the move since the breakout close', () => {
    const b = findBreakouts(held)[0]
    expect(outcomeOf(b, held, 31).movePct).toBeCloseTo((110 / 103 - 1) * 100, 5)
  })
})

describe('summarize', () => {
  it('has nothing to say before the first breakout, then reports the latest and the earlier ones', () => {
    const bars = base([103, 104, 105, 104, 106, 105, 107, 106, 108, 107, 109, 110, 100, 99, 100, 99, 100, 99, 100, 99, 100, 99, 100, 99, 100, 99, 100, 99, 100, 99, 112])
    const list = findBreakouts(bars)
    expect(summarize(list, bars, 19).latest).toBeNull()
    const s = summarize(list, bars, bars.length - 1)
    expect(list.length).toBeGreaterThanOrEqual(2)
    expect(s.latest?.idx).toBe(list[list.length - 1].idx)
    expect(s.earlier.held + s.earlier.failed + s.earlier.pending).toBe(list.length - 1)
  })
  it('exposes its thresholds', () => {
    expect(BREAKOUT.window).toBe(20)
  })
})
