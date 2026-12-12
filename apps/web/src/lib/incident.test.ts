import { describe, expect, it, vi } from 'vitest'
import type { AlertEvent } from '../api/types'
import { SCENARIOS, awaitAlert, findNewFiring } from './incident'

const event = (id: string, state: AlertEvent['state'] = 'firing'): AlertEvent => ({
  id, ruleId: 'rule-1', state, value: 14, threshold: 5, at: '2026-12-12T18:00:00Z', message: `alerta ${id}`,
})

/** A fake clock: sleeping just moves time forward, so nothing really waits. */
function clock() {
  let t = 0
  return { now: () => t, sleep: vi.fn(async (ms: number) => { t += ms }) }
}

describe('findNewFiring', () => {
  it('returns a firing alert that was not there before', () => {
    expect(findNewFiring([event('b'), event('a')], new Set(['a']))?.id).toBe('b')
  })
  it('ignores alerts already known and alerts that are resolved', () => {
    expect(findNewFiring([event('a'), event('c', 'resolved')], new Set(['a']))).toBeUndefined()
  })
})

describe('awaitAlert', () => {
  it('keeps asking until the new alert appears', async () => {
    const alerts = vi.fn()
      .mockResolvedValueOnce([event('a')])
      .mockResolvedValueOnce([event('a')])
      .mockResolvedValueOnce([event('b'), event('a')])
    const c = clock()
    const found = await awaitAlert({ alerts }, new Set(['a']), { intervalMs: 3000, ...c })
    expect(found?.id).toBe('b')
    expect(alerts).toHaveBeenCalledTimes(3)
    expect(c.sleep).toHaveBeenCalledTimes(2)
  })

  it('gives up with null when the time runs out', async () => {
    const alerts = vi.fn().mockResolvedValue([event('a')])
    const c = clock()
    const found = await awaitAlert({ alerts }, new Set(['a']), { intervalMs: 3000, timeoutMs: 10_000, ...c })
    expect(found).toBeNull()
    expect(c.now()).toBe(10_000)             // it never sleeps past the deadline
    expect(alerts.mock.calls.length).toBeGreaterThan(1)
  })

  it('survives a failed poll as long as the next one works', async () => {
    const alerts = vi.fn()
      .mockRejectedValueOnce(new Error('red caída'))
      .mockResolvedValueOnce([event('b')])
    const found = await awaitAlert({ alerts }, new Set(), { ...clock() })
    expect(found?.id).toBe('b')
  })

  it('throws when the API keeps failing', async () => {
    const alerts = vi.fn().mockRejectedValue(new Error('La API respondió 502.'))
    await expect(awaitAlert({ alerts }, new Set(), { maxFailures: 3, ...clock() })).rejects.toThrow('502')
    expect(alerts).toHaveBeenCalledTimes(3)
  })

  it('stops without asking again when it is cancelled', async () => {
    const ctl = new AbortController()
    const alerts = vi.fn().mockResolvedValue([])
    const sleep = vi.fn(async () => { ctl.abort() })
    const found = await awaitAlert({ alerts }, new Set(), { signal: ctl.signal, sleep, now: () => 0 })
    expect(found).toBeNull()
    expect(alerts).toHaveBeenCalledTimes(1)
  })
})

describe('SCENARIOS', () => {
  it('offers exactly the scenarios the contract defines', () => {
    expect(SCENARIOS.map((s) => s.id)).toEqual(['lambda-errors', 'lambda-latency', 'cost-spike'])
  })
})
