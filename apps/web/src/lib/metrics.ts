import type { MetricDescriptor, MetricRef, Series, Service } from '../api/types'

const dimsKey = (dims: MetricRef['dimensions']): string =>
  Object.entries(dims ?? {})
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([k, v]) => `${k}=${v}`)
    .join(',')

/**
 * What identifies a metric: connection, service, name, statistic, region and dimensions.
 * Two refs are the same metric only if all of it matches (the order of the dimensions does not matter).
 */
export const refKey = (r: MetricRef): string =>
  [r.connectionId, r.service, r.metric, r.stat, r.region ?? '', dimsKey(r.dimensions)].join('|')

/** The series that answers a metric. Matching only by service and name would mix up two statistics or two resources. */
export const seriesFor = (series: Series[], ref: MetricRef): Series | undefined =>
  series.find((s) => refKey(s.ref) === refKey(ref))

/**
 * The metrics to show for a service: the curated ones (they come first), or, when the catalog has none for it
 * (`curated: false` = the generic view, see the contract), the first `max` it exposes.
 */
export function pickMetrics(all: MetricDescriptor[], max = 6): MetricDescriptor[] {
  const curated = all.filter((m) => m.curated)
  return (curated.length > 0 ? curated : all).slice(0, max)
}

/** True when the metric is one of this service's (same connection, same service key and, if both say, same region). */
export const belongsTo = (service: Pick<Service, 'connectionId' | 'key' | 'region'>, metric: MetricDescriptor): boolean =>
  metric.ref.connectionId === service.connectionId &&
  metric.ref.service === service.key &&
  (metric.ref.region === undefined || service.region === undefined || metric.ref.region === service.region)
