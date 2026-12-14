import { useEffect, useRef, useState } from 'react'
import { ApiError, api } from '../api/client'
import type { AlertEvent, Scenario } from '../api/types'
import { SCENARIOS, awaitAlert } from '../lib/incident'
import { clock } from '../lib/format'
import { ProvenanceBadge, Chip } from '../ui/Badges'
import { Icon } from '../ui/Icon'

type Phase =
  | { name: 'idle' }
  | { name: 'starting' }
  | { name: 'waiting'; startedAt: string }
  | { name: 'fired'; event: AlertEvent }
  | { name: 'late'; startedAt: string }
  | { name: 'error'; message: string }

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
  const known = useRef<Set<string>>(new Set())   // alert ids that existed before the incident started
  const run = useRef<AbortController | null>(null)
  useEffect(() => () => run.current?.abort(), [])

  /** Begins a run and cancels the previous one, so only the latest run can touch the screen. */
  function begin() {
    run.current?.abort()
    const ctl = new AbortController()
    run.current = ctl
    return ctl
  }

  async function watch(startedAt: string, ctl: AbortController) {
    setPhase({ name: 'waiting', startedAt })
    try {
      const event = await awaitAlert(api, known.current, { signal: ctl.signal })
      if (ctl.signal.aborted) return
      if (event) {
        setPhase({ name: 'fired', event })
        onFired()
      } else {
        setPhase({ name: 'late', startedAt })
      }
    } catch (err) {
      if (!ctl.signal.aborted) setPhase({ name: 'error', message: errorText(err) })
    }
  }

  async function start() {
    const ctl = begin()   // created before the first request, so leaving the page cancels even while "starting"
    setPhase({ name: 'starting' })
    try {
      const before = new Set((await api.alerts()).map((e) => e.id))
      if (ctl.signal.aborted) return
      known.current = before
      const started = await api.simulate(scenario)
      if (ctl.signal.aborted) return
      await watch(started.startedAt, ctl)
    } catch (err) {
      if (!ctl.signal.aborted) setPhase({ name: 'error', message: errorText(err) })
    }
  }

  const busy = phase.name === 'starting' || phase.name === 'waiting'
  const hint = SCENARIOS.find((s) => s.id === scenario)?.hint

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
            {SCENARIOS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
          </select>
        </label>
        <button className="btn btn-primary" type="button" onClick={start} disabled={busy}>
          <Icon name="alert-triangle" size={16} /> Simular incidente
        </button>
      </div>
      {hint && <p className="muted small">{hint}</p>}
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
        {phase.name === 'late' && (
          <div className="stack">
            <p>Todavía no llega la alerta. Las reglas miran ventanas de varios minutos, así que puede tardar.</p>
            <button className="btn btn-secondary" type="button" onClick={() => watch(phase.startedAt, begin())}>
              <Icon name="refresh" size={16} /> Seguir esperando
            </button>
          </div>
        )}
        {phase.name === 'error' && <p className="field-error"><Icon name="alert-triangle" size={14} /> {phase.message}</p>}
      </div>
    </section>
  )
}
