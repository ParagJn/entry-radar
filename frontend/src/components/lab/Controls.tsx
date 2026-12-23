import { useState } from 'react'
import { Field } from '../ui'
import {
  activeCostPreset, COST_PRESETS, OVERRIDE_SPECS, RANGE, specUiMax, specUiMin, type LabErrors, type LabForm, type RuleAvailability,
} from '../../lab'
import type { LabStopMode, LabTargetsMode } from '../../types'

interface Props {
  form: LabForm
  errors: LabErrors
  rules: RuleAvailability[]
  loading: boolean
  onChange: (next: LabForm) => void
  onReset: () => void
  onRun: () => void
}

function Seg<T extends string>({ label, value, options, onChange }: {
  label: string
  value: T
  options: { id: T; label: string }[]
  onChange: (v: T) => void
}) {
  return (
    <div className="seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" role="radio" aria-checked={value === o.id} className={value === o.id ? 'on' : ''} onClick={() => onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

function Group({ title, blurb, children }: { title: string; blurb: string; children: React.ReactNode }) {
  return (
    <fieldset className="lab-group">
      <legend>{title}</legend>
      <p className="lab-blurb">{blurb}</p>
      {children}
    </fieldset>
  )
}

export default function Controls({ form, errors, rules, loading, onChange, onReset, onRun }: Props) {
  const [more, setMore] = useState(false)
  const set = <K extends keyof LabForm>(k: K, v: LabForm[K]) => onChange({ ...form, [k]: v })
  const text = (k: 'fixedStop' | 'trail' | 'timeStop' | 'brokerage' | 'slippage' | 'position') => (e: { target: { value: string } }) => set(k, e.target.value)
  const toggleRule = (id: string) =>
    set('rules', form.rules.includes(id) ? form.rules.filter((r) => r !== id) : [...form.rules, id])
  const preset = activeCostPreset(form)
  const errCount = Object.keys(errors).length
  const posNum = Number(form.position)

  return (
    <form
      className="card lab-controls"
      aria-label="Back-test settings"
      noValidate
      onSubmit={(e) => { e.preventDefault(); onRun() }}
    >
      <div className="card-head">
        <div>
          <h2>Settings</h2>
          <p className="sub">Change a setting, press Run, and see what would have happened. Try a few, but remember the warning at the bottom of the results.</p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onReset}>Reset to defaults</button>
      </div>

      <div className="lab-grid">
        <Group title="1. Rules to test" blurb="Each rule is a way of deciding when to buy.">
          <div className={`lab-rules ${errors.rules ? 'has-error' : ''}`} role="group" aria-label="Rules to test">
            {rules.map((r) => (
              <label key={r.id} className={`lab-rule ${r.ok ? '' : 'is-off'}`}>
                <input
                  type="checkbox" checked={r.ok && form.rules.includes(r.id)} disabled={!r.ok}
                  onChange={() => toggleRule(r.id)} aria-describedby={`rule-${r.id}-d`}
                />
                <span>
                  <span className="lab-rule-name"><span className="id-pill">{r.id}</span> {r.name}</span>
                  <span id={`rule-${r.id}-d`} className="fhint">{r.ok ? r.hint : r.reason}</span>
                </span>
              </label>
            ))}
          </div>
          {errors.rules && <div className="ferror" role="alert">{errors.rules}</div>}
        </Group>

        <Group title="2. When to sell" blurb="Decide how a trade ends before it starts.">
          <div className="ffield">
            <span className="flabel" id="stop-l">Stop-loss</span>
            <Seg<LabStopMode>
              label="Stop-loss type" value={form.stopMode} onChange={(v) => set('stopMode', v)}
              options={[{ id: 'rule', label: "Rule's own stop" }, { id: 'fixed', label: 'Fixed %' }, { id: 'none', label: 'No stop' }]}
            />
            <div className="fhint">
              {form.stopMode === 'rule' && 'Each rule uses the stop it was built with.'}
              {form.stopMode === 'fixed' && 'Sell if the price falls this far below what you paid.'}
              {form.stopMode === 'none' && 'No safety net. A trade can only end at a target, a trailing stop or the time stop.'}
            </div>
          </div>
          {form.stopMode === 'fixed' && (
            <Field label="Fixed stop (% below your buy price)" error={errors.fixedStop} hint={`From ${RANGE.fixedStop.min} to ${RANGE.fixedStop.max}.`}>
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={form.fixedStop} onChange={text('fixedStop')} />}
            </Field>
          )}
          <div className="lab-pair">
            <Field label="Trailing stop (%)" error={errors.trail} hint="Sell if the price drops this far from its highest close since you bought. 0 turns it off.">
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={form.trail} onChange={text('trail')} />}
            </Field>
            <Field label="Time stop (days)" error={errors.timeStop} hint="Leave after this many days if nothing has happened.">
              {(p) => <input {...p} className="text-input small" inputMode="numeric" value={form.timeStop} onChange={text('timeStop')} />}
            </Field>
          </div>
          <div className="ffield">
            <span className="flabel">Where to take profit</span>
            <Seg<LabTargetsMode>
              label="Profit targets" value={form.targetsMode} onChange={(v) => set('targetsMode', v)}
              options={[{ id: 'resistance', label: 'Resistance levels' }, { id: 'fixed', label: 'Fixed steps' }]}
            />
            <div className="fhint">
              {form.targetsMode === 'resistance'
                ? 'Sell a third at each of the next three price ceilings above your buy price.'
                : 'Sell a third at each step you choose, measured up from your buy price.'}
            </div>
          </div>
          {form.targetsMode === 'fixed' && (
            <Field label="Steps (% above your buy price)" error={errors.steps} hint="Up to three numbers, each bigger than the last.">
              {(p) => (
                <div className="lab-steps">
                  {[0, 1, 2].map((i) => (
                    <input
                      key={i} {...(i === 0 ? p : { 'aria-invalid': p['aria-invalid'] })} aria-label={`Step ${i + 1}`}
                      className="text-input small" inputMode="decimal" value={form.steps[i]}
                      onChange={(e) => { const s: LabForm['steps'] = [...form.steps]; s[i] = e.target.value; set('steps', s) }}
                    />
                  ))}
                </div>
              )}
            </Field>
          )}
        </Group>

        <Group title="3. What trading costs" blurb="Every buy and every sell costs a little. This is charged on both sides.">
          <div className="ffield">
            <span className="flabel">Quick choices</span>
            <div className="seg" role="radiogroup" aria-label="Cost presets">
              {COST_PRESETS.map((p) => (
                <button
                  key={p.id} type="button" role="radio" aria-checked={preset === p.id} title={p.hint} className={preset === p.id ? 'on' : ''}
                  onClick={() => onChange({ ...form, brokerage: String(p.brokerage), slippage: String(p.slippage) })}
                >
                  {p.label}
                </button>
              ))}
            </div>
            <div className="fhint">{COST_PRESETS.find((p) => p.id === preset)?.hint ?? 'Your own numbers.'}</div>
          </div>
          <div className="lab-pair">
            <Field label="Brokerage (%, each side)" error={errors.brokerage} hint="The fee your broker charges.">
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={form.brokerage} onChange={text('brokerage')} />}
            </Field>
            <Field label="Slippage (%, each side)" error={errors.slippage} hint="Getting a slightly worse price than you wanted.">
              {(p) => <input {...p} className="text-input small" inputMode="decimal" value={form.slippage} onChange={text('slippage')} />}
            </Field>
          </div>
        </Group>

        <Group title="4. Money per trade" blurb="How much of your money goes into each trade.">
          <Field label={`Share of your money: ${Number.isFinite(posNum) ? posNum : '?'}%`} error={errors.position} hint="A smaller share means one bad trade hurts less. If trades overlap and use up all your money, the extra ones are skipped.">
            {(p) => (
              <input
                {...p} type="range" className="lab-range" min={RANGE.position.min} max={RANGE.position.max} step={1}
                value={Number.isFinite(posNum) ? posNum : 33} onChange={text('position')}
              />
            )}
          </Field>
          <div className="lab-checks">
            <label className="lab-check">
              <input type="checkbox" checked={form.luck} onChange={(e) => set('luck', e.target.checked)} />
              <span><span className="lab-rule-name">Check against random luck</span><span className="fhint">Compares the rule with picking the same number of days at random.</span></span>
            </label>
            <label className="lab-check">
              <input type="checkbox" checked={form.sensitivity} onChange={(e) => set('sensitivity', e.target.checked)} />
              <span><span className="lab-rule-name">Check how fragile the settings are</span><span className="fhint">Nudges the trailing stop and time stop to see if the result holds up. Slower.</span></span>
            </label>
          </div>
        </Group>
      </div>

      <div className="lab-more">
        <button type="button" className="link-btn" aria-expanded={more} aria-controls="lab-more-body" onClick={() => setMore((m) => !m)}>
          {more ? 'Hide' : 'Show'} more rule settings
        </button>
        <span className="fhint"> For people who want to change how the rules spot a signal.</span>
        {more && (
          <div id="lab-more-body" className="lab-overrides">
            {OVERRIDE_SPECS.map((s) => (
              <Field
                key={s.key} label={`${s.label} (${s.unit})`} error={errors[`ov_${s.key}`]}
                hint={`${s.hint} From ${specUiMin(s)} to ${specUiMax(s)}.`}
              >
                {(p) => (
                  <input
                    {...p} type="number" className="text-input small" min={specUiMin(s)} max={specUiMax(s)} step={s.step}
                    value={form.overrides[s.key] ?? ''}
                    onChange={(e) => onChange({ ...form, overrides: { ...form.overrides, [s.key]: e.target.value } })}
                  />
                )}
              </Field>
            ))}
          </div>
        )}
      </div>

      <div className="lab-run">
        <button type="submit" className="btn btn-primary btn-lg" disabled={loading}>
          {loading ? (<><span className="spinner" aria-hidden /> Running</>) : 'Run back-test'}
        </button>
        {errCount > 0 && <span className="ferror" role="alert">Fix {errCount === 1 ? 'the highlighted setting' : `the ${errCount} highlighted settings`} first.</span>}
      </div>
    </form>
  )
}
