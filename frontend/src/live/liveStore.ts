// A tiny shared store for the Journal mode (Practice | Live) and for a "I bought this" request that arrives from
// another tab. The mode is remembered in localStorage, but every storage call is guarded: if storage throws, the
// choice simply lives in memory for this visit and the page still renders.
import { useSyncExternalStore } from 'react'
import { safeGet, safeSet } from '../coach/logic'
import { MODE_KEY, parseMode, type BuyFormValues, type BuyExtra, type JournalMode } from './live'

export interface PendingBuy { values: BuyFormValues; extra: BuyExtra }

let mem: JournalMode | null = null
let pending: PendingBuy | null = null
let tick = 0
const subs = new Set<() => void>()

function emit() {
  tick++
  subs.forEach((f) => f())
}
const subscribe = (f: () => void) => {
  subs.add(f)
  return () => { subs.delete(f) }
}

export const getMode = (): JournalMode => mem ?? parseMode(safeGet(MODE_KEY))

export function setMode(m: JournalMode): void {
  mem = m
  safeSet(MODE_KEY, m)
  emit()
}

/** "I bought this": remember the prefill, switch to Live, and let the Journal pick it up when it shows. */
export function requestLiveBuy(p: PendingBuy): void {
  pending = p
  setMode('live')
}

export function takePendingBuy(): PendingBuy | null {
  const p = pending
  pending = null
  return p
}

export const useJournalMode = (): JournalMode => useSyncExternalStore(subscribe, getMode, () => 'practice')
/** Changes whenever the mode or a pending buy request changes. */
export const useStoreTick = (): number => useSyncExternalStore(subscribe, () => tick, () => 0)
