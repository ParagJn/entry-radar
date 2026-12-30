import { describe, expect, it } from 'vitest'
import { evidence, parseAmount, sheetText, winPct, MAX_AMOUNT, MIN_AMOUNT } from './signals'
import type { ScanSignal } from './types'

describe('parseAmount', () => {
  it('reads what a person types, with commas, spaces and the rupee sign', () => {
    expect(parseAmount('20,000')).toBe(20000)
    expect(parseAmount(' \u20b9 50000 ')).toBe(50000)
    expect(parseAmount('1,00,000')).toBe(100000)
    expect(parseAmount('2500.50')).toBe(2500.5)
  })
  it('refuses anything out of range, negative, blank or not a plain number', () => {
    for (const bad of ['', ' ', 'abc', '20k', '1.5L', '-5000', '999', '100000001', '1e5', '20000.123', '20000,', 'NaN', 'Infinity', '0x10'])
      expect(parseAmount(bad), bad).toBeNull()
    expect(parseAmount(String(MIN_AMOUNT))).toBe(MIN_AMOUNT)
    expect(parseAmount(String(MAX_AMOUNT))).toBe(MAX_AMOUNT)
  })
})

describe('evidence', () => {
  it('never lets a thin back-test read like a track record', () => {
    expect(evidence({ bt_n: 4, bt_win_rate: 0.25, bt_thin: true })).toEqual({ text: 'Won 25% of 4 past trades. Too few to rely on.', tone: 'thin' })
    expect(evidence({ bt_n: 1, bt_win_rate: 1, bt_thin: true }).text).toContain('1 past trade.')
    expect(evidence({ bt_n: 11, bt_win_rate: 0.182, bt_thin: false })).toEqual({ text: 'Won 18% of 11 past trades.', tone: 'ok' })
    expect(evidence({ bt_n: 0, bt_win_rate: null, bt_thin: true }).tone).toBe('none')
  })
  it('formats a win rate', () => {
    expect(winPct(0.5)).toBe('50%')
    expect(winPct(null)).toBe('\u2013')
  })
})

describe('sheetText', () => {
  const s = (o: Partial<ScanSignal> = {}): ScanSignal => ({
    symbol: 'AMBUJACEM.NS', name: 'Ambuja', rule_id: 'E1', rule_name: 'Support starter', signal_date: '2026-12-30', ref_price: 327.7, stop: 313.99,
    targets: [341, 348.05, 368], ceiling: null, bt_n: 4, bt_win_rate: 0.25, bt_thin: true, position: { qty: 61, cost: 19989.7, risk_at_stop: 836.31, risk_pct: 4.2 }, ...o,
  })
  it('writes a plain copy that says it is not advice and that no order is placed', () => {
    const t = sheetText([s()], '2026-12-30')
    expect(t).toContain('not advice')
    expect(t).toContain('No orders are placed')
    expect(t).toContain('AMBUJACEM  E1 Support starter')
    expect(t).toContain('61 shares for about 19990')
    expect(t).not.toMatch(/\bbuy now\b|\bsell now\b|\byou should\b/i)
  })
  it('copes with no stop, no targets and an amount too small for one share', () => {
    const t = sheetText([s({ stop: null, targets: [], position: { qty: 0, cost: 0, risk_at_stop: null, risk_pct: null } })], null)
    expect(t).toContain('stop none')
    expect(t).toContain('targets none')
    expect(t).toContain('too small for one share')
    expect(t).toContain('the latest close')
  })
})
