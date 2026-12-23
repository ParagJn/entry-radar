// Generates src/fixtures/sample.json (Yahoo-like: no delivery/deals) and
// src/fixtures/sample-csv.json (CSV-like: delivery % and bulk deals present).
// Deterministic. Mirrors the AnalysisResult contract in PLAN.md. Run: npm run fixture
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const outDir = path.join(here, '..', 'src', 'fixtures')
fs.mkdirSync(outDir, { recursive: true })

const N = 371
const r2 = (x) => Math.round(x * 100) / 100
const r1 = (x) => Math.round(x * 10) / 10

function mulberry32(a) {
  return () => {
    a |= 0; a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
function gauss(rng) {
  const u = Math.max(rng(), 1e-9), v = rng()
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v)
}

function weekdays(endIso, count) {
  const out = []
  const d = new Date(endIso + 'T00:00:00Z')
  while (out.length < count) {
    const dow = d.getUTCDay()
    if (dow !== 0 && dow !== 6) out.push(d.toISOString().slice(0, 10))
    d.setUTCDate(d.getUTCDate() - 1)
  }
  return out.reverse()
}

const WP = [[0, 205], [40, 232], [80, 246], [111, 246], [130, 262], [150, 285], [165, 288], [190, 262],
  [215, 252], [244, 250], [258, 282], [285, 272], [300, 268], [322, 252], [345, 258], [370, 242]]
const interp = (t) => {
  for (let i = 1; i < WP.length; i++) {
    if (t <= WP[i][0]) {
      const [t0, p0] = WP[i - 1], [t1, p1] = WP[i]
      return p0 + ((p1 - p0) * (t - t0)) / (t1 - t0)
    }
  }
  return WP[WP.length - 1][1]
}
const IGN = { 112: 0.1, 152: 0.07, 258: 0.08 }
const FLU = { 170: 0.07, 205: 0.05, 300: 0.08 }
const BASES = [[82, 111], [215, 244]]
const inBase = (t) => BASES.some(([a, b]) => t >= a && t <= b)

function buildPrices() {
  const rng = mulberry32(7)
  const dates = weekdays('2026-12-21', N)
  const close = [], open = [], high = [], low = [], vol = []
  let o = 0, bump = 0, prev = 205
  const volMult = new Array(N).fill(1)
  for (const k of Object.keys(IGN)) {
    const i = +k
    ;[6.5, 3, 2.2, 1.7, 1.4, 1.2].forEach((m, j) => { if (i + j < N) volMult[i + j] = Math.max(volMult[i + j], m) })
  }
  for (const k of Object.keys(FLU)) {
    const i = +k
    ;[3.2, 2, 1.4].forEach((m, j) => { if (i + j < N) volMult[i + j] = Math.max(volMult[i + j], m) })
  }
  for (let t = 0; t < N; t++) {
    const calm = inBase(t) ? 0.35 : 1
    o = o * 0.9 + gauss(rng) * 0.011 * calm
    bump *= 0.86
    if (IGN[t]) bump += IGN[t]
    if (FLU[t]) bump -= FLU[t]
    const c = interp(t) * Math.exp(o + bump)
    const gap = gauss(rng) * 0.004 * calm
    const op = t === 0 ? c * 0.995 : prev * (1 + gap)
    const hi = Math.max(op, c) * (1 + Math.abs(gauss(rng)) * 0.008 * (inBase(t) ? 0.5 : 1))
    const lo = Math.min(op, c) * (1 - Math.abs(gauss(rng)) * 0.008 * (inBase(t) ? 0.5 : 1))
    let v = 180000 * Math.exp(gauss(rng) * 0.33) * volMult[t]
    if (inBase(t)) v *= 0.45
    if (t >= 130 && t < 152) v *= 1.5
    if (t >= N - 20) v *= 0.8
    close.push(r2(c)); open.push(r2(op)); high.push(r2(hi)); low.push(r2(lo)); vol.push(Math.round(v))
    prev = c
  }
  return { dates, close, open, high, low, vol }
}

const mean = (a) => a.reduce((s, x) => s + x, 0) / (a.length || 1)
const median = (a) => { const s = [...a].sort((x, y) => x - y); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : null }

function build(withDeals) {
  const P = buildPrices()
  const { dates, close, open, high, low, vol } = P
  const rng = mulberry32(99)

  // delivery and bulk deals (CSV variant only)
  const delivery = new Array(N).fill(null), bulk = new Array(N).fill(null)
  if (withDeals) {
    for (let t = 0; t < N; t++) {
      delivery[t] = r1(Math.min(70, Math.max(9, 38 + gauss(rng) * 6)))
      bulk[t] = 0
    }
    for (const k of Object.keys(IGN)) delivery[+k] = r1(14 + rng() * 4)
    for (const [i, cr] of [[150, 14.2], [151, 18.6], [152, 24.1], [154, 11.3], [256, 12.8], [257, 16.4], [258, 21.9], [260, 10.7], [112, 6.2], [296, 3.1]]) bulk[i] = cr
  }

  const ma = (n, i) => (i >= n - 1 ? r2(mean(close.slice(i - n + 1, i + 1))) : null)
  const volRatio = close.map((_, i) => (i >= 20 ? r2(vol[i] / mean(vol.slice(i - 20, i))) : null))
  const dd20 = close.map((c, i) => (i >= 19 ? r1((c / Math.max(...close.slice(i - 19, i + 1)) - 1) * 100) : null))
  const ret = close.map((c, i) => (i ? c / close[i - 1] - 1 : 0))

  const series = dates.map((d, i) => ({
    date: d, open: open[i], high: high[i], low: low[i], close: close[i], volume: vol[i],
    delivery_pct: delivery[i], bulk_cr: bulk[i], ma20: ma(20, i), ma50: ma(50, i), vol_ratio: volRatio[i], dd20: dd20[i],
  }))

  // swings (zig-zag, 9% reversal)
  const swings = []
  {
    const TH = 0.09
    const mk = (a, b) => ({ direction: close[b] >= close[a] ? 'up' : 'down', start_date: dates[a], start_px: close[a], end_date: dates[b], end_px: close[b], pct: r1((close[b] / close[a] - 1) * 100), days: b - a })
    let pivot = 0, ext = 0, dir = 0
    for (let i = 1; i < N; i++) {
      if (dir === 0) {
        if (close[i] >= close[pivot] * (1 + TH)) { dir = 1; ext = i } else if (close[i] <= close[pivot] * (1 - TH)) { dir = -1; ext = i }
      } else if (dir === 1) {
        if (close[i] > close[ext]) ext = i
        else if (close[i] <= close[ext] * (1 - TH)) { swings.push(mk(pivot, ext)); pivot = ext; ext = i; dir = -1 }
      } else {
        if (close[i] < close[ext]) ext = i
        else if (close[i] >= close[ext] * (1 + TH)) { swings.push(mk(pivot, ext)); pivot = ext; ext = i; dir = 1 }
      }
    }
    if (ext !== pivot) swings.push(mk(pivot, ext))
  }

  // flags
  const flags = []
  const flagAt = new Map()
  const addFlag = (i, type, severity, title, detail, price) => { flags.push({ date: dates[i], type, severity, title, detail, price: price ?? close[i] }); flagAt.set(i, [...(flagAt.get(i) || []), type]) }
  const ignIdx = [], fluIdx = []
  let quietRun = 0, lastBase = -99
  for (let i = 20; i < N; i++) {
    const vr = volRatio[i]
    if (ret[i] >= 0.07 && vr >= 4) {
      ignIdx.push(i)
      addFlag(i, 'IGNITION', vr >= 6 ? 3 : 2, 'Ignition day', `Up ${r1(ret[i] * 100)}% on ${r1(vr)}x the usual volume.`)
    }
    if ((ret[i] <= -0.04 && vr >= 2) || (dd20[i] <= -15 && vr >= 1.8)) {
      fluIdx.push(i)
      addFlag(i, 'FLUSH', vr >= 3 ? 3 : 2, 'Flush', `Down ${r1(ret[i] * 100)}% on ${r1(vr)}x volume. Weak holders shaken out.`)
    }
    const low20 = Math.min(...close.slice(i - 19, i + 1))
    if (vr < 0.7 && close[i] <= low20 * 1.08) quietRun++; else quietRun = 0
    if (quietRun === 3 && i - lastBase > 15) { lastBase = i; addFlag(i, 'QUIET_BASE', 1, 'Quiet base', 'Three or more sessions of thin volume near the 20-day low.') }
    if (withDeals) {
      if (vr >= 3 && delivery[i] < 20) addFlag(i, 'LOW_DELIVERY_SPIKE', 2, 'Low-delivery spike', `Volume ${r1(vr)}x normal but only ${delivery[i]}% was delivered. Mostly intraday churn.`)
      if (bulk[i] >= 10) addFlag(i, 'BULK_BUY', 2, 'Bulk buy', `Bulk or block buying of about Rs ${bulk[i]} cr.`)
    }
  }
  for (const i of ignIdx) if (i + 5 < N && close[i + 5] < close[i]) addFlag(i + 5, 'PUMP_FADE', 2, 'Pump faded', `Five sessions after the spike the close (${close[i + 5]}) is below the spike close (${close[i]}).`)
  for (let i = 130; i < N - 3; i++) {
    const prior = Math.max(...close.slice(Math.max(0, i - 120), i - 3))
    if (close[i] >= prior * 0.98 && close[i + 3] / close[i] - 1 <= -0.05 && !flags.some((f) => f.type === 'CEILING_REJECT' && Math.abs(dates.indexOf(f.date) - (i + 3)) < 12))
      addFlag(i + 3, 'CEILING_REJECT', 3, 'Rejected at the ceiling', `Pushed to ${close[i]}, near a prior high of ${r2(prior)}, then fell ${r1((close[i + 3] / close[i] - 1) * 100)}% in three sessions.`)
  }
  flags.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0))

  // levels
  const lowsIdx = [], highsIdx = []
  for (const s of swings) {
    if (s.direction === 'up') { highsIdx.push(dates.indexOf(s.end_date)); lowsIdx.push(dates.indexOf(s.start_date)) } else { lowsIdx.push(dates.indexOf(s.end_date)); highsIdx.push(dates.indexOf(s.start_date)) }
  }
  const fmt = (iso) => new Date(iso + 'T00:00:00Z').toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
  const cluster = (idxs, kind) => {
    const px = [...new Set(idxs)].map((i) => ({ i, p: close[i] })).sort((a, b) => a.p - b.p)
    const groups = []
    for (const x of px) {
      const g = groups.find((g) => Math.abs(g.p / x.p - 1) < 0.03)
      if (g) { g.n++; g.p = (g.p * (g.n - 1) + x.p) / g.n; g.i = x.i } else groups.push({ p: x.p, n: 1, i: x.i })
    }
    return groups.map((g) => ({ price: r2(g.p), touches: Math.max(1, close.filter((c) => Math.abs(c / g.p - 1) < 0.015).length >> 2), label: `${fmt(dates[g.i])} ${kind}` }))
  }
  const lastClose = close[N - 1]
  const support = cluster(lowsIdx, 'low').filter((l) => l.price < lastClose * 1.02).sort((a, b) => b.price - a.price).slice(0, 3)
  const resistance = cluster(highsIdx, 'high').filter((l) => l.price > lastClose).sort((a, b) => a.price - b.price).slice(0, 4)
  const ceilingPx = 306
  const levels = { support, resistance, ceiling: { price: ceilingPx, label: 'Two tops near 306' } }

  // timeline (walk-forward)
  const timeline = []
  for (let i = 0; i < N; i++) {
    if (i < 20) { timeline.push({ date: dates[i], buy_lo: null, buy_hi: null, sell_lo: null, sell_hi: null, stop: null, state: 'NEUTRAL' }); continue }
    const lo20 = Math.min(...close.slice(i - 19, i + 1))
    const hi60 = Math.max(...close.slice(Math.max(0, i - 59), i + 1))
    const within = (type, n) => flags.some((f) => f.type === type && dates.indexOf(f.date) <= i && i - dates.indexOf(f.date) <= n)
    let state = 'NEUTRAL'
    if (within('BULK_BUY', 10) && within('IGNITION', 15)) state = 'CAMPAIGN'
    else if (within('IGNITION', 3)) state = 'IGNITION'
    else if (within('PUMP_FADE', 6) || (within('IGNITION', 10) && close[i] < Math.max(...close.slice(i - 10, i)) * 0.95)) state = 'FADING'
    else if (within('FLUSH', 3)) state = 'FLUSH'
    else if (within('QUIET_BASE', 6)) state = 'QUIET_BASE'
    const sellHi = Math.min(hi60 * 1.01, ceilingPx)
    timeline.push({
      date: dates[i], buy_lo: r2(lo20 * 0.99), buy_hi: r2(lo20 * 1.03), sell_lo: r2(Math.min(hi60 * 0.96, sellHi * 0.97)), sell_hi: r2(sellHi),
      stop: r2(lo20 * 0.965), state,
    })
  }

  // entry signals + back-test
  const simulate = (signals, stopFor) => {
    const trades = []
    let busyUntil = -1
    for (const s of signals) {
      const e = s + 1
      if (e >= N - 1 || e <= busyUntil) continue
      const entry = close[e], stop = stopFor(s)
      let hi = entry, exit = null
      for (let j = e + 1; j < N && j <= e + 10; j++) {
        hi = Math.max(hi, close[j])
        let reason = null
        if (close[j] <= stop) reason = 'stop'
        else if (close[j] >= entry * 1.1) reason = 'target'
        else if (close[j] <= hi * 0.93) reason = 'trail'
        else if (j === e + 10) reason = 'time'
        if (reason) { exit = { j, reason }; break }
      }
      if (!exit) continue
      busyUntil = exit.j
      trades.push({ entry_i: e, entry_date: dates[e], entry_px: entry, exit_date: dates[exit.j], exit_px: close[exit.j], ret_pct: r1((close[exit.j] / entry - 1) * 100), exit_reason: exit.reason })
    }
    return trades
  }
  const stats = (trades) => {
    if (!trades.length) return null
    const rets = trades.map((t) => t.ret_pct)
    return { n: trades.length, win_rate: r2(rets.filter((x) => x > 0).length / rets.length), median_ret: r1(median(rets)), avg_ret: r1(mean(rets)), worst: Math.min(...rets), horizon_days: 10, thin: rets.length < 8 }
  }
  const supportAt = (i) => Math.min(...close.slice(Math.max(0, i - 40), i))
  const e1 = [], e3 = [], e2 = fluIdx.filter((i) => close[i + 1] > low[i]), e4 = []
  for (let i = 45; i < N - 1; i++) {
    const sp = supportAt(i)
    if (close[i] <= sp * 1.015 && dd20[i] <= -12) e1.push(i)
    const baseDay = flags.filter((f) => f.type === 'QUIET_BASE').map((f) => dates.indexOf(f.date)).find((b) => b < i && i - b <= 20)
    if (baseDay !== undefined) {
      const bh = Math.max(...close.slice(baseDay - 10, baseDay + 1))
      if (close[i] > bh * 1.03 && volRatio[i] >= 1.5) e3.push(i)
    }
  }
  if (withDeals) for (const i of ignIdx) if (delivery[i] < 20 || bulk.slice(Math.max(0, i - 2), i + 3).some((b) => b >= 10)) e4.push(i)
  const baseLowAt = (s) => { const b = flags.filter((f) => f.type === 'QUIET_BASE').map((f) => dates.indexOf(f.date)).filter((b) => b < s).pop() ?? s - 10; return Math.min(...close.slice(Math.max(0, b - 10), b + 1)) * 0.99 }
  const t1 = simulate(e1, (s) => supportAt(s) * 0.97)
  const t2 = simulate(e2, (s) => low[s] * 0.98)
  const t3 = simulate(e3, baseLowAt)
  const t4 = simulate(e4, (s) => close[s] * 0.93)
  const lastTimeline = timeline[N - 1]
  const liveNow = (sigs) => sigs.some((s) => s >= N - 3)
  const lastSupport = supportAt(N - 1)
  const lastFlush = fluIdx[fluIdx.length - 1]
  const lastBaseHigh = (() => { const b = flags.filter((f) => f.type === 'QUIET_BASE').map((f) => dates.indexOf(f.date)).pop(); return b === undefined ? null : Math.max(...close.slice(b - 10, b + 1)) })()
  const entries = [
    { id: 'E1', name: 'Support starter', rule: 'Buy a third when the close sits within 1.5% of the nearest support and the stock is 12% or more below its 20-day high.', trigger_price: r2(lastSupport * 1.015), stop: r2(lastSupport * 0.97), size: '1/3', status: liveNow(e1) ? 'live' : 'waiting', needs: [], backtest: stats(t1) },
    { id: 'E2', name: 'Flush add', rule: 'After a flush day, buy at the next close if it holds above the flush-day low.', trigger_price: r2(low[lastFlush]), stop: r2(low[lastFlush] * 0.98), size: '1/3', status: liveNow(e2) ? 'live' : 'waiting', needs: [], backtest: stats(t2) },
    { id: 'E3', name: 'Quiet base, then spark', rule: 'After a quiet base, buy when the close clears the base high by 3% and volume is 1.5x normal or more.', trigger_price: lastBaseHigh ? r2(lastBaseHigh * 1.03) : null, stop: r2(baseLowAt(N - 1)), size: '1/3', status: liveNow(e3) ? 'live' : 'waiting', needs: [], backtest: stats(t3) },
    { id: 'E4', name: 'Campaign start', rule: 'On an ignition day backed by bulk buying or delivery under 20%, buy the next session if the open is within 4% of the spike close.', trigger_price: null, stop: null, size: '1/3', status: withDeals ? (liveNow(e4) ? 'live' : 'waiting') : 'not_applicable', needs: withDeals ? [] : ['delivery', 'deals'], backtest: withDeals ? stats(t4) : null },
  ]
  const tradeLog = [['E1', t1], ['E2', t2], ['E3', t3], ['E4', t4]].flatMap(([rule, ts]) => ts.map((t) => { const { entry_i, ...rest } = t; return { rule, ...rest } })).sort((a, b) => (a.entry_date < b.entry_date ? -1 : 1))

  const targets = [...resistance.map((r) => r.price), ceilingPx].slice(0, 3)
  const plan = {
    entries,
    exits: [
      { id: 'X1', name: 'Scale out at resistance', rule: 'Sell a third at each of the first three resistance levels above your entry.', targets },
      { id: 'X2', name: 'Sell into bulk buying', rule: 'On campaign trades, sell a third on each day with large bulk or block buying.', targets: [] },
      { id: 'X3', name: 'Trailing stop', rule: 'Exit if the close falls 7% below the highest close since entry.', targets: [] },
      { id: 'X4', name: 'Stay out of the ceiling', rule: 'Do not hold through the ceiling zone near 306.', targets: [ceilingPx] },
    ],
    stop_rule: `Close below ${r2(lastSupport * 0.97)} (3% under support)`,
    time_stop_days: 10,
  }

  // risk
  const sortedVol = [...vol].sort((a, b) => b - a)
  const top5 = Math.ceil(N * 0.05)
  const conc = Math.round((sortedVol.slice(0, top5).reduce((s, x) => s + x, 0) / vol.reduce((s, x) => s + x, 0)) * 100)
  const ignFade = flags.filter((f) => f.type === 'PUMP_FADE').length
  const vola = r1(Math.sqrt(mean(ret.slice(-20).map((x) => x * x))) * Math.sqrt(252) * 100)
  const components = [
    { name: 'Volume concentration', value: `top 5% of days = ${conc}% of volume`, points: conc > 25 ? 20 : 12 },
    { name: 'Ignition frequency', value: `${ignIdx.length} ignition days in ${N} sessions`, points: Math.min(20, ignIdx.length * 6) },
    { name: 'Pump-fade rate', value: `${ignFade} of ${ignIdx.length} ignitions faded within 5 sessions`, points: ignIdx.length ? Math.round((ignFade / ignIdx.length) * 20) : 0 },
    { name: 'Low-delivery spikes', value: withDeals ? `${flags.filter((f) => f.type === 'LOW_DELIVERY_SPIKE').length} spikes on thin delivery` : 'needs delivery data', points: withDeals ? 10 : 0 },
    { name: '20-day volatility', value: `${vola}% annualised`, points: Math.min(20, Math.round(vola / 4)) },
  ]
  const score = Math.min(100, components.reduce((s, c) => s + c.points, 0) + 10)
  const risk = { score, label: score >= 80 ? 'Extreme' : score >= 60 ? 'High' : score >= 35 ? 'Elevated' : 'Low', components }

  // current
  const lastVr = volRatio[N - 1], lastDd = dd20[N - 1]
  const inBuy = lastClose >= lastTimeline.buy_lo && lastClose <= lastTimeline.buy_hi
  const inSell = lastClose >= lastTimeline.sell_lo
  const stance = entries.some((e) => e.status === 'live') ? 'BUY_TRIGGERED' : inSell ? 'SELL_ZONE' : inBuy ? 'STARTER' : 'WAIT'
  const headline = stance === 'WAIT'
    ? `Price is ${Math.abs(lastDd)}% off its 20-day high with no trigger yet. Wait for support near ${r2(lastSupport)} or a volume spark.`
    : stance === 'STARTER'
      ? `Price is inside the starter zone (${lastTimeline.buy_lo} to ${lastTimeline.buy_hi}). A small first position is the only reasonable size.`
      : stance === 'SELL_ZONE' ? 'Price is in the sell zone. Past rallies here stalled.' : 'An entry rule fired on the latest session.'
  const current = { date: dates[N - 1], close: lastClose, dd20: lastDd, vol_ratio: lastVr, state: lastTimeline.state, stance, headline }

  const narrative = {
    summary: `KROSS.NS has had ${ignIdx.length} ignition days in ${N} sessions, and ${ignFade} of them faded within five sessions. Both rallies that reached the 306 area turned back. The latest close of ${lastClose} sits ${Math.abs(lastDd)}% below its 20-day high on volume at ${lastVr}x normal.`,
    bullets: [
      `Volume is concentrated: the top 5% of days carry ${conc}% of all volume.`,
      `The nearest support is ${r2(lastSupport)}; the first resistance above price is ${resistance[0]?.price ?? 'n/a'}.`,
      `Entry E1 has ${entries[0].backtest?.n ?? 0} back-tested trades, which is a thin sample.`,
    ],
    caveats: ['Back-test samples are small; treat win rates as rough.', 'Volume and price patterns cannot prove manipulation.', 'This is pattern analysis of past data, not advice.'],
    model: 'claude-sonnet-5-5', verified: true,
  }

  const result = {
    meta: {
      symbol: 'KROSS.NS', source: withDeals ? 'csv' : 'yahoo', start: dates[0], end: dates[N - 1], n_days: N,
      has_ohlc: true, has_volume: true, has_delivery: withDeals, has_deals: withDeals,
      warnings: withDeals ? [] : ['Yahoo has no delivery % or bulk-deal data. Delivery-based signals are switched off.'],
    },
    series, swings, flags, levels, timeline, current, plan, backtest: { trades: tradeLog }, risk, narrative,
  }
  return result
}

for (const [name, deals] of [['sample.json', false], ['sample-csv.json', true]]) {
  const res = build(deals)
  fs.writeFileSync(path.join(outDir, name), JSON.stringify(res))
  console.log(name, 'rows', res.series.length, 'flags', res.flags.length, 'swings', res.swings.length, 'trades', res.backtest.trades.length, 'stance', res.current.stance, 'risk', res.risk.score)
}
