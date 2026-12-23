// Pure helpers for Live mode: money text, financial years, long-term countdowns, plan-status wording,
// form validation, the "I bought this" prefill and the step-by-step tax working. No React, no network.
import { DASH, fmtPx, isoDate } from '../lib'
import { buildPracticePrefill, daysBetween } from '../journal'
import type { AnalysisResult, Entry } from '../types'
import type {
  BetStatus, LiveHolding, NewLiveTxnBody, OutcomeLabel, PatchLiveTxnBody, PieceClass, PlanStatus, SettingsPutBody, TaxResponse,
  TaxSettings, LiveTxn,
} from './types'

export const RS = '\u20b9'
const MINUS = '\u2212'

// ---------- mode (Practice | Live) ----------
export type JournalMode = 'practice' | 'live'
export const MODE_KEY = 'entryRadar.journalMode'
export const parseMode = (raw: string | null | undefined): JournalMode => (raw === 'live' ? 'live' : 'practice')

// ---------- money text (Indian grouping through the shared formatter; the API's number is shown as it came) ----------
/** 125000 -> "₹1,25,000.00". Null or NaN -> an en dash. */
export function fmtRs(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return DASH
  const body = fmtPx(Math.abs(n))
  return `${n < 0 && body !== '0.00' ? MINUS : ''}${RS}${body}`
}
/** A gain or loss with an explicit sign: "+₹1,200.00" / "−₹300.00" / "₹0.00". */
export function fmtRsSigned(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return DASH
  const body = fmtPx(Math.abs(n))
  if (body === '0.00') return `${RS}0.00`
  return `${n < 0 ? MINUS : '+'}${RS}${body}`
}
/** Exact integer paise (what the API's 2-decimal rupees mean). Used only for the tax working, never for storage. */
export const toPaise = (rupees: number): number => Math.round(rupees * 100)
export const fmtRsFromPaise = (p: number): string => fmtRs(p / 100)

export function tone(n: number | null | undefined): string {
  return n == null || n === 0 ? '' : n > 0 ? 'pos' : 'neg'
}

/** "+3.2%" / "−1.0%" for a percent value that is already in percent units. */
export function fmtPctSigned(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return DASH
  const s = Math.abs(n).toFixed(2)
  return `${n < 0 ? MINUS : n > 0 ? '+' : ''}${s}%`
}

export function pluralShares(n: number): string {
  return n === 1 ? '1 share' : `${n} shares`
}

// ---------- symbols ----------
export const isIndianSymbol = (sym: string | null | undefined): boolean => !!sym && /\.(NS|BO)$/i.test(sym.trim())
export const SCOPE_MESSAGE = 'Live mode supports NSE (.NS) and BSE (.BO) shares for now, because the tax rules built in are Indian. Try NSE:KROSS or KROSS.NS.'

// ---------- financial years (1 Apr to 31 Mar, named by the year they start) ----------
export function fyOf(iso: string): number | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso)
  if (!m) return null
  const y = Number(m[1])
  return Number(m[2]) >= 4 ? y : y - 1
}
export const currentFy = (today: string = isoDate(new Date())): number => fyOf(today) ?? new Date().getFullYear()
export const fyLabel = (fy: number): string => `FY ${fy}-${String((fy + 1) % 100).padStart(2, '0')}`
/** Newest first. Always the current FY and the one before it; reaches back to the earliest recorded transaction (at most 12 years). */
export function fyOptions(current: number, earliestIso?: string | null): number[] {
  const from = Math.max(current - 11, Math.min(current - 1, earliestIso ? fyOf(earliestIso) ?? current - 1 : current - 1))
  const out: number[] = []
  for (let y = current; y >= from; y--) out.push(y)
  return out
}

// ---------- long-term countdown ----------
export function longTermText(isNow: boolean, daysToGo: number | null | undefined): string {
  if (isNow) return 'Long-term now'
  if (daysToGo == null) return DASH
  return daysToGo === 1 ? 'Long-term in 1 day' : `Long-term in ${daysToGo} days`
}

/** The summary for a whole holding, taken from its oldest lot (the one that turns long-term first). */
export function holdingLongTerm(h: Pick<LiveHolding, 'lots'>): { text: string; now: boolean; note: string | null } {
  const lots = [...(h.lots ?? [])].sort((a, b) => (a.buy_date < b.buy_date ? -1 : a.buy_date > b.buy_date ? 1 : 0))
  if (lots.length === 0) return { text: DASH, now: false, note: null }
  const oldest = lots[0]
  const longNow = lots.filter((l) => l.is_long_term_now).length
  const note = lots.length > 1 ? `${longNow} of ${lots.length} lots are long-term` : null
  return { text: longTermText(oldest.is_long_term_now, oldest.days_to_long_term), now: oldest.is_long_term_now, note }
}

// ---------- plan status: information, never an instruction ----------
export const PLAN_TEXT: Record<PlanStatus, string> = {
  none: 'No plan saved',
  ok: 'Price is between your planned stop and target',
  below_stop: 'Price is below your planned stop',
  near_stop: 'Price is within 3% of your planned stop',
  above_target: 'Price is at or above your planned target',
}
export const planStatusText = (s: PlanStatus | null | undefined): string => PLAN_TEXT[s ?? 'none'] ?? PLAN_TEXT.none
/** The statuses worth a chip for a holding: lots with a plan that the latest price has crossed or is close to. */
export function planChips(h: Pick<LiveHolding, 'lots'>): PlanStatus[] {
  const seen = new Set<PlanStatus>()
  for (const l of h.lots ?? []) if (l.plan_status && l.plan_status !== 'none' && l.plan_status !== 'ok') seen.add(l.plan_status)
  return (['below_stop', 'near_stop', 'above_target'] as PlanStatus[]).filter((s) => seen.has(s))
}
export const planChipTone = (s: PlanStatus): string => (s === 'above_target' ? 'chip-up' : s === 'below_stop' ? 'chip-down' : 'chip-warn')

// ---------- labels ----------
export const CLASS_LABEL: Record<PieceClass, string> = { short: 'Short-term', long: 'Long-term', intraday: 'Same-day' }
export const classLabel = (c: string | null | undefined): string => CLASS_LABEL[c as PieceClass] ?? (c || DASH)
export const classTone = (c: string | null | undefined): string => (c === 'long' ? 'chip-info' : c === 'intraday' ? 'chip-warn' : '')
export const BET_STATUS_LABEL: Record<BetStatus, string> = { open: 'Open', partly_sold: 'Partly sold', closed: 'Closed' }
export const betStatusLabel = (s: string | null | undefined): string => BET_STATUS_LABEL[s as BetStatus] ?? (s || DASH)
export const OUTCOME_LABEL: Record<OutcomeLabel, string> = { winning: 'Winning', losing: 'Losing', flat: 'Flat', unknown: 'Needs a price' }
export const outcomeText = (o: string | null | undefined): string => OUTCOME_LABEL[o as OutcomeLabel] ?? OUTCOME_LABEL.unknown
export const outcomeTone = (o: string | null | undefined): string => (o === 'winning' ? 'chip-up' : o === 'losing' ? 'chip-down' : '')

/** "As of 21 Dec" style text for a quote. */
export function priceSourceText(src: string | null | undefined): string {
  return src === 'yahoo' ? 'Yahoo' : src === 'manual' ? 'You set it' : DASH
}

// ---------- text -> number (string based: no float surprises) ----------
export type MoneyParse = { value: number | null; problem: 'blank' | 'bad' | 'decimals' | 'negative' | null }
/** "1,234.50", "₹ 98" and "Rs 98.5" work. At most 2 decimals. Zero is allowed here; callers add their own rule. */
export function parseMoneyText(text: string | null | undefined): MoneyParse {
  const t = (text ?? '').replace(/^\s*(?:rs\.?|\u20b9)\s*/i, '').replace(/[,\s]/g, '')
  if (t === '') return { value: null, problem: 'blank' }
  if (t.startsWith('-')) return { value: null, problem: 'negative' }
  if (!/^\d+(\.\d*)?$/.test(t) && !/^\.\d+$/.test(t)) return { value: null, problem: 'bad' }
  const frac = t.split('.')[1] ?? ''
  if (frac.replace(/0+$/, '').length > 2) return { value: null, problem: 'decimals' }
  const n = Number(t)
  return Number.isFinite(n) ? { value: n, problem: null } : { value: null, problem: 'bad' }
}
/** A whole number of shares: blank, fractions, zero and negatives are all refused. */
export function parseShares(text: string | null | undefined): number | null {
  const t = (text ?? '').replace(/[,\s]/g, '')
  if (!/^\d+$/.test(t)) return null
  const n = Number(t)
  return Number.isSafeInteger(n) && n >= 1 ? n : null
}
/** "12.5" -> 1250 basis points. At most 2 decimals. Null for junk. */
export function pctToBp(text: string | null | undefined): number | null {
  const t = (text ?? '').replace(/[%,\s]/g, '')
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null
  const [w, f = ''] = t.split('.')
  return Number(w) * 100 + Number((f + '00').slice(0, 2))
}
export function bpToPctText(bp: number | null | undefined): string {
  if (bp == null || !Number.isFinite(bp)) return ''
  const w = Math.trunc(bp / 100)
  const f = String(Math.abs(bp % 100)).padStart(2, '0').replace(/0+$/, '')
  return f ? `${w}.${f}` : String(w)
}
export function paiseToRupeesText(p: number | null | undefined): string {
  if (p == null || !Number.isFinite(p)) return ''
  const w = Math.trunc(p / 100)
  const f = String(Math.abs(p % 100)).padStart(2, '0').replace(/0+$/, '')
  return f ? `${w}.${f}` : String(w)
}
export function rupeesTextToPaise(text: string | null | undefined): number | null {
  const m = parseMoneyText(text)
  if (m.value == null) return null
  const [w, f = ''] = String(text ?? '').replace(/^\s*(?:rs\.?|\u20b9)\s*/i, '').replace(/[,\s]/g, '').split('.')
  return Number(w || '0') * 100 + Number((f + '00').slice(0, 2))
}
/** A price typed into an input, no grouping, no trailing zeros noise. */
export function inputRs(n: number | null | undefined): string {
  return n == null || Number.isNaN(n) ? '' : String(Math.round(n * 100) / 100)
}

const isBlank = (s: string | null | undefined) => s == null || s.trim() === ''
const MONEY_PROBLEM: Record<string, (what: string) => string> = {
  bad: (w) => `The ${w} should be a number, for example 252.45.`,
  decimals: (w) => `The ${w} can have at most 2 decimal places (paise), for example 252.45.`,
  negative: (w) => `The ${w} cannot be negative.`,
}

// ---------- buy form ----------
export interface BuyFormValues {
  symbol: string
  txn_date: string
  quantity: string
  /** Left empty on purpose: it must be the price you actually paid, never a guess. */
  price: string
  fees: string
  stt: string
  stop_price: string
  target_price: string
  rule_id: string
  notes: string
}
export type BuyFieldErrors = Partial<Record<keyof BuyFormValues, string>>
export type BuyExtra = Pick<NewLiveTxnBody, 'analysis_id' | 'setup'>

export const emptyBuyForm = (today: string = isoDate(new Date())): BuyFormValues => ({
  symbol: '', txn_date: today, quantity: '', price: '', fees: '', stt: '', stop_price: '', target_price: '', rule_id: '', notes: '',
})

export function validateBuyForm(
  v: BuyFormValues, today: string = isoDate(new Date()), extra: BuyExtra = {},
): { errors: BuyFieldErrors; body: NewLiveTxnBody | null } {
  const errors: BuyFieldErrors = {}
  const symbol = v.symbol.trim()
  if (!symbol) errors.symbol = 'Enter the share you bought, for example NSE:KROSS or KROSS.NS.'
  else if (!isIndianSymbol(symbol) && !/^(NSE|BSE|BOM):/i.test(symbol.replace(/\s+/g, ''))) errors.symbol = SCOPE_MESSAGE

  if (!v.txn_date) errors.txn_date = 'Pick the day you bought.'
  else if (v.txn_date > today) errors.txn_date = 'The date cannot be in the future. Pick today or an earlier day.'

  const qty = parseShares(v.quantity)
  if (isBlank(v.quantity)) errors.quantity = 'Enter how many shares you bought.'
  else if (qty == null) errors.quantity = 'Shares should be a whole number of at least 1, for example 10.'

  const price = parseMoneyText(v.price)
  if (price.problem === 'blank') errors.price = 'Enter the price per share you actually paid. It is left empty on purpose so it is never a guess.'
  else if (price.problem) errors.price = MONEY_PROBLEM[price.problem]('price')
  else if (price.value != null && price.value <= 0) errors.price = 'The price must be more than 0.'

  const fees = optionalMoney(v.fees, 'fees', errors, 'fees')
  const stt = optionalMoney(v.stt, 'STT', errors, 'stt')
  const stop = optionalPositive(v.stop_price, 'stop price', errors, 'stop_price')
  const target = optionalPositive(v.target_price, 'target price', errors, 'target_price')
  const p = price.value
  if (p != null && p > 0) {
    if (stop != null && stop >= p) errors.stop_price = 'The stop price must be lower than the price you paid. A stop is where you would get out if it goes wrong.'
    if (target != null && target <= p) errors.target_price = 'The target price must be higher than the price you paid. A target is where you would take your profit.'
  }
  if (v.rule_id.trim().length > 16) errors.rule_id = 'Keep the rule short, for example E1.'
  if (v.notes.length > 1000) errors.notes = 'Keep notes under 1000 characters.'

  if (Object.keys(errors).length || qty == null || p == null) return { errors, body: null }
  const body: NewLiveTxnBody = {
    ...extra,
    symbol, side: 'buy', txn_date: v.txn_date, quantity: qty, price: p, fees: fees ?? 0, stt: stt ?? 0,
    stop_price: stop, target_price: target,
    rule_id: v.rule_id.trim() ? v.rule_id.trim() : null,
    notes: v.notes.trim() ? v.notes.trim() : null,
  }
  return { errors, body }
}

function optionalMoney(text: string, what: string, errors: Record<string, string | undefined>, key: string): number | null {
  if (isBlank(text)) return null
  const m = parseMoneyText(text)
  if (m.problem) errors[key] = MONEY_PROBLEM[m.problem](what)
  return m.value
}
function optionalPositive(text: string, what: string, errors: Record<string, string | undefined>, key: string): number | null {
  if (isBlank(text)) return null
  const m = parseMoneyText(text)
  if (m.problem) errors[key] = MONEY_PROBLEM[m.problem](what)
  else if (m.value != null && m.value <= 0) errors[key] = `The ${what} must be more than 0, or leave it blank.`
  return m.value != null && m.value > 0 ? m.value : null
}

// ---------- sell form ----------
export interface SellFormValues {
  symbol: string
  txn_date: string
  quantity: string
  price: string
  fees: string
  stt: string
  notes: string
}
export type SellFieldErrors = Partial<Record<keyof SellFormValues, string>>

export const emptySellForm = (symbol = '', today: string = isoDate(new Date())): SellFormValues => ({
  symbol, txn_date: today, quantity: '', price: '', fees: '', stt: '', notes: '',
})

export function validateSellForm(
  v: SellFormValues, today: string = isoDate(new Date()), maxQty?: number | null,
): { errors: SellFieldErrors; body: NewLiveTxnBody | null } {
  const errors: SellFieldErrors = {}
  const symbol = v.symbol.trim()
  if (!symbol) errors.symbol = 'Choose the share you sold.'
  if (!v.txn_date) errors.txn_date = 'Pick the day you sold.'
  else if (v.txn_date > today) errors.txn_date = 'The date cannot be in the future. Pick today or an earlier day.'
  const qty = parseShares(v.quantity)
  if (isBlank(v.quantity)) errors.quantity = 'Enter how many shares you sold.'
  else if (qty == null) errors.quantity = 'Shares should be a whole number of at least 1, for example 10.'
  else if (maxQty != null && qty > maxQty) errors.quantity = `You hold ${pluralShares(maxQty)} of ${symbol || 'this share'} right now, so you cannot sell ${qty}.`
  const price = parseMoneyText(v.price)
  if (price.problem === 'blank') errors.price = 'Enter the price per share you actually received.'
  else if (price.problem) errors.price = MONEY_PROBLEM[price.problem]('price')
  else if (price.value != null && price.value <= 0) errors.price = 'The price must be more than 0.'
  const fees = optionalMoney(v.fees, 'fees', errors, 'fees')
  const stt = optionalMoney(v.stt, 'STT', errors, 'stt')
  if (v.notes.length > 1000) errors.notes = 'Keep notes under 1000 characters.'
  if (Object.keys(errors).length || qty == null || price.value == null) return { errors, body: null }
  return {
    errors,
    body: {
      symbol, side: 'sell', txn_date: v.txn_date, quantity: qty, price: price.value, fees: fees ?? 0, stt: stt ?? 0,
      notes: v.notes.trim() ? v.notes.trim() : null,
    },
  }
}

// ---------- confirmation lines ----------
export function buyConfirmation(b: Pick<NewLiveTxnBody, 'symbol' | 'quantity' | 'price'>): string {
  return `You are recording that you bought ${pluralShares(b.quantity)} of ${b.symbol} at Rs ${fmtPx(b.price)}. This only saves a record.`
}
export function sellConfirmation(b: Pick<NewLiveTxnBody, 'symbol' | 'quantity' | 'price'>): string {
  return `You are recording that you sold ${pluralShares(b.quantity)} of ${b.symbol} at Rs ${fmtPx(b.price)}. This only saves a record.`
}

// ---------- edit a saved transaction ----------
export interface EditTxnValues {
  txn_date: string
  quantity: string
  price: string
  fees: string
  stt: string
  stop_price: string
  target_price: string
  notes: string
}
export type EditTxnErrors = Partial<Record<keyof EditTxnValues, string>>

export function editTxnFrom(t: Pick<LiveTxn, 'txn_date' | 'quantity' | 'price' | 'fees' | 'stt' | 'stop_price' | 'target_price' | 'notes'>): EditTxnValues {
  return {
    txn_date: t.txn_date, quantity: String(t.quantity), price: inputRs(t.price), fees: t.fees ? inputRs(t.fees) : '', stt: t.stt ? inputRs(t.stt) : '',
    stop_price: inputRs(t.stop_price), target_price: inputRs(t.target_price), notes: t.notes ?? '',
  }
}

export function validateEditTxn(
  v: EditTxnValues, side: 'buy' | 'sell', today: string = isoDate(new Date()),
): { errors: EditTxnErrors; body: PatchLiveTxnBody | null } {
  const errors: EditTxnErrors = {}
  if (!v.txn_date) errors.txn_date = 'Pick the date of the transaction.'
  else if (v.txn_date > today) errors.txn_date = 'The date cannot be in the future. Pick today or an earlier day.'
  const qty = parseShares(v.quantity)
  if (qty == null) errors.quantity = 'Shares should be a whole number of at least 1, for example 10.'
  const price = parseMoneyText(v.price)
  if (price.problem === 'blank') errors.price = 'Enter the price per share.'
  else if (price.problem) errors.price = MONEY_PROBLEM[price.problem]('price')
  else if (price.value != null && price.value <= 0) errors.price = 'The price must be more than 0.'
  const fees = optionalMoney(v.fees, 'fees', errors, 'fees')
  const stt = optionalMoney(v.stt, 'STT', errors, 'stt')
  let stop: number | null = null
  let target: number | null = null
  if (side === 'buy') {
    stop = optionalPositive(v.stop_price, 'stop price', errors, 'stop_price')
    target = optionalPositive(v.target_price, 'target price', errors, 'target_price')
    const p = price.value
    if (p != null && p > 0) {
      if (stop != null && stop >= p) errors.stop_price = 'The stop price must be lower than the price you paid.'
      if (target != null && target <= p) errors.target_price = 'The target price must be higher than the price you paid.'
    }
  }
  if (v.notes.length > 1000) errors.notes = 'Keep notes under 1000 characters.'
  if (Object.keys(errors).length || qty == null || price.value == null) return { errors, body: null }
  const body: PatchLiveTxnBody = { txn_date: v.txn_date, quantity: qty, price: price.value, fees: fees ?? 0, stt: stt ?? 0, notes: v.notes.trim() ? v.notes.trim() : null }
  if (side === 'buy') { body.stop_price = stop; body.target_price = target }
  return { errors, body }
}

// ---------- "I bought this": prefill that NEVER fills the price ----------
export interface LivePrefill {
  values: BuyFormValues
  extra: BuyExtra
}
export function buildLiveBuyPrefill(entry: Entry, result: AnalysisResult, today: string = isoDate(new Date())): LivePrefill {
  const pf = buildPracticePrefill(entry, result)
  return {
    values: {
      ...emptyBuyForm(today),
      symbol: result.meta.symbol,
      rule_id: entry.id,
      stop_price: pf.values.stop_price,
      target_price: pf.values.target_price,
      // price stays '' on purpose: the learner must type what was really paid.
    },
    extra: { analysis_id: pf.extra.analysis_id ?? null, setup: pf.extra.setup ?? null },
  }
}

// ---------- tax settings form (rates shown as percent, saved as basis points) ----------
export interface SettingsFormValues {
  stcg: string
  ltcg: string
  exemption: string
  cess: string
  surcharge: string
  holding_months: string
}
export type SettingsFieldErrors = Partial<Record<keyof SettingsFormValues, string>>

export function settingsFormFrom(s: TaxSettings): SettingsFormValues {
  return {
    stcg: bpToPctText(s.stcg_rate_bp), ltcg: bpToPctText(s.ltcg_rate_bp), exemption: paiseToRupeesText(s.ltcg_exemption_paise),
    cess: bpToPctText(s.cess_bp), surcharge: bpToPctText(s.surcharge_bp), holding_months: String(s.holding_months),
  }
}

/** Returns only the values that differ from `current`, so an untouched form changes nothing. */
export function validateSettingsForm(
  v: SettingsFormValues, current: TaxSettings,
): { errors: SettingsFieldErrors; body: SettingsPutBody | null } {
  const errors: SettingsFieldErrors = {}
  const body: SettingsPutBody = {}
  const rate = (key: 'stcg' | 'ltcg' | 'cess' | 'surcharge', field: 'stcg_rate_bp' | 'ltcg_rate_bp' | 'cess_bp' | 'surcharge_bp', what: string) => {
    const bp = pctToBp(v[key])
    if (bp == null) errors[key] = `The ${what} should be a percent between 0 and 60, with at most 2 decimals, for example 12.5.`
    else if (bp > 6000) errors[key] = `The ${what} cannot be more than 60%.`
    else if (bp !== current[field]) body[field] = bp
  }
  rate('stcg', 'stcg_rate_bp', 'short-term rate')
  rate('ltcg', 'ltcg_rate_bp', 'long-term rate')
  rate('cess', 'cess_bp', 'cess')
  rate('surcharge', 'surcharge_bp', 'surcharge')
  const ex = rupeesTextToPaise(v.exemption)
  if (ex == null) errors.exemption = 'The tax-free amount should be a number in rupees, for example 125000.'
  else if (ex !== current.ltcg_exemption_paise) body.ltcg_exemption_paise = ex
  const hm = /^\d+$/.test(v.holding_months.trim()) ? Number(v.holding_months.trim()) : null
  if (hm == null || hm < 1 || hm > 60) errors.holding_months = 'The holding period should be a whole number of months between 1 and 60.'
  else if (hm !== current.holding_months) body.holding_months = hm
  return Object.keys(errors).length ? { errors, body: null } : { errors, body }
}

export interface CarryFormValues { stcl: string; ltcl: string }
export function validateCarryForm(v: CarryFormValues): { errors: Partial<Record<keyof CarryFormValues, string>>; body: { stcl: number; ltcl: number } | null } {
  const errors: Partial<Record<keyof CarryFormValues, string>> = {}
  const one = (text: string, key: 'stcl' | 'ltcl', what: string): number | null => {
    if (isBlank(text)) return 0
    const m = parseMoneyText(text)
    if (m.problem) errors[key] = MONEY_PROBLEM[m.problem](what)
    return m.value
  }
  const stcl = one(v.stcl, 'stcl', 'short-term loss')
  const ltcl = one(v.ltcl, 'ltcl', 'long-term loss')
  if (Object.keys(errors).length || stcl == null || ltcl == null) return { errors, body: null }
  return { errors, body: { stcl, ltcl } }
}

// ---------- the step-by-step tax working ----------
export interface TaxStepRow { label: string; value: string; strong?: boolean; tone?: string }
export interface TaxStep { key: string; title: string; term: string | null; plain: string; rows: TaxStepRow[] }

const pc = (bp: number) => `${bpToPctText(bp) || '0'}%`

/** Builds the learner-friendly steps from the API's numbers. Intermediate sums use whole paise so nothing drifts. */
export function taxSteps(t: TaxResponse): TaxStep[] {
  const w = t.working
  const s = t.settings
  const stcg = toPaise(w.stcg), stcl = toPaise(w.stcl), ltcg = toPaise(w.ltcg), ltcl = toPaise(w.ltcl)
  const openS = toPaise(w.opening_stcl), openL = toPaise(w.opening_ltcl)
  const sPool = stcl + openS
  const lPool = ltcl + openL
  const lUsed = Math.min(ltcg, lPool)
  const longAfterOwn = ltcg - lUsed
  const R = fmtRsFromPaise
  const exemption = s.ltcg_exemption_paise
  return [
    {
      key: 'gains', title: 'Add up this year\u2019s gains and losses', term: 'Short-term vs long-term (12 months)',
      plain: `Every sale in ${t.fy_label} is split by how long you held the shares: ${s.holding_months} months or less is short-term, longer is long-term. Gains and losses are kept apart.`,
      rows: [
        { label: 'Short-term gains', value: R(stcg) },
        { label: 'Short-term losses', value: R(stcl) },
        { label: 'Long-term gains', value: R(ltcg) },
        { label: 'Long-term losses', value: R(ltcl) },
        ...(openS || openL ? [
          { label: 'Short-term loss carried in', value: R(openS) },
          { label: 'Long-term loss carried in', value: R(openL) },
        ] : []),
      ],
    },
    {
      key: 'setoff', title: 'Losses first cancel gains of their own kind', term: 'Set-off',
      plain: 'A short-term loss cancels short-term gain. A long-term loss cancels long-term gain.',
      rows: [
        { label: `Short-term: gains ${R(stcg)} minus losses ${R(sPool)}`, value: R(toPaise(w.net_stcg)), strong: true },
        { label: `Long-term: gains ${R(ltcg)} minus losses ${R(lPool)}`, value: R(longAfterOwn), strong: true },
      ],
    },
    {
      key: 'cross', title: 'A short-term loss can also cancel long-term gain', term: 'Set-off',
      plain: 'If a short-term loss is still unused, it can reduce long-term gain. A long-term loss can never reduce short-term gain.',
      rows: [
        { label: 'Short-term loss used on long-term gain', value: R(toPaise(w.stcl_absorbed_by_ltcg)) },
        { label: 'Long-term gain now', value: R(toPaise(w.net_ltcg)), strong: true },
      ],
    },
    {
      key: 'exemption', title: 'The yearly tax-free amount', term: 'Exemption (Rs 1.25 lakh)',
      plain: `The first ${R(exemption)} of long-term gain in a year is not taxed.`,
      rows: [
        { label: 'Tax-free amount used', value: R(toPaise(w.exemption_used)) },
        { label: 'Long-term gain left to tax', value: R(toPaise(w.taxable_ltcg)), strong: true },
      ],
    },
    {
      key: 'tax', title: 'Tax on what is left', term: 'STCG',
      plain: 'Short-term gain is taxed at the short-term rate and long-term gain at the long-term rate.',
      rows: [
        { label: `Short-term: ${R(toPaise(w.net_stcg))} at ${pc(s.stcg_rate_bp)}`, value: R(toPaise(w.stcg_tax)) },
        { label: `Long-term: ${R(toPaise(w.taxable_ltcg))} at ${pc(s.ltcg_rate_bp)}`, value: R(toPaise(w.ltcg_tax)) },
      ],
    },
    {
      key: 'total', title: 'Surcharge and cess, then the total', term: 'Cess',
      plain: 'Cess is a small extra charge on the tax. Surcharge depends on your total income, so it is a number you set.',
      rows: [
        { label: `Surcharge at ${pc(s.surcharge_bp)} of the tax`, value: R(toPaise(w.surcharge)) },
        { label: `Cess at ${pc(s.cess_bp)} of tax plus surcharge`, value: R(toPaise(w.cess)) },
        { label: 'Estimated tax for the year', value: R(toPaise(w.total_tax)), strong: true },
      ],
    },
    {
      key: 'carry', title: 'Losses left over', term: 'Carry-forward',
      plain: 'A loss you could not use this year may be carried forward to later years. It needs the return filed on time, up to 8 years (check with your CA).',
      rows: [
        { label: 'Short-term loss to carry forward', value: fmtRs(t.closing_carry_forward?.stcl ?? 0) },
        { label: 'Long-term loss to carry forward', value: fmtRs(t.closing_carry_forward?.ltcl ?? 0) },
      ],
    },
  ]
}

// ---------- what the estimate leaves out (shown even when the tax call fails) ----------
export const NOT_HANDLED_FALLBACK: string[] = [
  'Same-day (intraday) trades: taxed as business income, so they are listed separately and left out of the totals.',
  'Futures and options.',
  'Shares bought before 1 Feb 2018 (grandfathering).',
  'Bonus issues, splits, dividends and other corporate actions.',
  'Surcharge slabs: you set one number yourself.',
  'Basic-exemption adjustment.',
  'Advance tax and interest.',
  'Foreign shares.',
  'Shares not sold on an exchange.',
]

// ---------- misc ----------
/** Days since a quote date, for "as of" hints. Null when unknown. */
export function quoteAgeDays(asOf: string | null | undefined, today: string = isoDate(new Date())): number | null {
  return daysBetween(asOf, today)
}

export const HOW_IT_WORKS: { q: string; a: string }[] = [
  { q: 'What does Live mode do?', a: 'It keeps a record of shares you really bought and sold at your broker, then works out your profit, your holding period and an estimate of the tax. It never places an order and never talks to your broker.' },
  { q: 'What is FIFO?', a: 'First in, first out. When you sell, the oldest shares you bought are treated as the ones sold. Buy 100 at Rs 500, then 100 at Rs 600, then sell 150: the first 100 and 50 of the second lot are matched to the sale.' },
  { q: 'Why does the price need refreshing?', a: 'The app does not stream prices. Press Refresh prices to fetch the latest close, or set a price yourself. Until a share has a price, its value and profit show as a dash.' },
  { q: 'What does "1/3" mean in a plan?', a: 'Splitting your planned money into three equal parts and buying one part at a time. If you plan to put in Rs 30,000, the first third is Rs 10,000. Record each part as its own buy.' },
]
