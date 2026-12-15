import { describe, expect, it } from 'vitest'
import { fixtures } from '../api/fixtures'
import type { MetricDescriptor, MetricRef, Series } from '../api/types'
import { belongsTo, metricTitles, pickMetrics, refKey, seriesFor } from './metrics'

const ref = (over: Partial<MetricRef> = {}): MetricRef => ({
  connectionId: 'conn-aws-1', service: 'AWS/Lambda', metric: 'Duration', stat: 'p95',
  dimensions: { FunctionName: 'a' }, region: 'us-east-2', ...over,
})
const metric = (curated: boolean, over: Partial<MetricRef> = {}): MetricDescriptor => ({ ref: ref(over), label: over.metric ?? 'm', unit: 'Count', curated })
const series = (r: MetricRef, v: number): Series => ({ ref: r, label: 'x', unit: 'Count', periodSeconds: 300, points: [{ t: '2026-12-12T18:00:00Z', v }], provenance: { origin: 'demo', fetchedAt: '2026-12-12T18:00:00Z' } })

describe('refKey', () => {
  it('ignores the order of the dimensions', () => {
    expect(refKey(ref({ dimensions: { A: '1', B: '2' } }))).toBe(refKey(ref({ dimensions: { B: '2', A: '1' } })))
  })
  it('tells apart statistic, resource, region and connection', () => {
    const base = refKey(ref())
    expect(refKey(ref({ stat: 'Average' }))).not.toBe(base)
    expect(refKey(ref({ dimensions: { FunctionName: 'b' } }))).not.toBe(base)
    expect(refKey(ref({ region: 'us-west-2' }))).not.toBe(base)
    expect(refKey(ref({ connectionId: 'conn-aws-2' }))).not.toBe(base)
  })
})

describe('seriesFor', () => {
  it('gives each card its own series when the same metric comes with another statistic or another resource', () => {
    const p95 = series(ref({ stat: 'p95' }), 95)
    const avg = series(ref({ stat: 'Average' }), 10)
    const other = series(ref({ dimensions: { FunctionName: 'b' } }), 7)
    const all = [p95, avg, other]
    expect(seriesFor(all, ref({ stat: 'Average' }))?.points[0].v).toBe(10)
    expect(seriesFor(all, ref({ dimensions: { FunctionName: 'b' } }))?.points[0].v).toBe(7)
    expect(seriesFor(all, ref({ stat: 'p95' }))?.points[0].v).toBe(95)
  })
  it('returns undefined when no series matches', () => {
    expect(seriesFor([series(ref(), 1)], ref({ metric: 'Errors' }))).toBeUndefined()
  })
  it('still finds the fixture series of the demo (strict matching must not break the demo)', () => {
    const errors = fixtures.serviceMetrics.find((m) => m.ref.metric === 'Errors')!
    expect(seriesFor(fixtures.metricsQuery, errors.ref)).toBeDefined()
  })
})

describe('pickMetrics', () => {
  it('shows only the curated ones when there are some', () => {
    const picked = pickMetrics([metric(true, { metric: 'Errors' }), metric(false, { metric: 'Other' })])
    expect(picked.map((m) => m.ref.metric)).toEqual(['Errors'])
  })
  it('falls back to the first generic ones when the service has no curated metrics', () => {
    const generic = ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map((n) => metric(false, { metric: n }))
    expect(pickMetrics(generic).map((m) => m.ref.metric)).toEqual(['A', 'B', 'C', 'D', 'E', 'F'])
    expect(pickMetrics(generic, Infinity)).toHaveLength(7)
  })
  it('takes the metrics in turns when one of them repeats once per resource, so the others are not hidden', () => {
    const fns = ['a', 'b', 'c', 'd', 'e', 'f']
    const lambda = [
      ...fns.map((f) => ({ ...metric(true, { metric: 'Errors', dimensions: { FunctionName: f } }), label: 'Errores' })),
      ...fns.map((f) => ({ ...metric(true, { metric: 'Duration', dimensions: { FunctionName: f } }), label: 'Duración' })),
      ...fns.map((f) => ({ ...metric(true, { metric: 'Throttles', dimensions: { FunctionName: f } }), label: 'Limitadas' })),
    ]
    const picked = pickMetrics(lambda)
    expect(picked.map((m) => `${m.label}:${m.ref.dimensions?.FunctionName}`)).toEqual([
      'Errores:a', 'Duración:a', 'Limitadas:a', 'Errores:b', 'Duración:b', 'Limitadas:b',
    ])
    expect(pickMetrics(lambda, Infinity)).toEqual(lambda)
  })
  it('returns nothing for a service that exposes nothing', () => {
    expect(pickMetrics([])).toEqual([])
  })
})

describe('belongsTo', () => {
  const lambda = { connectionId: 'conn-aws-1', key: 'AWS/Lambda', region: 'us-east-2' }
  it('accepts a metric of that service and rejects one of another service or connection', () => {
    expect(belongsTo(lambda, metric(true))).toBe(true)
    expect(belongsTo(lambda, metric(true, { service: 'AWS/S3' }))).toBe(false)
    expect(belongsTo(lambda, metric(true, { connectionId: 'conn-aws-2' }))).toBe(false)
  })
  it('rejects the same service in another region, but does not require a region when one side has none', () => {
    expect(belongsTo(lambda, metric(true, { region: 'us-west-2' }))).toBe(false)
    expect(belongsTo({ ...lambda, region: undefined }, metric(true))).toBe(true)
    expect(belongsTo(lambda, metric(true, { region: undefined }))).toBe(true)
  })
})

describe('metricTitles', () => {
  it('keeps a label as it is when it is the only one with that name', () => {
    expect(metricTitles([metric(true, { metric: 'Errors' }), metric(true, { metric: 'Duration' })])).toEqual(['Errors', 'Duration'])
  })
  it('adds the resource when the same label appears for two resources', () => {
    const list = [
      { ...metric(true, { metric: 'Errors', dimensions: { FunctionName: 'claudios-api' } }), label: 'Errores' },
      { ...metric(true, { metric: 'Errors', dimensions: { FunctionName: 'claudios-alerts' } }), label: 'Errores' },
      { ...metric(true, { metric: 'Duration', dimensions: { FunctionName: 'claudios-api' } }), label: 'Duración' },
    ]
    expect(metricTitles(list)).toEqual(['Errores · claudios-api', 'Errores · claudios-alerts', 'Duración'])
  })
  it('adds the statistic when the resource is not enough to tell them apart', () => {
    const list = [
      { ...metric(true, { metric: 'Duration', stat: 'p95' }), label: 'Duración' },
      { ...metric(true, { metric: 'Duration', stat: 'Average' }), label: 'Duración' },
    ]
    expect(metricTitles(list)).toEqual(['Duración · a (p95)', 'Duración · a (Average)'])
  })
  it('does not invent a suffix for a repeated label without dimensions', () => {
    const list = [metric(true, { metric: 'X', dimensions: undefined, stat: 'Sum' }), metric(true, { metric: 'X', dimensions: undefined, stat: 'Average' })]
    expect(metricTitles(list)).toEqual(['X (Sum)', 'X (Average)'])
  })
})
