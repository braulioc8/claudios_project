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
  it('demo: the pinned widgets start from the fixture and what you save lasts only for that client', async () => {
    const api = createApi('')
    expect(await api.dashboard()).toEqual(fixtures.dashboard)
    const saved = await api.saveDashboard({ widgets: [] })
    expect(saved.widgets).toEqual([])
    expect((await api.dashboard()).widgets).toEqual([])
    expect(await createApi('').dashboard()).toEqual(fixtures.dashboard)   // nothing was persisted anywhere
  })
  it('live: saving the dashboard PUTs the whole list to /dashboard', async () => {
    const body = { widgets: [{ id: 'w1', title: 'Errores', kind: 'metric' }] }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200 }))
    const api = createApi('https://api.example.test', fetchMock)
    expect(await api.saveDashboard(body as never)).toEqual(body)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://api.example.test/dashboard')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body)).toEqual(body)
  })
  it('live: a failed save is an ApiError, so the view can say it was not saved', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: 'invalid_dashboard', message: 'El tablero no es válido.' }), { status: 400 }))
    const api = createApi('https://api.example.test', fetchMock)
    await expect(api.saveDashboard({ widgets: [] })).rejects.toMatchObject({ name: 'ApiError', status: 400, message: 'El tablero no es válido.' })
  })
  it('keeps a generic message when the error body is not JSON', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('boom', { status: 502 }))
    const api = createApi('https://api.example.test', fetchMock)
    const err = await api.services().catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.message).toContain('502')
  })
})
