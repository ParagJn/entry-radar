import { describe, expect, it } from 'vitest'
import {
  activeCostPreset, bestTry, buildLabRequest, buyHoldReturn, COST_PRESETS, defaultLabForm, defaultOverrides, defaultRulesFor, fmtDrop,
  fmtProfitFactor, luckZone, normalizeLabResult, OVERRIDE_SPECS, recordTry, ruleAvailability, seriesProblem, settingsKey, sortTrades,
  specUiDefault, statCards, tradeCounts, triesMessage, validateLabForm, type LabForm, type LabTry,
} from './lab'
import { GLOSSARY } from './glossary'
import type { AnalysisResult, LabStats, LabTrade } from './types'

const stats = (o: Partial<LabStats> = {}): LabStats => ({
  n: 10, wins: 6, win_rate: 0.6, median_ret: 1.2, avg_ret: 1.5, best: 9, worst: -4, avg_win: 3.1, avg_loss: -2.2, expectancy: 1.5,
  profit_factor: 2.1, max_drawdown_pct: 8.3, time_in_market_pct: 41.2, total_return_pct: 14.6, thin: false, ...o,
})

const form = (o: Partial<LabForm> = {}): LabForm => ({ ...defaultLabForm(['E1', 'E3']), ...o })

describe('defaults', () => {
  it('match the engine and the documented ranges', () => {
    const f = defaultLabForm()
    expect(f.rules).toEqual(['E1', 'E2', 'E3'])
    expect(f).toMatchObject({ stopMode: 'rule', trail: '7', timeStop: '10', targetsMode: 'resistance', position: '33', luck: true, sensitivity: false })
    expect(f.steps).toEqual(['6', '12', '20'])
    expect(f.brokerage).toBe('0.1')
    expect(f.slippage).toBe('0.1')
  })
  it('has exactly the twelve whitelisted overrides, each default inside its range', () => {
    expect(OVERRIDE_SPECS.map((s) => s.key).sort()).toEqual(
      ['base_min_days', 'e1_dd', 'e1_near', 'e1_stop', 'e3_break', 'e3_stop', 'e3_vol', 'e3_window', 'flush_ret', 'flush_vol', 'ign_ret', 'ign_vol'],
    )
    for (const s of OVERRIDE_SPECS) {
      expect(s.def).toBeGreaterThanOrEqual(s.min)
      expect(s.def).toBeLessThanOrEqual(s.max)
    }
    const ranges = Object.fromEntries(OVERRIDE_SPECS.map((s) => [s.key, [s.min, s.max]]))
    expect(ranges.ign_ret).toEqual([0.03, 0.3])
    expect(ranges.flush_ret).toEqual([-0.3, -0.02])
    expect(ranges.e1_dd).toEqual([-40, -3])
    expect(ranges.e3_window).toEqual([3, 40])
  })
  it('shows fraction overrides as percent in the form', () => {
    expect(defaultOverrides().ign_ret).toBe('7')
    expect(defaultOverrides().flush_ret).toBe('-4')
    expect(defaultOverrides().e3_vol).toBe('1.5')
    expect(specUiDefault(OVERRIDE_SPECS.find((s) => s.key === 'e1_near')!)).toBe(1.5)
  })
})

describe('cost presets', () => {
  it('has the three documented presets', () => {
    expect(COST_PRESETS.map((p) => [p.label, p.brokerage, p.slippage])).toEqual([
      ['No costs', 0, 0], ['Typical', 0.1, 0.1], ['Thinly traded stock', 0.15, 0.5],
    ])
  })
  it('detects which preset is active', () => {
    expect(activeCostPreset({ brokerage: '0', slippage: '0' })).toBe('none')
    expect(activeCostPreset({ brokerage: '0.10', slippage: '0.1' })).toBe('typical')
    expect(activeCostPreset({ brokerage: '0.15', slippage: '0.5' })).toBe('thin')
    expect(activeCostPreset({ brokerage: '0.3', slippage: '0.1' })).toBeNull()
    expect(activeCostPreset({ brokerage: '', slippage: '0' })).toBeNull()
  })
})

describe('validation', () => {
  it('accepts the defaults and sends them in the backend shape', () => {
    const v = validateLabForm(form())
    expect(v.errors).toEqual({})
    expect(v.settings).toEqual({
      rules: ['E1', 'E3'],
      exits: { stop_mode: 'rule', fixed_stop_pct: 6, trail_pct: 7, time_stop_days: 10, targets_mode: 'resistance', target_steps_pct: [6, 12, 20] },
      costs: { brokerage_pct: 0.1, slippage_pct: 0.1 },
      position_frac: 0.33,
      include_luck_check: true,
      include_sensitivity: false,
    })
  })
  it('omits entry_overrides when nothing changed and sends only changed ones, in backend units', () => {
    expect(validateLabForm(form()).settings).not.toHaveProperty('entry_overrides')
    const f = form({ overrides: { ...defaultOverrides(), e3_vol: '2', ign_ret: '10', flush_ret: '-6' } })
    expect(validateLabForm(f).settings?.entry_overrides).toEqual({ e3_vol: 2, ign_ret: 0.1, flush_ret: -0.06 })
  })
  it('needs at least one rule', () => {
    expect(validateLabForm(form({ rules: [] })).errors.rules).toBe('Pick at least one rule to test.')
  })
  it('checks the fixed stop only when it is used', () => {
    expect(validateLabForm(form({ stopMode: 'rule', fixedStop: '999' })).errors.fixedStop).toBeUndefined()
    expect(validateLabForm(form({ stopMode: 'fixed', fixedStop: '0.4' })).errors.fixedStop).toContain('0.5%')
    expect(validateLabForm(form({ stopMode: 'fixed', fixedStop: '41' })).errors.fixedStop).toContain('40%')
    expect(validateLabForm(form({ stopMode: 'fixed', fixedStop: '6' })).settings?.exits.fixed_stop_pct).toBe(6)
  })
  it('allows trail 0 (off) or 1 to 40', () => {
    expect(validateLabForm(form({ trail: '0' })).errors.trail).toBeUndefined()
    expect(validateLabForm(form({ trail: '0.5' })).errors.trail).toContain('switch it off')
    expect(validateLabForm(form({ trail: '41' })).errors.trail).toBeDefined()
    expect(validateLabForm(form({ trail: '' })).errors.trail).toBeDefined()
    expect(validateLabForm(form({ trail: 'abc' })).errors.trail).toBeDefined()
    expect(validateLabForm(form({ trail: '0' })).settings?.exits.trail_pct).toBe(0)
  })
  it('keeps the time stop a whole number from 1 to 60', () => {
    expect(validateLabForm(form({ timeStop: '0' })).errors.timeStop).toBeDefined()
    expect(validateLabForm(form({ timeStop: '61' })).errors.timeStop).toBeDefined()
    expect(validateLabForm(form({ timeStop: '7.5' })).errors.timeStop).toBeDefined()
    expect(validateLabForm(form({ timeStop: '60' })).errors.timeStop).toBeUndefined()
  })
  it('checks fixed target steps: 1 to 3, increasing, 0.5 to 200', () => {
    const fixed = (steps: [string, string, string]) => validateLabForm(form({ targetsMode: 'fixed', steps }))
    expect(fixed(['6', '12', '20']).settings?.exits.target_steps_pct).toEqual([6, 12, 20])
    expect(fixed(['5', '', '']).settings?.exits.target_steps_pct).toEqual([5])
    expect(fixed(['', '', '']).errors.steps).toContain('at least one')
    expect(fixed(['6', '', '9']).errors.steps).toContain('in order')
    expect(fixed(['6', '6', '9']).errors.steps).toContain('bigger')
    expect(fixed(['6', '5', '9']).errors.steps).toContain('bigger')
    expect(fixed(['0.4', '5', '9']).errors.steps).toContain('0.5%')
    expect(fixed(['6', '12', '201']).errors.steps).toContain('200%')
    // not checked when the resistance levels are used
    expect(validateLabForm(form({ targetsMode: 'resistance', steps: ['x', '', ''] })).errors.steps).toBeUndefined()
  })
  it('checks costs 0 to 5 and the money share 5 to 100', () => {
    expect(validateLabForm(form({ brokerage: '-0.1' })).errors.brokerage).toBeDefined()
    expect(validateLabForm(form({ slippage: '5.1' })).errors.slippage).toBeDefined()
    expect(validateLabForm(form({ slippage: '5' })).errors.slippage).toBeUndefined()
    expect(validateLabForm(form({ position: '4' })).errors.position).toBeDefined()
    expect(validateLabForm(form({ position: '101' })).errors.position).toBeDefined()
    expect(validateLabForm(form({ position: '100' })).settings?.position_frac).toBe(1)
    expect(validateLabForm(form({ position: '5' })).settings?.position_frac).toBe(0.05)
  })
  it('checks each override against its own range', () => {
    const bad = (k: string, v: string) => validateLabForm(form({ overrides: { ...defaultOverrides(), [k]: v } })).errors[`ov_${k}`]
    expect(bad('e3_vol', '0.5')).toContain('1')
    expect(bad('e3_vol', '6.1')).toBeDefined()
    expect(bad('ign_ret', '2')).toBeDefined()
    expect(bad('ign_ret', '31')).toBeDefined()
    expect(bad('flush_ret', '-1')).toBeDefined()
    expect(bad('e1_dd', '-2')).toBeDefined()
    expect(bad('base_min_days', '2.5')).toContain('whole number')
    expect(bad('base_min_days', '11')).toBeDefined()
    expect(bad('e3_window', '')).toBeDefined()
    expect(bad('e3_window', '40')).toBeUndefined()
  })
})

describe('request builder', () => {
  const analysis = {
    series: [
      { date: '2026-01-01', open: 1, high: 2, low: 0.5, close: 1.5, volume: 100, delivery_pct: null, bulk_cr: null, ma20: 1, ma50: 1, vol_ratio: 1, dd20: 0 },
      { date: '2026-01-02', open: null, high: null, low: null, close: 1.6, volume: null, delivery_pct: 40, bulk_cr: 1.2, ma20: null, ma50: null, vol_ratio: null, dd20: null },
    ],
  } as unknown as AnalysisResult
  it('sends every field it should and drops the indicator columns', () => {
    const settings = validateLabForm(form()).settings!
    const body = buildLabRequest(analysis, settings)
    expect(Object.keys(body).sort()).toEqual(['costs', 'exits', 'include_luck_check', 'include_sensitivity', 'position_frac', 'rules', 'series'])
    expect(body.series[0]).toEqual({ date: '2026-01-01', open: 1, high: 2, low: 0.5, close: 1.5, volume: 100, delivery_pct: null, bulk_cr: null })
    expect(body.series[1]).toEqual({ date: '2026-01-02', open: null, high: null, low: null, close: 1.6, volume: null, delivery_pct: 40, bulk_cr: 1.2 })
    expect(Object.keys(body.exits).sort()).toEqual(['fixed_stop_pct', 'stop_mode', 'target_steps_pct', 'targets_mode', 'time_stop_days', 'trail_pct'])
  })
  it('checks the row-count limits', () => {
    expect(seriesProblem(29)).toContain('at least 30')
    expect(seriesProblem(30)).toBeNull()
    expect(seriesProblem(5000)).toBeNull()
    expect(seriesProblem(5001)).toContain('at most 5000')
  })
})

describe('rule availability', () => {
  const r = (meta: object, entries: object[]) => ({ meta, plan: { entries } }) as unknown as AnalysisResult
  it('disables E4 with the reason when delivery and deals are missing', () => {
    const a = ruleAvailability(r({ has_volume: true, has_delivery: false, has_deals: false }, [{ id: 'E4', name: 'Campaign start', needs: ['delivery', 'deals'] }]))
    const e4 = a.find((x) => x.id === 'E4')!
    expect(e4.ok).toBe(false)
    expect(e4.reason).toBe('Needs delivery % data and bulk-deal data, which this stock does not have.')
    expect(a.find((x) => x.id === 'E1')!.ok).toBe(true)
  })
  it('turns E2 to E4 off for a close-only stock and picks defaults from what is possible', () => {
    const x = r({ has_volume: false, has_delivery: false, has_deals: false }, [])
    expect(ruleAvailability(x).filter((a) => a.ok).map((a) => a.id)).toEqual(['E1'])
    expect(defaultRulesFor(x)).toEqual(['E1'])
    expect(defaultRulesFor(r({ has_volume: true, has_delivery: false, has_deals: false }, []))).toEqual(['E1', 'E2', 'E3'])
    expect(defaultRulesFor(null)).toEqual(['E1', 'E2', 'E3'])
  })
})

describe('tries counter', () => {
  const s = (median: number | null, n = 9) => ({ n, median_ret: median, total_return_pct: 3 })
  const base = validateLabForm(form()).settings!
  const tweak = (t: number) => ({ ...base, exits: { ...base.exits, trail_pct: t } })
  it('adds a try for new settings and refreshes a repeat', () => {
    let l: LabTry[] = []
    l = recordTry(l, base, s(1))
    l = recordTry(l, tweak(5), s(2))
    expect(l.map((t) => t.order)).toEqual([1, 2])
    l = recordTry(l, base, s(1.4))
    expect(l).toHaveLength(2)
    expect(l[0].median).toBe(1.4)
  })
  it('does not count a change to an unused field as a new setting', () => {
    const a = { ...base, exits: { ...base.exits, fixed_stop_pct: 6 } }
    const b = { ...base, exits: { ...base.exits, fixed_stop_pct: 9 } }
    expect(settingsKey(a)).toBe(settingsKey(b))
    expect(settingsKey({ ...a, exits: { ...a.exits, stop_mode: 'fixed' } })).not.toBe(settingsKey({ ...b, exits: { ...b.exits, stop_mode: 'fixed' } }))
  })
  it('ignores the luck and sensitivity switches and the order of the rules', () => {
    expect(settingsKey({ ...base, include_sensitivity: true })).toBe(settingsKey(base))
    expect(settingsKey({ ...base, rules: ['E3', 'E1'] })).toBe(settingsKey(base))
  })
  it('finds the best-looking try, ignoring ones without a median', () => {
    let l: LabTry[] = []
    l = recordTry(l, tweak(3), s(null, 0))
    l = recordTry(l, tweak(4), s(1))
    l = recordTry(l, tweak(5), s(3))
    l = recordTry(l, tweak(6), s(3))
    expect(bestTry(l)?.order).toBe(3)
    expect(bestTry([])).toBeNull()
  })
  it('words the message', () => {
    expect(triesMessage(1)).toBe('You have tried 1 setting. The more you try, the more likely the best-looking one is luck.')
    expect(triesMessage(4)).toBe('You have tried 4 different settings. The more you try, the more likely the best-looking one is luck.')
  })
})

describe('formatting', () => {
  it('formats profit factor, drop and blanks', () => {
    expect(fmtProfitFactor(2.126)).toBe('2.13')
    expect(fmtProfitFactor(null)).toBe('\u2013')
    expect(fmtDrop(8.3)).toBe('\u22128.3%')
    expect(fmtDrop(-8.3)).toBe('\u22128.3%')
    expect(fmtDrop(0)).toBe('0.0%')
    expect(fmtDrop(null)).toBe('\u2013')
  })
  it('builds the eleven stat cards with buy-and-hold in the note', () => {
    const eq = [
      { date: 'a', strategy: 100, buy_hold: 100, drawdown_pct: 0 },
      { date: 'b', strategy: 114.6, buy_hold: 106, drawdown_pct: 0 },
    ]
    const c = statCards(stats(), eq)
    expect(c.map((x) => x.label)).toEqual([
      'Trades', 'Win rate', 'Median', 'Average', 'Worst', 'Best', 'Expectancy', 'Profit factor', 'Max drop', 'Time in the market', 'Total return',
    ])
    const get = (k: string) => c.find((x) => x.key === k)!
    expect(get('win').value).toBe('60%')
    expect(get('median')).toMatchObject({ value: '+1.2%', tone: 'pos' })
    expect(get('worst')).toMatchObject({ value: '\u22124.0%', tone: 'neg' })
    expect(get('dd').value).toBe('\u22128.3%')
    expect(get('tim').value).toBe('41%')
    expect(get('tot')).toMatchObject({ value: '+14.6%', tone: 'pos' })
    expect(get('tot').note).toBe('buy and hold: +6.0%')
    expect(buyHoldReturn(eq)).toBeCloseTo(6)
  })
  it('copes with no trades', () => {
    const c = statCards(stats({ n: 0, wins: 0, win_rate: null, median_ret: null, avg_ret: null, best: null, worst: null, expectancy: null, profit_factor: null }), [])
    expect(c.find((x) => x.key === 'median')!.value).toBe('\u2013')
    expect(c.find((x) => x.key === 'pf')!.value).toBe('\u2013')
    expect(c.find((x) => x.key === 'tot')!.note).toBe('buy and hold: not available')
  })
  it('puts every stat card term in the glossary', () => {
    const terms = new Set(GLOSSARY.flatMap((g) => g.terms.map((t) => t.term)))
    for (const c of statCards(stats(), [])) expect(terms.has(c.term), c.term).toBe(true)
  })
  it('zones the luck gauge', () => {
    expect([luckZone(59.9), luckZone(60), luckZone(89.9), luckZone(90)]).toEqual(['low', 'mid', 'mid', 'high'])
  })
})

describe('trade list helpers', () => {
  const t = (entry_date: string, taken = true): LabTrade => ({
    rule: 'E1', entry_date, entry_px: 1, exit_date: entry_date, exit_px: 1, gross_ret_pct: 1, cost_pct: 0.4, ret_pct: 0.6,
    exit_reason: 'time', days_held: 3, taken, skipped_reason: taken ? null : 'x',
  })
  it('counts taken and skipped, sorts by date only', () => {
    const list = [t('2026-03-01'), t('2026-01-01', false), t('2026-02-01')]
    expect(tradeCounts(list)).toEqual({ taken: 2, skipped: 1 })
    expect(sortTrades(list, 'asc').map((x) => x.entry_date)).toEqual(['2026-01-01', '2026-02-01', '2026-03-01'])
    expect(sortTrades(list, 'desc').map((x) => x.entry_date)).toEqual(['2026-03-01', '2026-02-01', '2026-01-01'])
    expect(list[0].entry_date).toBe('2026-03-01')
  })
})

describe('normalizeLabResult', () => {
  it('survives junk', () => {
    for (const bad of [null, undefined, 5, 'x', [], {}, { summary: 3, trades: 'no', equity: [null, 1, { date: 3 }], by_rule: [], split: 'x', luck_check: { percentile: 'hi' }, sensitivity: { x_values: [] } }]) {
      const r = normalizeLabResult(bad)
      expect(r.trades).toEqual([])
      expect(r.equity).toEqual([])
      expect(r.split).toBeNull()
      expect(r.luck_check).toBeNull()
      expect(r.sensitivity).toBeNull()
      expect(r.summary.n).toBe(0)
      expect(r.summary.thin).toBe(true)
      expect(r.warnings).toEqual([])
    }
  })
  it('keeps good fields, nulls bad numbers, clamps the percentile', () => {
    const r = normalizeLabResult({
      is_default: true,
      summary: { n: 12, wins: 7, win_rate: 0.58, median_ret: NaN, profit_factor: null },
      trades: [{ rule: 'E1', entry_date: '2026-01-02', entry_px: 10, exit_date: '2026-01-05', exit_px: 11, ret_pct: 9, exit_reason: 'target', taken: true }],
      luck_check: { runs: 300, percentile: 140, message: 'm' },
      split: { verdict: 'weird', message: 'm', earlier: null, later: null },
      sensitivity: { x_values: [7], y_values: [10], cells: [{ x: 7, y: 10, n: 4, median_ret: null, win_rate: 0.5 }, { x: 'a' }], stable: true },
      warnings: ['w', 3],
    })
    expect(r.is_default).toBe(true)
    expect(r.summary).toMatchObject({ n: 12, median_ret: null, thin: false })
    expect(r.trades[0]).toMatchObject({ taken: true, skipped_reason: null })
    expect(r.luck_check?.percentile).toBe(100)
    expect(r.split?.verdict).toBe('too_few')
    expect(r.sensitivity?.cells).toHaveLength(1)
    expect(r.warnings).toEqual(['w'])
  })
})
