import { useId } from 'react'
import type { WorkedExample as WorkedExampleData } from '../types'
import { useScope } from './CoachProvider'
import { workedExampleSteps } from './logic'

/** The pretend-money walk-through: budget, one third, shares, loss at the stop, gain at the target. */
export default function WorkedExample({ example }: { example: WorkedExampleData | null | undefined }) {
  const id = useId()
  if (!example) return null
  const steps = workedExampleSteps(example)
  if (steps.length === 0) return null
  return (
    <figure className="worked" aria-labelledby={id}>
      <figcaption className="worked-head">
        <span id={id} className="worked-title">
          Worked example{example.rule_id ? ` using rule ${example.rule_id}` : ''}
        </span>
        <strong className="worked-pretend">Pretend money, for learning only</strong>
      </figcaption>
      <ol className="worked-steps">
        {steps.map((s) => (
          <li key={s.key} className={`worked-step worked-${s.key}`}>
            <div className="worked-fig tnum">{s.figure}</div>
            <div className="worked-txt">
              <div className="worked-label">{s.label}</div>
              <p>{s.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </figure>
  )
}

/** Reads the worked example from the nearest coach answer. Renders nothing until one has arrived. */
export function ScopedWorkedExample() {
  const { response } = useScope()
  return <WorkedExample example={response?.worked_example ?? null} />
}
