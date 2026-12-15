import { describe, expect, it } from 'vitest'
import type { AlertEvent } from '../api/types'
import { firingRuleIds, healthInfo, monthRange, num, relativeTime, usd, worstOrigin } from './format'

const ev = (id: string, ruleId: string, state: AlertEvent['state'], at: string): AlertEvent => ({ id, ruleId, state, at, value: 1, threshold: 1, message: id })

describe('format', () => {
  it('formats USD with two decimals', () => expect(usd(35.3)).toBe('$35.30'))
  it('rounds metric values to two decimals', () => {
    expect(num(1532.8937799169394)).toBe('1,532.89')
    expect(num(5)).toBe('5')
    expect(num(0.004)).toBe('0')
  })
  it('says how long ago', () => {
    const now = new Date('2026-12-12T18:00:00Z')
    expect(relativeTime('2026-12-12T17:59:50Z', now)).toBe('justo ahora')
    expect(relativeTime('2026-12-12T17:58:00Z', now)).toBe('hace 2 min')
    expect(relativeTime('2026-12-12T15:00:00Z', now)).toBe('hace 3 h')
    expect(relativeTime('2026-12-09T18:00:00Z', now)).toBe('hace 3 d')
  })
  it('does not crash on an invalid date', () => expect(relativeTime('not a date')).toBe('fecha desconocida'))
  it('the weakest origin wins: demo > estimated > real', () => {
    expect(worstOrigin(['real', 'real'])).toBe('real')
    expect(worstOrigin(['real', 'estimated'])).toBe('estimated')
    expect(worstOrigin(['estimated', 'demo', 'real'])).toBe('demo')
  })
  it('maps health to a label and a tone', () => {
    expect(healthInfo('alarm')).toEqual({ label: 'Crítico', tone: 'danger' })
    expect(healthInfo('unknown').tone).toBe('neutral')
  })
  it('a rule is firing only if its newest event is firing', () => {
    const events = [ev('3', 'a', 'resolved', '2026-12-12T10:00:00Z'), ev('2', 'a', 'firing', '2026-12-12T09:00:00Z'), ev('1', 'b', 'firing', '2026-12-12T08:00:00Z')]
    expect(firingRuleIds(events)).toEqual(['b'])
  })
  it('month range starts on day 1', () => expect(monthRange(new Date('2026-12-12T10:00:00Z'))).toEqual({ from: '2026-12-01', to: '2026-12-12' }))
})
