import { useState, type ReactNode } from 'react'
import Help from '../components/lab/Help'
import { safeGet, safeSet } from '../coach/logic'
import { fmtRs, fmtRsSigned, tone } from './live'

/** A rupee amount. `signed` adds a + or minus and green/red for up/down only. */
export function Rs({ v, signed }: { v: number | null | undefined; signed?: boolean }) {
  return <span className={`tnum ${signed ? tone(v) : ''}`}>{signed ? fmtRsSigned(v) : fmtRs(v)}</span>
}

/** A label with the small "?" glossary help next to it. */
export function Term({ children, term }: { children: ReactNode; term: string }) {
  return <span className="term">{children} <Help term={term} /></span>
}

export function FySelect({ value, options, onChange, label = 'Financial year' }: { value: number; options: number[]; onChange: (fy: number) => void; label?: string }) {
  return (
    <label className="fy-select">
      <span className="flabel">{label}</span>
      <select className="select" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {options.map((y) => <option key={y} value={y}>{`FY ${y}-${String((y + 1) % 100).padStart(2, '0')}`}</option>)}
      </select>
    </label>
  )
}

const OPEN_PREFIX = 'entryRadar.live.open.'

/**
 * A card whose body can be folded away. Closed by default; the choice is remembered per section.
 * The body stays mounted while closed, so its data keeps loading and the hint in the title stays current.
 */
export function Collapsible({ id, title, hint, children, defaultOpen = false }: {
  id: string; title: string; hint?: ReactNode; children: ReactNode; defaultOpen?: boolean
}) {
  const [open, setOpen] = useState(() => {
    const saved = safeGet(OPEN_PREFIX + id)
    return saved === '1' ? true : saved === '0' ? false : defaultOpen
  })
  const toggle = (e: { preventDefault: () => void }) => {
    e.preventDefault()
    setOpen((o) => {
      safeSet(OPEN_PREFIX + id, o ? '0' : '1')
      return !o
    })
  }
  return (
    <details className="card collapsible" open={open} data-collapsible={id}>
      <summary onClick={toggle} aria-expanded={open}>
        <h2>{title}</h2>
        {hint != null && <span className="collapse-hint">{hint}</span>}
      </summary>
      <div className="collapse-body">{children}</div>
    </details>
  )
}
