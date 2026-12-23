import type { CoachKind } from '../types'

/** Every coach section id, by kind. Mirrors COACH.md; the backend returns a note for each of these. */
export const ANALYSIS_IDS = [
  'verdict', 'chart_story', 'chart_reading', 'swing_map', 'risk', 'delivery_deals', 'position_size', 'entries',
  'entry_E1', 'entry_E2', 'entry_E3', 'entry_E4', 'exits', 'trade_log',
] as const
export const LAB_IDS = ['lab_numbers', 'lab_equity', 'lab_costs', 'lab_trades', 'lab_real'] as const
export const ALL_IDS = [...ANALYSIS_IDS, ...LAB_IDS] as const

export type SectionId = (typeof ALL_IDS)[number]

const ID_SET: ReadonlySet<string> = new Set(ALL_IDS)
export const isSectionId = (id: string): id is SectionId => ID_SET.has(id)

export const kindOfId = (id: SectionId): CoachKind => (id.startsWith('lab_') ? 'lab' : 'analysis')

/** Where each note is placed. Documentation that a test keeps honest: every id has exactly one home. */
export const PLACEMENT: Record<SectionId, string> = {
  verdict: 'App.tsx: directly under the Verdict strip',
  chart_story: 'App.tsx: directly under the main chart',
  chart_reading: 'App.tsx: under the chart story',
  swing_map: 'App.tsx: coach row under the swing / delivery / risk grid',
  risk: 'App.tsx: coach row under the swing / delivery / risk grid',
  delivery_deals: 'App.tsx: coach row, only when the delivery / deals card is shown',
  position_size: 'App.tsx: above the Entry rules table (holds the worked example)',
  entries: 'App.tsx: above the Entry rules table',
  entry_E1: 'Tables.tsx: expandable row under rule E1',
  entry_E2: 'Tables.tsx: expandable row under rule E2',
  entry_E3: 'Tables.tsx: expandable row under rule E3',
  entry_E4: 'Tables.tsx: expandable row under rule E4',
  exits: 'Tables.tsx: bottom of the Exit rules card',
  trade_log: 'Tables.tsx: bottom of the Back-test trade log card',
  lab_numbers: 'LabTab.tsx: under the stat cards',
  lab_equity: 'LabTab.tsx: under the money-over-time chart',
  lab_costs: 'LabTab.tsx: under the warnings, before the stat cards',
  lab_trades: 'lab/Results.tsx: under the "Every trade" heading',
  lab_real: 'lab/Honesty.tsx: top of "Is this real?"',
}
