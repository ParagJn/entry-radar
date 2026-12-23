import { useState } from 'react'
import { createTrade } from '../api'
import { validateTradeForm, type TradeFieldErrors, type TradeFormValues } from '../journal'
import { isoDate } from '../lib'
import type { NewTradeBody, PracticeTrade } from '../types'
import { Field } from './ui'

interface Props {
  initial: TradeFormValues
  /** Server-side extras that are not typed by hand: rule id, analysis id, setup snapshot. */
  extra?: Pick<NewTradeBody, 'rule_id' | 'analysis_id' | 'setup'>
  /** Lock the ticker when the trade comes from a specific analysis. */
  lockSymbol?: boolean
  heading: string
  submitLabel?: string
  onCreated: (t: PracticeTrade) => void
  onCancel: () => void
}

/** The form behind both "Practice this" (prefilled) and "New practice trade" (blank). */
export default function TradeForm({ initial, extra, lockSymbol, heading, submitLabel = 'Save practice trade', onCreated, onCancel }: Props) {
  const [v, setV] = useState<TradeFormValues>(initial)
  const [errors, setErrors] = useState<TradeFieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const today = isoDate(new Date())
  const set = (k: keyof TradeFormValues) => (e: { target: { value: string } }) => setV((p) => ({ ...p, [k]: e.target.value }))

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)
    const { errors: errs, body } = validateTradeForm(v, today, extra)
    setErrors(errs)
    if (!body) return
    setBusy(true)
    try {
      onCreated(await createTrade(body))
    } catch (err) {
      setApiError(err instanceof Error ? err.message : 'Something went wrong.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="trade-form" onSubmit={submit} noValidate aria-label={heading}>
      <div className="trade-form-head">
        <h3>{heading}</h3>
        <span className="practice-tag">Practice only. No real money.</span>
      </div>
      <div className="form-grid">
        <Field label="Ticker" error={errors.symbol}>
          {(p) => <input {...p} className="text-input small" value={v.symbol} onChange={set('symbol')} readOnly={lockSymbol} placeholder="KROSS.NS" autoComplete="off" spellCheck={false} />}
        </Field>
        <Field label="Entry date" error={errors.entry_date} hint="The day you would have bought.">
          {(p) => <input {...p} type="date" value={v.entry_date} max={today} onChange={set('entry_date')} />}
        </Field>
        <Field label="Entry price" error={errors.entry_price} hint="What you would have paid per share.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.entry_price} onChange={set('entry_price')} />}
        </Field>
        <Field label="Stop (optional)" error={errors.stop_price} hint="Sell here to limit the loss. Must be under the entry price.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stop_price} onChange={set('stop_price')} />}
        </Field>
        <Field label="Target (optional)" error={errors.target_price} hint="Sell here to take a profit. Must be above the entry price.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.target_price} onChange={set('target_price')} />}
        </Field>
        <Field label="Shares (optional)" error={errors.quantity} hint="Only if you want to see a pretend profit in money.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.quantity} onChange={set('quantity')} />}
        </Field>
      </div>
      <Field label="Why are you taking this trade? (optional)" error={errors.notes} className="notes-field">
        {(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} placeholder="For example: price is sitting on support with quiet volume." />}
      </Field>
      {apiError && <div className="error" role="alert"><strong>Could not save the trade.</strong> {apiError}</div>}
      <div className="form-actions">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving' : submitLabel}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </form>
  )
}
