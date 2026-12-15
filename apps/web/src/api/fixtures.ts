import type { AlertEvent, AlertRule, Connection, CostItem, Dashboard, LogEntry, MetricDescriptor, Series, Service } from './types'
import dashboard from '@contract/fixtures/dashboard.json'
import services from '@contract/fixtures/services.json'
import connections from '@contract/fixtures/connections.json'
import costs from '@contract/fixtures/costs.json'
import logs from '@contract/fixtures/logs.json'
import alerts from '@contract/fixtures/alerts.json'
import alertRules from '@contract/fixtures/alert-rules.json'
import serviceMetrics from '@contract/fixtures/service-metrics.json'
import metricsQuery from '@contract/fixtures/metrics-query.json'

// contract/validate.py checks that each fixture matches the contract (CI: "Fixtures match the contract"),
// so the casts below only narrow JSON string literals to the generated enums.
export const fixtures = {
  services: services as unknown as Service[],
  connections: connections as unknown as Connection[],
  costs: costs as unknown as CostItem[],
  logs: logs as unknown as LogEntry[],
  alerts: alerts as unknown as AlertEvent[],
  alertRules: alertRules as unknown as AlertRule[],
  serviceMetrics: serviceMetrics as unknown as MetricDescriptor[],
  metricsQuery: metricsQuery as unknown as Series[],
  dashboard: dashboard as unknown as Dashboard,
}
