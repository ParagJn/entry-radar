import { useEffect, useId, useState, type ReactNode } from 'react'
import { termMeaning } from '../glossary'
import type { Note } from '../types'
import ErrorBoundary from '../components/ErrorBoundary'
import { useCoach, useScope } from './CoachProvider'
import { staticNote } from './coachStatic'
import { attribution, chapterDate, hasDetails, loadOpen, saveOpen, sortStory } from './logic'
import { isSectionId, type SectionId } from './sections'

function Badge() {
  return (
    <span className="coach-badge">
      <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden>
        <path d="M2.5 3.5h11a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1H8l-3 2.5V11.5H2.5a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1z" fill="currentColor" />
      </svg>
      Coach
    </span>
  )
}

/** Opens the matching group in the "Learn the words" glossary and scrolls to the term. Returns false when it is not on the page. */
export function openInGlossary(term: string): boolean {
  if (typeof document === 'undefined') return false
  const rows = Array.from(document.querySelectorAll<HTMLElement>('[data-term]'))
  const el = rows.find((r) => r.getAttribute('data-term') === term)
  if (!el) return false
  const group = el.closest('details')
  if (group) group.open = true
  try {
    el.scrollIntoView({ block: 'center', behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  } catch {
    /* scrolling is a nicety */
  }
  el.classList.add('glossary-hit')
  window.setTimeout(() => el.classList.remove('glossary-hit'), 2200)
  return true
}

function Terms({ terms }: { terms: string[] }) {
  const [picked, setPicked] = useState<string | null>(null)
  const known = terms.filter((t) => termMeaning(t))
  if (terms.length === 0) return null
  const meaning = picked ? termMeaning(picked) : ''
  return (
    <div className="coach-terms">
      <h4>Words in this note</h4>
      <ul className="coach-term-list">
        {terms.map((t) =>
          known.includes(t) ? (
            <li key={t}>
              <button type="button" className="coach-term" aria-pressed={picked === t} onClick={() => setPicked((p) => (p === t ? null : t))}>{t}</button>
            </li>
          ) : (
            <li key={t}><span className="coach-term coach-term-plain">{t}</span></li>
          ),
        )}
      </ul>
      {picked && meaning && (
        <p className="coach-def" role="status">
          <strong>{picked}.</strong> {meaning}{' '}
          <button type="button" className="link-btn" onClick={() => openInGlossary(picked)}>Find it in the glossary</button>
        </p>
      )}
    </div>
  )
}

function Quiz({ quiz }: { quiz: NonNullable<Note['quiz']> }) {
  const [shown, setShown] = useState(false)
  const id = useId()
  return (
    <div className="coach-quiz">
      <h4>Check yourself</h4>
      <p className="coach-q">{quiz.question}</p>
      <button type="button" className="btn btn-ghost btn-sm" aria-expanded={shown} aria-controls={id} onClick={() => setShown((s) => !s)}>
        {shown ? 'Hide the answer' : 'Show the answer'}
      </button>
      <p id={id} className="coach-a" hidden={!shown}>{quiz.answer}</p>
    </div>
  )
}

export interface CoachNoteProps {
  /** Section id: keys the remembered open/closed state. */
  id: string
  note: Note
  model?: string | null
  /** Shown after the numbers and story, before the takeaway (worked example, chart legend). */
  children?: ReactNode
  /** No collapse header: used where the surrounding UI already opens and closes the note (entry rows). */
  bare?: boolean
  /** Extra quiet line, e.g. "Still writing a personal note". */
  status?: string | null
}

/** The note itself. Pure presentation: give it a Note and it renders, with no context or network. */
export function CoachNote({ id, note, model = null, children, bare = false, status = null }: CoachNoteProps) {
  const headId = useId()
  const panelId = useId()
  const [open, setOpen] = useState<boolean>(() => (bare ? true : loadOpen(id)))
  const expanded = bare || open
  const toggle = () => {
    const next = !open
    setOpen(next)
    saveOpen(id, next)
  }
  const credit = attribution(note, model)
  const details = hasDetails(note)

  return (
    <aside className={`coach coach-${note.origin}${bare ? ' coach-bare' : ''}`} aria-labelledby={headId} data-coach-id={id}>
      <h3 className="coach-head" id={headId}>
        {bare ? (
          <span className="coach-head-in"><Badge /><span className="coach-title">{note.headline}</span></span>
        ) : (
          <button type="button" className="coach-head-btn" aria-expanded={expanded} aria-controls={panelId} onClick={toggle}>
            <Badge />
            <span className="coach-title">{note.headline}</span>
            <span className="coach-chev" aria-hidden />
            <span className="sr-only">{expanded ? 'Hide this note' : 'Show this note'}</span>
          </button>
        )}
      </h3>
      <div id={panelId} className="coach-panel" hidden={!expanded}>
        {status && <p className="coach-status">{status}</p>}
        {note.body && <p className="coach-body">{note.body}</p>}

        {note.numbers.length > 0 && (
          <div className="coach-block">
            <h4>What these numbers mean</h4>
            <dl className="coach-nums">
              {note.numbers.map((n, i) => (
                <div key={`${n.label}-${i}`} className="coach-num">
                  <dt>
                    {n.value && <span className="coach-num-v tnum">{n.value}</span>}
                    <span className="coach-num-l">{n.label}</span>
                  </dt>
                  <dd>{n.meaning}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}

        {note.story.length > 0 && (
          <div className="coach-block">
            <h4>The story, in order</h4>
            <ol className="coach-story">
              {sortStory(note.story).map((c, i) => (
                <li key={`${c.date}-${i}`}>
                  {c.date && <time className="coach-when tnum" dateTime={c.date}>{chapterDate(c.date)}</time>}
                  <span className="coach-what">{c.text}</span>
                </li>
              ))}
            </ol>
          </div>
        )}

        {children}

        {note.takeaway && <p className="coach-take"><strong>To remember</strong> {note.takeaway}</p>}
        {note.quiz && <Quiz quiz={note.quiz} />}
        {details && <Terms terms={note.terms} />}
        {credit && <p className="coach-credit">{credit}</p>}
      </div>
    </aside>
  )
}

function Skeleton({ id }: { id: string }) {
  return (
    <aside className="coach coach-loading" data-coach-id={id} role="status" aria-live="polite" aria-label="Coach is writing a note about these numbers">
      <div className="coach-sk-head"><Badge /><span className="sk coach-sk-title" /></div>
      <div className="sk coach-sk-line" />
      <div className="sk coach-sk-line coach-sk-short" />
    </aside>
  )
}

/** After this long we stop showing a skeleton and show the standard explanation while the personal note finishes. */
export const SLOW_AFTER_MS = 8000

function useSlow(active: boolean, ms: number): boolean {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!active) return setSlow(false)
    const t = setTimeout(() => setSlow(true), ms)
    return () => clearTimeout(t)
  }, [active, ms])
  return slow
}

function SlotInner({ id, children, bare }: { id: SectionId; children?: ReactNode; bare?: boolean }) {
  const { enabled } = useCoach()
  const scope = useScope()
  const loading = enabled && scope.state === 'loading'
  const slow = useSlow(loading, SLOW_AFTER_MS)
  if (!enabled || scope.state === 'off') return null
  const live = scope.state === 'ready' ? scope.response?.notes[id] : undefined
  if (!live && loading && !slow) return <Skeleton id={id} />
  const note = live ?? staticNote(id)
  const status = !live && loading ? 'This is the standard explanation. A note written about these exact numbers is still on its way.' : null
  return (
    <CoachNote id={id} note={note} model={scope.response?.model ?? null} bare={bare} status={status}>
      {children}
    </CoachNote>
  )
}

/**
 * A coach note placed next to an existing card. Renders nothing when the Coach is off, and a coach problem can never
 * blank the page: the error boundary swallows it without a banner.
 */
export default function CoachSlot({ id, children, bare }: { id: string; children?: ReactNode; bare?: boolean }) {
  if (!isSectionId(id)) return null
  return (
    <ErrorBoundary label="Coach" fallback={null}>
      <SlotInner id={id} bare={bare}>{children}</SlotInner>
    </ErrorBoundary>
  )
}
