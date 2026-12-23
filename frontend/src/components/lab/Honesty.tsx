import { useMemo } from 'react'
import EChart from '../EChart'
import Help from './Help'
import { heatmapOption } from '../../charts/labModel'
import { fmtDate, fmtPct, fmtShare } from '../../lib'
import {
  bestTry, fmtProfitFactor, luckZone, retTone, sensitivityHasData, SPLIT_LABEL, TRIES_COMPARE_AT, triesMessage, type LabTry,
} from '../../lab'
import type { LabLuck, LabResult, LabSensitivity, LabSplit, LabStats } from '../../types'
import CoachSlot from '../../coach/CoachNote'

function MiniStats({ title, s }: { title: string; s: LabStats | null }) {
  return (
    <div className="mini">
      <div className="mini-t">{title}</div>
      {s == null ? (
        <div className="muted tiny">Not enough trades.</div>
      ) : (
        <dl>
          <div><dt>Trades</dt><dd className="tnum">{s.n}</dd></div>
          <div><dt>Win rate</dt><dd className="tnum">{fmtShare(s.win_rate)}</dd></div>
          <div><dt>Median</dt><dd className={`tnum ${retTone(s.median_ret)}`}>{fmtPct(s.median_ret)}</dd></div>
          <div><dt>Profit factor</dt><dd className="tnum">{fmtProfitFactor(s.profit_factor)}</dd></div>
        </dl>
      )}
    </div>
  )
}

function SplitBlock({ split }: { split: LabSplit | null }) {
  return (
    <div className="honest-block">
      <h3>Earlier half vs later half <Help term="Earlier vs later (out-of-sample)" /></h3>
      {split == null ? (
        <p className="muted">The split was not part of this result.</p>
      ) : (
        <>
          <div className="split-pair">
            <MiniStats title="Earlier trades" s={split.earlier} />
            <MiniStats title={split.boundary_date ? `Later trades (from ${fmtDate(split.boundary_date)})` : 'Later trades'} s={split.later} />
          </div>
          <p className={`verdict-line verdict-${split.verdict}`}>
            <span className="verdict-tag">{SPLIT_LABEL[split.verdict]}</span> {split.message}
          </p>
        </>
      )}
    </div>
  )
}

function LuckBlock({ luck, asked }: { luck: LabLuck | null; asked: boolean }) {
  const zone = luck ? luckZone(luck.percentile) : 'low'
  return (
    <div className="honest-block">
      <h3>Random-luck check <Help term="Random-luck check" /></h3>
      {luck == null ? (
        <p className="muted">{asked ? 'The luck check needs at least 3 trades, so it was not run.' : 'Switched off. Tick "Check against random luck" in the settings to run it.'}</p>
      ) : (
        <>
          <div className="gauge" role="img" aria-label={`The rule beat ${Math.round(luck.percentile)} out of 100 random runs`}>
            <div className="gauge-track">
              <span className="gauge-zone z-low" />
              <span className="gauge-zone z-mid" />
              <span className="gauge-zone z-high" />
              <span className={`gauge-dot z-${zone}`} style={{ left: `${luck.percentile}%` }} />
            </div>
            <div className="gauge-scale tiny muted"><span>0</span><span>60</span><span>90</span><span>100</span></div>
          </div>
          <p className="gauge-read"><strong className="tnum">{Math.round(luck.percentile)}</strong> out of 100 random runs did worse than the rule{luck.runs ? ` (${luck.runs} runs)` : ''}.</p>
          <p className="gauge-sub tiny muted">
            Rule average {fmtPct(luck.rule_mean_ret)} per trade. Random picks averaged {fmtPct(luck.random_median_mean_ret)}.
          </p>
          <p className={`verdict-line verdict-luck-${zone}`}>{luck.message}</p>
        </>
      )}
    </div>
  )
}

function Heatmap({ s }: { s: LabSensitivity }) {
  const option = useMemo(() => heatmapOption(s), [s])
  return <EChart option={option} style={{ height: 360 }} ariaLabel={`Median return for each ${s.x_label} and ${s.y_label} pair`} />
}

function SensitivityBlock({ s, asked }: { s: LabSensitivity | null; asked: boolean }) {
  return (
    <div className="honest-block honest-wide">
      <h3>How fragile are the settings? <Help term="Sensitivity" /></h3>
      {s == null ? (
        <p className="muted">{asked ? 'No grid came back for this run.' : 'Not run. Tick "Check how fragile the settings are" and run again. It is slower.'}</p>
      ) : (
        <>
          <p className="fhint">Each square is the middle result when the trailing stop and time stop move a little. Mostly green with similar numbers is a good sign. One lone green square is a warning.</p>
          {sensitivityHasData(s) ? <Heatmap s={s} /> : <p className="muted">Every square had too few trades to give a number.</p>}
          <p className={`verdict-line ${s.stable ? 'verdict-similar' : 'verdict-weaker_later'}`}>
            <span className="verdict-tag">{s.stable ? 'Steady' : 'Fragile'}</span> {s.message}
          </p>
        </>
      )}
    </div>
  )
}

export function TriesBlock({ tries }: { tries: LabTry[] }) {
  const best = bestTry(tries)
  const first = tries[0]
  return (
    <div className="honest-block honest-wide tries">
      <h3>Settings tried this visit <Help term="Overfitting (curve fitting)" /></h3>
      <p className="tries-line"><strong>{triesMessage(tries.length)}</strong></p>
      {tries.length >= TRIES_COMPARE_AT && best && first && (
        <div className="tries-compare">
          <div className="mini">
            <div className="mini-t">Your first try (#{first.order})</div>
            <div className={`stat-v tnum ${retTone(first.median)}`}>{fmtPct(first.median)}</div>
            <div className="stat-n">median return, {first.n} trades</div>
          </div>
          <div className="mini">
            <div className="mini-t">Best-looking try (#{best.order})</div>
            <div className={`stat-v tnum ${retTone(best.median)}`}>{fmtPct(best.median)}</div>
            <div className="stat-n">median return, {best.n} trades</div>
          </div>
          <p className="fhint">The best-looking one was picked because it looked best. That makes it look better than it will probably behave next time.</p>
        </div>
      )}
      <p className="fhint">This list is only kept while this page is open. It is not saved.</p>
    </div>
  )
}

export function IsThisReal({ result, tries, lucked, sensed }: { result: LabResult; tries: LabTry[]; lucked: boolean; sensed: boolean }) {
  return (
    <section className="card honest" aria-labelledby="lab-real-h">
      <h2 id="lab-real-h">Is this real?</h2>
      <p className="sub">A good-looking back-test can still be luck. These checks try to catch that. Passing them is not proof.</p>
      <CoachSlot id="lab_real" />
      <div className="honest-grid">
        <SplitBlock split={result.split} />
        <LuckBlock luck={result.luck_check} asked={lucked} />
        <SensitivityBlock s={result.sensitivity} asked={sensed} />
        <TriesBlock tries={tries} />
      </div>
    </section>
  )
}
