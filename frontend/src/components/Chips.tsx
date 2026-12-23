import type { MarketState, Stance } from '../types'
import { STANCE_LABEL, STATE_LABEL } from '../lib'

export function StanceChip({ stance, small }: { stance: Stance; small?: boolean }) {
  return <span className={`stance stance-${stance.toLowerCase()} ${small ? 'stance-sm' : ''}`}>{STANCE_LABEL[stance]}</span>
}

export function StateChip({ state }: { state: MarketState }) {
  return (
    <span className={`chip state-${state.toLowerCase()}`}>
      <span className="chip-dot" aria-hidden />
      {STATE_LABEL[state]}
    </span>
  )
}
