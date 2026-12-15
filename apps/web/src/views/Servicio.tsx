import { Link, useParams } from 'react-router-dom'
import { api } from '../api/client'
import type { Dashboard, MetricDescriptor, Series } from '../api/types'
import { useData } from '../lib/useData'
import { metricTitles, pickMetrics, refKey, seriesFor } from '../lib/metrics'
import { num, relativeTime, usd } from '../lib/format'
import { isPinned } from '../lib/pins'
import { usePins } from '../lib/usePins'
import { Async, Empty } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { HealthChip, Prov } from '../ui/Badges'
import { Icon, providerName } from '../ui/Icon'
import { LineChart } from '../ui/LineChart'
import { PinButton } from '../ui/PinButton'

export function Servicio() {
  const { serviceId = '' } = useParams()
  const state = useData(async () => {
    const service = (await api.services()).find((s) => s.id === serviceId)
    if (!service) return { service: undefined, metrics: [], series: [] as Series[], dashboard: undefined }
    const metrics = pickMetrics(await api.serviceMetrics(service))   // curated first; generic ones when the catalog has none
    const to = new Date()
    const from = new Date(to.getTime() - 3 * 3600 * 1000)
    const series = metrics.length ? await api.queryMetrics({ refs: metrics.map((m) => m.ref), from: from.toISOString(), to: to.toISOString(), periodSeconds: 300 }) : []
    // Pinning is optional: if the dashboard cannot be read, the page works without the pin buttons.
    const dashboard = await api.dashboard().catch(() => undefined)
    return { service, metrics, series, dashboard }
  }, [serviceId])

  return (
    <Async state={state}>
      {({ service, metrics, series, dashboard }) =>
        !service ? (
          <>
            <PageHead title="Servicio no encontrado" />
            <Empty>No existe un servicio con ese identificador. <Link to="/">Volver al panel</Link></Empty>
          </>
        ) : (
          <>
            <PageHead
              title={service.name}
              subtitle={`${providerName(service.provider)}${service.region ? ` · ${service.region}` : ''}${service.resourceCount !== undefined ? ` · ${service.resourceCount} recursos` : ''}`}
              actions={<><HealthChip health={service.health} /><Prov p={service.provenance} /></>}
            />
            <p className="muted"><Link to="/">← Panel</Link> · Gasto del mes: <strong className="num">{service.monthToDateCostUsd !== undefined ? usd(service.monthToDateCostUsd) : 'sin dato'}</strong> · datos obtenidos {relativeTime(service.provenance.fetchedAt)}</p>
            {metrics.length === 0 ? <Empty>Este servicio aún no expone métricas.</Empty> : (
              <MetricCards serviceName={service.name} metrics={metrics} series={series} dashboard={dashboard} />
            )}
          </>
        )
      }
    </Async>
  )
}

function MetricCards({ serviceName, metrics, series, dashboard }: { serviceName: string; metrics: MetricDescriptor[]; series: Series[]; dashboard: Dashboard | undefined }) {
  const pins = usePins(dashboard)
  const titles = metricTitles(metrics)
  return (
    <>
      {pins.error && <p className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> {pins.error}</p>}
      {pins.notice && <p className="muted small" role="status"><Icon name="info-circle" size={14} /> {pins.notice}</p>}
      {!pins.dashboard && <p className="muted small">No pudimos leer tu tablero, así que por ahora no se pueden fijar métricas. Vuelve a abrir la página para reintentar.</p>}
      <div className="metrics">
        {metrics.map((m, i) => {
          const s = seriesFor(series, m.ref)
          const title = titles[i]
          const last = s?.points[s.points.length - 1]
          return (
            <section className="card" key={refKey(m.ref)} aria-label={title}>
              <div className="kpi-head"><h2>{title}</h2>{s && <Prov p={s.provenance} />}</div>
              {m.description && <p className="muted small">{m.description}</p>}
              {last && <p className="kpi-value">{num(last.v)} <span className="muted small">{m.unit}</span></p>}
              {s ? <LineChart series={s} /> : <Empty>Sin datos para esta métrica.</Empty>}
              {m.suggestedAlert && <p className="muted small">Alerta sugerida: {m.suggestedAlert.op === 'gt' ? 'más de' : 'menos de'} {m.suggestedAlert.value} en {m.suggestedAlert.windowMinutes} min · <Link to="/alertas">crear regla</Link></p>}
              {pins.dashboard && (
                <PinButton
                  pinned={isPinned(pins.dashboard, m.ref)}
                  busy={pins.busy}
                  onClick={() => pins.toggle({ ref: m.ref, title: `${serviceName} · ${title}` })}
                />
              )}
            </section>
          )
        })}
      </div>
    </>
  )
}
