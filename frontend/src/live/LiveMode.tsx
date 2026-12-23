import { useEffect, useMemo, useRef, useState } from 'react'
import { liveHoldings, liveTxns } from '../api'
import { useLoad } from '../hooks'
import ErrorBoundary from '../components/ErrorBoundary'
import { InlineError, Notice, SkeletonRows } from '../components/ui'
import { BuyForm, SellForm } from './Forms'
import { BetsCard, HoldingsCard, RealizedCard, SummaryCards, TaxCard, TransactionsCard } from './Sections'
import { currentFy, emptyBuyForm, emptySellForm, fyLabel, fyOptions, HOW_IT_WORKS, pluralShares, type BuyFormValues } from './live'
import { takePendingBuy, useStoreTick, type PendingBuy } from './liveStore'
import type { LiveHolding, LiveTxn } from './types'

type FormState =
  | null
  | { kind: 'buy'; values: BuyFormValues; extra: PendingBuy['extra']; note: string | null; key: number }
  | { kind: 'sell'; symbol: string; key: number }

function Banner() {
  return (
    <div className="live-banner" role="note" aria-label="This is real money">
      <span className="live-pill">REAL MONEY</span>
      <span className="live-banner-text">Records what you did at your broker. This app never places orders.</span>
      <span className="live-banner-small">Estimates only, not tax advice.</span>
    </div>
  )
}

function HowItWorks() {
  return (
    <details className="card live-how">
      <summary><h2>How this works</h2></summary>
      <dl className="how-list">
        {HOW_IT_WORKS.map((h) => <div key={h.q}><dt>{h.q}</dt><dd>{h.a}</dd></div>)}
      </dl>
    </details>
  )
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <ErrorBoundary label={label} detail="This part of Live mode hit an error. The rest of the page still works. Please send this text so it can be fixed:">
      {children}
    </ErrorBoundary>
  )
}

/** Real-money records and the India tax estimate. Talks only to the app's own /api/live endpoints; no AI, no Coach. */
export default function LiveMode() {
  const [rk, setRk] = useState(0)
  const bump = () => setRk((k) => k + 1)
  const [fy, setFy] = useState(() => currentFy())
  const [form, setForm] = useState<FormState>(null)
  const [saved, setSaved] = useState<string | null>(null)
  const txns = useLoad((s) => liveTxns(s), [rk])
  const hold = useLoad((s) => liveHoldings(s), [rk])
  const tick = useStoreTick()
  const seq = useRef(0)

  // "I bought this" on the Analyze tab leaves a prefill behind; pick it up when this view is on screen.
  useEffect(() => {
    const p = takePendingBuy()
    if (!p) return
    setSaved(null)
    setForm({
      kind: 'buy', values: p.values, extra: p.extra, key: ++seq.current,
      note: `Filled in from ${p.values.rule_id ? `rule ${p.values.rule_id}` : 'your analysis'}: the share, your plan's stop and target. The price is blank on purpose. Type what you actually paid.`,
    })
  }, [tick])

  const earliest = useMemo(() => {
    const dates = (txns.data ?? []).map((t) => t.txn_date).filter(Boolean).sort()
    return dates[0] ?? null
  }, [txns.data])
  const fyList = useMemo(() => fyOptions(currentFy(), earliest), [earliest])
  const holdings = hold.data?.holdings ?? []

  const openBuy = () => { setSaved(null); setForm({ kind: 'buy', values: emptyBuyForm(), extra: {}, note: null, key: ++seq.current }) }
  const openSell = (h?: LiveHolding) => { setSaved(null); setForm({ kind: 'sell', symbol: h?.symbol ?? '', key: ++seq.current }) }
  const done = (t: LiveTxn) => {
    setForm(null)
    setSaved(`Saved: you ${t.side === 'buy' ? 'bought' : 'sold'} ${pluralShares(t.quantity)} of ${t.symbol}. This is a record only.`)
    bump()
  }

  const firstLoad = txns.loading && !txns.data
  const empty = !!txns.data && txns.data.length === 0

  return (
    <div className="stack live-mode">
      <Banner />

      <section className="card live-actions-card" aria-labelledby="lm-h">
        <div className="card-head">
          <div>
            <h2 id="lm-h">Your real portfolio</h2>
            <p className="sub">Record what you bought or sold at your broker. The app works out your profit, how long you have held each share and an estimate of the tax.</p>
          </div>
          <div className="head-actions">
            <button type="button" className="btn btn-primary btn-sm" aria-expanded={form?.kind === 'buy'} onClick={openBuy}>Record a buy</button>
            <button type="button" className="btn btn-ghost btn-sm" aria-expanded={form?.kind === 'sell'} onClick={() => openSell()}>Record a sale</button>
          </div>
        </div>
        {saved && <Notice>{saved}</Notice>}
        {form?.kind === 'buy' && (
          <BuyForm key={form.key} initial={form.values} extra={form.extra} prefillNote={form.note} onSaved={done} onCancel={() => setForm(null)} />
        )}
        {form?.kind === 'sell' && (
          <SellForm
            key={form.key} holdings={holdings} initial={emptySellForm(form.symbol)} onSaved={done} onCancel={() => setForm(null)}
          />
        )}
      </section>

      {txns.error && !txns.data ? (
        <InlineError title="Could not load your records." message={txns.error} onRetry={() => { txns.reload(); hold.reload() }} />
      ) : firstLoad ? (
        <section className="card" aria-busy="true"><SkeletonRows rows={4} label="Loading your portfolio" /></section>
      ) : empty ? (
        <section className="card live-empty" aria-labelledby="le-h">
          <h2 id="le-h">Nothing recorded yet</h2>
          <p>When you buy a share at your broker, press Record a buy and type what you paid. You will see what you hold, how each bet is going and what you may owe in tax.</p>
          <p className="muted">You can also start from the Analyze tab: press I bought this on an entry rule. It fills in the share and your plan, but never the price.</p>
          <button type="button" className="btn btn-primary btn-sm" onClick={openBuy}>Record your first buy</button>
        </section>
      ) : (
        <>
          <Section label="Totals"><section className="card" aria-labelledby="ls-h">
            <div className="card-head">
              <div>
                <h2 id="ls-h">Where you stand</h2>
                <p className="sub">Real money, in rupees. Green is up and red is down. Yearly figures are for {fyLabel(fy)}.</p>
              </div>
            </div>
            <SummaryCards fy={fy} fyLabelText={fyLabel(fy)} reloadKey={rk} />
          </section></Section>
          <Section label="Holdings"><HoldingsCard hold={hold} onChanged={bump} onSell={openSell} /></Section>
          <Section label="Your bets"><BetsCard reloadKey={rk} /></Section>
          <Section label="Realized sales"><RealizedCard fy={fy} fyOptionsList={fyList} onFy={setFy} reloadKey={rk} /></Section>
          <Section label="Tax estimate"><TaxCard fy={fy} fyOptionsList={fyList} onFy={setFy} reloadKey={rk} onChanged={bump} /></Section>
          <Section label="Transactions"><TransactionsCard txns={txns} onChanged={bump} /></Section>
        </>
      )}
      <HowItWorks />
    </div>
  )
}
