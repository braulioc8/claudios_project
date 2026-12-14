/** The part of `sessionStorage` this app uses. Tests pass a fake one. */
export interface TabStore {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/**
 * The storage of this browser tab: it survives a reload and is gone when the tab closes.
 * Never `localStorage`: what goes here must not outlive the tab. Some browsers block the storage
 * (and even reading the property can throw), so it can be undefined.
 */
export function tabStorage(): TabStore | undefined {
  try {
    return globalThis.sessionStorage
  } catch {
    return undefined
  }
}
