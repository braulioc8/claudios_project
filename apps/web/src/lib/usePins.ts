import { useEffect, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { Dashboard, MetricRef } from '../api/types'
import { togglePin } from './pins'

/**
 * The pinned metrics of the workspace, with a `toggle` that saves to the API.
 * One save at a time (a second click is ignored while `busy`), because every save replaces the whole list.
 * The list only changes once the API confirmed it: if the save fails, the metric is not shown as pinned.
 * Before saving it reads the list again, so a change made from another tab is kept; `notice` says when that happened.
 */
export function usePins(initial: Dashboard | undefined) {
  const [dashboard, setDashboard] = useState(initial)
  // A reload of the page's data brings a new dashboard (or the first one, if the first read failed): take it
  // instead of keeping whatever this hook saw first. A save only changes `dashboard`, never `initial`.
  useEffect(() => setDashboard(initial), [initial])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function toggle(metric: { ref: MetricRef; title: string }) {
    if (!dashboard || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await togglePin(api, dashboard, metric)
      setDashboard(result.dashboard)
      if (result.changedElsewhere) setNotice('Alguien cambió el tablero desde otra pestaña mientras tanto. Conservamos ese cambio y ya lo ves aquí.')
    } catch (err) {
      // The API's own message when it sent one; a plain one when the request never got an answer (network, CORS).
      setError(`No se guardó: ${err instanceof ApiError ? err.message : 'no pudimos hablar con la API. Revisa tu conexión e inténtalo de nuevo.'}`)
    } finally {
      setBusy(false)
    }
  }

  return { dashboard, busy, error, notice, toggle }
}
