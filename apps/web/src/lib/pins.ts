import type { Dashboard, MetricRef } from '../api/types'
import { refKey } from './metrics'

/** The metrics pinned to the dashboard, in the order they were pinned. */
export const pinnedRefs = (d: Dashboard): MetricRef[] =>
  d.widgets.filter((w) => w.kind === 'metric').flatMap((w) => w.refs ?? [])

/** One entry per pinned metric, with the title of the widget it sits in: what the panel draws, one card each. */
export const pinnedItems = (d: Dashboard): { key: string; title: string; ref: MetricRef }[] =>
  d.widgets
    .filter((w) => w.kind === 'metric')
    .flatMap((w) => (w.refs ?? []).map((ref) => ({ key: `${w.id}|${refKey(ref)}`, title: w.title, ref })))

export const isPinned = (d: Dashboard, ref: MetricRef): boolean => pinnedRefs(d).some((r) => refKey(r) === refKey(ref))

/** A new dashboard with the metric added at the end. Pinning something already pinned changes nothing. */
export function pinMetric(d: Dashboard, metric: { ref: MetricRef; title: string }): Dashboard {
  if (isPinned(d, metric.ref)) return d
  return { ...d, widgets: [...d.widgets, { id: `pin:${refKey(metric.ref)}`, title: metric.title, kind: 'metric', refs: [metric.ref] }] }
}

/** A new dashboard without that metric. A widget that grouped several metrics keeps the others. */
export function unpinMetric(d: Dashboard, ref: MetricRef): Dashboard {
  const key = refKey(ref)
  const widgets = d.widgets.flatMap((w) => {
    if (w.kind !== 'metric' || !w.refs?.some((r) => refKey(r) === key)) return [w]
    const refs = w.refs.filter((r) => refKey(r) !== key)
    return refs.length > 0 ? [{ ...w, refs }] : []
  })
  return { ...d, widgets }
}

/**
 * Pins or unpins `metric` and saves the whole list with `save` (the contract only has "replace the dashboard").
 * Resolves with what the API answered; rejects if the save fails, and never touches `dashboard`.
 */
export function togglePin(
  save: (d: Dashboard) => Promise<Dashboard>,
  dashboard: Dashboard,
  metric: { ref: MetricRef; title: string },
): Promise<Dashboard> {
  return save(isPinned(dashboard, metric.ref) ? unpinMetric(dashboard, metric.ref) : pinMetric(dashboard, metric))
}
