import { describe, expect, it, vi } from 'vitest'
import type { TabStore } from './tabStorage'
import { MAX_KEY_LENGTH, checkTeamKey, createTeamKey } from './teamKey'

function fakeStore(): TabStore & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return {
    data,
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
  }
}
const blocked: TabStore = {
  getItem: () => { throw new Error('blocked') },
  setItem: () => { throw new Error('blocked') },
  removeItem: () => { throw new Error('blocked') },
}

describe('checkTeamKey', () => {
  it('accepts a key and trims the spaces around it', () => {
    expect(checkTeamKey('  abc-123_XYZ.~  ')).toEqual({ ok: true, key: 'abc-123_XYZ.~' })
  })
  it('asks for a key when there is none', () => {
    expect(checkTeamKey('')).toMatchObject({ ok: false })
    expect(checkTeamKey('   ')).toMatchObject({ ok: false })
  })
  it('refuses what an HTTP header cannot carry, so fetch does not throw later', () => {
    for (const bad of ['dos palabras', 'con\nsalto', 'tab\tulador', 'clavé', 'clave🔑']) {
      expect(checkTeamKey(bad)).toMatchObject({ ok: false })
    }
  })
  it('refuses a key that is too long (probably a paste of something else)', () => {
    expect(checkTeamKey('a'.repeat(MAX_KEY_LENGTH))).toMatchObject({ ok: true })
    expect(checkTeamKey('a'.repeat(MAX_KEY_LENGTH + 1))).toMatchObject({ ok: false })
  })
  it('never repeats the key in the message it gives back', () => {
    const secret = 'secreto con espacios'
    const result = checkTeamKey(secret)
    expect(result.ok).toBe(false)
    expect(JSON.stringify(result)).not.toContain('secreto')
  })
})

describe('createTeamKey', () => {
  it('saves in the tab storage and reads it back, also from a new holder (a reload)', () => {
    const store = fakeStore()
    expect(createTeamKey(store).save('k-1')).toEqual({ ok: true, key: 'k-1' })
    expect(createTeamKey(store).get()).toBe('k-1')
  })
  it('has no key until one is saved, and forgets it on clear', () => {
    const holder = createTeamKey(fakeStore())
    expect(holder.get()).toBe('')
    holder.save('k-1')
    holder.clear()
    expect(holder.get()).toBe('')
  })
  it('does not save a key that fails the check, and keeps the previous one', () => {
    const holder = createTeamKey(fakeStore())
    holder.save('buena')
    expect(holder.save('mala clave')).toMatchObject({ ok: false })
    expect(holder.get()).toBe('buena')
  })
  it('writes only its own entry to the tab storage', () => {
    const store = fakeStore()
    createTeamKey(store).save('k-1')
    expect([...store.data.keys()]).toEqual(['claudios.team-key'])
  })
  it('when the browser blocks the storage it keeps the key in memory and still works', () => {
    const holder = createTeamKey(blocked)
    expect(holder.save('k-1')).toEqual({ ok: true, key: 'k-1' })
    expect(holder.get()).toBe('k-1')
    holder.clear()
    expect(holder.get()).toBe('')
  })
  it('ignores a value in the storage that fetch could not send (put there by something else)', () => {
    const store = fakeStore()
    store.setItem('claudios.team-key', 'clave con espacio')
    expect(createTeamKey(store).get()).toBe('')
    store.setItem('claudios.team-key', 'clavé')
    expect(createTeamKey(store).get()).toBe('')
  })
  it('without any storage (undefined) it also keeps the key in memory', () => {
    const holder = createTeamKey(undefined)
    holder.save('k-1')
    expect(holder.get()).toBe('k-1')
  })
  it('tells the subscribers when the key changes, and stops after they unsubscribe', () => {
    const holder = createTeamKey(fakeStore())
    const listener = vi.fn()
    const off = holder.subscribe(listener)
    holder.save('k-1')
    holder.clear()
    expect(listener).toHaveBeenCalledTimes(2)
    off()
    holder.save('k-2')
    expect(listener).toHaveBeenCalledTimes(2)
  })
})
