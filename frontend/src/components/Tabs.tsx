import { createContext, useRef, type KeyboardEvent } from 'react'

export type TabId = 'analyze' | 'signals' | 'patterns' | 'screener' | 'watchlist' | 'history' | 'journal' | 'lab'

export const TABS: { id: TabId; label: string }[] = [
  { id: 'analyze', label: 'Analyze' },
  { id: 'signals', label: 'Signals' },
  { id: 'patterns', label: 'Chart patterns' },
  { id: 'screener', label: 'Screener' },
  { id: 'watchlist', label: 'Watchlist' },
  { id: 'history', label: 'History' },
  { id: 'journal', label: 'Journal' },
  { id: 'lab', label: 'Backtest Lab' },
]

/** Lets deep components (like the entry-rules table) send the learner to another tab. */
export const NavContext = createContext<{ go: (t: TabId) => void }>({ go: () => {} })

export const tabDomId = (t: TabId) => `tab-${t}`
export const panelDomId = (t: TabId) => `panel-${t}`

/** Plain state-based tabs: arrow keys, Home and End move between tabs; only the active tab is in the tab order. */
export default function Tabs({ active, onChange, enabled }: { active: TabId; onChange: (t: TabId) => void; enabled?: Partial<Record<TabId, boolean>> }) {
  const refs = useRef<Partial<Record<TabId, HTMLButtonElement | null>>>({})
  const isOn = (id: TabId) => enabled?.[id] !== false
  const usable = TABS.filter((t) => isOn(t.id))
  const onKey = (e: KeyboardEvent) => {
    const i = Math.max(0, usable.findIndex((t) => t.id === active))
    let n = i
    if (e.key === 'ArrowRight') n = (i + 1) % usable.length
    else if (e.key === 'ArrowLeft') n = (i - 1 + usable.length) % usable.length
    else if (e.key === 'Home') n = 0
    else if (e.key === 'End') n = usable.length - 1
    else return
    e.preventDefault()
    const id = usable[n].id
    onChange(id)
    refs.current[id]?.focus()
  }
  return (
    <nav className="tabs-bar" aria-label="Sections">
      <div className="tabs" role="tablist" aria-label="Entry Radar sections" onKeyDown={onKey}>
        {TABS.map((t) => (
          <button
            key={t.id}
            disabled={!isOn(t.id)}
            title={!isOn(t.id) ? 'Analyze a stock first to unlock this tab.' : undefined}
            ref={(el) => { refs.current[t.id] = el }}
            type="button"
            role="tab"
            id={tabDomId(t.id)}
            aria-selected={active === t.id}
            aria-controls={panelDomId(t.id)}
            tabIndex={active === t.id ? 0 : -1}
            className={`tab ${active === t.id ? 'on' : ''}${!isOn(t.id) ? ' off' : ''}`}
            onClick={() => onChange(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>
    </nav>
  )
}
