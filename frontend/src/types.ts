// Mirrors the AnalysisResult contract in PLAN.md. Every nullable field is typed nullable.

export type FlagType =
  | 'IGNITION'
  | 'QUIET_BASE'
  | 'FLUSH'
  | 'LOW_DELIVERY_SPIKE'
  | 'BULK_BUY'
  | 'PUMP_FADE'
  | 'CEILING_REJECT'

export type MarketState = 'NEUTRAL' | 'QUIET_BASE' | 'FLUSH' | 'IGNITION' | 'FADING' | 'CAMPAIGN'
export type Stance = 'WAIT' | 'STARTER' | 'BUY_TRIGGERED' | 'SELL_ZONE'
export type EntryStatus = 'live' | 'waiting' | 'not_applicable'
export type ExitReason = 'target' | 'stop' | 'trail' | 'time'
export type RiskLabel = 'Low' | 'Elevated' | 'High' | 'Extreme'

export interface Meta {
  symbol: string
  source: 'yahoo' | 'csv'
  start: string
  end: string
  n_days: number
  has_ohlc: boolean
  has_volume: boolean
  has_delivery: boolean
  has_deals: boolean
  warnings: string[]
}

export interface Bar {
  date: string
  open: number | null
  high: number | null
  low: number | null
  close: number
  volume: number | null
  delivery_pct: number | null
  bulk_cr: number | null
  ma20: number | null
  ma50: number | null
  vol_ratio: number | null
  dd20: number | null
}

export interface Swing {
  direction: 'up' | 'down'
  start_date: string
  start_px: number
  end_date: string
  end_px: number
  pct: number
  days: number
}

export interface Flag {
  date: string
  type: FlagType
  severity: number
  title: string
  detail: string
  price: number | null
}

export interface Level {
  price: number
  touches: number
  label: string
}

export interface Levels {
  support: Level[]
  resistance: Level[]
  ceiling: { price: number; label: string } | null
}

export interface TimelineRow {
  date: string
  buy_lo: number | null
  buy_hi: number | null
  sell_lo: number | null
  sell_hi: number | null
  stop: number | null
  state: MarketState
}

export interface Current {
  date: string
  close: number
  dd20: number | null
  vol_ratio: number | null
  state: MarketState
  stance: Stance
  headline: string
}

export interface BacktestStats {
  n: number
  win_rate: number | null
  median_ret: number | null
  avg_ret: number | null
  worst: number | null
  horizon_days: number
  thin: boolean
}

export interface Entry {
  id: string
  name: string
  rule: string
  trigger_price: number | null
  stop: number | null
  size: string
  status: EntryStatus
  needs: string[]
  backtest: BacktestStats | null
}

export interface Exit {
  id: string
  name: string
  rule: string
  targets: number[]
}

export interface Plan {
  entries: Entry[]
  exits: Exit[]
  stop_rule: string | null
  time_stop_days: number | null
}

export interface Trade {
  rule: string
  entry_date: string
  entry_px: number
  exit_date: string
  exit_px: number
  ret_pct: number
  exit_reason: ExitReason
}

export interface RiskComponent {
  name: string
  value: string
  points: number
}

export interface Risk {
  score: number
  label: RiskLabel
  components: RiskComponent[]
}

export interface Narrative {
  summary: string
  bullets: string[]
  caveats: string[]
  model: string | null
  verified: boolean
}

export interface AnalysisResult {
  meta: Meta
  series: Bar[]
  swings: Swing[]
  flags: Flag[]
  levels: Levels
  timeline: TimelineRow[]
  current: Current
  plan: Plan
  backtest: { trades: Trade[] }
  risk: Risk
  narrative: Narrative | null
  /** Id of the saved copy in History. Null when saving was off or the database was unavailable. */
  analysis_id?: string | null
}

export interface HealthInfo {
  ica_configured: boolean
  model: string
}

export interface ResolveInfo {
  input: string
  yahoo_symbol: string
}

export interface AnalyzeForm {
  symbol?: string
  file?: File | null
  start?: string
  end?: string
  narrate: boolean
  /** Save the run to History. Defaults to true. */
  save?: boolean
}

// ---------- persistence: history, watchlist, practice journal ----------

/** Light row for the History list (no price series). */
export interface AnalysisSummary {
  id: string
  symbol: string
  source: 'yahoo' | 'csv'
  range_start: string
  range_end: string
  n_days: number
  last_close: number
  stance: Stance
  state: MarketState
  risk_score: number
  risk_label: RiskLabel
  has_delivery: boolean
  has_deals: boolean
  narrated: boolean
  created_at: string
}

export interface WatchlistLatest {
  analysis_id: string
  as_of: string
  last_close: number
  stance: Stance
  state: MarketState
  risk_score: number
  risk_label: RiskLabel
  analyzed_at: string
}

/** The latest close fetched by "Refresh all" (separate from the saved analysis). */
export interface WatchlistQuote {
  price: number
  as_of: string
  source: string
  fetched_at: string
}

export interface WatchlistItem {
  id: string
  symbol: string
  note: string | null
  created_at: string
  latest: WatchlistLatest | null
  quote: WatchlistQuote | null
}

export interface WatchlistRefreshResult {
  symbol: string
  ok: boolean
  message: string
}

/** Why a practice trade was closed. The first four match the back-test; 'manual' is the learner's own choice. */
export type JournalExitReason = ExitReason | 'manual'
export type TradeStatus = 'open' | 'closed'

/** A pretend ("paper") trade from the practice journal. Named PracticeTrade because `Trade` is the back-test row. */
export interface PracticeTrade {
  id: string
  symbol: string
  analysis_id: string | null
  rule_id: string | null
  setup: Record<string, unknown> | null
  entry_date: string
  entry_price: number
  stop_price: number | null
  target_price: number | null
  quantity: number | null
  status: TradeStatus
  exit_date: string | null
  exit_price: number | null
  exit_reason: JournalExitReason | null
  notes: string | null
  created_at: string
  updated_at: string
  ret_pct: number | null
  pnl: number | null
  last_close: number | null
  last_close_as_of: string | null
  held_days: number | null
}

export interface TradeSummary {
  open_n: number
  closed_n: number
  wins: number
  win_rate: number | null
  median_ret: number | null
  avg_ret: number | null
  worst: number | null
}

export interface NewTradeBody {
  symbol: string
  entry_date: string
  entry_price: number
  stop_price?: number | null
  target_price?: number | null
  quantity?: number | null
  rule_id?: string | null
  analysis_id?: string | null
  setup?: Record<string, unknown> | null
  notes?: string | null
}

export interface CloseTradeBody {
  exit_date: string
  exit_price: number
  exit_reason: JournalExitReason
  notes?: string | null
}

export interface PatchTradeBody {
  stop_price?: number | null
  target_price?: number | null
  notes?: string | null
}

// ---------- Backtest Lab (POST /api/backtest/lab), see BACKTEST.md ----------
export type LabStopMode = 'rule' | 'fixed' | 'none'
export type LabTargetsMode = 'resistance' | 'fixed'
export type LabSplitVerdict = 'similar' | 'weaker_later' | 'stronger_later' | 'too_few'

/** The price rows the lab needs. Extra fields on a Bar are not sent. */
export interface LabSeriesRow {
  date: string
  open: number | null
  high: number | null
  low: number | null
  close: number
  volume: number | null
  delivery_pct: number | null
  bulk_cr: number | null
}

export interface LabExits {
  stop_mode: LabStopMode
  fixed_stop_pct: number
  /** 0 = off. */
  trail_pct: number
  time_stop_days: number
  targets_mode: LabTargetsMode
  target_steps_pct: number[]
}

export interface LabCosts {
  brokerage_pct: number
  slippage_pct: number
}

export interface LabSettings {
  rules: string[]
  exits: LabExits
  costs: LabCosts
  position_frac: number
  entry_overrides?: Record<string, number>
  include_luck_check: boolean
  include_sensitivity: boolean
}

export interface LabRequest extends LabSettings {
  series: LabSeriesRow[]
}

/** Return fields are PERCENT. max_drawdown_pct, time_in_market_pct and total_return_pct are null outside the whole-portfolio summary. */
export interface LabStats {
  n: number
  wins: number
  win_rate: number | null
  median_ret: number | null
  avg_ret: number | null
  best: number | null
  worst: number | null
  avg_win: number | null
  avg_loss: number | null
  expectancy: number | null
  profit_factor: number | null
  max_drawdown_pct: number | null
  time_in_market_pct: number | null
  total_return_pct: number | null
  thin: boolean
}

export interface LabTrade {
  rule: string
  entry_date: string
  entry_px: number | null
  exit_date: string
  exit_px: number | null
  gross_ret_pct: number | null
  cost_pct: number | null
  ret_pct: number | null
  exit_reason: string
  days_held: number | null
  taken: boolean
  skipped_reason: string | null
}

export interface LabEquityRow {
  date: string
  strategy: number | null
  buy_hold: number | null
  drawdown_pct: number | null
}

export interface LabSplit {
  boundary_date: string | null
  earlier: LabStats | null
  later: LabStats | null
  verdict: LabSplitVerdict
  message: string
}

export interface LabLuck {
  runs: number
  rule_mean_ret: number | null
  random_median_mean_ret: number | null
  percentile: number
  message: string
}

export interface LabSensitivityCell {
  x: number
  y: number
  n: number
  median_ret: number | null
  win_rate: number | null
}

export interface LabSensitivity {
  x_label: string
  x_values: number[]
  y_label: string
  y_values: number[]
  cells: LabSensitivityCell[]
  stable: boolean
  message: string
}

export interface LabUnavailable {
  rule: string
  needs: string[]
}

export interface LabResult {
  settings: Partial<LabSettings>
  is_default: boolean
  window: { start: string; end: string; n_days: number }
  unavailable: LabUnavailable[]
  summary: LabStats
  by_rule: Record<string, LabStats>
  trades: LabTrade[]
  equity: LabEquityRow[]
  split: LabSplit | null
  luck_check: LabLuck | null
  sensitivity: LabSensitivity | null
  warnings: string[]
  notes: string[]
}

// ---------- Coach (POST /api/coach), see COACH.md ----------
export type CoachKind = 'analysis' | 'lab'

export interface NoteNumber {
  label: string
  value: string
  meaning: string
}

export interface NoteChapter {
  date: string
  text: string
}

export interface NoteQuiz {
  question: string
  answer: string
}

/** One piece of learning commentary. `origin` says whether the AI or a fixed template wrote it. */
export interface Note {
  id: string
  origin: 'ai' | 'template'
  headline: string
  body: string
  numbers: NoteNumber[]
  story: NoteChapter[]
  takeaway: string
  quiz: NoteQuiz | null
  terms: string[]
}

/** Pretend-money arithmetic computed by the backend. Any field can be null. */
export interface WorkedExample {
  currency: string
  budget: number | null
  fraction_label: string | null
  per_trade: number | null
  rule_id: string | null
  entry_price: number | null
  shares: number | null
  cost: number | null
  stop_price: number | null
  loss_if_stop: number | null
  loss_pct_of_budget: number | null
  target_price: number | null
  gain_if_target: number | null
  gain_pct_of_budget: number | null
  reward_to_risk: number | null
  note: string | null
}

export interface CoachResponse {
  kind: CoachKind
  source: 'ai' | 'template' | 'mixed'
  model: string | null
  generated_for: { symbol: string | null; as_of: string | null }
  notes: Record<string, Note>
  warnings: string[]
  worked_example: WorkedExample | null
}

export interface HourlyPoint {
  label: string
  price: number | null
}
export interface HourlySwing {
  session: string
  open: number
  points: HourlyPoint[]
  change_pct: number | null
  complete: boolean
}
export interface HourlyResult {
  symbol: string
  ok: boolean
  message: string
  data: HourlySwing | null
}

// ---------- chart patterns ----------
export type PatternStatus = 'forming' | 'broke_up' | 'broke_down' | 'confirmed'
export interface PatternPoint { date: string; price: number }
export interface PatternLine { role: string; label: string; start: PatternPoint; end: PatternPoint }
export interface PatternMarker extends PatternPoint { label: string; kind: 'high' | 'low' }
export interface ChartPattern {
  id: string
  name: string
  status: PatternStatus
  status_label: string
  family: 'trend' | 'reversal'
  band: boolean
  converging: boolean
  start_date: string
  end_date: string
  sessions: number
  touches: number
  lines: PatternLine[]
  markers: PatternMarker[]
  touch_points: PatternPoint[]
  levels: Record<string, number>
}
export interface PatternGuideItem {
  id: string
  lean: 'up' | 'down' | 'either'
  lean_label: string
  headline: string
  shape: string
  reading: string
  change: string
}
export interface PatternCommentary { headline: string; body: string; watch: string[]; caveat: string }
/** A pattern that was forming a few sessions ago and has since closed beyond one of its lines. */
export interface RecentBreak {
  id: string
  name: string
  family: 'trend' | 'reversal'
  direction: 'up' | 'down'
  break_date: string
  level: number
  level_now: number
  close_at_break: number
  sessions_ago: number
  move_since_pct: number
  back_inside: boolean
  pattern_sessions: number
  pattern: ChartPattern
}
export interface PatternsResponse {
  symbol: string | null
  as_of: string
  patterns: ChartPattern[]
  recent_break?: RecentBreak | null
  guide: PatternGuideItem[]
  commentary: PatternCommentary
  source: 'ai' | 'template'
  model?: string | null
  warnings: string[]
}

// ---------- screener ----------
export interface ScreenerMetric { id: string; label: string; kind: 'number' | 'stage' | 'sector'; unit: string; meaning: string }
export interface ScreenerCondition { metric: string; op: string; value: number | number[] | string | string[] }
export interface ScreenerSpec {
  universe: { kind: 'top'; size: number } | { kind: 'index'; index: string } | { kind: 'list'; symbols: string[] }
  conditions: ScreenerCondition[]
  sort: { metric: string; dir: 'asc' | 'desc' }
  limit: number
}
export interface ScreenerRow {
  symbol: string
  name: string
  as_of: string | null
  price: number | null
  change_1d_pct: number | null
  change_5d_pct: number | null
  change_1m_pct: number | null
  change_3m_pct: number | null
  change_6m_pct: number | null
  rsi14: number | null
  from_52w_high_pct: number | null
  from_52w_low_pct: number | null
  vol_ratio: number | null
  vs_ma50_pct: number | null
  vs_ma200_pct: number | null
  rs_score: number | null
  market_cap_cr: number | null
  stage: string | null
  sector: string | null
  tv_symbol: string | null
  is_bank: boolean
}
export interface ScreenerInterpretation {
  title: string
  summary: string
  spec: ScreenerSpec
  chips: { metric: string; text: string }[]
  unsupported: string[]
  source: 'ai' | 'manual'
}
export interface UniverseNote { label: string; source: string; fetched_on: string | null; stale: boolean }
export interface ScreenerResult extends ScreenerInterpretation {
  run_id?: string | null
  prices_used?: boolean
  universe_note?: UniverseNote
  notes?: string[]
  matched: number
  screened: number
  requested: number
  as_of: string | null
  rows: ScreenerRow[]
}
export interface ScreenerInfo { metrics: ScreenerMetric[]; examples: string[]; ai: boolean; universe_sizes: number[]; stages: string[]; sectors?: string[]; indexes?: { id: string; label: string }[] }

/** One row of the saved-screens list. */
export interface SavedScreen {
  id: string
  prompt: string | null
  title: string
  source: 'ai' | 'manual'
  universe_label: string
  matched: number
  screened: number
  requested: number
  n_symbols: number
  prices_used: boolean
  as_of: string | null
  created_at: string
}
export interface SavedScreenFull extends SavedScreen { response: ScreenerResult }

// ---------- signals ----------
export type SignalStatus = 'pending' | 'open' | 'closed'
export interface SignalPosition { qty: number; cost: number; risk_at_stop: number | null; risk_pct: number | null }
export interface ScanSignal {
  symbol: string
  name: string | null
  rule_id: string
  rule_name: string
  signal_date: string
  ref_price: number
  stop: number | null
  targets: number[]
  ceiling: number | null
  bt_n: number
  bt_win_rate: number | null
  bt_thin: boolean
  from?: string
  position: SignalPosition
}
export interface ScanResult {
  scanned: number
  skipped: number
  requested: number
  as_of: string | null
  notes: string[]
  recorded: { new: number; already_recorded: number; updated_checked: number; updated_closed: number; updated_failed: number }
  amount: number
  scope: string
  signals: ScanSignal[]
  disclaimer: string
}
export interface LedgerSignal extends Omit<ScanSignal, 'from'> {
  id: string
  status: SignalStatus
  entry_date: string | null
  entry_price: number | null
  exit_date: string | null
  exit_price: number | null
  exit_reason: string | null
  ret_pct: number | null
  last_close: number | null
  last_date: string | null
  created_at: string
}
export interface SignalStats { n: number; wins: number; win_rate: number | null; avg_ret: number | null; median_ret: number | null; worst: number | null; best: number | null; enough: boolean; needed: number }
export interface Ledger { items: LedgerSignal[]; stats: SignalStats; disclaimer: string }
