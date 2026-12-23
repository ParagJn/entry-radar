import { useId, useState } from 'react'
import { termMeaning } from '../../glossary'

/** A small "?" button that explains a word in plain English. Opens on hover, focus or press; Escape closes it. */
export default function Help({ term, text }: { term: string; text?: string }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const body = text ?? termMeaning(term)
  if (!body) return null
  return (
    <span className={`help ${open ? 'is-open' : ''}`} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        className="help-btn"
        aria-label={`What is ${term}?`}
        aria-describedby={id}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => { if (e.key === 'Escape') setOpen(false) }}
      >
        ?
      </button>
      <span id={id} role="tooltip" className="help-pop">{body}</span>
    </span>
  )
}
