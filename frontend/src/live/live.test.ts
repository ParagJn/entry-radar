import { describe, expect, it } from 'vitest'
import { GLOSSARY } from '../glossary'
import sample from '../fixtures/sample.json'
import type { AnalysisResult } from '../types'
import {
  bpToPctText, buildLiveBuyPrefill, buyConfirmation, currentFy, emptyBuyForm, fmtPctSigned, fmtRs, fmtRsSigned, fyLabel, fyOf, fyOptions,
  holdingLongTerm, longTermText, parseMode, parseMoneyText, parseShares, pctToBp, planChips, planStatusText, rupeesTextToPaise, sellConfirmation,
  settingsFormFrom, taxSteps, validateBuyForm, validateCarryForm, validateEditTxn, validateSellForm, validateSettingsForm,
} from './live'
import type { LiveLot, TaxResponse, TaxSettings } from './types'

const TODAY = '2026-12-22'
const SETTINGS: TaxSettings = { holding_months: 12, stcg_rate_bp: 2000, ltcg_rate_bp: 1250, ltcg_exemption_paise: 12_500_000, cess_bp: 400, surcharge_bp: 0, confirmed_on: null }
const lot = (o: Partial<LiveLot> = {}): LiveLot => ({
  txn_id: 'a', buy_date: '2026-01-05', buy_price: 500, qty_bought: 100, qty_remaining: 100, unit_cost: 500, remaining_cost: 50000, days_held: 100,
  long_term_on: '2027-01-06', is_long_term_now: false, days_to_long_term: 15, rule_id: null, stop: null, target: null, plan_status: 'none', ...o,
})

describe('money text', () => {
  it('uses Indian grouping and the exact API number', () => {
    expect(fmtRs(125000)).toBe('\u20b91,25,000.00')
    expect(fmtRs(12345678.9)).toBe('\u20b91,23,45,678.90')
    expect(fmtRs(null)).toBe('\u2013')
    expect(fmtRs(-300)).toBe('\u2212\u20b9300.00')
    expect(fmtRs(0)).toBe('\u20b90.00')
  })
  it('signs gains and losses', () => {
    expect(fmtRsSigned(1200)).toBe('+\u20b91,200.00')
    expect(fmtRsSigned(-5)).toBe('\u2212\u20b95.00')
    expect(fmtRsSigned(0)).toBe('\u20b90.00')
    expect(fmtPctSigned(3.2)).toBe('+3.20%')
    expect(fmtPctSigned(-1)).toBe('\u22121.00%')
  })
  it('parses typed money without float surprises', () => {
    expect(parseMoneyText('1,234.50').value).toBe(1234.5)
    expect(parseMoneyText('\u20b9 98').value).toBe(98)
    expect(parseMoneyText('Rs 98.5').value).toBe(98.5)
    expect(parseMoneyText('').problem).toBe('blank')
    expect(parseMoneyText('12.345').problem).toBe('decimals')
    expect(parseMoneyText('12.350').value).toBe(12.35)
    expect(parseMoneyText('-4').problem).toBe('negative')
    expect(parseMoneyText('abc').problem).toBe('bad')
    expect(rupeesTextToPaise('125000')).toBe(12_500_000)
    expect(rupeesTextToPaise('0.07')).toBe(7)
    expect(parseShares('10')).toBe(10)
    expect(parseShares('2.5')).toBeNull()
    expect(parseShares('0')).toBeNull()
    expect(parseShares('')).toBeNull()
  })
  it('converts percent text and basis points both ways', () => {
    expect(pctToBp('12.5')).toBe(1250)
    expect(pctToBp('20%')).toBe(2000)
    expect(pctToBp('0.05')).toBe(5)
    expect(pctToBp('12.345')).toBeNull()
    expect(bpToPctText(1250)).toBe('12.5')
    expect(bpToPctText(2000)).toBe('20')
    expect(bpToPctText(0)).toBe('0')
  })
})

describe('financial years', () => {
  it('assigns the sale date to the right year', () => {
    expect(fyOf('2027-03-31')).toBe(2026)
    expect(fyOf('2027-04-01')).toBe(2027)
    expect(fyLabel(2026)).toBe('FY 2026-27')
    expect(fyLabel(2099)).toBe('FY 2099-00')
    expect(currentFy('2026-12-22')).toBe(2026)
  })
  it('lists the current and previous year, reaching back to the first transaction', () => {
    expect(fyOptions(2026, null)).toEqual([2026, 2025])
    expect(fyOptions(2026, '2023-06-01')).toEqual([2026, 2025, 2024, 2023])
    expect(fyOptions(2026, '2026-05-01')).toEqual([2026, 2025])
    expect(fyOptions(2026, '1990-01-01').length).toBe(12)
  })
})

describe('long-term countdown and plan wording', () => {
  it('words the countdown', () => {
    expect(longTermText(true, 0)).toBe('Long-term now')
    expect(longTermText(false, 1)).toBe('Long-term in 1 day')
    expect(longTermText(false, 40)).toBe('Long-term in 40 days')
    expect(longTermText(false, null)).toBe('\u2013')
  })
  it('summarises a holding from its oldest lot', () => {
    const h = holdingLongTerm({ lots: [lot({ buy_date: '2026-03-01', days_to_long_term: 70 }), lot({ buy_date: '2025-01-01', is_long_term_now: true, days_to_long_term: 0 })] })
    expect(h.now).toBe(true)
    expect(h.note).toBe('1 of 2 lots are long-term')
    expect(holdingLongTerm({ lots: [] }).text).toBe('\u2013')
  })
  it('phrases the plan status as information, never as an instruction', () => {
    for (const s of ['none', 'ok', 'below_stop', 'near_stop', 'above_target'] as const) {
      expect(planStatusText(s)).not.toMatch(/\b(sell|buy|exit|you should|must)\b/i)
    }
    expect(planStatusText('below_stop')).toBe('Price is below your planned stop')
    expect(planChips({ lots: [lot({ plan_status: 'ok' }), lot({ plan_status: 'near_stop' }), lot({ plan_status: 'below_stop' })] })).toEqual(['below_stop', 'near_stop'])
  })
})

describe('buy form', () => {
  const good = { ...emptyBuyForm(TODAY), symbol: 'NSE:KROSS', quantity: '10', price: '252.45' }
  it('starts with an empty price on purpose', () => {
    expect(emptyBuyForm(TODAY).price).toBe('')
  })
  it('blocks saving without a price', () => {
    const r = validateBuyForm({ ...good, price: '' }, TODAY)
    expect(r.body).toBeNull()
    expect(r.errors.price).toMatch(/price/i)
  })
  it('accepts a complete form and sends numbers', () => {
    const r = validateBuyForm({ ...good, fees: '20', stop_price: '240', target_price: '280', rule_id: 'E1', notes: ' hi ' }, TODAY, { analysis_id: 'an1' })
    expect(r.errors).toEqual({})
    expect(r.body).toMatchObject({ symbol: 'NSE:KROSS', side: 'buy', quantity: 10, price: 252.45, fees: 20, stt: 0, stop_price: 240, target_price: 280, rule_id: 'E1', notes: 'hi', analysis_id: 'an1' })
  })
  it('explains each mistake in plain words', () => {
    expect(validateBuyForm({ ...good, quantity: '2.5' }, TODAY).errors.quantity).toMatch(/whole number/)
    expect(validateBuyForm({ ...good, price: '12.345' }, TODAY).errors.price).toMatch(/2 decimal/)
    expect(validateBuyForm({ ...good, txn_date: '2027-01-01' }, TODAY).errors.txn_date).toMatch(/future/)
    expect(validateBuyForm({ ...good, stop_price: '260' }, TODAY).errors.stop_price).toMatch(/lower than the price you paid/)
    expect(validateBuyForm({ ...good, target_price: '250' }, TODAY).errors.target_price).toMatch(/higher than the price you paid/)
    expect(validateBuyForm({ ...good, symbol: 'AAPL.L' }, TODAY).errors.symbol).toMatch(/NSE/)
    expect(validateBuyForm({ ...good, symbol: '' }, TODAY).errors.symbol).toBeTruthy()
  })
  it('words the confirmation line', () => {
    expect(buyConfirmation({ symbol: 'KROSS.NS', quantity: 10, price: 252.45 })).toBe('You are recording that you bought 10 shares of KROSS.NS at Rs 252.45. This only saves a record.')
    expect(sellConfirmation({ symbol: 'KROSS.NS', quantity: 1, price: 300 })).toContain('sold 1 share of KROSS.NS at Rs 300.00')
  })
})

describe('sell and edit forms', () => {
  it('limits the sale to what is held', () => {
    const v = { symbol: 'INFY.NS', txn_date: TODAY, quantity: '100', price: '1500', fees: '', stt: '', notes: '' }
    expect(validateSellForm(v, TODAY, 40).errors.quantity).toMatch(/hold 40 shares of INFY.NS/)
    expect(validateSellForm({ ...v, quantity: '40' }, TODAY, 40).body).toMatchObject({ side: 'sell', quantity: 40, price: 1500 })
    expect(validateSellForm({ ...v, price: '' }, TODAY, 40).body).toBeNull()
  })
  it('validates edits and only sends plan fields for buys', () => {
    const v = { txn_date: '2026-03-02', quantity: '5', price: '100', fees: '', stt: '', stop_price: '90', target_price: '', notes: '' }
    expect(validateEditTxn(v, 'buy', TODAY).body).toMatchObject({ stop_price: 90, target_price: null })
    expect(validateEditTxn(v, 'sell', TODAY).body).not.toHaveProperty('stop_price')
    expect(validateEditTxn({ ...v, stop_price: '120' }, 'buy', TODAY).errors.stop_price).toBeTruthy()
  })
})

describe('"I bought this" prefill', () => {
  it('never fills the price and keeps the plan', () => {
    const r = sample as unknown as AnalysisResult
    const e = r.plan.entries[0]
    const pf = buildLiveBuyPrefill(e, r, TODAY)
    expect(pf.values.price).toBe('')
    expect(pf.values.quantity).toBe('')
    expect(pf.values.symbol).toBe(r.meta.symbol)
    expect(pf.values.rule_id).toBe(e.id)
    expect(pf.values.txn_date).toBe(TODAY)
    expect(pf.extra.setup).toBeTruthy()
  })
})

describe('tax settings form', () => {
  it('round-trips and only sends what changed', () => {
    const f = settingsFormFrom(SETTINGS)
    expect(f).toEqual({ stcg: '20', ltcg: '12.5', exemption: '125000', cess: '4', surcharge: '0', holding_months: '12' })
    expect(validateSettingsForm(f, SETTINGS).body).toEqual({})
    expect(validateSettingsForm({ ...f, ltcg: '13' }, SETTINGS).body).toEqual({ ltcg_rate_bp: 1300 })
    expect(validateSettingsForm({ ...f, exemption: '1,00,000' }, SETTINGS).body).toEqual({ ltcg_exemption_paise: 10_000_000 })
  })
  it('refuses rates above 60 percent and junk', () => {
    const f = settingsFormFrom(SETTINGS)
    expect(validateSettingsForm({ ...f, stcg: '61' }, SETTINGS).errors.stcg).toMatch(/60/)
    expect(validateSettingsForm({ ...f, cess: 'x' }, SETTINGS).body).toBeNull()
    expect(validateSettingsForm({ ...f, holding_months: '0' }, SETTINGS).errors.holding_months).toBeTruthy()
  })
  it('carry-forward form treats blank as zero', () => {
    expect(validateCarryForm({ stcl: '', ltcl: '' }).body).toEqual({ stcl: 0, ltcl: 0 })
    expect(validateCarryForm({ stcl: '20,000', ltcl: '' }).body).toEqual({ stcl: 20000, ltcl: 0 })
    expect(validateCarryForm({ stcl: '-1', ltcl: '' }).errors.stcl).toBeTruthy()
  })
})

describe('tax working', () => {
  // LIVE.md case 6: STCG 10,000 + STCL 4,000 + LTCG 2,00,000 + LTCL 50,000
  const t: TaxResponse = {
    fy: 2026, fy_label: 'FY 2026-27', settings: SETTINGS, rates_confirmed: false,
    working: { stcg: 10000, stcl: 4000, ltcg: 200000, ltcl: 50000, opening_stcl: 0, opening_ltcl: 0, net_stcg: 6000, net_ltcg: 150000, stcl_absorbed_by_ltcg: 0, exemption_used: 125000, taxable_ltcg: 25000, stcg_tax: 1200, ltcg_tax: 3125, surcharge: 0, cess: 173, total_tax: 4498 },
    closing_carry_forward: { stcl: 0, ltcl: 0 }, intraday_excluded: 0, intraday_gain: null, not_handled: [], notes: [],
  }
  it('walks the steps in order with the server numbers', () => {
    const steps = taxSteps(t)
    expect(steps.map((s) => s.key)).toEqual(['gains', 'setoff', 'cross', 'exemption', 'tax', 'total', 'carry'])
    const flat = Object.fromEntries(steps.flatMap((s) => s.rows.map((r) => [r.label, r.value])))
    expect(flat['Short-term gains']).toBe('\u20b910,000.00')
    expect(flat['Long-term gain left to tax']).toBe('\u20b925,000.00')
    expect(flat['Estimated tax for the year']).toBe('\u20b94,498.00')
    expect(steps[1].rows[0].value).toBe('\u20b96,000.00')
    expect(steps[1].rows[1].value).toBe('\u20b91,50,000.00')
    expect(steps.every((s) => s.rows.every((r) => !/NaN|undefined|null/.test(r.value)))).toBe(true)
  })
  it('only shows carried-in rows when there are some', () => {
    expect(taxSteps(t)[0].rows).toHaveLength(4)
    expect(taxSteps({ ...t, working: { ...t.working, opening_stcl: 20000 } })[0].rows).toHaveLength(6)
  })
})

describe('mode and glossary', () => {
  it('defaults to practice for anything unknown', () => {
    expect(parseMode('live')).toBe('live')
    expect(parseMode('practice')).toBe('practice')
    expect(parseMode(null)).toBe('practice')
    expect(parseMode('x')).toBe('practice')
  })
  it('adds exactly one "Live money and tax" group with every term the screens point at', () => {
    expect(GLOSSARY.filter((g) => g.title === 'Live money and tax')).toHaveLength(1)
    const terms = new Set(GLOSSARY.flatMap((g) => g.terms.map((x) => x.term)))
    for (const k of [
      'Live vs Practice', 'Cost basis (incl. fees)', 'FIFO', 'Short-term vs long-term (12 months)', 'STCG', 'LTCG', 'Exemption (Rs 1.25 lakh)', 'Set-off',
      'Carry-forward', 'STT', 'Financial year', 'Cess', 'Intraday vs delivery', 'Realized vs unrealized', 'Net cash P&L', 'Why prices need refreshing',
    ]) expect(terms.has(k), k).toBe(true)
    expect(GLOSSARY.map((g) => g.title).slice(0, 5)).toEqual(['The basics', 'Protecting your money', 'Patterns the app looks for', 'What the app is telling you', 'Reading the back-test'])
  })
})
