import { useId, useState } from 'react'
import CoachSlot from './CoachNote'
import { useCoach, useScope } from './CoachProvider'
import { isSectionId } from './sections'

/**
 * An extra table row under one entry rule: a small "What does this rule mean?" toggle that opens the rule's note.
 * It adds a valid <tr><td colSpan> and leaves every existing column and cell untouched. Renders nothing when the Coach is off.
 */
export default function EntryCoachRow({ ruleId, colSpan }: { ruleId: string; colSpan: number }) {
  const { enabled } = useCoach()
  const { state } = useScope()
  const [open, setOpen] = useState(false)
  const panel = useId()
  const sectionId = `entry_${ruleId}`
  if (!enabled || state === 'off' || !isSectionId(sectionId)) return null
  return (
    <tr className="coach-row-tr" data-coach-row={ruleId}>
      <td colSpan={colSpan}>
        <button type="button" className="coach-more" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((o) => !o)}>
          What does this rule mean?
        </button>
        <div id={panel} hidden={!open}>
          {open && <CoachSlot id={sectionId} bare />}
        </div>
      </td>
    </tr>
  )
}
