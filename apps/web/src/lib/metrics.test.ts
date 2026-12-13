import { describe, expect, it } from 'vitest'
import { fixtures } from '../api/fixtures'
import type { MetricDescriptor, MetricRef, Series } from '../api/types'
import { belongsTo, pickMetrics, refKey, seriesFor } from './metrics'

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
