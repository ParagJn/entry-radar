import type { ScanSignal } from './types'

export const AMOUNT_KEY = 'entry-radar.signal-amount'
export const DEFAULT_AMOUNT = 20_000
export const MIN_AMOUNT = 1_000
export const MAX_AMOUNT = 100_000_000

/** A rupee amount typed by a person ("20,000", "₹ 50000", "1.5L" is NOT accepted) -> a number in range, or null. */
export function parseAmount(raw: string): number | null {
  const t = raw.replace(/[\s\u20b9]/g, '')
  // Plain digits, or digits grouped with commas ("20,000" or the Indian "1,00,000"), then an optional paise part. A stray comma is a typo.
  if (!/^(\d+|\d{1,3}(,\d{2,3})+)(\.\d{1,2})?$/.test(t)) return null
  return finish(Number(t.replace(/,/g, '')))
}

function finish(n: number): number | null {
  return Number.isFinite(n) && n >= MIN_AMOUNT && n <= MAX_AMOUNT ? n : null
}

export function readAmount(): number {
  try {
    const v = Number(localStorage.getItem(AMOUNT_KEY))
    return Number.isFinite(v) && v >= MIN_AMOUNT && v <= MAX_AMOUNT ? v : DEFAULT_AMOUNT
  } catch {
    return DEFAULT_AMOUNT
  }
}
export function saveAmount(n: number): void {
  try { localStorage.setItem(AMOUNT_KEY, String(n)) } catch { /* private window: the amount just is not remembered */ }
}

/** "0.18" -> "18%". null when there is nothing to say. */
export const winPct = (v: number | null): string => (v == null ? '\u2013' : `${Math.round(v * 100)}%`)

/** How much weight to put on a rule's back-test: plain words, so a thin sample is never read as a track record. */
export function evidence(s: { bt_n: number; bt_win_rate: number | null; bt_thin: boolean }): { text: string; tone: 'thin' | 'ok' | 'none' } {
  if (!s.bt_n) return { text: 'No past trades to judge by', tone: 'none' }
  const w = winPct(s.bt_win_rate)
  return s.bt_thin
    ? { text: `Won ${w} of ${s.bt_n} past trade${s.bt_n === 1 ? '' : 's'}. Too few to rely on.`, tone: 'thin' }
    : { text: `Won ${w} of ${s.bt_n} past trades.`, tone: 'ok' }
}

export const EXIT_WORDS: Record<string, string> = { stop: 'Stop hit', trail: 'Trailing stop', target: 'Targets reached', time: 'Time limit' }

/** A plain-text copy of the sheet for pasting into notes. */
export function sheetText(rows: ScanSignal[], asOf: string | null): string {
  const head = `Signals as of ${asOf ?? 'the latest close'}. Rules only, not advice. No orders are placed by the app.`
  const body = rows.map((s) => {
    const p = s.position
    return [`${s.symbol.replace(/\.NS$/, '')}  ${s.rule_id} ${s.rule_name}`, `  price ${s.ref_price}, stop ${s.stop ?? 'none'}, targets ${s.targets.join('/') || 'none'}`,
      p.qty > 0 ? `  ${p.qty} shares for about ${Math.round(p.cost)}${p.risk_at_stop != null ? `, about ${Math.round(p.risk_at_stop)} lost if the stop is hit` : ''}` : '  amount too small for one share'].join('\n')
  })
  return [head, '', ...body].join('\n') + '\n'
}
