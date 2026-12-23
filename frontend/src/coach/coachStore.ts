// A tiny request cache for the Coach, outside React so it is easy to test.
// One entry per result object (an analysis or a lab result): switching tabs never refetches, a new result always does.
// Failures are never cached past the last listener, so coming back later tries again.
import type { CoachResponse } from '../types'

export interface Snapshot {
  state: 'loading' | 'ready' | 'failed'
  response: CoachResponse | null
}
export const LOADING: Snapshot = { state: 'loading', response: null }

interface Entry {
  snap: Snapshot
  subs: Set<(s: Snapshot) => void>
  ctrl: AbortController | null
  timer: ReturnType<typeof setTimeout> | null
  started: boolean
}

const entries = new WeakMap<object, Entry>()

/** Wait a beat after the analysis renders so the coach never competes with first paint. */
export const START_DELAY_MS = 80

export function peek(key: object): Snapshot | null {
  return entries.get(key)?.snap ?? null
}

function publish(e: Entry, snap: Snapshot) {
  e.snap = snap
  for (const cb of [...e.subs]) {
    try {
      cb(snap)
    } catch {
      /* a broken listener must not break the others */
    }
  }
}

/**
 * Listen to the coach answer for `key`. The first listener starts the request (after a short delay);
 * later listeners share it. When the last listener leaves, an unfinished request is aborted.
 * Returns the unsubscribe function.
 */
export function subscribe(key: object, load: (signal: AbortSignal) => Promise<CoachResponse>, cb: (s: Snapshot) => void): () => void {
  let e = entries.get(key)
  if (!e) {
    e = { snap: LOADING, subs: new Set(), ctrl: null, timer: null, started: false }
    entries.set(key, e)
  }
  const entry = e
  entry.subs.add(cb)
  cb(entry.snap)
  if (entry.snap.state === 'loading' && !entry.started && !entry.timer) {
    entry.timer = setTimeout(() => {
      entry.timer = null
      entry.started = true
      const ctrl = new AbortController()
      entry.ctrl = ctrl
      let p: Promise<CoachResponse>
      try {
        p = load(ctrl.signal)
      } catch (err) {
        p = Promise.reject(err)
      }
      p.then(
        (response) => { if (!ctrl.signal.aborted) publish(entry, { state: 'ready', response }) },
        () => { if (!ctrl.signal.aborted) publish(entry, { state: 'failed', response: null }) },
      )
    }, START_DELAY_MS)
  }
  return () => {
    entry.subs.delete(cb)
    if (entry.subs.size === 0 && entry.snap.state !== 'ready') {
      if (entry.timer) clearTimeout(entry.timer)
      entry.timer = null
      entry.ctrl?.abort()
      if (entries.get(key) === entry) entries.delete(key)
    }
  }
}
