import { Link } from 'react-router-dom'
import { api } from '../api/client'
import type { Dashboard, Series } from '../api/types'
import { useData } from '../lib/useData'
import { isMissing, settleAll } from '../lib/settle'
import { Unreadable } from '../ui/Unreadable'
import { clock, firingRuleIds, monthRange, num, relativeTime, usd, worstOrigin } from '../lib/format'
import { refKey, seriesFor } from '../lib/metrics'
import { loadedKeys, pinnedItems } from '../lib/pins'
import { usePins } from '../lib/usePins'
import { Async, Empty } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { Chip, HealthChip, Prov, ProvenanceBadge } from '../ui/Badges'
import { Icon, providerIcon, providerName } from '../ui/Icon'
import { LineChart } from '../ui/LineChart'
import { PinButton } from '../ui/PinButton'

const MAX_PINNED = 20   // the contract allows up to 20 refs per metrics query

export function Panel() {
  const state = useData(async () => {
    const { from, to } = monthRange()
    const [services, costs, events, rules, logs, connections] = await settleAll([
      api.services(), api.costs(from, to), api.alerts(), api.alertRules(), api.logs(6), api.connections(),
    ])
    // The pinned metrics are an extra: if they cannot be loaded, the rest of the panel still works, and says so.
    let dashboardFailed = false
    const dashboard = await api.dashboard().catch(() => { dashboardFailed = true; return undefined })
    const refs = (dashboard ? pinnedItems(dashboard) : []).slice(0, MAX_PINNED).map((i) => i.ref)
    const now = new Date()
    let seriesFailed = false
    const pinnedSeries = refs.length
      ? await api.queryMetrics({ refs, from: new Date(now.getTime() - 3 * 3600 * 1000).toISOString(), to: now.toISOString(), periodSeconds: 300 })
          .catch((): Series[] => { seriesFailed = true; return [] })
      : []
    return { services, costs, events, rules, logs, connections, dashboard, dashboardFailed, pinnedSeries, seriesFailed }
  })

  return (
    <>
      <PageHead
        title="Panel"
        subtitle="Costos, errores y logs de tus servicios, en un solo lugar"
        actions={
          <>
            {state.data && state.data.services.length > 0 && (
              <span className="muted small"><Icon name="clock" size={16} /> Actualizado {relativeTime(state.data.services[0].provenance.fetchedAt)}</span>
            )}
            <button className="btn btn-secondary" onClick={state.reload}><Icon name="refresh" size={16} /> Actualizar</button>
          </>
        }
      />
      <div className="legend" role="note">
        <Icon name="info-circle" size={16} />
        <span>Cada dato dice de dónde viene:</span>
        <span className="legend-item"><ProvenanceBadge origin="real" /> lo leímos de tu cuenta</span>
        <span className="legend-item"><ProvenanceBadge origin="estimated" /> calculado con otros datos</span>
        <span className="legend-item"><ProvenanceBadge origin="demo" /> datos de ejemplo</span>
      </div>
      <Async state={state}>
        {({ services, costs, events, rules, logs, connections, dashboard, dashboardFailed, pinnedSeries, seriesFailed }) => {
          const total = costs.reduce((s, c) => s + c.amountUsd, 0)
          const charged = costs.filter((c) => c.amountUsd > 0).length
          const firing = firingRuleIds(events)
          const alarms = services.filter((s) => s.health === 'alarm').length
          const warnings = services.filter((s) => s.health === 'warning').length
          const connected = connections.filter((c) => c.status === 'connected').length
          const failing = connections.filter((c) => c.status === 'error').length
          return (
            <>
              <section className="kpis" aria-label="Resumen">
                <div className="card kpi">
                  <div className="kpi-head"><span className="muted small">Gasto del mes</span>{costs.length > 0 && <ProvenanceBadge origin={worstOrigin(costs.map((c) => c.provenance.origin))} />}</div>
                  <p className="kpi-value">{costs.length === 0 ? 'Sin dato' : usd(total)}</p>
                  <p className="muted small">{isMissing(costs) ? 'No pudimos leer los costos' : costs.length === 0 ? 'Aún no hay costos de este mes' : `${charged} ${charged === 1 ? 'servicio con costo' : 'servicios con costo'}`} · <Link to="/costos">ver detalle</Link></p>
                </div>
                <div className="card kpi">
                  <div className="kpi-head"><span className="muted small">Servicios</span>{services.length > 0 && <ProvenanceBadge origin={worstOrigin(services.map((s) => s.provenance.origin))} />}</div>
                  <p className="kpi-value">{isMissing(services) ? 'Sin dato' : services.length}</p>
                  <p className="muted small">{isMissing(services) ? 'No pudimos leer los servicios' : `${alarms} en estado crítico · ${warnings} con aviso`}</p>
                </div>
                <div className="card kpi">
                  <div className="kpi-head"><span className="muted small">Alertas activas</span></div>
                  <p className="kpi-value">{isMissing(events) ? 'Sin dato' : firing.length}</p>
                  <p className="muted small">{isMissing(rules) ? 'No pudimos leer las reglas' : `${rules.length} ${rules.length === 1 ? 'regla definida' : 'reglas definidas'}`} · <Link to="/alertas">ver alertas</Link></p>
                </div>
                <div className="card kpi">
                  <div className="kpi-head"><span className="muted small">Cuentas conectadas</span></div>
                  <p className="kpi-value">{isMissing(connections) ? 'Sin dato' : connected}</p>
                  <p className="muted small">{isMissing(connections) ? 'No pudimos leer las cuentas · ' : failing > 0 ? `${failing} con error · ` : ''}<Link to="/conectar">gestionar cuentas</Link></p>
                </div>
              </section>

              {dashboard && <Fijadas dashboard={dashboard} series={pinnedSeries} seriesFailed={seriesFailed} />}
              {dashboardFailed && (
                <p className="muted small"><Icon name="alert-triangle" size={14} /> No pudimos leer tus métricas fijadas. El resto del panel funciona; usa «Actualizar» para reintentar.</p>
              )}

              <section aria-labelledby="h-servicios">
                <h2 id="h-servicios">Tus servicios</h2>
                {isMissing(services) ? <Unreadable what="tus servicios" /> : services.length === 0 ? <Empty>Aún no hay servicios. Conecta una cuenta para verlos aquí.</Empty> : (
                  <ul className="grid">
                    {services.map((s) => (
                      <li key={s.id}>
                        <Link className="card service" to={`/servicios/${encodeURIComponent(s.id)}`}>
                          <span className="service-top"><span className="service-name"><Icon name={providerIcon(s.provider)} size={20} />{s.name}</span><HealthChip health={s.health} /></span>
                          <span className="muted small">{providerName(s.provider)}{s.region ? ` · ${s.region}` : ''}{s.resourceCount !== undefined ? ` · ${s.resourceCount} ${s.resourceCount === 1 ? 'recurso' : 'recursos'}` : ''}</span>
                          <span className="service-foot"><span className="num">{s.monthToDateCostUsd !== undefined ? usd(s.monthToDateCostUsd) : 'Sin dato'}</span><Prov p={s.provenance} /></span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <div className="two">
                <section className="card" aria-labelledby="h-alertas">
                  <h2 id="h-alertas">Alertas recientes</h2>
                  {isMissing(events) ? <Unreadable what="las alertas" /> : events.length === 0 ? <Empty>Sin alertas por ahora.</Empty> : (
                    <ul className="plain">
                      {events.slice(0, 4).map((e) => (
                        <li key={e.id} className="row">
                          <span>{e.message}<br /><span className="muted small">{relativeTime(e.at)}</span></span>
                          {e.state === 'firing' ? <Chip tone="danger">Activa</Chip> : <Chip tone="ok">Resuelta</Chip>}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
                <section className="card" aria-labelledby="h-logs">
                  <h2 id="h-logs">Logs recientes</h2>
                  <p className="muted small"><Icon name="lock" size={14} /> Contraseñas, tokens y datos personales se ocultan</p>
                  {isMissing(logs) ? <Unreadable what="los logs" /> : logs.length === 0 ? <Empty>Sin registros recientes.</Empty> : (
                    <div className="logs" role="log">
                      {logs.map((l, i) => (
                        <p key={i}><span className="muted">{clock(l.at)}</span> <span className={`lvl lvl-${l.level}`}>{l.level.toUpperCase()}</span> <span>{l.service}</span> <span>{l.message}</span></p>
                      ))}
                    </div>
                  )}
                </section>
              </div>
            </>
          )
        }}
      </Async>
    </>
  )
}

/** The metrics the person pinned from a service's page. Cost, alerts and logs already have their own place on the panel. */
function Fijadas({ dashboard, series, seriesFailed }: { dashboard: Dashboard; series: Series[]; seriesFailed: boolean }) {
  const pins = usePins(dashboard)
  const all = pinnedItems(pins.dashboard ?? { widgets: [] })   // one card per pinned metric, also for widgets that group several
  const items = all.slice(0, MAX_PINNED)
  const loaded = loadedKeys(dashboard, MAX_PINNED)   // the series below were asked for these only
  const demo = api.mode === 'demo'
  return (
    <section aria-labelledby="h-fijadas">
      <div className="kpi-head">
        <h2 id="h-fijadas">Fijadas en tu tablero</h2>
        {demo && <ProvenanceBadge origin="demo" />}
      </div>
      {demo && <p className="muted small">Modo demostración: lo que fijes o quites se guarda solo mientras tengas la página abierta.</p>}
      {pins.error && <p className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> {pins.error}</p>}
      {pins.notice && <p className="muted small" role="status"><Icon name="info-circle" size={14} /> {pins.notice}</p>}
      {items.length === 0 ? (
        <Empty>Aún no fijas ninguna métrica. Abre un servicio y pulsa «Fijar en mi tablero» en la que quieras ver aquí.</Empty>
      ) : (
        <div className="metrics">
          {items.map(({ key, title, ref }) => {
            const s = seriesFor(series, ref)
            const last = s?.points[s.points.length - 1]
            return (
              <section className="card" key={key} aria-label={title}>
                <div className="kpi-head"><h3>{title}</h3>{s && <Prov p={s.provenance} />}</div>
                {last && s && <p className="kpi-value">{num(last.v)} <span className="muted small">{s.unit}</span></p>}
                {s ? <LineChart series={s} /> : (
                  <Empty>
                    {!loaded.has(refKey(ref))
                      ? 'Esta métrica se fijó después de cargar el panel: pulsa «Actualizar» para ver sus datos.'
                      : seriesFailed ? 'No pudimos cargar los datos de esta métrica.' : 'Sin datos para esta métrica.'}
                  </Empty>
                )}
                <PinButton pinned busy={pins.busy} onClick={() => pins.toggle({ ref, title })} />
              </section>
            )
          })}
        </div>
      )}
      {all.length > MAX_PINNED && <p className="muted small">Mostramos las primeras {MAX_PINNED} de {all.length} métricas fijadas.</p>}
    </section>
  )
}
