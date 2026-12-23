import { CHART_LEGEND } from './coachStatic'

/** Static "How to read this chart": always available, whatever the coach request does. */
export default function ChartLegend() {
  return (
    <div className="coach-block coach-legend">
      <h4>How to read this chart</h4>
      <dl className="coach-legend-list">
        {CHART_LEGEND.map((l) => (
          <div key={l.key}>
            <dt>{l.name}</dt>
            <dd>{l.text}</dd>
          </div>
        ))}
      </dl>
    </div>
  )
}
