import { describe, expect, it, vi } from 'vitest'
import type { Dashboard, MetricRef } from '../api/types'
import { refKey } from './metrics'
import { isPinned, loadedKeys, pinAction, pinMetric, pinnedItems, pinnedRefs, togglePin, unpinMetric } from './pins'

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
  const errors = { ref: ref('Errors'), title: 'Lambda · Errores' }
  const invocations = { ref: ref('Invocations'), title: 'Lambda · Invocaciones' }

  /** An API in memory, like the real one: it holds one list and every save replaces it. */
  function fakeApi(initial: Dashboard) {
    let stored = structuredClone(initial)
    return {
      get stored() { return stored },
      dashboard: vi.fn(async () => structuredClone(stored)),
      saveDashboard: vi.fn(async (d: Dashboard) => { stored = structuredClone(d); return structuredClone(stored) }),
    }
  }

  it('saves the whole list: the existing widgets plus the new one', async () => {
    const api = fakeApi({ widgets: [cost] })
    const result = await togglePin(api, { widgets: [cost] }, errors)
    expect(api.saveDashboard).toHaveBeenCalledOnce()
    expect(api.saveDashboard.mock.calls[0][0].widgets.map((w) => w.id)).toEqual(['w2', `pin:${refKey(ref('Errors'))}`])
    expect(isPinned(result.dashboard, ref('Errors'))).toBe(true)
    expect(result.changedElsewhere).toBe(false)
  })
  it('unpins when the metric is already pinned', async () => {
    const pinned = pinMetric({ widgets: [cost] }, errors)
    const api = fakeApi(pinned)
    const result = await togglePin(api, pinned, errors)
    expect(result.dashboard.widgets).toEqual([cost])
    expect(api.stored.widgets).toEqual([cost])
  })
  it('when the save fails it rejects and leaves the dashboard as it was (the view keeps showing it unpinned)', async () => {
    const before: Dashboard = { widgets: [cost] }
    const api = { dashboard: vi.fn(async () => before), saveDashboard: vi.fn().mockRejectedValue(new Error('La API respondió 500.')) }
    await expect(togglePin(api, before, errors)).rejects.toThrow('500')
    expect(before).toEqual({ widgets: [cost] })
    expect(isPinned(before, ref('Errors'))).toBe(false)
  })
  it('when the fresh read fails it rejects and saves nothing', async () => {
    const api = { dashboard: vi.fn().mockRejectedValue(new Error('La API respondió 502.')), saveDashboard: vi.fn() }
    await expect(togglePin(api, { widgets: [cost] }, errors)).rejects.toThrow('502')
    expect(api.saveDashboard).not.toHaveBeenCalled()
  })

  describe('two clients that read the dashboard before either saved', () => {
    it('keeps both pins: the second save is built on what the first one saved, not on what its page loaded', async () => {
      const api = fakeApi({ widgets: [cost] })
      const pageA: Dashboard = { widgets: [cost] }      // both pages loaded the same list...
      const pageB: Dashboard = { widgets: [cost] }
      await togglePin(api, pageA, errors)               // ...A pins Errors...
      const b = await togglePin(api, pageB, invocations) // ...and B, still showing the old list, pins Invocations
      expect(pinnedRefs(api.stored)).toEqual([ref('Errors'), ref('Invocations')])
      expect(pinnedRefs(b.dashboard)).toEqual([ref('Errors'), ref('Invocations')])
      expect(b.changedElsewhere).toBe(true)             // B is told the list had changed under it
    })
    it('keeps the other client\'s pin when the second one unpins something else', async () => {
      const both = pinMetric(pinMetric({ widgets: [cost] }, errors), invocations)
      const api = fakeApi(both)
      const pageB = both                                // B shows both pinned
      await togglePin(api, both, invocations)           // A unpins Invocations
      const b = await togglePin(api, pageB, errors)     // B unpins Errors, still believing Invocations is there
      expect(api.stored.widgets).toEqual([cost])
      expect(b.changedElsewhere).toBe(true)
    })
    it('asks for the same thing the person clicked, even if the other client already did it: no toggle back', async () => {
      const api = fakeApi({ widgets: [cost] })
      const pageB: Dashboard = { widgets: [cost] }      // B shows Errors unpinned and clicks "Fijar"
      await togglePin(api, { widgets: [cost] }, errors) // A pinned Errors in the meantime
      const b = await togglePin(api, pageB, errors)
      expect(isPinned(api.stored, ref('Errors'))).toBe(true)   // still pinned: a toggle on the fresh list would have removed it
      expect(api.saveDashboard).toHaveBeenCalledTimes(1)       // and B's click saved nothing
      expect(b.changedElsewhere).toBe(true)
    })
    it('does not save when the metric the person wants gone was already unpinned by the other client', async () => {
      const pinned = pinMetric({ widgets: [cost] }, errors)
      const api = fakeApi(pinned)
      await togglePin(api, pinned, errors)              // A unpins
      const b = await togglePin(api, pinned, errors)    // B, showing it pinned, clicks "Quitar"
      expect(isPinned(api.stored, ref('Errors'))).toBe(false)
      expect(api.saveDashboard).toHaveBeenCalledTimes(1)
      expect(b.dashboard.widgets).toEqual([cost])
    })
  })
})

describe('pinAction', () => {
  it('asks to pin what is not pinned and to unpin what is', () => {
    const d = pinMetric(empty, { ref: ref('Errors'), title: 'a' })
    expect(pinAction(empty, ref('Errors'))).toBe('pin')
    expect(pinAction(d, ref('Errors'))).toBe('unpin')
  })
})

describe('loadedKeys', () => {
  it('lists the metrics of the dashboard the panel loaded, up to the most it asks for, and not one pinned afterwards', () => {
    const loaded = pinMetric(pinMetric(empty, { ref: ref('Errors'), title: 'a' }), { ref: ref('Duration'), title: 'b' })
    expect([...loadedKeys(loaded, 20)]).toEqual([refKey(ref('Errors')), refKey(ref('Duration'))])
    expect([...loadedKeys(loaded, 1)]).toEqual([refKey(ref('Errors'))])
    const later = pinMetric(loaded, { ref: ref('Invocations'), title: 'c' })      // kept from another tab on a later save
    expect(loadedKeys(loaded, 20).has(refKey(ref('Invocations')))).toBe(false)
    expect(pinnedItems(later).map((i) => refKey(i.ref))).toContain(refKey(ref('Invocations')))
  })
  it('is empty for an empty dashboard', () => {
    expect(loadedKeys(empty, 20).size).toBe(0)
  })
})
