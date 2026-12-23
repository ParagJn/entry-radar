import type { ReactNode } from 'react'
import { useCoach, useScope } from './CoachProvider'

/** A responsive row of coach notes. Renders no element at all while the Coach is off, so the page layout is unchanged. */
export default function CoachRow({ children }: { children: ReactNode }) {
  const { enabled } = useCoach()
  const { state } = useScope()
  if (!enabled || state === 'off') return null
  return <div className="coach-row">{children}</div>
}
