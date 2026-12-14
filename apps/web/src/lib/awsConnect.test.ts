import { describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import type { Connection, ConnectStart } from '../api/types'
import {
  EXPIRED_MESSAGE, LINK_VALID_MS, ROLE_ARN, beginAwsConnection, buildRegistration, clearPending, expiresAt, finishAwsConnection,
  loadPending, parseRegions, readPending, savePending,
} from './awsConnect'
import type { TabStore } from './tabStorage'

const ARN = 'arn:aws:iam::123456789012:role/claudios-readonly'
const EXTERNAL_ID = 'x'.repeat(40)
const NOW = Date.UTC(2026, 11, 13, 20, 0, 0)
const LINK = 'https://console.aws.amazon.com/cloudformation/home?region=us-east-2#/stacks/quickcreate'

function fakeStore(): TabStore & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v), removeItem: (k) => void data.delete(k) }
}
const started = (over: Partial<ConnectStart> = {}): ConnectStart => ({ kind: 'cloudformation', url: LINK, externalId: EXTERNAL_ID, ...over })
const connection: Connection = { id: 'aws-1', provider: 'aws', name: 'Mi cuenta', status: 'connected', regions: ['us-east-2'] }

describe('ROLE_ARN', () => {
  it('accepts the ARN of a role, with a path too', () => {
    expect(ROLE_ARN.test(ARN)).toBe(true)
    expect(ROLE_ARN.test('arn:aws:iam::123456789012:role/service/claudios-readonly')).toBe(true)
  })
  it('refuses what is not the ARN of a role of a standard account', () => {
    for (const bad of [
      'arn:aws:iam::123456789012:user/alguien', 'arn:aws:iam::12345:role/x', 'arn:aws:iam::123456789012:role/', 'arn:aws-cn:iam::123456789012:role/x',
      'arn:aws:iam::123456789012:role/con espacio', 'role/claudios-readonly', '', 'http://evil.test/arn:aws:iam::123456789012:role/x',
    ]) expect(ROLE_ARN.test(bad), bad).toBe(false)
  })
})

describe('parseRegions', () => {
  it('splits by commas or spaces and drops duplicates', () => {
    expect(parseRegions('us-east-2, eu-west-1 us-east-2')).toEqual({ regions: ['us-east-2', 'eu-west-1'], invalid: [], unsupported: [] })
  })
  it('sets apart what does not look like a region', () => {
    expect(parseRegions('us-east-2, mundo, US-EAST-1')).toEqual({ regions: ['us-east-2'], invalid: ['mundo', 'US-EAST-1'], unsupported: [] })
  })
  it('sets apart the China and GovCloud regions: they look like regions but the API refuses to connect them', () => {
    expect(parseRegions('us-east-2, cn-north-1, us-gov-west-1')).toEqual({ regions: ['us-east-2'], invalid: [], unsupported: ['cn-north-1', 'us-gov-west-1'] })
  })
  it('an empty text has no regions and nothing invalid', () => {
    expect(parseRegions('  ')).toEqual({ regions: [], invalid: [], unsupported: [] })
  })
})

describe('buildRegistration', () => {
  it('builds the request, with the external id the API gave and the default region', () => {
    expect(buildRegistration({ roleArn: ` ${ARN} `, name: '', regions: '' }, EXTERNAL_ID)).toEqual({
      ok: true, request: { roleArn: ARN, externalId: EXTERNAL_ID, regions: ['us-east-2'] },
    })
  })
  it('sends the name (trimmed) and the regions when the person gave them', () => {
    expect(buildRegistration({ roleArn: ARN, name: '  Mi cuenta ', regions: 'us-east-2, eu-west-1' }, EXTERNAL_ID)).toEqual({
      ok: true, request: { roleArn: ARN, externalId: EXTERNAL_ID, name: 'Mi cuenta', regions: ['us-east-2', 'eu-west-1'] },
    })
  })
  it('asks for the role when it is empty, and explains the format when it is wrong, without inventing an account id', () => {
    expect(buildRegistration({ roleArn: '', name: '', regions: '' }, EXTERNAL_ID)).toMatchObject({ ok: false })
    const wrong = buildRegistration({ roleArn: 'mi-rol', name: '', regions: '' }, EXTERNAL_ID)
    expect(wrong).toMatchObject({ ok: false })
    expect(wrong.ok === false && wrong.message).toContain('Salidas')
    expect(wrong.ok === false && wrong.message).not.toMatch(/[0-9]{12}/)
  })
  it('names the region that does not look like one', () => {
    const result = buildRegistration({ roleArn: ARN, name: '', regions: 'us-east-2, marte' }, EXTERNAL_ID)
    expect(result.ok === false && result.message).toContain('marte')
  })
  it('says a China or GovCloud region cannot be connected, instead of letting the API answer with a message about the link', () => {
    for (const region of ['cn-north-1', 'us-gov-west-1']) {
      const result = buildRegistration({ roleArn: ARN, name: '', regions: `us-east-2, ${region}` }, EXTERNAL_ID)
      expect(result).toMatchObject({ ok: false, field: 'regions' })
      expect(result.ok === false && result.message).toContain(region)
      expect(result.ok === false && result.message).toContain('GovCloud')
    }
  })
  it('says in which input the problem is, so the screen marks only that one', () => {
    expect(buildRegistration({ roleArn: '', name: '', regions: '' }, EXTERNAL_ID)).toMatchObject({ field: 'roleArn' })
    expect(buildRegistration({ roleArn: 'x', name: '', regions: '' }, EXTERNAL_ID)).toMatchObject({ field: 'roleArn' })
    expect(buildRegistration({ roleArn: ARN, name: '', regions: 'marte' }, EXTERNAL_ID)).toMatchObject({ field: 'regions' })
  })
})

describe('the pending connection of the tab', () => {
  const pending = { externalId: EXTERNAL_ID, url: LINK, startedAt: NOW }
  it('is read back after a reload while the link is valid', () => {
    const store = fakeStore()
    savePending(store, pending)
    expect(readPending(store, NOW + 10 * 60_000)).toEqual(pending)
    expect(expiresAt(pending)).toBe(new Date(NOW + LINK_VALID_MS).toISOString())
  })
  it('expires with the link (one hour), and is forgotten then', () => {
    const store = fakeStore()
    savePending(store, pending)
    expect(readPending(store, NOW + LINK_VALID_MS - 1)).toEqual(pending)
    expect(readPending(store, NOW + LINK_VALID_MS)).toBeUndefined()
    expect(store.data.size).toBe(0)
  })
  it('ignores and clears what is not a pending connection (damaged, edited, an unsafe link)', () => {
    for (const bad of ['no es json', '{"externalId":""}', JSON.stringify({ ...pending, url: 'javascript:alert(1)' }), JSON.stringify({ ...pending, startedAt: 'ayer' }), 'null']) {
      const store = fakeStore()
      store.setItem('claudios.aws-pending', bad)
      expect(readPending(store, NOW), bad).toBeUndefined()
      expect(store.data.size, bad).toBe(0)
    }
  })
  it('tells apart a pending connection that ran out of time from one that was never there, so the screen can say it', () => {
    const store = fakeStore()
    savePending(store, pending)
    expect(loadPending(store, NOW + LINK_VALID_MS)).toEqual({ expired: true })
    expect(store.data.size).toBe(0)
    expect(loadPending(store, NOW + LINK_VALID_MS)).toEqual({ expired: false })   // already forgotten
    store.setItem('claudios.aws-pending', 'no es json')
    expect(loadPending(store, NOW)).toEqual({ expired: false })                    // damaged: not expired, just not ours
    savePending(store, pending)
    expect(loadPending(store, NOW)).toEqual({ pending, expired: false })
    expect(EXPIRED_MESSAGE).toContain('una hora')
  })
  it('works without any storage', () => {
    expect(() => savePending(undefined, pending)).not.toThrow()
    expect(readPending(undefined, NOW)).toBeUndefined()
    clearPending(undefined)
  })
  it('a blocked storage does not break the flow', () => {
    const blocked: TabStore = { getItem: () => { throw new Error('x') }, setItem: () => { throw new Error('x') }, removeItem: () => { throw new Error('x') } }
    expect(() => savePending(blocked, pending)).not.toThrow()
    expect(readPending(blocked, NOW)).toBeUndefined()
  })
})

describe('beginAwsConnection', () => {
  it('keeps the link and the external id, and saves them for a reload', async () => {
    const store = fakeStore()
    const api = { startConnection: vi.fn().mockResolvedValue(started()) }
    const result = await beginAwsConnection(api, store, NOW)
    expect(api.startConnection).toHaveBeenCalledWith('aws')
    expect(result).toEqual({ ok: true, pending: { externalId: EXTERNAL_ID, url: LINK, startedAt: NOW } })
    expect(readPending(store, NOW)).toMatchObject({ externalId: EXTERNAL_ID })
  })
  it('shows the message of the API when it refuses (for example no team key), and saves nothing', async () => {
    const store = fakeStore()
    const api = { startConnection: vi.fn().mockRejectedValue(new ApiError(401, 'team_key_missing', 'Esta acción necesita la clave del equipo. Escríbela en «Conectar cuentas».')) }
    expect(await beginAwsConnection(api, store, NOW)).toEqual({ ok: false, message: 'Esta acción necesita la clave del equipo. Escríbela en «Conectar cuentas».' })
    expect(store.data.size).toBe(0)
  })
  it('words a failed request (network, CORS) in plain Spanish', async () => {
    const api = { startConnection: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) }
    const result = await beginAwsConnection(api, fakeStore(), NOW)
    expect(result.ok === false && result.message).toContain('No pudimos hablar con la API')
  })
  it('does not follow a link that is not https, and saves nothing', async () => {
    for (const url of ['http://console.aws.amazon.com/x', 'javascript:alert(1)', 'data:text/html,hola', 'no es una url']) {
      const store = fakeStore()
      const result = await beginAwsConnection({ startConnection: vi.fn().mockResolvedValue(started({ url })) }, store, NOW)
      expect(result, url).toMatchObject({ ok: false })
      expect(store.data.size, url).toBe(0)
    }
  })
  it('refuses an answer that is not a CloudFormation link with its external id', async () => {
    for (const answer of [started({ kind: 'oauth' }), started({ externalId: undefined }), started({ externalId: '' })]) {
      expect(await beginAwsConnection({ startConnection: vi.fn().mockResolvedValue(answer) }, fakeStore(), NOW)).toMatchObject({ ok: false })
    }
  })
})

describe('finishAwsConnection', () => {
  const pending = { externalId: EXTERNAL_ID, url: LINK, startedAt: NOW }
  const form = { roleArn: ARN, name: 'Mi cuenta', regions: '' }
  it('registers the account with the external id of the pending connection, and forgets the pending one', async () => {
    const store = fakeStore()
    savePending(store, pending)
    const api = { registerAwsConnection: vi.fn().mockResolvedValue(connection) }
    expect(await finishAwsConnection(api, store, pending, form)).toEqual({ ok: true, connection })
    expect(api.registerAwsConnection).toHaveBeenCalledWith({ roleArn: ARN, externalId: EXTERNAL_ID, name: 'Mi cuenta', regions: ['us-east-2'] })
    expect(store.data.size).toBe(0)
  })
  it('does not call the API with a role that is not an ARN', async () => {
    const api = { registerAwsConnection: vi.fn() }
    expect(await finishAwsConnection(api, fakeStore(), pending, { ...form, roleArn: 'mi-rol' })).toMatchObject({ ok: false })
    expect(api.registerAwsConnection).not.toHaveBeenCalled()
  })
  it('when the API refuses (wrong role or expired link) it shows its message and keeps the pending connection to retry', async () => {
    const store = fakeStore()
    savePending(store, pending)
    const message = 'Revisa el ARN del rol, el nombre y las regiones. Si pasó más de una hora desde que abriste el enlace, empieza de nuevo.'
    const api = { registerAwsConnection: vi.fn().mockRejectedValue(new ApiError(400, 'invalid_request', message)) }
    expect(await finishAwsConnection(api, store, pending, form)).toEqual({ ok: false, message })
    expect(readPending(store, NOW)).toEqual(pending)
  })
  it('words a failed request in plain Spanish and keeps the pending connection', async () => {
    const store = fakeStore()
    savePending(store, pending)
    const api = { registerAwsConnection: vi.fn().mockRejectedValue(new TypeError('Failed to fetch')) }
    const result = await finishAwsConnection(api, store, pending, form)
    expect(result.ok === false && result.message).toContain('No pudimos hablar con la API')
    expect(readPending(store, NOW)).toEqual(pending)
  })
  it('passes on which input a local problem is in, and leaves it out when the API is the one that refuses', async () => {
    const local = await finishAwsConnection({ registerAwsConnection: vi.fn() }, fakeStore(), pending, { ...form, roleArn: 'mi-rol' })
    expect(local).toMatchObject({ ok: false, field: 'roleArn' })
    const remote = await finishAwsConnection({ registerAwsConnection: vi.fn().mockRejectedValue(new ApiError(400, 'invalid_request', 'Revisa el ARN.')) }, fakeStore(), pending, form)
    expect(remote).toEqual({ ok: false, message: 'Revisa el ARN.' })
  })
})
