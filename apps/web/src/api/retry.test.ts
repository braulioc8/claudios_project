import { describe, expect, it, vi } from 'vitest'
import { retryDelay, retryOnThrottle } from './retry'

const ok = () => new Response('[]', { status: 200 })
const throttled = (headers?: Record<string, string>) => new Response('{"message":"Too Many Requests"}', { status: 429, headers })
const noWait = () => Promise.resolve()

describe('retryOnThrottle', () => {
  it('asks again after a 429 and returns the good answer', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(throttled()).mockResolvedValueOnce(throttled()).mockResolvedValueOnce(ok())
    const res = await retryOnThrottle(fetchMock, { sleep: noWait })('https://api.example.test/services')
    expect(res.status).toBe(200)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })
  it('gives up after the last retry and returns the 429', async () => {
    const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(throttled()))
    const res = await retryOnThrottle(fetchMock, { retries: 2, sleep: noWait })('https://api.example.test/services')
    expect(res.status).toBe(429)
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })
  it('does not retry other errors', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('boom', { status: 502 }))
    const res = await retryOnThrottle(fetchMock, { sleep: noWait })('https://api.example.test/services')
    expect(res.status).toBe(502)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
  it('sends the same request again', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(throttled()).mockResolvedValueOnce(ok())
    const init = { method: 'POST', body: '{"refs":[]}' }
    await retryOnThrottle(fetchMock, { sleep: noWait })('https://api.example.test/metrics/query', init)
    expect(fetchMock.mock.calls[1]).toEqual(['https://api.example.test/metrics/query', init])
  })
})

describe('retryDelay', () => {
  const opts = { baseDelayMs: 400, maxDelayMs: 4000, random: () => 0 }
  it('doubles the wait on each attempt, up to the limit', () => {
    expect([0, 1, 2, 3, 4].map((a) => retryDelay(a, null, opts))).toEqual([400, 800, 1600, 3200, 4000])
  })
  it('follows a Retry-After in seconds, within the limit', () => {
    expect(retryDelay(0, '1', opts)).toBe(1000)
    expect(retryDelay(0, '60', opts)).toBe(4000)
  })
})
