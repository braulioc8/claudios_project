import type { Api } from '../api/client'
import type { AlertEvent, AlertRule, Scenario } from '../api/types'
import { parseInstant } from './instant'

/**
 * The incidents the contract can start (`SimulationRequest.scenario`), in plain words.
 * `demoOnly`: the live API refuses it on purpose (`UnsupportedSimulation` in #66: a real cost spike would be real money),
 * so the board only offers it in demo mode and never sends it.
 */
export const SCENARIOS: { id: Scenario; label: string; hint: string; rule: string; demoOnly?: true }[] = [
  { id: 'lambda-errors', label: 'Errores en una función', hint: 'Una función falla varias veces seguidas.', rule: 'los errores de la función de prueba' },
  { id: 'lambda-latency', label: 'Función lenta', hint: 'Una función tarda más de lo normal en responder.', rule: 'la duración de la función de prueba' },
  { id: 'cost-spike', label: 'Pico de gasto', hint: 'El gasto del mes sube de golpe.', rule: 'el gasto del mes', demoOnly: true },
]

/** Whether the board may start `scenario` in this mode. Live, a demo-only scenario is never sent to the API. */
export const canSimulate = (scenario: Scenario, mode: Api['mode']): boolean =>
  mode === 'demo' || !SCENARIOS.find((s) => s.id === scenario)?.demoOnly

/** Why a demo-only scenario is not offered live. */
export const DEMO_ONLY_TEXT = 'Solo en modo demostración: provocarlo en vivo generaría un gasto real en AWS.'

/**
 * The simulator provokes a function of its own, named `<stack>-chaos` when deployed (`claudios-demo-chaos`; PR #53's
 * README) and `claudios-chaos` in the contract fixtures. The board only uses the name to recognise the rule that watches
 * it; it is never sent to the API, which is the one that decides where an incident lands.
 */
export const isProbeFunction = (name: string): boolean => /(^|-)chaos$/.test(name)

/**
 * The enabled rules whose alert can come from `scenario`. The contract gives an incident no run id, so the rule is how the
 * board tells "the alert of the incident I started" from an alert of anything else that fires at the same time.
 */
export function rulesFor(scenario: Scenario, rules: AlertRule[]): AlertRule[] {
  return rules.filter((rule) => {
    if (!rule.enabled) return false
    const target = rule.target
    if (target.kind === 'cost') return scenario === 'cost-spike'
    const wanted = scenario === 'lambda-errors' ? 'Errors' : scenario === 'lambda-latency' ? 'Duration' : undefined
    // CloudWatch lists each Lambda metric twice: per function and for the whole account. The account-wide one also
    // watches the test function (its total includes it), so only a rule on ANOTHER function is left out.
    const fn = target.ref.dimensions?.FunctionName
    return wanted !== undefined && target.ref.service === 'AWS/Lambda' && target.ref.metric === wanted
      && (fn === undefined || isProbeFunction(fn))
  })
}

/** What identifies the alert of one incident: which alerts were there before, which rules watch it, and when it began. */
export interface IncidentWatch {
  /** Ids of the alerts that existed before the incident started. */
  known: ReadonlySet<string>
  /** Ids of the rules that watch this incident (`rulesFor`). An alert of any other rule is not ours. */
  ruleIds: ReadonlySet<string>
  /** When the API says the incident started (`SimulationStarted.startedAt`). */
  startedAt: string
}

/** The alert timestamp comes from the evaluator's clock and `startedAt` from the simulator's: allow a little drift. */
export const CLOCK_DRIFT_MS = 60_000

/** The first alert that is firing, is new, belongs to a rule watching this incident and is not older than it. */
export function findNewFiring(events: AlertEvent[], watch: IncidentWatch): AlertEvent | undefined {
  const since = parseInstant(watch.startedAt) - CLOCK_DRIFT_MS
  return events.find((e) =>
    e.state === 'firing' && !watch.known.has(e.id) && watch.ruleIds.has(e.ruleId) && parseInstant(e.at) >= since)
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
 * Polls `GET /alerts` until the alert of this incident is firing (`findNewFiring`).
 * Returns it, or `null` if the time ran out or the wait was cancelled. Throws if the API keeps failing.
 */
export async function awaitAlert(
  api: Pick<Api, 'alerts'>,
  watch: IncidentWatch,
  { intervalMs = 3000, timeoutMs = 300_000, signal, maxFailures = 3, sleep = realSleep, now = Date.now }: WaitOptions = {},
): Promise<AlertEvent | null> {
  const deadline = now() + timeoutMs
  let failures = 0
  while (!signal?.aborted) {
    try {
      const found = findNewFiring(await api.alerts(), watch)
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
