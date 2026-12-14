import { DEMO_ONLY_TEXT, canSimulate } from '../lib/incident'
import { parseInstant } from '../lib/instant'
import { teamKey } from '../lib/teamKey'
import { fixtures } from './fixtures'
import type {
  AlertEvent, AlertRule, AwsConnectionRequest, Connection, ConnectStart, CopilotAnswer, CostItem, LogEntry,
  MetricDescriptor, MetricQuery, Provider, Scenario, Series, Service, SimulationStarted,
  AlertEvent, AlertRule, AwsConnectionRequest, Connection, ConnectStart, CopilotAnswer, CostItem, Dashboard, LogEntry,
  MetricDescriptor, MetricQuery, Provider, Series, Service,
} from './types'

/** An error answer from the API (shape `Error` in the contract) or a failed request. */
export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface Api {
  /** `demo` = no API configured: everything comes from contract/fixtures/. */
  mode: 'live' | 'demo'
  connections(): Promise<Connection[]>
  services(): Promise<Service[]>
  serviceMetrics(service: Service): Promise<MetricDescriptor[]>
  queryMetrics(query: MetricQuery): Promise<Series[]>
  costs(from: string, to: string): Promise<CostItem[]>
  logs(limit?: number): Promise<LogEntry[]>
  alertRules(): Promise<AlertRule[]>
  alerts(): Promise<AlertEvent[]>
  createAlertRule(rule: AlertRule): Promise<AlertRule>
  startConnection(provider: Provider): Promise<ConnectStart>
  /** After the person created the AWS role stack: registers the account (`POST /connections/aws`). */
  registerAwsConnection(request: AwsConnectionRequest): Promise<Connection>
  copilot(question: string): Promise<CopilotAnswer>
  /** Starts a small incident in the team's own demo account. The alert then shows up in `alerts()`. */
  simulate(scenario: Scenario): Promise<SimulationStarted>
}

/** In demo mode there is no backend: a made-up alert appears this long after the incident starts. */
const DEMO_ALERT_DELAY_MS = 2500

/**
 * The rule each demo incident "trips". Errors and cost are the rules of contract/fixtures/alert-rules.json; the
 * fixtures have none for a slow function, so the demo brings its own (below) and lists it with the others.
 */
const DEMO_LATENCY_RULE: AlertRule = {
  id: 'rule-demo-latency',
  name: 'Función de demo lenta',
  target: { kind: 'metric', ref: { connectionId: 'conn-aws-1', service: 'AWS/Lambda', metric: 'Duration', dimensions: { FunctionName: 'claudios-chaos' }, stat: 'Average', region: 'us-east-2' } },
  threshold: { op: 'gt', value: 3, windowMinutes: 5 },
  notify: ['equipo@example.com'],
  enabled: true,
}

const DEMO_ALERT: Record<Scenario, { ruleId: string; value: number; threshold: number; message: string }> = {
  'lambda-errors': { ruleId: 'rule-1', value: 12, threshold: 5, message: 'La función de prueba tuvo 12 errores en 5 minutos (límite: 5). Revisa sus registros recientes.' },
  'lambda-latency': { ruleId: DEMO_LATENCY_RULE.id!, value: 4.8, threshold: 3, message: 'La función de prueba tardó 4,8 s en responder (límite: 3 s). Revisa qué la está frenando.' },
  'cost-spike': { ruleId: 'rule-2', value: 41.2, threshold: 35, message: 'El gasto del mes subió a $41.20 (límite: $35.00). Mira en Costos qué servicio lo causó.' },
}

const demoAlert = (scenario: Scenario, at: string): AlertEvent => ({
  id: `evt-demo-${Date.parse(at)}`,
  state: 'firing',
  at,
  ...DEMO_ALERT[scenario],
})

const NOT_CONFIRMED = 'La API respondió, pero no confirmó que el incidente empezara. No esperes una alerta: avisa a quien mantiene la API.'

/**
 * What `POST /simulate` must answer once the incident is under way (`SimulationStarted` in the contract): the scenario
 * we asked for and when it started, as an instant with its zone. Anything else is not a started incident, and the
 * board must not wait for an alert.
 */
export function parseSimulationStarted(raw: unknown, requested: Scenario): SimulationStarted {
  const body = (typeof raw === 'object' && raw !== null ? raw : {}) as Partial<SimulationStarted>
  if (body.scenario !== requested || Number.isNaN(parseInstant(body.startedAt))) throw new ApiError(502, 'bad_response', NOT_CONFIRMED)
  return { scenario: body.scenario, startedAt: body.startedAt as string }
  /** The widgets this workspace pinned to its dashboard. */
  dashboard(): Promise<Dashboard>
  /** Replaces the pinned widgets with the given list (the contract has no per-widget route). */
  saveDashboard(dashboard: Dashboard): Promise<Dashboard>
}

const sameRef = (a: { connectionId: string; service: string; metric: string }, b: typeof a) =>
  a.connectionId === b.connectionId && a.service === b.service && a.metric === b.metric

function demoApi(alertDelayMs: number): Api {
  const wait = <T,>(value: T) => Promise.resolve(structuredClone(value))
  const simulated: AlertEvent[] = []   // alerts "fired" by simulate(), newest first (the contract order)
  let dashboard = structuredClone(fixtures.dashboard)   // lives only as long as this page: nothing is saved anywhere
  const registered: Connection[] = []   // accounts "connected" in this demo page; gone on reload
  return {
    mode: 'demo',
    connections: () => wait([...fixtures.connections, ...registered]),
    services: () => wait(fixtures.services),
    serviceMetrics: (s) => wait(fixtures.serviceMetrics.filter((m) => m.ref.service === s.key && m.ref.connectionId === s.connectionId)),
    queryMetrics: (q) => wait(fixtures.metricsQuery.filter((s) => q.refs.some((r) => sameRef(r, s.ref)))),
    costs: () => wait(fixtures.costs),
    logs: (limit = 50) => wait(fixtures.logs.slice(0, limit)),
    alertRules: () => wait([...fixtures.alertRules, DEMO_LATENCY_RULE]),
    alerts: () => wait([...simulated, ...fixtures.alerts]),
    createAlertRule: (rule) => wait({ ...rule, id: `rule-demo-${Date.now()}` }),
    simulate: (scenario) => {
      const startedAt = new Date().toISOString()
      setTimeout(() => simulated.unshift(demoAlert(scenario, new Date().toISOString())), alertDelayMs)
      return wait<SimulationStarted>({ scenario, startedAt })
    dashboard: () => wait(dashboard),
    saveDashboard: (d) => {
      dashboard = structuredClone(d)
      return wait(dashboard)
    },
    startConnection: (provider) =>
      wait<ConnectStart>(
        provider === 'aws'
          ? { kind: 'cloudformation', url: 'https://example.invalid/demo', externalId: 'demo-external-id-000000000000000000' }
          : { kind: 'oauth', url: 'https://example.invalid/demo' },
      ),
    registerAwsConnection: (request) => {
      const connection: Connection = {
        id: `aws-demo-${registered.length + 1}`, provider: 'aws', name: request.name ?? 'AWS', status: 'connected',
        regions: request.regions, lastSyncAt: new Date().toISOString(),
      }
      registered.push(connection)
      return wait(connection)
    },
    copilot: () =>
      wait<CopilotAnswer>({
        answer:
          'Respuesta de ejemplo: ' + (fixtures.alerts.find((a) => a.state === 'firing')?.message ?? 'no hay alertas activas.'),
        references: fixtures.serviceMetrics.slice(0, 1).map((m) => m.ref),
      }),
  }
}

/** POST routes that only read: the API does not ask for the team key there (`POST /metrics/query`). */
const READS_BY_POST = new Set(['/metrics/query'])

export function createApi(
  baseUrl: string,
  fetchImpl: typeof fetch = (...a) => fetch(...a),
  getKey: () => string = teamKey.get,
  { demoAlertDelayMs = DEMO_ALERT_DELAY_MS }: { demoAlertDelayMs?: number } = {},
): Api {
  const base = baseUrl.trim().replace(/\/$/, '')
  if (!base) return demoApi(demoAlertDelayMs)

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    // Every change asks for the team key. Without one we do not send a request we know the API will refuse.
    const writes = (init?.method ?? 'GET').toUpperCase() !== 'GET' && !READS_BY_POST.has(path.split('?')[0])
    const key = writes ? getKey() : ''
    if (writes && !key) throw new ApiError(401, 'team_key_missing', 'Esta acción necesita la clave del equipo. Escríbela en la pantalla «Conectar cuentas», en «Clave del equipo».')
    if (key) headers['x-claudios-key'] = key
    const res = await fetchImpl(base + path, { ...init, headers })
    if (!res.ok) {
      let code = `http_${res.status}`
      let message = `La API respondió ${res.status}.`
      try {
        const body = (await res.json()) as { code?: string; message?: string }
        code = body.code ?? code
        message = body.message ?? message
      } catch {
        /* the body was not JSON: keep the generic message */
      }
      // The API answers 401 both for no key and for a wrong one; we know we sent one, so this one is wrong.
      if (res.status === 401 && key) message = 'La clave del equipo no es correcta. Revísala en la pantalla «Conectar cuentas», en «Clave del equipo».'
      throw new ApiError(res.status, code, message)
    }
    return (res.status === 204 ? undefined : await res.json()) as T
  }
  const post = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

  return {
    mode: 'live',
    connections: () => call('/connections'),
    services: () => call('/services'),
    serviceMetrics: (s) => call(`/services/${encodeURIComponent(s.id)}/metrics`),
    queryMetrics: (q) => call('/metrics/query', post(q)),
    costs: (from, to) => call(`/costs?from=${from}&to=${to}`),
    logs: (limit = 50) => call(`/logs?limit=${limit}`),
    alertRules: () => call('/alert-rules'),
    alerts: () => call('/alerts'),
    createAlertRule: (rule) => call('/alert-rules', post(rule)),
    startConnection: (p) => call(`/connections/${p}/start`, { method: 'POST' }),
    registerAwsConnection: (request) => call('/connections/aws', post(request)),
    copilot: (question) => call('/copilot', post({ question })),
    // Only the scenario goes out: which function the incident hits is decided by the API, never by the board.
    simulate: async (scenario) => {
      // A demo-only scenario (a cost spike) would be real money: the board refuses it here and POST /simulate never goes out.
      if (!canSimulate(scenario, 'live')) throw new ApiError(400, 'demo_only_scenario', DEMO_ONLY_TEXT)
      let raw: unknown
      try {
        raw = await call('/simulate', post({ scenario }))
      } catch (err) {
        // A success answer whose body is not JSON (an empty 202) is the API answering, not the network failing.
        if (err instanceof SyntaxError) throw new ApiError(502, 'bad_response', NOT_CONFIRMED)
        throw err
      }
      return parseSimulationStarted(raw, scenario)
    },
    dashboard: () => call('/dashboard'),
    saveDashboard: (d) => call('/dashboard', { method: 'PUT', body: JSON.stringify(d) }),
  }
}

// Imported here, next to its only use, so this change does not touch the imports other branches edit.
import { retryOnThrottle } from './retry'

export const api: Api = createApi(import.meta.env.VITE_API_URL ?? '', retryOnThrottle((...a) => fetch(...a)))
