import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApi } from './client'
import { fixtures } from './fixtures'

describe('api client', () => {
  it('without a URL it serves the contract fixtures (demo mode)', async () => {
    const api = createApi('')
    expect(api.mode).toBe('demo')
    const services = await api.services()
    expect(services.length).toBe(fixtures.services.length)
    expect(services.every((s) => s.provenance.origin === 'demo')).toBe(true)
  })
  it('demo metrics are filtered by service', async () => {
    const api = createApi('')
    const lambda = fixtures.services.find((s) => s.key === 'AWS/Lambda')!
    const other = fixtures.services.find((s) => s.key !== 'AWS/Lambda')!
    expect((await api.serviceMetrics(lambda)).length).toBeGreaterThan(0)
    expect(await api.serviceMetrics(other)).toEqual([])
  })
  it('with a URL it calls the API with the contract path', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify([]), { status: 200 }))
    const api = createApi('https://api.example.test/', fetchMock)
    await api.costs('2026-12-01', '2026-12-12')
    expect(api.mode).toBe('live')
    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.test/costs?from=2026-12-01&to=2026-12-12')
  })
  it('turns an API error body into an ApiError with its message', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: 'forbidden', message: 'No tienes permiso.' }), { status: 403 }))
    const api = createApi('https://api.example.test', fetchMock)
    await expect(api.services()).rejects.toMatchObject({ name: 'ApiError', status: 403, code: 'forbidden', message: 'No tienes permiso.' })
  })
  it('demo: simulate makes a firing alert appear a moment later, and not before', async () => {
    vi.useFakeTimers()
    try {
      const api = createApi('', undefined, { demoAlertDelayMs: 1000 })
      const before = await api.alerts()
      const started = await api.simulate('lambda-latency')
      expect(started.scenario).toBe('lambda-latency')
      expect(Number.isNaN(Date.parse(started.startedAt))).toBe(false)
      expect(await api.alerts()).toEqual(before)          // nothing yet
      await vi.advanceTimersByTimeAsync(1000)
      const after = await api.alerts()
      expect(after).toHaveLength(before.length + 1)
      expect(after[0]).toMatchObject({ state: 'firing', ruleId: 'rule-demo' })
      expect(before.map((e) => e.id)).not.toContain(after[0].id)
    } finally {
      vi.useRealTimers()
    }
  })
  it('live: simulate posts the scenario to /simulate', async () => {
    const started = { scenario: 'lambda-errors', startedAt: '2026-12-12T18:00:00Z' }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(started), { status: 202 }))
    const api = createApi('https://api.example.test', fetchMock)
    expect(await api.simulate('lambda-errors')).toEqual(started)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://api.example.test/simulate')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ scenario: 'lambda-errors' })
  })
  it('live: simulate surfaces the API answer instead of pretending it started (a 501 with the team key)', async () => {
    // The shape backend/functions/api/app.py sends for POST /simulate until the simulator lands (#32), but only
    // when the request carries the team key; without it (which this board does not send) the answer is a 401.
    const body = { code: 'not_implemented', message: 'Esta función todavía no está disponible.' }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 501 }))
    const api = createApi('https://api.example.test', fetchMock)
    await expect(api.simulate('cost-spike')).rejects.toMatchObject({ name: 'ApiError', status: 501, code: 'not_implemented', message: body.message })
  })
  it('keeps a generic message when the error body is not JSON', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('boom', { status: 502 }))
    const api = createApi('https://api.example.test', fetchMock)
    const err = await api.services().catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.message).toContain('502')
  })
})
