import { useState } from 'react'
import { api } from '../api/client'
import type { AlertRule, Service } from '../api/types'
import { useData } from '../lib/useData'
import { belongsTo, metricTitles, pickMetrics } from '../lib/metrics'
import { relativeTime } from '../lib/format'
import { Async, Empty } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { Chip, ProvenanceBadge } from '../ui/Badges'
import { Icon } from '../ui/Icon'
import { SimularIncidente } from './SimularIncidente'

const describeTarget = (r: AlertRule, services: Service[]): string => {
  if (r.target.kind === 'cost') return r.target.scope === 'month-to-date' ? 'Gasto del mes' : 'Gasto proyectado del mes'
  const ref = r.target.ref
  const svc = services.find((s) => s.connectionId === ref.connectionId && s.key === ref.service)
  return `${svc?.name ?? ref.service} · ${ref.metric}`
}
const describeThreshold = (r: AlertRule): string =>
  `${r.threshold.op === 'gt' ? 'Más de' : 'Menos de'} ${r.threshold.value} en ${r.threshold.windowMinutes} min`

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

export function Alertas() {
  const state = useData(async () => {
    const [rules, events, services] = await Promise.all([api.alertRules(), api.alerts(), api.services()])
    return { rules, events, services }
  })
  const [added, setAdded] = useState<AlertRule[]>([])

  return (
    <>
      <PageHead title="Límites y alertas" subtitle="Decide cuándo te avisamos. Te mandamos un correo cuando pasa algo que importa." />
      <Async state={state}>
        {({ rules, events, services }) => (
          <div className="two two-wide">
            <div className="stack">
              <section className="card" aria-labelledby="h-reglas">
                <h2 id="h-reglas">Reglas</h2>
                {[...rules, ...added].length === 0 ? <Empty>Aún no tienes reglas. Crea la primera abajo.</Empty> : (
                  <ul className="plain">
                    {[...rules, ...added].map((r) => (
                      <li key={r.id ?? r.name} className="row">
                        <span><strong>{r.name}</strong><br /><span className="muted small">{describeTarget(r, services)} · {describeThreshold(r)} · avisa a {r.notify.join(', ')}</span></span>
                        {r.enabled ? <Chip tone="ok">Activa</Chip> : <Chip tone="neutral">Pausada</Chip>}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
              <RuleForm services={services} onCreated={(r) => setAdded((a) => [...a, r])} />
            </div>
            <div className="stack">
            <SimularIncidente onFired={state.reload} />
            <section className="card" aria-labelledby="h-historial">
              <div className="kpi-head">
                <h2 id="h-historial">Historial de alertas</h2>
                {/* An alert carries no provenance of its own (contract), so in demo mode the whole list is stamped. */}
                {api.mode === 'demo' && <ProvenanceBadge origin="demo" />}
              </div>
              {events.length === 0 ? <Empty>Todavía no se ha disparado ninguna alerta.</Empty> : (
                <ul className="plain">
                  {events.map((e) => (
                    <li key={e.id} className="row">
                      <span>{e.message}<br /><span className="muted small">{relativeTime(e.at)}</span></span>
                      {e.state === 'firing' ? <Chip tone="danger">Activa</Chip> : <Chip tone="ok">Resuelta</Chip>}
                    </li>
                  ))}
                </ul>
              )}
            </section>
            </div>
          </div>
        )}
      </Async>
    </>
  )
}

function RuleForm({ services, onCreated }: { services: Service[]; onCreated: (r: AlertRule) => void }) {
  const [name, setName] = useState('')
  const [serviceId, setServiceId] = useState('')   // '' = gasto del mes
  const [metricIdx, setMetricIdx] = useState(0)
  const [op, setOp] = useState<'gt' | 'lt'>('gt')
  const [value, setValue] = useState('')
  const [windowMinutes, setWindow] = useState('5')
  const [email, setEmail] = useState('')
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [busy, setBusy] = useState(false)
  const service = services.find((s) => s.id === serviceId)
  const metrics = useData(async () => (service ? pickMetrics(await api.serviceMetrics(service), Infinity) : []), [serviceId])
  // After the service changes, `metrics.data` still holds the previous service's list until the new one arrives.
  // Only trust metrics that belong to the selected service, so a rule never points at another service's metric.
  const options = service ? (metrics.data ?? []).filter((m) => belongsTo(service, m)) : []
  const optionTitles = metricTitles(options)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setSaved('')
    const v = Number(value)
    const w = Number(windowMinutes)
    const descriptor = options[metricIdx]
    if (!name.trim()) return setError('Ponle un nombre a la regla.')
    if (service && metrics.loading) return setError('Espera un momento: todavía estamos cargando las métricas de este servicio.')
    if (service && !descriptor) return setError('Elige la métrica que quieres vigilar.')
    if (value.trim() === '' || !Number.isFinite(v)) return setError('Escribe el valor del límite como número.')
    if (!Number.isInteger(w) || w < 1) return setError('El tiempo debe ser un número entero de minutos, 1 o más.')
    if (!EMAIL.test(email.trim())) return setError('Escribe un correo válido para el aviso.')
    setError('')
    const rule: AlertRule = {
      name: name.trim(),
      target: service && descriptor ? { kind: 'metric', ref: descriptor.ref } : { kind: 'cost', scope: 'month-to-date' },
      threshold: { op, value: v, windowMinutes: w },
      notify: [email.trim()],
      enabled: true,
    }
    setBusy(true)
    try {
      onCreated(await api.createAlertRule(rule))
      setSaved(`Regla «${rule.name}» creada.`)
      setName(''); setValue('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No pudimos guardar la regla.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card form" onSubmit={submit} noValidate aria-labelledby="h-nueva">
      <h2 id="h-nueva">Nueva regla</h2>
      <label>Nombre<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Errores de la función de pagos" /></label>
      <label>Qué vigilar
        <select value={serviceId} onChange={(e) => { setServiceId(e.target.value); setMetricIdx(0) }}>
          <option value="">Gasto del mes</option>
          {services.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      {service && (
        <label>Métrica
          <select value={metricIdx} onChange={(e) => setMetricIdx(Number(e.target.value))} disabled={options.length === 0}>
            {options.map((m, i) => <option key={`${m.label}-${m.ref.stat}-${i}`} value={i}>{optionTitles[i]}</option>)}
          </select>
          {metrics.data && !metrics.loading && options.length === 0 && <span className="muted small">Este servicio aún no expone métricas.</span>}
        </label>
      )}
      <div className="fields">
        <label>Avisar cuando sea<select value={op} onChange={(e) => setOp(e.target.value as 'gt' | 'lt')}><option value="gt">mayor que</option><option value="lt">menor que</option></select></label>
        <label>Valor<input inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} placeholder="5" /></label>
        <label>En cuántos minutos<input inputMode="numeric" value={windowMinutes} onChange={(e) => setWindow(e.target.value)} /></label>
      </div>
      <label>Correo del aviso<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="tu-correo@ejemplo.com" /></label>
      <p className="muted small">Los correos se envían con Amazon SNS. La primera vez tienes que confirmar la suscripción desde tu bandeja.</p>
      <div aria-live="polite">
        {error && <p className="field-error"><Icon name="alert-triangle" size={14} /> {error}</p>}
        {saved && <p className="field-ok"><Icon name="circle-check" size={14} /> {saved}</p>}
      </div>
      <button className="btn btn-primary" type="submit" disabled={busy}><Icon name="check" size={16} /> Guardar regla</button>
    </form>
  )
}
