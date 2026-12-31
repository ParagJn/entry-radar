// Shapes of the /api/live responses (see LIVE.md). Money is rupees as the API sends it (at most 2 decimals).
// Every field the UI might lack is nullable on purpose: the screens must never crash on a thin response.

export type TxnSide = 'buy' | 'sell'
export type PlanStatus = 'none' | 'below_stop' | 'near_stop' | 'above_target' | 'ok'
export type BetStatus = 'open' | 'partly_sold' | 'closed'
export type OutcomeLabel = 'winning' | 'losing' | 'flat' | 'unknown'
export type PieceClass = 'short' | 'long' | 'intraday'
export type PriceSource = 'yahoo' | 'manual'

export interface LiveTxn {
  id: string
  symbol: string
  side: TxnSide
  txn_date: string
  quantity: number
  price: number
  fees: number
  stt: number
  amount: number | null
  rule_id: string | null
  analysis_id: string | null
  stop_price: number | null
  target_price: number | null
  setup: Record<string, unknown> | null
  notes: string | null
  created_at: string | null
  updated_at: string | null
}

export interface NewLiveTxnBody {
  symbol: string
  side: TxnSide
  txn_date: string
  quantity: number
  price: number
  fees?: number
  stt?: number
  rule_id?: string | null
  analysis_id?: string | null
  stop_price?: number | null
  target_price?: number | null
  setup?: Record<string, unknown> | null
  notes?: string | null
}

export interface PatchLiveTxnBody {
  txn_date?: string
  quantity?: number
  price?: number
  fees?: number
  stt?: number
  stop_price?: number | null
  target_price?: number | null
  notes?: string | null
}

export interface LiveLot {
  txn_id: string
  buy_date: string
  buy_price: number | null
  qty_bought: number | null
  qty_remaining: number
  unit_cost: number | null
  remaining_cost: number | null
  days_held: number | null
  long_term_on: string | null
  is_long_term_now: boolean
  days_to_long_term: number | null
  rule_id: string | null
  stop: number | null
  target: number | null
  /** The API also sends these two names; either may be present. */
  stop_price?: number | null
  target_price?: number | null
  plan_status: PlanStatus
}

export interface LiveHolding {
  symbol: string
  quantity: number
  avg_cost: number | null
  invested: number | null
  price: number | null
  price_as_of: string | null
  price_source: PriceSource | null
  value: number | null
  unrealized: number | null
  unrealized_pct: number | null
  unrealized_short: number | null
  unrealized_long: number | null
  /** Gain or loss in the latest session: shares held now x (latest close - the close before it). Null when there is no honest figure. */
  day_change: number | null
  day_change_pct: number | null
  prev_close: number | null
  prev_close_as_of: string | null
  oldest_buy_date: string | null
  lots: LiveLot[]
}

export interface HoldingsTotals {
  invested: number | null
  value: number | null
  unrealized: number | null
  unrealized_pct: number | null
  value_known: boolean
  /** Only given when every holding has a day change. */
  day_change: number | null
  day_change_pct: number | null
  day_known: boolean
}

export interface HoldingsResponse {
  as_of: string | null
  holdings: LiveHolding[]
  totals: HoldingsTotals
}

export interface LiveBet {
  txn_id: string
  symbol: string
  buy_date: string
  buy_price: number | null
  qty_bought: number
  qty_remaining: number
  qty_sold: number
  status: BetStatus
  rule_id: string | null
  plan: { stop: number | null; target: number | null }
  realized_gain: number | null
  unrealized_gain: number | null
  total_gain: number | null
  total_return_pct: number | null
  days_held: number | null
  outcome_label: OutcomeLabel
}

export interface RealizedPiece {
  sell_txn_id: string
  buy_txn_id: string
  symbol: string
  qty: number
  buy_date: string
  buy_price: number | null
  sell_date: string
  sell_price: number | null
  days_held: number | null
  class: PieceClass
  cost: number | null
  proceeds: number | null
  gain: number | null
  net_cash_pnl: number | null
}

export interface RealizedTotals {
  short_gain: number | null
  long_gain: number | null
  intraday_gain: number | null
  gross_gain: number | null
  fees_paid: number | null
  stt_paid: number | null
  net_cash_pnl: number | null
}

export interface RealizedResponse {
  fy: number
  fy_label: string
  pieces: RealizedPiece[]
  totals: RealizedTotals
}

/** Settings as stored: rates in basis points (100 bp = 1%), the exemption in paise. */
export interface TaxSettings {
  holding_months: number
  stcg_rate_bp: number
  ltcg_rate_bp: number
  ltcg_exemption_paise: number
  cess_bp: number
  surcharge_bp: number
  confirmed_on: string | null
}

export interface TaxWorking {
  stcg: number
  stcl: number
  ltcg: number
  ltcl: number
  opening_stcl: number
  opening_ltcl: number
  net_stcg: number
  net_ltcg: number
  stcl_absorbed_by_ltcg: number
  exemption_used: number
  taxable_ltcg: number
  stcg_tax: number
  ltcg_tax: number
  surcharge: number
  cess: number
  total_tax: number
  /** The server's own plain-English steps. Optional and not used for layout: the screen builds its steps from the numbers. */
  steps?: string[]
}

export interface TaxResponse {
  fy: number
  fy_label: string
  settings: TaxSettings
  rates_confirmed: boolean
  working: TaxWorking
  closing_carry_forward: { stcl: number; ltcl: number }
  intraday_excluded: number
  intraday_gain: number | null
  not_handled: string[]
  notes: string[]
}

export interface SettingsPutBody {
  holding_months?: number
  stcg_rate_bp?: number
  ltcg_rate_bp?: number
  ltcg_exemption_paise?: number
  cess_bp?: number
  surcharge_bp?: number
  confirm?: boolean
}

export interface SettingsResponse extends TaxSettings {
  rates_confirmed: boolean
}

export interface LiveSummary {
  invested: number | null
  value: number | null
  unrealized: number | null
  unrealized_pct: number | null
  value_known: boolean
  realized_fy: number | null
  est_tax_fy: number | null
  net_after_tax_fy: number | null
  open_bets: number
  closed_bets: number
  rates_confirmed: boolean
}

export interface PriceRefreshResult {
  symbol: string
  ok: boolean
  price: number | null
  as_of: string | null
  message: string | null
}
