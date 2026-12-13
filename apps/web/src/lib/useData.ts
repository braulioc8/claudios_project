import { useCallback, useEffect, useState } from 'react'

export interface DataState<T> {
  data?: T
  error?: Error
  loading: boolean
  reload: () => void
}

/** Runs `load` on mount (and on `reload`). Ignores answers that arrive after the view is gone. */
export function useData<T>(load: () => Promise<T>, deps: unknown[] = []): DataState<T> {
  const [state, setState] = useState<{ data?: T; error?: Error; loading: boolean }>({ loading: true })
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let alive = true
    setState((s) => ({ data: s.data, loading: true }))
    load()
      .then((data) => alive && setState({ data, loading: false }))
      .catch((e: unknown) => alive && setState({ error: e instanceof Error ? e : new Error(String(e)), loading: false }))
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])
  const reload = useCallback(() => setTick((t) => t + 1), [])
  return { ...state, reload }
}
