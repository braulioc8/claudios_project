import { useState } from 'react'
import { api } from '../api/client'
import type { Dashboard, MetricRef } from '../api/types'
import { togglePin } from './pins'

/**
 * The pinned metrics of the workspace, with a `toggle` that saves to the API.
 * One save at a time (a second click is ignored while `busy`), because every save replaces the whole list.
 * The list only changes once the API confirmed it: if the save fails, the metric is not shown as pinned.
 */
export function usePins(initial: Dashboard | undefined) {
  const [dashboard, setDashboard] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function toggle(metric: { ref: MetricRef; title: string }) {
    if (!dashboard || busy) return
    setBusy(true)
    setError('')
    try {
      setDashboard(await togglePin(api.saveDashboard, dashboard, metric))
    } catch (err) {
      setError(err instanceof Error ? `No se guardó: ${err.message}` : 'No se pudo guardar el cambio.')
    } finally {
      setBusy(false)
    }
  }

  return { dashboard, busy, error, toggle }
}
