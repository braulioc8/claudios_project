import { Link } from 'react-router-dom'
import { api } from '../api/client'
import { useData } from '../lib/useData'
import { isMissing, settleAll } from '../lib/settle'
import { Unreadable } from '../ui/Unreadable'
import { clock, firingRuleIds, monthRange, relativeTime, usd, worstOrigin } from '../lib/format'
import { Async, Empty } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { Chip, HealthChip, Prov, ProvenanceBadge } from '../ui/Badges'
import { Icon, providerIcon, providerName } from '../ui/Icon'

export function Panel() {
  const state = useData(async () => {
    const { from, to } = monthRange()
    const [services, costs, events, rules, logs, connections] = await settleAll([
      api.services(), api.costs(from, to), api.alerts(), api.alertRules(), api.logs(6), api.connections(),
    ])
    return { services, costs, events, rules, logs, connections }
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
        {({ services, costs, events, rules, logs, connections }) => {
          const total = costs.reduce((s, c) => s + c.amountUsd, 0)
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
                  <p className="kpi-value">{isMissing(costs) ? 'Sin dato' : usd(total)}</p>
                  <p className="muted small">{isMissing(costs) ? 'No pudimos leer los costos' : `${costs.length} ${costs.length === 1 ? 'servicio con costo' : 'servicios con costo'}`} · <Link to="/costos">ver detalle</Link></p>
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
