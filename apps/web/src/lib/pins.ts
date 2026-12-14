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

/**
 * `refKey` of the pinned metrics the panel asked data for: the first `max` of the dashboard it read when it loaded.
 * A pin that appears later (kept from another tab when saving) is not here, and its card must not say "no data".
 */
export const loadedKeys = (loaded: Dashboard, max: number): Set<string> =>
  new Set(pinnedItems(loaded).slice(0, max).map((i) => refKey(i.ref)))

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

/** What the person asked for by clicking: decided once, from what they see, so a later read cannot turn it around. */
export type PinAction = 'pin' | 'unpin'
export const pinAction = (shown: Dashboard, ref: MetricRef): PinAction => (isPinned(shown, ref) ? 'unpin' : 'pin')

/** The two routes the save needs. The contract has no "add one widget": only read the list and replace it. */
export interface PinSource {
  dashboard(): Promise<Dashboard>
  saveDashboard(dashboard: Dashboard): Promise<Dashboard>
}

export interface PinResult {
  /** The list as the API holds it after this click. */
  dashboard: Dashboard
  /** The list the API held was not the one the page was showing: someone else changed it, and that change was kept. */
  changedElsewhere: boolean
}

/** Which widgets a list has and which metrics they hold: enough to tell if two lists are the same. */
const signature = (d: Dashboard): string =>
  JSON.stringify(d.widgets.map((w) => [w.id, w.kind, (w.refs ?? []).map(refKey)]))

/**
 * Pins or unpins `metric`. Every save replaces the whole list, so saving what the page loaded minutes ago would erase
 * what another tab or person changed since. This reads the list again right before writing and applies only what the
 * person asked for on top of it. Asking for something already true in the latest list (pinning what another tab
 * pinned) saves nothing.
 *
 * It narrows the window to the moment between that read and the write, but cannot close it: that needs the API to
 * refuse a write made over a stale version, which the contract does not offer.
 * Rejects if the read or the save fails, and never touches `shown`.
 */
export async function togglePin(
  source: PinSource,
  shown: Dashboard,
  metric: { ref: MetricRef; title: string },
): Promise<PinResult> {
  const action = pinAction(shown, metric.ref)
  const latest = await source.dashboard()
  const changedElsewhere = signature(shown) !== signature(latest)
  if (isPinned(latest, metric.ref) === (action === 'pin')) return { dashboard: latest, changedElsewhere }
  const next = action === 'pin' ? pinMetric(latest, metric) : unpinMetric(latest, metric.ref)
  return { dashboard: await source.saveDashboard(next), changedElsewhere }
}
