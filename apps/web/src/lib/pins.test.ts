import { describe, expect, it, vi } from 'vitest'
import type { Dashboard, MetricRef } from '../api/types'
import { refKey } from './metrics'
import { isPinned, pinMetric, pinnedItems, pinnedRefs, togglePin, unpinMetric } from './pins'

const ref = (metric: string, dimensions: Record<string, string> = { FunctionName: 'f' }): MetricRef => ({
  connectionId: 'conn-aws-1', service: 'AWS/Lambda', metric, dimensions, stat: 'Sum', region: 'us-east-2',
})
const empty: Dashboard = { widgets: [] }

describe('pinMetric / unpinMetric', () => {
  it('pins a metric as a widget with its title and ref, without changing the original', () => {
    const next = pinMetric(empty, { ref: ref('Errors'), title: 'Lambda · Errores' })
    expect(next.widgets).toHaveLength(1)
    expect(next.widgets[0]).toMatchObject({ kind: 'metric', title: 'Lambda · Errores', refs: [ref('Errors')] })
    expect(empty.widgets).toHaveLength(0)
    expect(isPinned(next, ref('Errors'))).toBe(true)
    expect(isPinned(next, ref('Invocations'))).toBe(false)
  })
  it('tells apart the same metric on another resource or with another statistic', () => {
    const next = pinMetric(empty, { ref: ref('Errors'), title: 'Lambda · Errores' })
    expect(isPinned(next, ref('Errors', { FunctionName: 'other' }))).toBe(false)           // another resource
    expect(isPinned(next, { ...ref('Errors'), stat: 'Average' })).toBe(false)               // another statistic
    const both = pinMetric(next, { ref: ref('Errors', { FunctionName: 'other' }), title: 'Lambda · Errores (otra)' })
    expect(both.widgets).toHaveLength(2)                                                    // both can be pinned
    expect(unpinMetric(both, ref('Errors')).widgets).toHaveLength(1)                        // unpinning one keeps the other
  })
  it('pinning the same metric twice does nothing', () => {
    const once = pinMetric(empty, { ref: ref('Errors'), title: 'a' })
    expect(pinMetric(once, { ref: ref('Errors', { FunctionName: 'f' }), title: 'b' })).toBe(once)
  })
  it('unpins only that metric and leaves cost and alert widgets alone', () => {
    const d: Dashboard = {
      widgets: [
        { id: 'w2', title: 'Gasto del mes', kind: 'cost' },
        { id: 'w1', title: 'Errores', kind: 'metric', refs: [ref('Errors')] },
        { id: 'w4', title: 'Otra', kind: 'metric', refs: [ref('Invocations')] },
      ],
    }
    const next = unpinMetric(d, ref('Errors'))
    expect(next.widgets.map((w) => w.id)).toEqual(['w2', 'w4'])
    expect(d.widgets).toHaveLength(3)
  })
  it('a widget that grouped several metrics keeps the others', () => {
    const d: Dashboard = { widgets: [{ id: 'g', title: 'Grupo', kind: 'metric', refs: [ref('Errors'), ref('Invocations')] }] }
    const next = unpinMetric(d, ref('Errors'))
    expect(pinnedRefs(next)).toEqual([ref('Invocations')])
  })
  it('unpinning something that is not pinned changes nothing', () => {
    const d = pinMetric(empty, { ref: ref('Errors'), title: 'a' })
    expect(unpinMetric(d, ref('Duration')).widgets).toEqual(d.widgets)
  })
})

describe('pinnedItems', () => {
  it('gives one entry per pinned metric, also for a widget that groups several, and skips the other widgets', () => {
    const d: Dashboard = {
      widgets: [
        { id: 'w1', title: 'Gasto del mes', kind: 'cost' },
        { id: 'w2', title: 'Errores', kind: 'metric', refs: [ref('Errors'), ref('Invocations')] },
        { id: 'w3', title: 'Duración', kind: 'metric', refs: [ref('Duration')] },
      ],
    }
    const items = pinnedItems(d)
    expect(items.map((i) => [i.title, i.ref.metric])).toEqual([['Errores', 'Errors'], ['Errores', 'Invocations'], ['Duración', 'Duration']])
    expect(new Set(items.map((i) => i.key)).size).toBe(3)   // each card has its own key
    expect(pinnedItems(empty)).toEqual([])
  })
})

describe('pinnedRefs', () => {
  it('lists only the metric widgets', () => {
    const d: Dashboard = { widgets: [{ id: 'c', title: 'Gasto', kind: 'cost' }, { id: 'm', title: 'E', kind: 'metric', refs: [ref('Errors')] }] }
    expect(pinnedRefs(d)).toEqual([ref('Errors')])
  })
})

describe('togglePin', () => {
  const cost: Dashboard['widgets'][number] = { id: 'w2', title: 'Gasto del mes', kind: 'cost' }
  it('saves the whole list: the existing widgets plus the new one', async () => {
    const save = vi.fn(async (d: Dashboard) => d)
    const result = await togglePin(save, { widgets: [cost] }, { ref: ref('Errors'), title: 'Lambda · Errores' })
    expect(save).toHaveBeenCalledOnce()
    expect(save.mock.calls[0][0].widgets.map((w) => w.id)).toEqual(['w2', `pin:${refKey(ref('Errors'))}`])
    expect(isPinned(result, ref('Errors'))).toBe(true)
  })
  it('unpins when the metric is already pinned', async () => {
    const pinned = pinMetric({ widgets: [cost] }, { ref: ref('Errors'), title: 'x' })
    const save = vi.fn(async (d: Dashboard) => d)
    const result = await togglePin(save, pinned, { ref: ref('Errors'), title: 'x' })
    expect(result.widgets).toEqual([cost])
  })
  it('when the save fails it rejects and leaves the dashboard as it was (the view keeps showing it unpinned)', async () => {
    const before: Dashboard = { widgets: [cost] }
    const save = vi.fn().mockRejectedValue(new Error('La API respondió 500.'))
    await expect(togglePin(save, before, { ref: ref('Errors'), title: 'x' })).rejects.toThrow('500')
    expect(before).toEqual({ widgets: [cost] })
    expect(isPinned(before, ref('Errors'))).toBe(false)
  })
})
