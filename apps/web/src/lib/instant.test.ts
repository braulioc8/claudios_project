import { describe, expect, it } from 'vitest'
import { parseInstant } from './instant'

describe('parseInstant', () => {
  it('reads an instant with Z or an offset', () => {
    expect(parseInstant('2026-12-13T18:00:00Z')).toBe(Date.UTC(2026, 11, 13, 18))
    expect(parseInstant('2026-12-13T13:00:00-05:00')).toBe(Date.UTC(2026, 11, 13, 18))
    expect(parseInstant('2026-12-13T18:00:00.250Z')).toBe(Date.UTC(2026, 11, 13, 18, 0, 0, 250))
    expect(parseInstant('2026-12-13T18:00Z')).toBe(Date.UTC(2026, 11, 13, 18))
  })
  it('refuses a time without a zone, a bare date, other text and other types', () => {
    for (const bad of ['2026-12-13T18:00:00', '2026-12-13', 'ayer', '', '2026-12-13 18:00:00Z', undefined, null, 20261213, {}]) {
      expect(parseInstant(bad)).toBeNaN()
    }
  })
  it('refuses a date that has the right shape but does not exist', () => {
    expect(parseInstant('2026-13-45T99:99:99Z')).toBeNaN()
  })
})
