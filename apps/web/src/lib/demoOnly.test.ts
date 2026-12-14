import { describe, expect, it, vi } from 'vitest'
import { createApi } from '../api/client'
import { SCENARIOS, canSimulate } from './incident'

// The live API refuses a cost spike on purpose (#66): a real one would be real money. The board must not even ask.
describe('the cost spike is demo-only', () => {
  it('live, it is not offered; the other scenarios are', () => {
    expect(SCENARIOS.filter((s) => canSimulate(s.id, 'live')).map((s) => s.id)).toEqual(['lambda-errors', 'lambda-latency'])
  })
  it('in demo mode every scenario can be tried', () => {
    expect(SCENARIOS.every((s) => canSimulate(s.id, 'demo'))).toBe(true)
  })
  it('live, asking for it fails in the board and POST /simulate never goes out', async () => {
    const fetchMock = vi.fn()
    const api = createApi('https://api.example.test', fetchMock, () => 'k-test')
    await expect(api.simulate('cost-spike')).rejects.toMatchObject({ name: 'ApiError', status: 400, code: 'demo_only_scenario' })
    expect(fetchMock).not.toHaveBeenCalled()
  })
  it('in demo mode it still works, since nothing is spent', async () => {
    const api = createApi('', undefined, undefined, { demoAlertDelayMs: 0 })
    expect((await api.simulate('cost-spike')).scenario).toBe('cost-spike')
  })
})
