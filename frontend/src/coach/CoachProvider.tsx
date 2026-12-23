import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { coachRequest } from '../api'
import type { AnalysisResult, CoachKind, CoachResponse, LabResult } from '../types'
import { LOADING, peek, subscribe, type Snapshot } from './coachStore'
import { loadEnabled, saveEnabled } from './logic'

/** What the learner is told, quietly, when the live notes could not be used. */
export interface StandardInfo { warning: string | null }

interface CoachCtx {
  enabled: boolean
  setEnabled: (on: boolean) => void
  /** Scopes call this so the top bar can show the quiet "standard explanations" chip. Null clears it. */
  report: (kind: CoachKind, info: StandardInfo | null) => void
  standard: StandardInfo | null
}

// Without a provider (existing tests, other pages) the coach is simply off.
const CoachContext = createContext<CoachCtx>({ enabled: false, setEnabled: () => {}, report: () => {}, standard: null })

export const useCoach = (): CoachCtx => useContext(CoachContext)

/** Holds the on/off switch (default ON, remembered in localStorage, safe if storage throws). */
export function CoachProvider({ children, initialEnabled }: { children?: ReactNode; initialEnabled?: boolean }) {
  const [enabled, setOn] = useState<boolean>(() => initialEnabled ?? loadEnabled())
  const [reports, setReports] = useState<Partial<Record<CoachKind, StandardInfo>>>({})

  const setEnabled = useCallback((on: boolean) => {
    setOn(on)
    saveEnabled(on)
  }, [])
  const report = useCallback((kind: CoachKind, info: StandardInfo | null) => {
    setReports((r) => {
      if ((r[kind] ?? null) === info || (!r[kind] && !info)) return r
      const next = { ...r }
      if (info) next[kind] = info
      else delete next[kind]
      return next
    })
  }, [])

  const standard = useMemo<StandardInfo | null>(() => {
    const all = Object.values(reports)
    if (!enabled || all.length === 0) return null
    return { warning: all.map((x) => x.warning).find((w) => !!w) ?? null }
  }, [reports, enabled])

  const value = useMemo(() => ({ enabled, setEnabled, report, standard }), [enabled, setEnabled, report, standard])
  return <CoachContext.Provider value={value}>{children}</CoachContext.Provider>
}

// ---------- scope: one request per result, shared by every note placed under it ----------
export interface ScopeValue {
  state: 'off' | 'loading' | 'ready' | 'failed'
  response: CoachResponse | null
}
const OFF: ScopeValue = { state: 'off', response: null }
const ScopeContext = createContext<ScopeValue>(OFF)
export const useScope = (): ScopeValue => useContext(ScopeContext)

export function CoachScope({
  kind, analysis, lab, tries, children,
}: { kind: CoachKind; analysis: AnalysisResult | null; lab?: LabResult | null; tries?: number | null; children?: ReactNode }) {
  const { enabled, report } = useCoach()
  const key: object | null = kind === 'lab' ? (lab && analysis ? lab : null) : analysis
  const active = enabled && key != null

  const latest = useRef({ kind, analysis, lab, tries })
  latest.current = { kind, analysis, lab, tries }

  const [seen, setSeen] = useState<{ key: object; snap: Snapshot } | null>(null)
  useEffect(() => {
    if (!active || !key) return
    return subscribe(
      key,
      (signal) => {
        const l = latest.current
        if (!l.analysis) return Promise.reject(new Error('no analysis'))
        return coachRequest(l.kind, l.analysis, l.lab, l.tries, signal)
      },
      (snap) => setSeen({ key, snap }),
    )
  }, [active, key])

  // Never show notes that belong to a previous result.
  const snap: Snapshot | null = active && key ? (seen && seen.key === key ? seen.snap : peek(key) ?? LOADING) : null
  const value = useMemo<ScopeValue>(() => (snap ? { state: snap.state, response: snap.response } : OFF), [snap])

  const standard =
    snap && (snap.state === 'failed' || (snap.state === 'ready' && snap.response?.source === 'template'))
      ? { warning: snap.response?.warnings?.[0] ?? null }
      : null
  const warning = standard?.warning ?? null
  const isStandard = standard != null
  useEffect(() => {
    report(kind, isStandard ? { warning } : null)
    return () => report(kind, null)
  }, [kind, isStandard, warning, report])

  return <ScopeContext.Provider value={value}>{children}</ScopeContext.Provider>
}
