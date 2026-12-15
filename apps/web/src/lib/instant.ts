/**
 * An ISO 8601 instant with an explicit zone (`Z` or `±hh:mm`), as the contract's `date-time` demands, in milliseconds.
 * NaN for anything else. `Date.parse` alone reads "2026-12-13T18:00:00" in the browser's own zone, which would move an
 * incident's start by the person's UTC offset.
 */
const WITH_ZONE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/

export function parseInstant(value: unknown): number {
  return typeof value === 'string' && WITH_ZONE.test(value) ? Date.parse(value) : NaN
}
