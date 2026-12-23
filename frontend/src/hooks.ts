import { useCallback, useEffect, useState } from 'react'

export interface LoadState<T> {
  data: T | null
  error: string | null
  loading: boolean
  reload: () => void
  setData: (updater: (prev: T | null) => T | null) => void
}

/** Loads data when `deps` change, with abort on change/unmount. Keeps the last good data while reloading. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[]): LoadState<T> {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: true })
  const [tick, setTick] = useState(0)

  useEffect(() => {
    const ac = new AbortController()
    setState((s) => ({ ...s, loading: true, error: null }))
    fn(ac.signal)
      .then((data) => {
        if (!ac.signal.aborted) setState({ data, error: null, loading: false })
      })
      .catch((e: unknown) => {
        if (ac.signal.aborted || (e as { name?: string })?.name === 'AbortError') return
        setState((s) => ({ data: s.data, error: e instanceof Error ? e.message : 'Something went wrong.', loading: false }))
      })
    return () => ac.abort()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])

  const reload = useCallback(() => setTick((t) => t + 1), [])
  const setData = useCallback((updater: (prev: T | null) => T | null) => setState((s) => ({ ...s, data: updater(s.data) })), [])
  return { ...state, reload, setData }
}

export function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : 'Something went wrong.'
}
