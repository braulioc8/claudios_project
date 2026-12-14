import { describe, expect, it, vi } from 'vitest'
import { createApi } from '../api/client'
import { fixtures } from '../api/fixtures'
import type { AlertEvent, AlertRule } from '../api/types'
import { CLOCK_DRIFT_MS, SCENARIOS, awaitAlert, findNewFiring, isProbeFunction, rulesFor, type IncidentWatch } from './incident'

const STARTED = '2026-12-13T18:00:00Z'
const after = (seconds: number) => new Date(Date.parse(STARTED) + seconds * 1000).toISOString()

const event = (id: string, over: Partial<AlertEvent> = {}): AlertEvent => ({
  id, ruleId: 'rule-1', state: 'firing', value: 14, threshold: 5, at: after(90), message: `alerta ${id}`, ...over,
})

/** What the board knows when the incident starts: "a" was already there and "rule-1" is the rule watching it. */
const watch = (over: Partial<IncidentWatch> = {}): IncidentWatch => ({
  known: new Set(['a']), ruleIds: new Set(['rule-1']), startedAt: STARTED, ...over,
})

/** A fake clock: sleeping just moves time forward, so nothing really waits. */
function clock() {
  let t = 0
  return { now: () => t, sleep: vi.fn(async (ms: number) => { t += ms }) }
}

describe('findNewFiring', () => {
  it('returns a firing alert of the watching rule that was not there before', () => {
    expect(findNewFiring([event('b'), event('a')], watch())?.id).toBe('b')
  })
  it('ignores alerts already known and alerts that are resolved', () => {
    expect(findNewFiring([event('a'), event('c', { state: 'resolved' })], watch())).toBeUndefined()
  })
  it('ignores a new firing alert of another rule: something else fired while the incident ran', () => {
    expect(findNewFiring([event('x', { ruleId: 'rule-2' })], watch())).toBeUndefined()
    expect(findNewFiring([event('x', { ruleId: 'rule-2' }), event('b')], watch())?.id).toBe('b')
  })
  it('ignores an alert of the right rule that is older than the incident, but not one within the clock drift', () => {
    const tooOld = event('old', { at: after(-CLOCK_DRIFT_MS / 1000 - 1) })
    const close = event('close', { at: after(-CLOCK_DRIFT_MS / 1000 + 1) })
    expect(findNewFiring([tooOld], watch())).toBeUndefined()
    expect(findNewFiring([tooOld, close], watch())?.id).toBe('close')
  })
  it('ignores an alert whose time cannot be read: it cannot be tied to the incident', () => {
    expect(findNewFiring([event('b', { at: 'ayer' })], watch())).toBeUndefined()
  })
  it('ignores an alert whose time has no zone: it would be read in the browser zone', () => {
    expect(findNewFiring([event('b', { at: '2026-12-13T18:01:00' })], watch())).toBeUndefined()
  })
  it('accepts any of several rules that watch the same incident', () => {
    expect(findNewFiring([event('b', { ruleId: 'rule-9' })], watch({ ruleIds: new Set(['rule-1', 'rule-9']) }))?.id).toBe('b')
  })
})

describe('rulesFor', () => {
  const lambdaRule = (metric: string, over: Partial<AlertRule> = {}, fn = 'claudios-chaos'): AlertRule => ({
    id: `rule-${metric}`, name: metric, enabled: true, notify: [], threshold: { op: 'gt', value: 1, windowMinutes: 5 },
    target: { kind: 'metric', ref: { connectionId: 'c', service: 'AWS/Lambda', metric, dimensions: { FunctionName: fn }, stat: 'Sum' } },
    ...over,
  })
  const costRule: AlertRule = { id: 'rule-cost', name: 'gasto', enabled: true, notify: [], threshold: { op: 'gt', value: 5, windowMinutes: 60 }, target: { kind: 'cost', scope: 'month-to-date' } }
  const rules = [lambdaRule('Errors'), lambdaRule('Duration'), costRule]

  it('picks the rule on the errors of the test function for lambda-errors, and nothing else', () => {
    expect(rulesFor('lambda-errors', rules).map((r) => r.id)).toEqual(['rule-Errors'])
  })
  it('picks the rule on its duration for lambda-latency', () => {
    expect(rulesFor('lambda-latency', rules).map((r) => r.id)).toEqual(['rule-Duration'])
  })
  it('picks a cost rule for cost-spike', () => {
    expect(rulesFor('cost-spike', rules).map((r) => r.id)).toEqual(['rule-cost'])
  })
  it('recognises the probe by the name it has deployed (`<stack>-chaos`) and by the fixtures\' name, and no other function', () => {
    for (const name of ['claudios-chaos', 'claudios-demo-chaos', 'chaos']) expect(isProbeFunction(name)).toBe(true)
    for (const name of ['claudios-api', 'mi-funcion', 'chaos-tools', 'claudios-chaosx', '']) expect(isProbeFunction(name)).toBe(false)
    const deployed = lambdaRule('Errors', {}, 'claudios-demo-chaos')
    expect(rulesFor('lambda-errors', [deployed]).map((r) => r.id)).toEqual(['rule-Errors'])
  })
  it('also takes a rule on the account-wide metric (no function dimension): its total includes the test function', () => {
    const wide = lambdaRule('Errors', { id: 'rule-wide', target: { kind: 'metric', ref: { connectionId: 'c', service: 'AWS/Lambda', metric: 'Errors', stat: 'Sum' } } })
    expect(rulesFor('lambda-errors', [wide, lambdaRule('Errors', {}, 'mi-funcion')]).map((r) => r.id)).toEqual(['rule-wide'])
  })
  it('ignores a disabled rule, a rule on another function and a rule on another service', () => {
    const other = lambdaRule('Errors', {}, 'mi-funcion')
    const dynamo: AlertRule = { ...lambdaRule('Errors'), id: 'rule-dynamo', target: { kind: 'metric', ref: { connectionId: 'c', service: 'AWS/DynamoDB', metric: 'Errors', dimensions: { FunctionName: 'claudios-chaos' }, stat: 'Sum' } } }
    expect(rulesFor('lambda-errors', [lambdaRule('Errors', { enabled: false }), other, dynamo])).toEqual([])
  })
  it('finds nothing when there are no rules', () => {
    for (const { id } of SCENARIOS) expect(rulesFor(id, [])).toEqual([])
  })
  it('the contract fixtures have a rule for errors and one for cost, but none for a slow function', () => {
    expect(rulesFor('lambda-errors', fixtures.alertRules).map((r) => r.id)).toEqual(['rule-1'])
    expect(rulesFor('cost-spike', fixtures.alertRules).map((r) => r.id)).toEqual(['rule-2'])
    expect(rulesFor('lambda-latency', fixtures.alertRules)).toEqual([])
  })
})

describe('awaitAlert', () => {
  it('keeps asking until the new alert appears', async () => {
    const alerts = vi.fn()
      .mockResolvedValueOnce([event('a')])
      .mockResolvedValueOnce([event('a')])
      .mockResolvedValueOnce([event('b'), event('a')])
    const c = clock()
    const found = await awaitAlert({ alerts }, watch(), { intervalMs: 3000, ...c })
    expect(found?.id).toBe('b')
    expect(alerts).toHaveBeenCalledTimes(3)
    expect(c.sleep).toHaveBeenCalledTimes(2)
  })

  it('does not take the alert of another rule for ours, and keeps waiting for the right one', async () => {
    const foreign = event('x', { ruleId: 'rule-2' })
    const alerts = vi.fn()
      .mockResolvedValueOnce([foreign, event('a')])
      .mockResolvedValueOnce([event('b'), foreign, event('a')])
    const found = await awaitAlert({ alerts }, watch(), { intervalMs: 3000, ...clock() })
    expect(found?.id).toBe('b')
    expect(alerts).toHaveBeenCalledTimes(2)
  })

  it('gives up with null when only alerts of other rules show up', async () => {
    const alerts = vi.fn().mockResolvedValue([event('x', { ruleId: 'rule-2' }), event('a')])
    const found = await awaitAlert({ alerts }, watch(), { intervalMs: 3000, timeoutMs: 10_000, ...clock() })
    expect(found).toBeNull()
  })

  it('gives up with null when the time runs out', async () => {
    const alerts = vi.fn().mockResolvedValue([event('a')])
    const c = clock()
    const found = await awaitAlert({ alerts }, watch(), { intervalMs: 3000, timeoutMs: 10_000, ...c })
    expect(found).toBeNull()
    expect(c.now()).toBe(10_000)             // it never sleeps past the deadline
    expect(alerts.mock.calls.length).toBeGreaterThan(1)
  })

  it('survives a failed poll as long as the next one works', async () => {
    const alerts = vi.fn()
      .mockRejectedValueOnce(new Error('red caída'))
      .mockResolvedValueOnce([event('b')])
    const found = await awaitAlert({ alerts }, watch({ known: new Set() }), { ...clock() })
    expect(found?.id).toBe('b')
  })

  it('throws when the API keeps failing', async () => {
    const alerts = vi.fn().mockRejectedValue(new Error('La API respondió 502.'))
    await expect(awaitAlert({ alerts }, watch(), { maxFailures: 3, ...clock() })).rejects.toThrow('502')
    expect(alerts).toHaveBeenCalledTimes(3)
  })

  it('stops without asking again when it is cancelled', async () => {
    const ctl = new AbortController()
    const alerts = vi.fn().mockResolvedValue([])
    const sleep = vi.fn(async () => { ctl.abort() })
    const found = await awaitAlert({ alerts }, watch(), { signal: ctl.signal, sleep, now: () => 0 })
    expect(found).toBeNull()
    expect(alerts).toHaveBeenCalledTimes(1)
  })
})

describe('SCENARIOS', () => {
  it('offers exactly the scenarios the contract defines', () => {
    expect(SCENARIOS.map((s) => s.id)).toEqual(['lambda-errors', 'lambda-latency', 'cost-spike'])
  })
})

describe('the demo and the matching', () => {
  // The published site runs in demo mode: its alert has to come from a rule the demo itself lists as watching it,
  // or the board would refuse the very alert it just provoked.
  it.each(SCENARIOS.map((s) => s.id))('the demo alert of %s is found by the same matching the live board uses', async (scenario) => {
    vi.useFakeTimers()
    try {
      const api = createApi('', undefined, undefined, { demoAlertDelayMs: 100 })
      const known = new Set((await api.alerts()).map((e) => e.id))
      const ruleIds = new Set(rulesFor(scenario, await api.alertRules()).flatMap((r) => (r.id ? [r.id] : [])))
      expect(ruleIds.size).toBeGreaterThan(0)
      const started = await api.simulate(scenario)
      await vi.advanceTimersByTimeAsync(100)
      expect(findNewFiring(await api.alerts(), { known, ruleIds, startedAt: started.startedAt })).toMatchObject({ state: 'firing' })
    } finally {
      vi.useRealTimers()
    }
  })
})
