import { useState } from 'react'
import { createLiveTxn, patchLiveTxn, resolve } from '../api'
import { errMessage } from '../hooks'
import { isoDate, fmtPx } from '../lib'
import { Field } from '../components/ui'
import Help from '../components/lab/Help'
import type { LiveHolding, LiveTxn, NewLiveTxnBody } from './types'
import {
  buyConfirmation, editTxnFrom, pluralShares, sellConfirmation, validateBuyForm, validateEditTxn, validateSellForm,
  type BuyExtra, type BuyFieldErrors, type BuyFormValues, type EditTxnErrors, type EditTxnValues, type SellFieldErrors, type SellFormValues,
} from './live'

const REAL_TAG = 'Real money record. Nothing is bought or sold by this app.'

function ConfirmBar({ text, busy, saveLabel, onSave, onBack }: { text: string; busy: boolean; saveLabel: string; onSave: () => void; onBack: () => void }) {
  return (
    <div className="live-confirm" role="status">
      <p>{text}</p>
      <div className="form-actions">
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={onSave}>{busy ? 'Saving' : saveLabel}</button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={onBack}>Change something</button>
      </div>
    </div>
  )
}

/** "Record a buy". The price starts EMPTY and is required: it has to be what you really paid. */
export function BuyForm({ initial, extra, prefillNote, onSaved, onCancel }: {
  initial: BuyFormValues
  extra?: BuyExtra
  /** Plain text such as "Filled in from rule E1. Type the price you actually paid." */
  prefillNote?: string | null
  onSaved: (t: LiveTxn) => void
  onCancel: () => void
}) {
  const [v, setV] = useState<BuyFormValues>(initial)
  const [errors, setErrors] = useState<BuyFieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState<NewLiveTxnBody | null>(null)
  const today = isoDate(new Date())
  const set = (k: keyof BuyFormValues) => (e: { target: { value: string } }) => {
    setReady(null)
    setV((p) => ({ ...p, [k]: e.target.value }))
  }
  const resolveSymbol = async () => {
    const s = v.symbol.trim()
    if (!s) return
    try {
      const r = await resolve(s)
      setV((p) => (p.symbol.trim() === s ? { ...p, symbol: r.yahoo_symbol } : p))
    } catch { /* the check on save explains any problem in plain words */ }
  }
  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault()
    setApiError(null)
    if (ready) {
      setBusy(true)
      try {
        onSaved(await createLiveTxn(ready))
      } catch (err) {
        setApiError(errMessage(err))
        setReady(null)
      } finally {
        setBusy(false)
      }
      return
    }
    const { errors: errs, body } = validateBuyForm(v, today, extra)
    setErrors(errs)
    setReady(body)
  }
  return (
    <form className="trade-form live-form" onSubmit={(e) => void submit(e)} noValidate aria-label="Record a buy">
      <div className="trade-form-head"><h3>Record a buy</h3><span className="real-tag">{REAL_TAG}</span></div>
      {prefillNote && <p className="live-prefill" role="note">{prefillNote}</p>}
      <div className="form-grid">
        <Field label="Share" error={errors.symbol} hint="NSE:KROSS or KROSS.NS. Indian shares only.">
          {(p) => <input {...p} className="text-input small" value={v.symbol} onChange={set('symbol')} onBlur={() => void resolveSymbol()} placeholder="NSE:KROSS" autoComplete="off" spellCheck={false} />}
        </Field>
        <Field label="Date bought" error={errors.txn_date}>
          {(p) => <input {...p} type="date" value={v.txn_date} max={today} onChange={set('txn_date')} />}
        </Field>
        <Field label="Shares bought" error={errors.quantity} hint="A whole number.">
          {(p) => <input {...p} className="text-input small" inputMode="numeric" value={v.quantity} onChange={set('quantity')} autoComplete="off" />}
        </Field>
        <Field label="Price you paid per share (Rs)" error={errors.price} hint="Required. Type what your broker's contract note says. It is never filled in for you.">
          {(p) => <input {...p} aria-required="true" className="text-input small" inputMode="decimal" value={v.price} onChange={set('price')} placeholder="For example 252.45" autoComplete="off" />}
        </Field>
        <Field label="Fees (Rs, optional)" error={errors.fees} hint="Brokerage, exchange charges, GST, stamp duty. They add to your cost.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.fees} onChange={set('fees')} placeholder="0" autoComplete="off" />}
        </Field>
        <Field label="STT (Rs, optional)" error={errors.stt} hint="Securities Transaction Tax, shown on the contract note.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stt} onChange={set('stt')} placeholder="0" autoComplete="off" />}
        </Field>
        <Field label="Planned stop (Rs, optional)" error={errors.stop_price} hint="Under the price you paid.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stop_price} onChange={set('stop_price')} autoComplete="off" />}
        </Field>
        <Field label="Planned target (Rs, optional)" error={errors.target_price} hint="Above the price you paid.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.target_price} onChange={set('target_price')} autoComplete="off" />}
        </Field>
        <Field label="Rule (optional)" error={errors.rule_id} hint="For example E1, if you followed an entry rule.">
          {(p) => <input {...p} className="text-input small" value={v.rule_id} onChange={set('rule_id')} autoComplete="off" />}
        </Field>
      </div>
      <Field label="Why did you buy? (optional)" error={errors.notes} className="notes-field">
        {(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} />}
      </Field>
      {apiError && <div className="error" role="alert"><strong>Could not save the buy.</strong> {apiError}</div>}
      {ready ? (
        <ConfirmBar text={buyConfirmation(ready)} busy={busy} saveLabel="Save record" onSave={() => void submit()} onBack={() => setReady(null)} />
      ) : (
        <div className="form-actions">
          <button type="submit" className="btn btn-primary btn-sm">Review record</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
        </div>
      )}
    </form>
  )
}

/** "Record a sale" for shares you hold. */
export function SellForm({ holdings, initial, onSaved, onCancel }: {
  holdings: LiveHolding[]
  initial: SellFormValues
  onSaved: (t: LiveTxn) => void
  onCancel: () => void
}) {
  const [v, setV] = useState<SellFormValues>(initial)
  const [errors, setErrors] = useState<SellFieldErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [ready, setReady] = useState<NewLiveTxnBody | null>(null)
  const today = isoDate(new Date())
  const held = holdings.find((h) => h.symbol === v.symbol)
  const set = (k: keyof SellFormValues) => (e: { target: { value: string } }) => {
    setReady(null)
    setV((p) => ({ ...p, [k]: e.target.value }))
  }
  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault()
    setApiError(null)
    if (ready) {
      setBusy(true)
      try {
        onSaved(await createLiveTxn(ready))
      } catch (err) {
        setApiError(errMessage(err))
        setReady(null)
      } finally {
        setBusy(false)
      }
      return
    }
    const { errors: errs, body } = validateSellForm(v, today, held?.quantity ?? null)
    setErrors(errs)
    setReady(body)
  }
  return (
    <form className="trade-form live-form" onSubmit={(e) => void submit(e)} noValidate aria-label="Record a sale">
      <div className="trade-form-head"><h3>Record a sale</h3><span className="real-tag">{REAL_TAG}</span></div>
      {holdings.length === 0 && <p className="live-prefill" role="note">You do not hold any shares yet, so there is nothing to sell. Record a buy first.</p>}
      <div className="form-grid">
        <Field label="Share" error={errors.symbol} hint={held ? `You hold ${pluralShares(held.quantity)}.` : undefined}>
          {(p) => (
            <select {...p} className="select" value={v.symbol} onChange={(e) => { setReady(null); setV((q) => ({ ...q, symbol: e.target.value, quantity: '' })) }}>
              <option value="">Choose a share</option>
              {holdings.map((h) => <option key={h.symbol} value={h.symbol}>{h.symbol}</option>)}
            </select>
          )}
        </Field>
        <Field label="Date sold" error={errors.txn_date}>
          {(p) => <input {...p} type="date" value={v.txn_date} max={today} onChange={set('txn_date')} />}
        </Field>
        <Field label="Shares sold" error={errors.quantity} hint={held ? `Up to ${held.quantity}.` : 'A whole number.'}>
          {(p) => <input {...p} className="text-input small" inputMode="numeric" value={v.quantity} onChange={set('quantity')} autoComplete="off" />}
        </Field>
        <Field label="Price you received per share (Rs)" error={errors.price} hint="Required. From your broker's contract note.">
          {(p) => <input {...p} aria-required="true" className="text-input small" inputMode="decimal" value={v.price} onChange={set('price')} placeholder="For example 280.10" autoComplete="off" />}
        </Field>
        <Field label="Fees (Rs, optional)" error={errors.fees} hint="They reduce what you received.">
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.fees} onChange={set('fees')} placeholder="0" autoComplete="off" />}
        </Field>
        <Field label="STT (Rs, optional)" error={errors.stt}>
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stt} onChange={set('stt')} placeholder="0" autoComplete="off" />}
        </Field>
      </div>
      <Field label="Notes (optional)" error={errors.notes} className="notes-field">
        {(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} />}
      </Field>
      {apiError && <div className="error" role="alert"><strong>Could not save the sale.</strong> {apiError}</div>}
      {ready ? (
        <ConfirmBar text={sellConfirmation(ready)} busy={busy} saveLabel="Save record" onSave={() => void submit()} onBack={() => setReady(null)} />
      ) : (
        <div className="form-actions">
          <button type="submit" className="btn btn-primary btn-sm" disabled={holdings.length === 0}>Review record</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
        </div>
      )}
    </form>
  )
}

/** Edit one saved transaction. The server re-checks the whole ledger and any problem is shown here. */
export function EditTxnForm({ t, onSaved, onCancel }: { t: LiveTxn; onSaved: () => void; onCancel: () => void }) {
  const [v, setV] = useState<EditTxnValues>(editTxnFrom(t))
  const [errors, setErrors] = useState<EditTxnErrors>({})
  const [apiError, setApiError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const today = isoDate(new Date())
  const set = (k: keyof EditTxnValues) => (e: { target: { value: string } }) => setV((p) => ({ ...p, [k]: e.target.value }))
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setApiError(null)
    const { errors: errs, body } = validateEditTxn(v, t.side, today)
    setErrors(errs)
    if (!body) return
    setBusy(true)
    try {
      await patchLiveTxn(t.id, body)
      onSaved()
    } catch (err) {
      setApiError(errMessage(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="trade-form live-form" onSubmit={(e) => void submit(e)} noValidate aria-label={`Edit the ${t.symbol} ${t.side}`}>
      <div className="trade-form-head"><h3>Edit this {t.side === 'buy' ? 'buy' : 'sale'} of {t.symbol}</h3><span className="real-tag">{REAL_TAG}</span></div>
      <div className="form-grid">
        <Field label="Date" error={errors.txn_date}>
          {(p) => <input {...p} type="date" value={v.txn_date} max={today} onChange={set('txn_date')} />}
        </Field>
        <Field label="Shares" error={errors.quantity}>
          {(p) => <input {...p} className="text-input small" inputMode="numeric" value={v.quantity} onChange={set('quantity')} />}
        </Field>
        <Field label="Price per share (Rs)" error={errors.price}>
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.price} onChange={set('price')} />}
        </Field>
        <Field label="Fees (Rs)" error={errors.fees}>
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.fees} onChange={set('fees')} placeholder="0" />}
        </Field>
        <Field label="STT (Rs)" error={errors.stt}>
          {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stt} onChange={set('stt')} placeholder="0" />}
        </Field>
        {t.side === 'buy' && (
          <>
            <Field label="Planned stop (Rs)" error={errors.stop_price} hint="Leave blank to clear it.">
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.stop_price} onChange={set('stop_price')} />}
            </Field>
            <Field label="Planned target (Rs)" error={errors.target_price} hint="Leave blank to clear it.">
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={v.target_price} onChange={set('target_price')} />}
            </Field>
          </>
        )}
      </div>
      <Field label="Notes" error={errors.notes}>{(p) => <textarea {...p} className="text-area" rows={2} value={v.notes} onChange={set('notes')} />}</Field>
      {apiError && <div className="error" role="alert"><strong>Could not save the changes.</strong> {apiError}</div>}
      <div className="form-actions">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>{busy ? 'Saving' : 'Save changes'}</button>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel} disabled={busy}>Cancel</button>
        <span className="muted tiny">Original price Rs {fmtPx(t.price)} <Help term="Cost basis (incl. fees)" /></span>
      </div>
    </form>
  )
}
