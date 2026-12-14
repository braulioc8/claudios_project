import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApi } from './client'
import { fixtures } from './fixtures'

/** A key for the tests that call a live write: the board never sends one it does not have. */
const TEAM_KEY = 'k-test-123'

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
      const api = createApi('', undefined, undefined, { demoAlertDelayMs: 1000 })
      const before = await api.alerts()
      const started = await api.simulate('lambda-latency')
      expect(started.scenario).toBe('lambda-latency')
      expect(Number.isNaN(Date.parse(started.startedAt))).toBe(false)
      expect(await api.alerts()).toEqual(before)          // nothing yet
      await vi.advanceTimersByTimeAsync(1000)
      const after = await api.alerts()
      expect(after).toHaveLength(before.length + 1)
      expect(after[0]).toMatchObject({ state: 'firing', ruleId: 'rule-demo-latency' })
      expect(before.map((e) => e.id)).not.toContain(after[0].id)
    } finally {
      vi.useRealTimers()
    }
  })
  it('live: simulate posts the scenario to /simulate', async () => {
    const started = { scenario: 'lambda-errors', startedAt: '2026-12-12T18:00:00Z' }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(started), { status: 202 }))
    const api = createApi('https://api.example.test', fetchMock, () => TEAM_KEY)
    expect(await api.simulate('lambda-errors')).toEqual(started)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://api.example.test/simulate')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual({ scenario: 'lambda-errors' })
  })
  it('live: simulate surfaces the API answer instead of pretending it started (a 501 with the team key)', async () => {
    // The shape backend/functions/api/app.py sends for POST /simulate until the simulator lands (#32), but only
    // when the request carries the team key; without it the answer is a 401.
    const body = { code: 'not_implemented', message: 'Esta función todavía no está disponible.' }
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 501 }))
    const api = createApi('https://api.example.test', fetchMock, () => TEAM_KEY)
    await expect(api.simulate('lambda-errors')).rejects.toMatchObject({ name: 'ApiError', status: 501, code: 'not_implemented', message: body.message })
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
    const api = createApi('https://api.example.test', fetchMock, () => TEAM_KEY)
    expect(await api.saveDashboard(body as never)).toEqual(body)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://api.example.test/dashboard')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body)).toEqual(body)
  })
  it('live: a failed save is an ApiError, so the view can say it was not saved', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: 'invalid_dashboard', message: 'El tablero no es válido.' }), { status: 400 }))
    const api = createApi('https://api.example.test', fetchMock, () => TEAM_KEY)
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

describe('writes and the team key', () => {
  const KEY = 'k-test-123'
  const request = { roleArn: 'arn:aws:iam::123456789012:role/claudios-readonly', externalId: 'e'.repeat(40), name: 'Mi cuenta', regions: ['us-east-2'] }
  const answer = (body: unknown, status = 200) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }))
  const sentHeaders = (fetchMock: ReturnType<typeof vi.fn>) => fetchMock.mock.calls[0][1].headers as Record<string, string>

  it('a write sends the key in x-claudios-key, never in the URL', async () => {
    const fetchMock = answer({ id: 'aws-1', provider: 'aws', name: 'Mi cuenta', status: 'connected' }, 201)
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    const connection = await api.registerAwsConnection(request)
    expect(connection.status).toBe('connected')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('https://api.example.test/connections/aws')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body)).toEqual(request)
    expect(sentHeaders(fetchMock)['x-claudios-key']).toBe(KEY)
    expect(url).not.toContain(KEY)
  })
  it('starting an AWS connection is a write too', async () => {
    const fetchMock = answer({ kind: 'cloudformation', url: 'https://console.aws.amazon.com/cloudformation/home', externalId: request.externalId })
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    expect((await api.startConnection('aws')).kind).toBe('cloudformation')
    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.test/connections/aws/start')
    expect(sentHeaders(fetchMock)['x-claudios-key']).toBe(KEY)
  })
  it('reads never carry the key', async () => {
    const fetchMock = answer([])
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    await api.services()
    expect(sentHeaders(fetchMock)).not.toHaveProperty('x-claudios-key')
  })
  it('POST /metrics/query is a read: it works without a key and does not send it', async () => {
    const fetchMock = answer([])
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    await api.queryMetrics({ refs: [], from: '2026-12-13T00:00:00Z', to: '2026-12-13T01:00:00Z', periodSeconds: 300 })
    expect(sentHeaders(fetchMock)).not.toHaveProperty('x-claudios-key')
    const noKey = answer([])
    await createApi('https://api.example.test', noKey, () => '').queryMetrics({ refs: [], from: '2026-12-13T00:00:00Z', to: '2026-12-13T01:00:00Z', periodSeconds: 300 })
    expect(noKey).toHaveBeenCalledOnce()
  })
  it('without a key a write is not sent, and the error says where to type it', async () => {
    const fetchMock = answer({})
    const api = createApi('https://api.example.test', fetchMock, () => '')
    const err = await api.registerAwsConnection(request).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 401, code: 'team_key_missing' })
    expect(err.message).toContain('Conectar cuentas')
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it('a 401 with a key we sent means the key is wrong, and the message never repeats it', async () => {
    const fetchMock = answer({ code: 'unauthorized', message: 'Esta acción necesita la clave del equipo.' }, 401)
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    const err = await api.registerAwsConnection(request).catch((e) => e)
    expect(err).toMatchObject({ status: 401, code: 'unauthorized' })
    expect(err.message).toContain('no es correcta')
    expect(err.message).not.toContain(KEY)
  })
  it('a 401 on a read keeps the API message: no key was sent, so we cannot say the key is wrong', async () => {
    const fetchMock = answer({ code: 'unauthorized', message: 'Sin acceso.' }, 401)
    const err = await createApi('https://api.example.test', fetchMock, () => KEY).services().catch((e) => e)
    expect(err).toMatchObject({ status: 401, message: 'Sin acceso.' })
  })
  it('registering shows the API message for a bad role or an expired link (400) and for a provider not configured (503)', async () => {
    const bad = { code: 'invalid_request', message: 'Revisa el ARN del rol, el nombre y las regiones. Si pasó más de una hora desde que abriste el enlace, empieza de nuevo.' }
    await expect(createApi('https://api.example.test', answer(bad, 400), () => KEY).registerAwsConnection(request))
      .rejects.toMatchObject({ status: 400, code: 'invalid_request', message: bad.message })
    const off = { code: 'not_configured', message: 'Falta configurar este proveedor en el despliegue.' }
    await expect(createApi('https://api.example.test', answer(off, 503), () => KEY).registerAwsConnection(request))
      .rejects.toMatchObject({ status: 503, code: 'not_configured', message: off.message })
  })
  it('a network failure reaches the caller as it is (the screen words it)', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    const api = createApi('https://api.example.test', fetchMock, () => KEY)
    await expect(api.registerAwsConnection(request)).rejects.toBeInstanceOf(TypeError)
  })
  it('demo mode: AWS starts with an example link and registering adds an example account, with no request and no key', async () => {
    const api = createApi('')
    const start = await api.startConnection('aws')
    expect(start).toMatchObject({ kind: 'cloudformation' })
    expect(start.externalId).toBeTruthy()
    const before = (await api.connections()).length
    const connection = await api.registerAwsConnection(request)
    expect(connection).toMatchObject({ provider: 'aws', name: 'Mi cuenta', status: 'connected', regions: ['us-east-2'] })
    expect((await api.connections()).length).toBe(before + 1)
    expect((await createApi('').connections()).length).toBe(before)   // another page load starts clean
  })
})

describe('POST /simulate', () => {
  const started = { scenario: 'lambda-errors', startedAt: '2026-12-13T18:00:00Z' }
  const answer = (body: unknown, status: number) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }))
  const sent = (fetchMock: ReturnType<typeof vi.fn>) => fetchMock.mock.calls[0][1] as { headers: Record<string, string>; body: string }

  it('sends the team key in x-claudios-key and only the scenario in the body, never a function name', async () => {
    const fetchMock = answer(started, 202)
    await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).simulate('lambda-errors')
    expect(sent(fetchMock).headers['x-claudios-key']).toBe(TEAM_KEY)
    expect(JSON.parse(sent(fetchMock).body)).toEqual({ scenario: 'lambda-errors' })
    expect(fetchMock.mock.calls[0][0]).not.toContain(TEAM_KEY)
  })
  it('without a key nothing is sent, and the error says where to type it', async () => {
    const fetchMock = answer(started, 202)
    const err = await createApi('https://api.example.test', fetchMock, () => '').simulate('lambda-errors').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 401, code: 'team_key_missing' })
    expect(err.message).toContain('Conectar cuentas')
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it('a wrong key (401 from the API) says the key is wrong and never repeats it', async () => {
    const fetchMock = answer({ code: 'unauthorized', message: 'Esta acción necesita la clave del equipo.' }, 401)
    const err = await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).simulate('lambda-errors').catch((e) => e)
    expect(err).toMatchObject({ status: 401, code: 'unauthorized' })
    expect(err.message).toContain('no es correcta')
    expect(err.message).not.toContain(TEAM_KEY)
  })
  it('returns what the contract promises for the 202 and nothing else', async () => {
    const extra = answer({ ...started, executionArn: 'no-es-parte-del-contrato' }, 202)
    expect(await createApi('https://api.example.test', extra, () => TEAM_KEY).simulate('lambda-errors')).toEqual(started)
  })
  it.each([
    ['an empty answer', undefined],
    ['an answer of another shape', { ok: true }],
    ['another scenario than the one asked for', { scenario: 'cost-spike', startedAt: started.startedAt }],
    ['no start time', { scenario: 'lambda-errors' }],
    ['a start time that is not a date', { scenario: 'lambda-errors', startedAt: 'ayer' }],
    ['a start time without a zone', { scenario: 'lambda-errors', startedAt: '2026-12-13T18:00:00' }],
  ])('%s is an error, not a started incident', async (_name, body) => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(body === undefined ? null : JSON.stringify(body), { status: body === undefined ? 204 : 200 }))
    const err = await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).simulate('lambda-errors').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ code: 'bad_response' })
  })
  it('a 202 with an empty body is the API answering without confirming the incident, not a network failure', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('', { status: 202 }))
    const err = await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).simulate('lambda-errors').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ code: 'bad_response' })
    expect(err.message).not.toContain('conexión')
  })
  it('a network failure still reaches the caller as it is', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(createApi('https://api.example.test', fetchMock, () => TEAM_KEY).simulate('lambda-errors')).rejects.toBeInstanceOf(TypeError)
  })
  // The codes PR #53 documents for the route: 400 invalid scenario (cost-spike included), 429 cooldown, 502 partial run, 503 not configured.
  it.each([[400, 'invalid_request'], [429, 'cooldown'], [501, 'not_implemented'], [502, 'partial'], [503, 'not_configured']])('a refusal (%i) keeps the API message', async (status, code) => {
    const body = { code, message: `Mensaje de la API para ${status}.` }
    const err = await createApi('https://api.example.test', answer(body, status), () => TEAM_KEY).simulate('lambda-errors').catch((e) => e)
    expect(err).toMatchObject({ status, code, message: body.message })
  })
})

describe('PUT /dashboard and the team key', () => {
  const body = { widgets: [{ id: 'w1', title: 'Errores', kind: 'metric' }] }
  const answer = (payload: unknown, status: number) => vi.fn().mockResolvedValue(new Response(JSON.stringify(payload), { status }))
  const sentInit = (fetchMock: ReturnType<typeof vi.fn>) => fetchMock.mock.calls[0][1] as { method: string; headers: Record<string, string>; body: string }

  it('sends the team key in x-claudios-key, never in the URL', async () => {
    const fetchMock = answer(body, 200)
    expect(await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).saveDashboard(body as never)).toEqual(body)
    expect(sentInit(fetchMock).method).toBe('PUT')
    expect(sentInit(fetchMock).headers['x-claudios-key']).toBe(TEAM_KEY)
    expect(fetchMock.mock.calls[0][0]).not.toContain(TEAM_KEY)
  })
  it('without a key nothing is sent, and the error says where to type it', async () => {
    const fetchMock = answer(body, 200)
    const err = await createApi('https://api.example.test', fetchMock, () => '').saveDashboard(body as never).catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ status: 401, code: 'team_key_missing' })
    expect(err.message).toContain('Conectar cuentas')
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it('a wrong key (401 from the API) says the key is wrong and never repeats it', async () => {
    const fetchMock = answer({ code: 'unauthorized', message: 'Esta acción necesita la clave del equipo.' }, 401)
    const err = await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).saveDashboard(body as never).catch((e) => e)
    expect(err).toMatchObject({ status: 401, code: 'unauthorized' })
    expect(err.message).toContain('no es correcta')
    expect(err.message).not.toContain(TEAM_KEY)
  })
  it('reading the dashboard needs no key and does not send it', async () => {
    const fetchMock = answer(body, 200)
    await createApi('https://api.example.test', fetchMock, () => TEAM_KEY).dashboard()
    expect(sentInit(fetchMock).headers).not.toHaveProperty('x-claudios-key')
    const noKey = answer(body, 200)
    await createApi('https://api.example.test', noKey, () => '').dashboard()
    expect(noKey).toHaveBeenCalledOnce()
  })
})
