import type { Api } from '../api/client'
import type { AlertEvent, Scenario } from '../api/types'

/** The incidents the contract can start (`SimulationRequest.scenario`), in plain words. */
export const SCENARIOS: { id: Scenario; label: string; hint: string }[] = [
  { id: 'lambda-errors', label: 'Errores en una función', hint: 'Una función falla varias veces seguidas.' },
  { id: 'lambda-latency', label: 'Función lenta', hint: 'Una función tarda más de lo normal en responder.' },
  { id: 'cost-spike', label: 'Pico de gasto', hint: 'El gasto del mes sube de golpe.' },
]

/** The first alert that is firing and was not in the list before the incident started. */
export function findNewFiring(events: AlertEvent[], known: ReadonlySet<string>): AlertEvent | undefined {
  return events.find((e) => e.state === 'firing' && !known.has(e.id))
}

export interface WaitOptions {
  /** How often to ask the API for alerts. */
  intervalMs?: number
  /** Give up after this long. */
  timeoutMs?: number
  /** Stops the wait (the view was closed). */
  signal?: AbortSignal
  /** How many polls in a row may fail before the error is thrown. A single network hiccup should not end the wait. */
  maxFailures?: number
  /** Injected by the tests so they do not really wait. */
  sleep?: (ms: number, signal?: AbortSignal) => Promise<void>
  now?: () => number
}

const realSleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve) => {
    const timer = setTimeout(resolve, ms)
    signal?.addEventListener('abort', () => { clearTimeout(timer); resolve() }, { once: true })
  })

/**
 * Polls `GET /alerts` until an alert that was not in `known` is firing.
 * Returns it, or `null` if the time ran out or the wait was cancelled. Throws if the API keeps failing.
 */
export async function awaitAlert(
  api: Pick<Api, 'alerts'>,
  known: ReadonlySet<string>,
  { intervalMs = 3000, timeoutMs = 300_000, signal, maxFailures = 3, sleep = realSleep, now = Date.now }: WaitOptions = {},
): Promise<AlertEvent | null> {
  const deadline = now() + timeoutMs
  let failures = 0
  while (!signal?.aborted) {
    try {
      const found = findNewFiring(await api.alerts(), known)
      if (found) return found
      failures = 0
    } catch (err) {
      failures += 1
      if (failures >= maxFailures) throw err
    }
    const left = deadline - now()
    if (left <= 0) return null
    await sleep(Math.min(intervalMs, left), signal)
  }
  return null
}
