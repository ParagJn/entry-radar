import { useCoach } from './CoachProvider'

/** The top-bar switch. Off means no coach UI at all and no requests. */
export default function CoachToggle() {
  const { enabled, setEnabled, standard } = useCoach()
  return (
    <div className="coach-toggle">
      <button
        type="button" role="switch" aria-checked={enabled} className={`coach-switch ${enabled ? 'on' : ''}`}
        onClick={() => setEnabled(!enabled)}
      >
        <span className="coach-track" aria-hidden><span className="coach-knob" /></span>
        <span className="coach-switch-l">Coach: explain things to me</span>
      </button>
      {standard && (
        <span className="coach-chip" role="status" title={standard.warning ?? undefined}>Coach is using standard explanations</span>
      )}
    </div>
  )
}
