// Pure helpers for the Backtest Lab tab: defaults, presets, validation, request builder, response guard,
// the "how many settings have you tried" counter and number formatting. No React, no network.
// Ranges and field names follow BACKTEST.md (the backend contract).
import { DASH, fmtPct, fmtShare } from './lib'
import type {
  AnalysisResult, LabCosts, LabEquityRow, LabExits, LabLuck, LabRequest, LabResult, LabSensitivity, LabSensitivityCell,
  LabSettings, LabSplit, LabSplitVerdict, LabStats, LabStopMode, LabTargetsMode, LabTrade, LabUnavailable,
} from './types'

// ---------- ranges (mirror the backend; see BACKTEST.md "Endpoint") ----------
export const LAB_MIN_ROWS = 30
export const LAB_MAX_ROWS = 5000
export const RANGE = {
  fixedStop: { min: 0.5, max: 40 },
  trail: { min: 1, max: 40 }, // 0 means off
  timeStop: { min: 1, max: 60 },
  step: { min: 0.5, max: 200 },
  cost: { min: 0, max: 5 },
  position: { min: 5, max: 100 }, // percent in the UI, 0.05..1 on the wire
} as const

export const RULE_IDS = ['E1', 'E2', 'E3', 'E4'] as const
export const RULE_NAMES: Record<string, string> = {
  E1: 'Support starter',
  E2: 'Flush add',
  E3: 'Quiet base, then spark',
  E4: 'Campaign start',
}
export const RULE_HINTS: Record<string, string> = {
  E1: 'Buys near a price floor after a big drop.',
  E2: 'Buys after a sudden heavy sell-off.',
  E3: 'Buys when a quiet stock suddenly wakes up.',
  E4: 'Needs delivery and bulk-deal data.',
}

export interface OverrideSpec {
  key: string
  label: string
  hint: string
  /** Backend units. */
  min: number
  max: number
  def: number
  /** Step in the units shown in the form. */
  step: number
  /** True when the backend wants a fraction (0.07) but the form shows percent (7). */
  pct: boolean
  int?: boolean
  unit: string
}

const r6 = (n: number) => Math.round(n * 1e6) / 1e6

/** The whitelisted entry overrides, with the engine defaults (backend/app/analysis/params.py). */
export const OVERRIDE_SPECS: OverrideSpec[] = [
  { key: 'ign_ret', label: 'Big jump counts as', hint: 'A one-day rise of at least this much marks an ignition day.', min: 0.03, max: 0.3, def: 0.07, step: 0.5, pct: true, unit: '% rise' },
  { key: 'ign_vol', label: 'Jump needs volume of', hint: 'How many times busier than normal the jump day must be.', min: 1.5, max: 20, def: 4, step: 0.5, pct: false, unit: 'x normal' },
  { key: 'flush_ret', label: 'Sell-off counts as', hint: 'A one-day fall of at least this much marks a flush.', min: -0.3, max: -0.02, def: -0.04, step: 0.5, pct: true, unit: '% fall' },
  { key: 'flush_vol', label: 'Sell-off needs volume of', hint: 'How many times busier than normal the sell-off day must be.', min: 1, max: 10, def: 2, step: 0.5, pct: false, unit: 'x normal' },
  { key: 'e1_near', label: 'E1: how close to the floor', hint: 'The price must be within this distance of a support level.', min: 0.002, max: 0.05, def: 0.015, step: 0.1, pct: true, unit: '%' },
  { key: 'e1_dd', label: 'E1: how far below the recent high', hint: 'The stock must already be this far under its 20-day high. A more negative number asks for a deeper drop.', min: -40, max: -3, def: -12, step: 1, pct: false, unit: '%' },
  { key: 'e1_stop', label: 'E1: stop below support', hint: 'Where E1 puts its own stop, under the support level.', min: 0.005, max: 0.2, def: 0.03, step: 0.5, pct: true, unit: '%' },
  { key: 'e3_break', label: 'E3: breakout size', hint: 'The close must beat the quiet base high by this much.', min: 0.005, max: 0.15, def: 0.03, step: 0.5, pct: true, unit: '%' },
  { key: 'e3_vol', label: 'E3: breakout volume', hint: 'How many times busier than normal the breakout day must be.', min: 1, max: 6, def: 1.5, step: 0.1, pct: false, unit: 'x normal' },
  { key: 'e3_stop', label: 'E3: stop below the base', hint: 'Where E3 puts its own stop, under the quiet base low.', min: 0.002, max: 0.1, def: 0.01, step: 0.1, pct: true, unit: '%' },
  { key: 'base_min_days', label: 'Quiet days needed', hint: 'How many calm days in a row make a quiet base.', min: 2, max: 10, def: 3, step: 1, pct: false, int: true, unit: 'days' },
  { key: 'e3_window', label: 'How long a base stays usable', hint: 'Days after a quiet base ends in which E3 may still fire.', min: 3, max: 40, def: 15, step: 1, pct: false, int: true, unit: 'days' },
]

export const specUiMin = (s: OverrideSpec) => (s.pct ? r6(s.min * 100) : s.min)
export const specUiMax = (s: OverrideSpec) => (s.pct ? r6(s.max * 100) : s.max)
export const specUiDefault = (s: OverrideSpec) => (s.pct ? r6(s.def * 100) : s.def)

// ---------- cost presets ----------
export interface CostPreset { id: string; label: string; hint: string; brokerage: number; slippage: number }
export const COST_PRESETS: CostPreset[] = [
  { id: 'none', label: 'No costs', hint: 'Zero costs. Matches the Entry rules table when the exits are the defaults.', brokerage: 0, slippage: 0 },
  { id: 'typical', label: 'Typical', hint: 'A usual cost for a busy stock.', brokerage: 0.1, slippage: 0.1 },
  { id: 'thin', label: 'Thinly traded stock', hint: 'Small stocks cost much more to buy and sell.', brokerage: 0.15, slippage: 0.5 },
]

// ---------- form state (strings, so typing never fights the input) ----------
export interface LabForm {
  rules: string[]
  stopMode: LabStopMode
  fixedStop: string
  trail: string
  timeStop: string
  targetsMode: LabTargetsMode
  steps: [string, string, string]
  brokerage: string
  slippage: string
  position: string
  overrides: Record<string, string>
  luck: boolean
  sensitivity: boolean
}

export function defaultOverrides(): Record<string, string> {
  const o: Record<string, string> = {}
  for (const s of OVERRIDE_SPECS) o[s.key] = String(specUiDefault(s))
  return o
}

export function defaultLabForm(rules: string[] = ['E1', 'E2', 'E3']): LabForm {
  return {
    rules,
    stopMode: 'rule',
    fixedStop: '6',
    trail: '7',
    timeStop: '10',
    targetsMode: 'resistance',
    steps: ['6', '12', '20'],
    brokerage: '0.1',
    slippage: '0.1',
    position: '33',
    overrides: defaultOverrides(),
    luck: true,
    sensitivity: false,
  }
}

export function activeCostPreset(f: Pick<LabForm, 'brokerage' | 'slippage'>): string | null {
  const b = Number(f.brokerage)
  const s = Number(f.slippage)
  if (f.brokerage.trim() === '' || f.slippage.trim() === '') return null
  return COST_PRESETS.find((p) => Math.abs(p.brokerage - b) < 1e-9 && Math.abs(p.slippage - s) < 1e-9)?.id ?? null
}

// ---------- which rules can run on the loaded stock ----------
export interface RuleAvailability { id: string; name: string; hint: string; ok: boolean; reason: string | null }

const NEED_TEXT: Record<string, string> = {
  delivery: 'delivery % data',
  deals: 'bulk-deal data',
  volume: 'volume data',
}

export function ruleAvailability(r: Pick<AnalysisResult, 'meta' | 'plan'> | null): RuleAvailability[] {
  return RULE_IDS.map((id) => {
    const entry = r?.plan?.entries?.find((e) => e.id === id)
    const needs: string[] = []
    if (entry) for (const n of entry.needs ?? []) needs.push(n)
    if (r && id !== 'E1' && r.meta && r.meta.has_volume === false && !needs.includes('volume')) needs.push('volume')
    if (id === 'E4') {
      if (!r?.meta?.has_delivery && !needs.includes('delivery')) needs.push('delivery')
      if (!r?.meta?.has_deals && !needs.includes('deals')) needs.push('deals')
    }
    const ok = needs.length === 0
    return {
      id,
      name: entry?.name || RULE_NAMES[id],
      hint: RULE_HINTS[id],
      ok,
      reason: ok ? null : `Needs ${needs.map((n) => NEED_TEXT[n] ?? n).join(' and ')}, which this stock does not have.`,
    }
  })
}

export function defaultRulesFor(r: Pick<AnalysisResult, 'meta' | 'plan'> | null): string[] {
  const ok = ruleAvailability(r).filter((a) => a.ok).map((a) => a.id)
  return ok.length ? ok : ['E1']
}

// ---------- validation ----------
export type LabErrors = Partial<Record<string, string>>

function num(s: string): number {
  return s.trim() === '' ? NaN : Number(s)
}
const inRange = (v: number, lo: number, hi: number) => Number.isFinite(v) && v >= lo && v <= hi
const isInt = (v: number) => Number.isInteger(v)

export interface LabValidation {
  errors: LabErrors
  /** Present only when there are no errors. */
  settings: LabSettings | null
}

/** Checks the form against the backend ranges and returns plain-English errors keyed by field. */
export function validateLabForm(f: LabForm): LabValidation {
  const e: LabErrors = {}

  if (f.rules.length === 0) e.rules = 'Pick at least one rule to test.'

  let fixedStop = 6
  if (f.stopMode === 'fixed') {
    fixedStop = num(f.fixedStop)
    if (!inRange(fixedStop, RANGE.fixedStop.min, RANGE.fixedStop.max)) e.fixedStop = `Use a stop between ${RANGE.fixedStop.min}% and ${RANGE.fixedStop.max}%.`
  }

  const trail = num(f.trail)
  if (!(trail === 0 || inRange(trail, RANGE.trail.min, RANGE.trail.max))) e.trail = `Use 0 to switch it off, or a number from ${RANGE.trail.min}% to ${RANGE.trail.max}%.`

  const timeStop = num(f.timeStop)
  if (!inRange(timeStop, RANGE.timeStop.min, RANGE.timeStop.max) || !isInt(timeStop)) e.timeStop = `Use a whole number of days from ${RANGE.timeStop.min} to ${RANGE.timeStop.max}.`

  let steps: number[] = [6, 12, 20]
  if (f.targetsMode === 'fixed') {
    const raw = f.steps.map((s) => s.trim())
    const filled = raw.filter((s) => s !== '')
    steps = filled.map(Number)
    const gap = raw.findIndex((s, i) => s === '' && raw.slice(i + 1).some((x) => x !== ''))
    if (filled.length === 0) e.steps = 'Enter at least one target step.'
    else if (gap >= 0) e.steps = 'Fill the steps in order, with no empty box between them.'
    else if (steps.some((s) => !inRange(s, RANGE.step.min, RANGE.step.max))) e.steps = `Each step must be between ${RANGE.step.min}% and ${RANGE.step.max}%.`
    else if (steps.some((s, i) => i > 0 && s <= steps[i - 1])) e.steps = 'Each step must be bigger than the one before it.'
  }

  const brokerage = num(f.brokerage)
  if (!inRange(brokerage, RANGE.cost.min, RANGE.cost.max)) e.brokerage = `Use a number from ${RANGE.cost.min}% to ${RANGE.cost.max}%.`
  const slippage = num(f.slippage)
  if (!inRange(slippage, RANGE.cost.min, RANGE.cost.max)) e.slippage = `Use a number from ${RANGE.cost.min}% to ${RANGE.cost.max}%.`

  const position = num(f.position)
  if (!inRange(position, RANGE.position.min, RANGE.position.max)) e.position = `Use a share between ${RANGE.position.min}% and ${RANGE.position.max}% of your money.`

  const overrides: Record<string, number> = {}
  for (const s of OVERRIDE_SPECS) {
    const raw = f.overrides[s.key] ?? ''
    const v = num(raw)
    const lo = specUiMin(s)
    const hi = specUiMax(s)
    if (!inRange(v, lo, hi) || (s.int && !isInt(v))) {
      e[`ov_${s.key}`] = `${s.int ? 'Use a whole number' : 'Use a number'} from ${lo} to ${hi}.`
      continue
    }
    const wire = s.pct ? r6(v / 100) : v
    if (Math.abs(wire - s.def) > 1e-9) overrides[s.key] = wire
  }

  if (Object.keys(e).length) return { errors: e, settings: null }

  const exits: LabExits = {
    stop_mode: f.stopMode,
    fixed_stop_pct: f.stopMode === 'fixed' ? fixedStop : (Number.isFinite(num(f.fixedStop)) ? num(f.fixedStop) : 6),
    trail_pct: trail,
    time_stop_days: timeStop,
    targets_mode: f.targetsMode,
    target_steps_pct: steps,
  }
  const costs: LabCosts = { brokerage_pct: brokerage, slippage_pct: slippage }
  const settings: LabSettings = {
    rules: RULE_IDS.filter((id) => f.rules.includes(id)),
    exits,
    costs,
    position_frac: r6(position / 100),
    include_luck_check: f.luck,
    include_sensitivity: f.sensitivity,
  }
  if (Object.keys(overrides).length) settings.entry_overrides = overrides
  return { errors: e, settings }
}

/** True when the form is a one-click "reset" away from defaults for the given rules. */
export function sameForm(a: LabForm, b: LabForm): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

// ---------- request ----------
export function seriesRows(r: Pick<AnalysisResult, 'series'>): LabRequest['series'] {
  return (r.series ?? []).map((b) => ({
    date: b.date,
    open: b.open ?? null,
    high: b.high ?? null,
    low: b.low ?? null,
    close: b.close,
    volume: b.volume ?? null,
    delivery_pct: b.delivery_pct ?? null,
    bulk_cr: b.bulk_cr ?? null,
  }))
}

/** Row-count problems the backend would reject anyway. Null when fine. */
export function seriesProblem(n: number): string | null {
  if (n < LAB_MIN_ROWS) return `The lab needs at least ${LAB_MIN_ROWS} days of prices. This stock has ${n}. Load a longer date range on the Analyze tab.`
  if (n > LAB_MAX_ROWS) return `The lab accepts at most ${LAB_MAX_ROWS} days of prices. Load a shorter date range on the Analyze tab.`
  return null
}

export function buildLabRequest(r: Pick<AnalysisResult, 'series'>, settings: LabSettings): LabRequest {
  return { series: seriesRows(r), ...settings }
}

// ---------- tries counter (kept in memory only) ----------
export interface LabTry {
  key: string
  /** 1-based order in which this setting was first tried. */
  order: number
  median: number | null
  total: number | null
  n: number
}

/** A stable fingerprint of the settings that change results. Unused fields (a fixed stop while the stop is the rule's own) are left out. */
export function settingsKey(s: Partial<LabSettings>): string {
  const ex = s.exits
  const ov = s.entry_overrides ?? {}
  return JSON.stringify({
    rules: [...(s.rules ?? [])].sort(),
    stop: ex?.stop_mode ?? null,
    fixed_stop: ex?.stop_mode === 'fixed' ? ex.fixed_stop_pct : null,
    trail: ex?.trail_pct ?? null,
    time: ex?.time_stop_days ?? null,
    targets: ex?.targets_mode ?? null,
    steps: ex?.targets_mode === 'fixed' ? ex.target_steps_pct : null,
    brokerage: s.costs?.brokerage_pct ?? null,
    slippage: s.costs?.slippage_pct ?? null,
    position: s.position_frac ?? null,
    overrides: Object.keys(ov).sort().map((k) => [k, ov[k]]),
  })
}

/** Adds a try, or refreshes the numbers if the same settings were already tried. */
export function recordTry(list: LabTry[], settings: Partial<LabSettings>, summary: Pick<LabStats, 'n' | 'median_ret' | 'total_return_pct'>): LabTry[] {
  const key = settingsKey(settings)
  const median = summary.median_ret ?? null
  const total = summary.total_return_pct ?? null
  const i = list.findIndex((t) => t.key === key)
  if (i >= 0) return list.map((t, j) => (j === i ? { ...t, median, total, n: summary.n } : t))
  return [...list, { key, order: list.length + 1, median, total, n: summary.n }]
}

/** The try with the highest median return (first one wins a tie). Tries without a median are ignored. */
export function bestTry(list: LabTry[]): LabTry | null {
  let best: LabTry | null = null
  for (const t of list) if (t.median != null && (best == null || t.median > (best.median as number))) best = t
  return best
}

export const TRIES_COMPARE_AT = 3

export function triesMessage(n: number): string {
  if (n <= 0) return 'You have not tried any settings yet.'
  const word = n === 1 ? 'setting' : 'different settings'
  return `You have tried ${n} ${word}. The more you try, the more likely the best-looking one is luck.`
}

// ---------- number formatting ----------
export function fmtProfitFactor(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n) ? DASH : n.toFixed(2)
}
/** Drawdown is shown as a drop, whichever sign the backend used. */
export function fmtDrop(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n) ? DASH : n === 0 ? '0.0%' : fmtPct(-Math.abs(n))
}
export function fmtMarket(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n) ? DASH : `${Math.round(n)}%`
}
export const retTone = (n: number | null | undefined): '' | 'pos' | 'neg' => (n == null || !Number.isFinite(n) || n === 0 ? '' : n > 0 ? 'pos' : 'neg')

/** Buy and hold over the whole window, in percent, from the equity rows (base 100). */
export function buyHoldReturn(equity: LabEquityRow[]): number | null {
  for (let i = equity.length - 1; i >= 0; i--) {
    const v = equity[i].buy_hold
    if (v != null && Number.isFinite(v)) return v - 100
  }
  return null
}
export function strategyReturn(equity: LabEquityRow[], summary: LabStats): number | null {
  if (summary.total_return_pct != null) return summary.total_return_pct
  for (let i = equity.length - 1; i >= 0; i--) {
    const v = equity[i].strategy
    if (v != null && Number.isFinite(v)) return v - 100
  }
  return null
}

export interface StatCard {
  key: string
  label: string
  /** The glossary term that explains this card. */
  term: string
  value: string
  tone: '' | 'pos' | 'neg'
  note: string
}

export function statCards(s: LabStats, equity: LabEquityRow[]): StatCard[] {
  const bh = buyHoldReturn(equity)
  const total = strategyReturn(equity, s)
  return [
    { key: 'n', label: 'Trades', term: 'Trades', value: String(s.n), tone: '', note: s.n === 1 ? '1 trade was taken' : `${s.n} trades were taken` },
    { key: 'win', label: 'Win rate', term: 'Win rate', value: fmtShare(s.win_rate), tone: '', note: s.n ? `${s.wins} of ${s.n} made money` : 'no trades' },
    { key: 'median', label: 'Median', term: 'Median', value: fmtPct(s.median_ret), tone: retTone(s.median_ret), note: 'the middle result' },
    { key: 'avg', label: 'Average', term: 'Average return', value: fmtPct(s.avg_ret), tone: retTone(s.avg_ret), note: 'per trade, after costs' },
    { key: 'worst', label: 'Worst', term: 'Worst', value: fmtPct(s.worst), tone: retTone(s.worst), note: 'biggest loss' },
    { key: 'best', label: 'Best', term: 'Best trade', value: fmtPct(s.best), tone: retTone(s.best), note: 'biggest gain' },
    { key: 'exp', label: 'Expectancy', term: 'Expectancy', value: fmtPct(s.expectancy ?? s.avg_ret), tone: retTone(s.expectancy ?? s.avg_ret), note: 'what one trade is worth on average' },
    {
      key: 'pf', label: 'Profit factor', term: 'Profit factor', value: fmtProfitFactor(s.profit_factor), tone: '',
      note: s.profit_factor == null && s.n > 0 ? 'needs a losing trade' : 'gains per 1 of losses',
    },
    { key: 'dd', label: 'Max drop', term: 'Drawdown / max drop', value: fmtDrop(s.max_drawdown_pct), tone: s.max_drawdown_pct ? 'neg' : '', note: 'worst fall from a peak' },
    { key: 'tim', label: 'Time in the market', term: 'Time in the market', value: fmtMarket(s.time_in_market_pct), tone: '', note: 'days with money invested' },
    {
      key: 'tot', label: 'Total return', term: 'Buy and hold', value: fmtPct(total), tone: retTone(total),
      note: bh == null ? 'buy and hold: not available' : `buy and hold: ${fmtPct(bh)}`,
    },
  ]
}

// ---------- response guard ----------
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
const numOrNull = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)
const strOr = (v: unknown, d = ''): string => (typeof v === 'string' ? v : d)
const strList = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [])

export function emptyStats(): LabStats {
  return {
    n: 0, wins: 0, win_rate: null, median_ret: null, avg_ret: null, best: null, worst: null, avg_win: null, avg_loss: null,
    expectancy: null, profit_factor: null, max_drawdown_pct: null, time_in_market_pct: null, total_return_pct: null, thin: true,
  }
}

export function normalizeStats(v: unknown): LabStats {
  if (!isObj(v)) return emptyStats()
  const n = numOrNull(v.n) ?? 0
  return {
    n,
    wins: numOrNull(v.wins) ?? 0,
    win_rate: numOrNull(v.win_rate),
    median_ret: numOrNull(v.median_ret),
    avg_ret: numOrNull(v.avg_ret),
    best: numOrNull(v.best),
    worst: numOrNull(v.worst),
    avg_win: numOrNull(v.avg_win),
    avg_loss: numOrNull(v.avg_loss),
    expectancy: numOrNull(v.expectancy),
    profit_factor: numOrNull(v.profit_factor),
    max_drawdown_pct: numOrNull(v.max_drawdown_pct),
    time_in_market_pct: numOrNull(v.time_in_market_pct),
    total_return_pct: numOrNull(v.total_return_pct),
    thin: typeof v.thin === 'boolean' ? v.thin : n < 8,
  }
}

function normalizeTrade(v: unknown): LabTrade | null {
  if (!isObj(v) || typeof v.entry_date !== 'string') return null
  return {
    rule: strOr(v.rule, '?'),
    entry_date: v.entry_date,
    entry_px: numOrNull(v.entry_px),
    exit_date: strOr(v.exit_date),
    exit_px: numOrNull(v.exit_px),
    gross_ret_pct: numOrNull(v.gross_ret_pct),
    cost_pct: numOrNull(v.cost_pct),
    ret_pct: numOrNull(v.ret_pct),
    exit_reason: strOr(v.exit_reason),
    days_held: numOrNull(v.days_held),
    taken: v.taken !== false,
    skipped_reason: typeof v.skipped_reason === 'string' ? v.skipped_reason : null,
  }
}

const VERDICTS: LabSplitVerdict[] = ['similar', 'weaker_later', 'stronger_later', 'too_few']

function normalizeSplit(v: unknown): LabSplit | null {
  if (!isObj(v)) return null
  const verdict = VERDICTS.includes(v.verdict as LabSplitVerdict) ? (v.verdict as LabSplitVerdict) : 'too_few'
  return {
    boundary_date: typeof v.boundary_date === 'string' ? v.boundary_date : null,
    earlier: isObj(v.earlier) ? normalizeStats(v.earlier) : null,
    later: isObj(v.later) ? normalizeStats(v.later) : null,
    verdict,
    message: strOr(v.message),
  }
}

function normalizeLuck(v: unknown): LabLuck | null {
  if (!isObj(v)) return null
  const pct = numOrNull(v.percentile)
  if (pct == null) return null
  return {
    runs: numOrNull(v.runs) ?? 0,
    rule_mean_ret: numOrNull(v.rule_mean_ret),
    random_median_mean_ret: numOrNull(v.random_median_mean_ret),
    percentile: Math.max(0, Math.min(100, pct)),
    message: strOr(v.message),
  }
}

function normalizeSensitivity(v: unknown): LabSensitivity | null {
  if (!isObj(v)) return null
  const xs = Array.isArray(v.x_values) ? v.x_values.filter((x): x is number => typeof x === 'number' && Number.isFinite(x)) : []
  const ys = Array.isArray(v.y_values) ? v.y_values.filter((x): x is number => typeof x === 'number' && Number.isFinite(x)) : []
  if (!xs.length || !ys.length) return null
  const cells: LabSensitivityCell[] = []
  for (const c of Array.isArray(v.cells) ? v.cells : []) {
    if (!isObj(c)) continue
    const x = numOrNull(c.x)
    const y = numOrNull(c.y)
    if (x == null || y == null) continue
    cells.push({ x, y, n: numOrNull(c.n) ?? 0, median_ret: numOrNull(c.median_ret), win_rate: numOrNull(c.win_rate) })
  }
  return {
    x_label: strOr(v.x_label, 'Trailing stop %'),
    x_values: xs,
    y_label: strOr(v.y_label, 'Time stop (days)'),
    y_values: ys,
    cells,
    stable: v.stable === true,
    message: strOr(v.message),
  }
}

/** Turns whatever the server sent into a LabResult the screen can always draw. Never throws. */
export function normalizeLabResult(raw: unknown): LabResult {
  const o: Record<string, unknown> = isObj(raw) ? raw : {}
  const byRule: Record<string, LabStats> = {}
  if (isObj(o.by_rule)) for (const [k, v] of Object.entries(o.by_rule)) byRule[k] = normalizeStats(v)
  const win = isObj(o.window) ? o.window : {}
  const unavailable: LabUnavailable[] = []
  for (const u of Array.isArray(o.unavailable) ? o.unavailable : []) {
    if (isObj(u) && typeof u.rule === 'string') unavailable.push({ rule: u.rule, needs: strList(u.needs) })
  }
  const equity: LabEquityRow[] = []
  for (const e of Array.isArray(o.equity) ? o.equity : []) {
    if (isObj(e) && typeof e.date === 'string') {
      equity.push({ date: e.date, strategy: numOrNull(e.strategy), buy_hold: numOrNull(e.buy_hold), drawdown_pct: numOrNull(e.drawdown_pct) })
    }
  }
  const trades: LabTrade[] = []
  for (const t of Array.isArray(o.trades) ? o.trades : []) {
    const nt = normalizeTrade(t)
    if (nt) trades.push(nt)
  }
  return {
    settings: isObj(o.settings) ? (o.settings as LabResult['settings']) : {},
    is_default: o.is_default === true,
    window: { start: strOr(win.start), end: strOr(win.end), n_days: numOrNull(win.n_days) ?? 0 },
    unavailable,
    summary: normalizeStats(o.summary),
    by_rule: byRule,
    trades,
    equity,
    split: normalizeSplit(o.split),
    luck_check: normalizeLuck(o.luck_check),
    sensitivity: normalizeSensitivity(o.sensitivity),
    warnings: strList(o.warnings),
    notes: strList(o.notes),
  }
}

// ---------- trade list ----------
export interface TradeCounts { taken: number; skipped: number }
export function tradeCounts(trades: LabTrade[]): TradeCounts {
  const skipped = trades.filter((t) => !t.taken).length
  return { taken: trades.length - skipped, skipped }
}

/** Sorted by entry date, ascending or descending. Stable for equal dates. */
export function sortTrades(trades: LabTrade[], dir: 'asc' | 'desc'): LabTrade[] {
  const out = trades.map((t, i) => ({ t, i }))
  out.sort((a, b) => {
    const c = a.t.entry_date < b.t.entry_date ? -1 : a.t.entry_date > b.t.entry_date ? 1 : 0
    return (dir === 'asc' ? c : -c) || a.i - b.i
  })
  return out.map((x) => x.t)
}

/** Fraction of cells with a number vs total, used to word the empty heatmap case. */
export function sensitivityHasData(s: LabSensitivity | null): boolean {
  return !!s && s.cells.some((c) => c.median_ret != null)
}

export const SPLIT_LABEL: Record<LabSplitVerdict, string> = {
  similar: 'Held up',
  weaker_later: 'Weaker later',
  stronger_later: 'Stronger later',
  too_few: 'Too few trades',
}

/** Where the luck gauge zones sit (percent), from BACKTEST.md. */
export const LUCK_ZONES = { some: 60, strong: 90 } as const
export function luckZone(pct: number): 'low' | 'mid' | 'high' {
  return pct >= LUCK_ZONES.strong ? 'high' : pct >= LUCK_ZONES.some ? 'mid' : 'low'
}

// ---------- chart labels ----------
/** Axis tick text for the sensitivity grid: "7%", "Off" for a 0 percent setting, plain numbers otherwise. */
export function fmtAxisValue(label: string, v: number): string {
  if (label.includes('%')) return v === 0 ? 'Off' : `${v}%`
  return String(v)
}

/** The y/x label without a trailing unit marker, for tooltips. */
export const cleanLabel = (s: string): string => s.replace(/\s*%$/, '').trim()

export const EXIT_ORDER = ['target', 'stop', 'trail', 'time'] as const
export const SOLD_LABEL: Record<string, string> = {
  target: 'Sold at target',
  stop: 'Sold at stop',
  trail: 'Sold by trailing stop',
  time: 'Sold by time stop',
}
