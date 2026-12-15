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
 * A service with several resources lists the same metric once per resource (Errors for each Lambda function);
 * taking them in turns by label keeps one metric from filling every slot and hiding the rest.
 */
export function pickMetrics(all: MetricDescriptor[], max = 6): MetricDescriptor[] {
  const curated = all.filter((m) => m.curated)
  const pool = curated.length > 0 ? curated : all
  if (pool.length <= max) return pool.slice()
  const byLabel = new Map<string, MetricDescriptor[]>()
  for (const m of pool) byLabel.set(m.label, [...(byLabel.get(m.label) ?? []), m])
  const picked: MetricDescriptor[] = []
  for (let round = 0; picked.length < max; round++) {
    const before = picked.length
    for (const group of byLabel.values()) {
      if (round < group.length) picked.push(group[round])
      if (picked.length === max) break
    }
    if (picked.length === before) break
  }
  return picked
}

const dimsText = (r: MetricRef): string =>
  Object.entries(r.dimensions ?? {})
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([, v]) => v)
    .join(' · ')

/**
 * The name to show for each metric of a list, in the same order. A label that appears more than once gets what tells
 * the metrics apart: the resource (its dimensions, e.g. the function name) and, if that is not enough, the statistic.
 */
export function metricTitles(list: MetricDescriptor[]): string[] {
  const count = (keys: string[]) => keys.reduce((acc, k) => acc.set(k, (acc.get(k) ?? 0) + 1), new Map<string, number>())
  const labels = count(list.map((m) => m.label))
  const withDims = list.map((m) => {
    const dims = dimsText(m.ref)
    return labels.get(m.label)! > 1 && dims ? `${m.label} · ${dims}` : m.label
  })
  const repeated = count(withDims)
  return withDims.map((t, i) => (repeated.get(t)! > 1 ? `${t} (${list[i].ref.stat})` : t))
}

/** True when the metric is one of this service's (same connection, same service key and, if both say, same region). */
export const belongsTo = (service: Pick<Service, 'connectionId' | 'key' | 'region'>, metric: MetricDescriptor): boolean =>
  metric.ref.connectionId === service.connectionId &&
  metric.ref.service === service.key &&
  (metric.ref.region === undefined || service.region === undefined || metric.ref.region === service.region)
