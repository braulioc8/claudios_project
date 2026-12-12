import type { Dashboard, MetricRef } from '../api/types'

const dimsKey = (dims: MetricRef['dimensions']): string =>
  Object.entries(dims ?? {})
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([k, v]) => `${k}=${v}`)
    .join(',')

/** Two refs point at the same metric when everything that identifies it matches (dimension order does not matter). */
export const refKey = (r: MetricRef): string =>
  [r.connectionId, r.service, r.metric, r.stat, r.region ?? '', dimsKey(r.dimensions)].join('|')

/** The metrics pinned to the dashboard, in the order they were pinned. */
export const pinnedRefs = (d: Dashboard): MetricRef[] =>
  d.widgets.filter((w) => w.kind === 'metric').flatMap((w) => w.refs ?? [])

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
