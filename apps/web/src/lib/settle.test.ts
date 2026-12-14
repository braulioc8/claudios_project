import { describe, expect, it } from 'vitest'
import { isMissing, settleAll } from './settle'

describe('settleAll', () => {
  it('returns every list when all requests answer', async () => {
    const [a, b] = await settleAll([Promise.resolve([1, 2]), Promise.resolve([] as string[])])
    expect(a).toEqual([1, 2])
    expect(b).toEqual([])
    expect(isMissing(a)).toBe(false)
    expect(isMissing(b)).toBe(false)   // a real empty answer is not a failure
  })

  it('keeps the rest when one request fails', async () => {
    const [a, b, c] = await settleAll([Promise.resolve([1]), Promise.reject(new Error('502')), Promise.resolve(['x'])])
    expect(a).toEqual([1])
    expect(b).toEqual([])
    expect(isMissing(b)).toBe(true)
    expect(c).toEqual(['x'])
    expect(isMissing(c)).toBe(false)
  })

  it('fails with the first error when every request fails', async () => {
    await expect(settleAll([Promise.reject(new Error('first')), Promise.reject(new Error('second'))])).rejects.toThrow('first')
  })
})
