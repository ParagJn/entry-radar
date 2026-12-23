import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

export interface FieldControlProps {
  id: string
  'aria-invalid'?: true
  'aria-describedby'?: string
}

/** A label, a control and an inline error wired together for screen readers. */
export function Field({
  label, hint, error, className, children,
}: {
  label: string
  hint?: string
  error?: string
  className?: string
  children: (p: FieldControlProps) => ReactNode
}) {
  const id = useId()
  const msgId = `${id}-msg`
  const describedby = error || hint ? msgId : undefined
  return (
    <div className={`ffield ${error ? 'has-error' : ''} ${className ?? ''}`}>
      <label htmlFor={id} className="flabel">{label}</label>
      {children({ id, 'aria-invalid': error ? true : undefined, 'aria-describedby': describedby })}
      {error ? <div id={msgId} className="ferror">{error}</div> : hint ? <div id={msgId} className="fhint">{hint}</div> : null}
    </div>
  )
}

export function InlineError({ title, message, onRetry }: { title: string; message: string; onRetry?: () => void }) {
  return (
    <div className="error inline-error" role="alert">
      <div><strong>{title}</strong> {message}</div>
      {onRetry && <button type="button" className="btn btn-ghost btn-sm" onClick={onRetry}>Try again</button>}
    </div>
  )
}

export function Notice({ children, tone = 'ok' }: { children: ReactNode; tone?: 'ok' | 'info' }) {
  return <div className={`notice notice-${tone}`} role="status">{children}</div>
}

export function SkeletonRows({ rows = 4, label }: { rows?: number; label: string }) {
  return (
    <div className="sk-list" role="status" aria-live="polite" aria-label={label}>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="sk sk-line" />)}
      <span className="sr-only">{label}</span>
    </div>
  )
}

/**
 * Two-step delete: the first press asks "Are you sure?" in place, the second does it.
 * Escape or "Keep" backs out. Avoids window.confirm, which is easy to dismiss by reflex.
 */
export function ConfirmButton({
  label, confirmLabel = 'Yes, delete', question, busy, onConfirm, disabled, icon,
}: {
  label: string
  /** Show a small trash icon instead of the text label (the label stays as the accessible name). */
  icon?: boolean
  confirmLabel?: string
  question: string
  busy?: boolean
  disabled?: boolean
  onConfirm: () => void
}) {
  const [asking, setAsking] = useState(false)
  const first = useRef<HTMLButtonElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (asking) first.current?.focus()
  }, [asking])
  if (!asking)
    return (
      <button ref={trigger} type="button" className={`btn btn-ghost btn-sm btn-danger-ghost${icon ? ' btn-icon' : ''}`} disabled={disabled}
        onClick={() => setAsking(true)} aria-label={icon ? label : undefined} title={icon ? label : undefined}>
        {icon ? (
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M3 6h18" /><path d="M8 6V4h8v2" /><path d="M19 6l-1 14H6L5 6" /><path d="M10 11v6" /><path d="M14 11v6" />
          </svg>
        ) : label}
      </button>
    )
  const back = () => {
    setAsking(false)
    requestAnimationFrame(() => trigger.current?.focus())
  }
  return (
    <span className="confirm" role="group" aria-label={question} onKeyDown={(e) => { if (e.key === 'Escape') back() }}>
      <span className="confirm-q">{question}</span>
      <button ref={first} type="button" className="btn btn-sm btn-danger" disabled={busy} onClick={() => { setAsking(false); onConfirm() }}>
        {confirmLabel}
      </button>
      <button type="button" className="btn btn-ghost btn-sm" onClick={back}>Keep</button>
    </span>
  )
}
