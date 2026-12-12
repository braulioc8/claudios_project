import { fixtures } from './fixtures'
import type {
  AlertEvent, AlertRule, Connection, ConnectStart, CopilotAnswer, CostItem, Dashboard, LogEntry, MetricDescriptor,
  MetricQuery, Provider, Series, Service,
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
  copilot(question: string): Promise<CopilotAnswer>
  /** The widgets this workspace pinned to its dashboard. */
  dashboard(): Promise<Dashboard>
  /** Replaces the pinned widgets with the given list (the contract has no per-widget route). */
  saveDashboard(dashboard: Dashboard): Promise<Dashboard>
}

const sameRef = (a: { connectionId: string; service: string; metric: string }, b: typeof a) =>
  a.connectionId === b.connectionId && a.service === b.service && a.metric === b.metric

function demoApi(): Api {
  const wait = <T,>(value: T) => Promise.resolve(structuredClone(value))
  let dashboard = structuredClone(fixtures.dashboard)   // lives only as long as this page: nothing is saved anywhere
  return {
    mode: 'demo',
    connections: () => wait(fixtures.connections),
    services: () => wait(fixtures.services),
    serviceMetrics: (s) => wait(fixtures.serviceMetrics.filter((m) => m.ref.service === s.key && m.ref.connectionId === s.connectionId)),
    queryMetrics: (q) => wait(fixtures.metricsQuery.filter((s) => q.refs.some((r) => sameRef(r, s.ref)))),
    costs: () => wait(fixtures.costs),
    logs: (limit = 50) => wait(fixtures.logs.slice(0, limit)),
    alertRules: () => wait(fixtures.alertRules),
    alerts: () => wait(fixtures.alerts),
    createAlertRule: (rule) => wait({ ...rule, id: `rule-demo-${Date.now()}` }),
    dashboard: () => wait(dashboard),
    saveDashboard: (d) => {
      dashboard = structuredClone(d)
      return wait(dashboard)
    },
    startConnection: () => wait<ConnectStart>({ kind: 'oauth', url: 'https://example.invalid/demo' }),
    copilot: () =>
      wait<CopilotAnswer>({
        answer:
          'Respuesta de ejemplo: ' + (fixtures.alerts.find((a) => a.state === 'firing')?.message ?? 'no hay alertas activas.'),
        references: fixtures.serviceMetrics.slice(0, 1).map((m) => m.ref),
      }),
  }
}

export function createApi(baseUrl: string, fetchImpl: typeof fetch = (...a) => fetch(...a)): Api {
  const base = baseUrl.trim().replace(/\/$/, '')
  if (!base) return demoApi()

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetchImpl(base + path, { headers: { 'Content-Type': 'application/json' }, ...init })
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
    copilot: (question) => call('/copilot', post({ question })),
    dashboard: () => call('/dashboard'),
    saveDashboard: (d) => call('/dashboard', { method: 'PUT', body: JSON.stringify(d) }),
  }
}

export const api: Api = createApi(import.meta.env.VITE_API_URL ?? '')
