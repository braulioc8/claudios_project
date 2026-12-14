import { tabStorage, type TabStore } from './tabStorage'

/**
 * The team key the API asks for on every write (`x-claudios-key`).
 *
 * Nothing in this app ships it: any `VITE_` variable ends up readable in the built JS, so the person types the key
 * (AVANCE of #10) and it lives only in this tab, in `sessionStorage`. Where the browser blocks that storage, it is kept
 * in memory for as long as the page stays open. It is never put in a URL, a message or the console.
 */
const STORAGE_KEY = 'claudios.team-key'
export const MAX_KEY_LENGTH = 256

export type KeyCheck = { ok: true; key: string } | { ok: false; message: string }

/** An HTTP header value must be printable ASCII: anything else makes `fetch` throw before sending. */
export function checkTeamKey(raw: string): KeyCheck {
  const key = raw.trim()
  if (!key) return { ok: false, message: 'Escribe la clave del equipo.' }
  if (key.length > MAX_KEY_LENGTH) return { ok: false, message: `La clave es demasiado larga (más de ${MAX_KEY_LENGTH} caracteres). Revisa que copiaste solo la clave.` }
  if (!/^[\x21-\x7e]+$/.test(key)) return { ok: false, message: 'La clave no puede llevar espacios, saltos de línea ni tildes. Revisa que copiaste solo la clave.' }
  return { ok: true, key }
}

export function createTeamKey(store: TabStore | undefined) {
  let memory = ''
  const listeners = new Set<() => void>()
  const notify = () => listeners.forEach((listener) => listener())

  function get(): string {
    try {
      const stored = store?.getItem(STORAGE_KEY)
      // What is in the storage may have been put there by something else: a value fetch cannot send is as good as none.
      return stored && checkTeamKey(stored).ok ? stored : memory
    } catch {
      return memory
    }
  }

  /** Checks and saves. The answer never repeats the key. */
  function save(raw: string): KeyCheck {
    const checked = checkTeamKey(raw)
    if (!checked.ok) return checked
    try {
      if (!store) throw new Error('no storage')
      store.setItem(STORAGE_KEY, checked.key)
      memory = ''
    } catch {
      memory = checked.key
    }
    notify()
    return { ok: true, key: checked.key }
  }

  function clear(): void {
    memory = ''
    try {
      store?.removeItem(STORAGE_KEY)
    } catch {
      /* nothing else to forget */
    }
    notify()
  }

  function subscribe(listener: () => void): () => void {
    listeners.add(listener)
    return () => listeners.delete(listener)
  }

  return { get, save, clear, subscribe }
}

export const teamKey = createTeamKey(tabStorage())
