import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, api } from '../api/client'
import type { AlertEvent, Scenario } from '../api/types'
import { DEMO_ONLY_TEXT, type IncidentWatch, SCENARIOS, awaitAlert, canSimulate, rulesFor } from '../lib/incident'
import { clock } from '../lib/format'
import { teamKey } from '../lib/teamKey'
import { ProvenanceBadge, Chip } from '../ui/Badges'
import { Icon } from '../ui/Icon'

type Phase =
  | { name: 'idle' }
  | { name: 'starting' }
  | { name: 'norule'; watching: string }
  | { name: 'waiting'; startedAt: string }
  | { name: 'fired'; event: AlertEvent }
  | { name: 'late'; startedAt: string }
  | { name: 'error'; message: string; resumable?: boolean }   // resumable: the incident did start, only watching failed

/** The API's own message when it sent one; a plain one when the request never got an answer (network, CORS). */
const errorText = (err: unknown) =>
  err instanceof ApiError ? err.message : 'No pudimos hablar con la API. Revisa tu conexión e inténtalo de nuevo.'

/**
 * Step 5 of the demo: start a small incident and watch the alert land in the history.
 * The e-mail is sent by the backend (#13); this card only checks that the alert was registered.
 */
export function SimularIncidente({ onFired }: { onFired: () => void }) {
  const demo = api.mode === 'demo'
  const [scenario, setScenario] = useState<Scenario>('lambda-errors')
  const [phase, setPhase] = useState<Phase>({ name: 'idle' })
  // Live, a write needs the team key: say so before the click instead of after a refusal.
  const key = useSyncExternalStore(teamKey.subscribe, teamKey.get)
  const needsKey = !demo && key === ''
  const watching = useRef<IncidentWatch | null>(null)   // what tells the alert of this incident from any other
  const run = useRef<AbortController | null>(null)
  useEffect(() => () => run.current?.abort(), [])

  /** Begins a run and cancels the previous one, so only the latest run can touch the screen. */
  function begin() {
    run.current?.abort()
    const ctl = new AbortController()
    run.current = ctl
    return ctl
  }

  async function watch(incident: IncidentWatch, ctl: AbortController) {
    setPhase({ name: 'waiting', startedAt: incident.startedAt })
    try {
      const event = await awaitAlert(api, incident, { signal: ctl.signal })
      if (ctl.signal.aborted) return
      if (event) {
        setPhase({ name: 'fired', event })
        onFired()
      } else {
        setPhase({ name: 'late', startedAt: incident.startedAt })
      }
    } catch (err) {
      // The incident already started: pressing "Simular" again would start another one, so offer to keep watching.
      if (!ctl.signal.aborted) setPhase({ name: 'error', message: errorText(err), resumable: true })
    }
  }

  async function start() {
    if (!canSimulate(scenario, api.mode)) return   // the option is disabled live; this keeps the click from ever reaching the API
    const ctl = begin()   // created before the first request, so leaving the page cancels even while "starting"
    setPhase({ name: 'starting' })
    try {
      const [events, rules] = await Promise.all([api.alerts(), api.alertRules()])
      if (ctl.signal.aborted) return
      const ruleIds = new Set(rulesFor(scenario, rules).flatMap((r) => (r.id ? [r.id] : [])))
      if (ruleIds.size === 0) {
        // Nothing would catch the incident, and the simulator holds a cooldown after each one (PR #53): do not spend it on an incident nobody watches.
        setPhase({ name: 'norule', watching: SCENARIOS.find((s) => s.id === scenario)?.rule ?? '' })
        return
      }
      const known = new Set(events.map((e) => e.id))
      const started = await api.simulate(scenario)
      if (ctl.signal.aborted) return
      watching.current = { known, ruleIds, startedAt: started.startedAt }
      await watch(watching.current, ctl)
    } catch (err) {
      if (!ctl.signal.aborted) setPhase({ name: 'error', message: errorText(err) })
    }
  }

  const busy = phase.name === 'starting' || phase.name === 'waiting'
  const hint = SCENARIOS.find((s) => s.id === scenario)?.hint
  const unavailable = SCENARIOS.filter((s) => !canSimulate(s.id, api.mode))

  return (
    <section className="card" aria-labelledby="h-simular">
      <div className="kpi-head">
        <h2 id="h-simular">Simular un incidente</h2>
        {demo && <ProvenanceBadge origin="demo" />}
      </div>
      <p className="muted">
        {demo
          ? 'Modo demostración: el incidente y la alerta son de ejemplo y no se envía ningún correo.'
          : 'Provoca un incidente pequeño en nuestra propia cuenta de demostración para ver cómo reacciona el tablero. No toca tus cuentas conectadas.'}
      </p>
      <div className="sim-controls">
        <label>Qué incidente
          <select value={scenario} onChange={(e) => setScenario(e.target.value as Scenario)} disabled={busy}>
            {SCENARIOS.map((s) => {
              const off = !canSimulate(s.id, api.mode)
              return <option key={s.id} value={s.id} disabled={off}>{off ? `${s.label} (solo en demostración)` : s.label}</option>
            })}
          </select>
        </label>
        <button className="btn btn-primary" type="button" onClick={start} disabled={busy || needsKey || !canSimulate(scenario, api.mode)}>
          <Icon name="alert-triangle" size={16} /> Simular incidente
        </button>
      </div>
      {hint && <p className="muted small">{hint}</p>}
      {unavailable.length > 0 && (
        <p className="muted small">«{unavailable.map((s) => s.label).join('», «')}»: {DEMO_ONLY_TEXT}</p>
      )}
      {needsKey && (
        <p className="muted small"><Icon name="lock" size={14} /> Simular un incidente necesita la clave del equipo. Escríbela en <Link to="/conectar">Conectar cuentas</Link>, en «Clave del equipo».</p>
      )}
      <div aria-live="polite" role="status">
        {phase.name === 'starting' && <p className="muted"><Icon name="clock" size={14} /> Iniciando el incidente…</p>}
        {phase.name === 'waiting' && (
          <p className="muted"><Icon name="clock" size={14} /> Incidente iniciado a las {clock(phase.startedAt)}. Esperando que salte la alerta; lo revisamos cada pocos segundos.</p>
        )}
        {phase.name === 'fired' && (
          <div className="stack">
            <Chip tone="danger">Alerta activa</Chip>
            <p><strong>{phase.event.message}</strong></p>
            <p className="muted small">
              {demo
                ? 'La alerta ya está en el historial. Demostración: no se envía ningún correo.'
                : 'La alerta quedó registrada en el historial. El correo lo envía el servicio de avisos por separado: revisa tu bandeja.'}
            </p>
          </div>
        )}
        {phase.name === 'norule' && (
          <p className="field-error"><Icon name="alert-triangle" size={14} /> Todavía no hay una regla de alerta activa sobre {phase.watching}, así que la alerta no saltaría y no iniciamos el incidente. Crea la regla en «Nueva regla», en esta misma pantalla, y vuelve a intentarlo.</p>
        )}
        {phase.name === 'late' && (
          <div className="stack">
            <p>Todavía no llega la alerta. Las reglas miran ventanas de varios minutos, así que puede tardar.</p>
            <button className="btn btn-secondary" type="button" onClick={() => watching.current && watch(watching.current, begin())}>
              <Icon name="refresh" size={16} /> Seguir esperando
            </button>
          </div>
        )}
        {phase.name === 'error' && (
          <div className="stack">
            <p className="field-error"><Icon name="alert-triangle" size={14} /> {phase.message}</p>
            {phase.resumable && (
              <>
                <p className="muted small">El incidente ya empezó; no lo repitas. Cuando vuelva la conexión puedes seguir vigilando su alerta.</p>
                <button className="btn btn-secondary" type="button" onClick={() => watching.current && watch(watching.current, begin())}>
                  <Icon name="refresh" size={16} /> Volver a revisar
                </button>
              </>
            )}
          </div>
        )}
      </div>
    </section>
  )
}
