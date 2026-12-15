import { useState, useSyncExternalStore } from 'react'
import { teamKey } from '../lib/teamKey'
import { Icon } from './Icon'

/**
 * Where the person types the team key the API asks for on every change (conectar una cuenta, fijar una métrica, simular un incidente).
 * It never shows the key back: once saved, it only says so.
 */
export function TeamKeyField() {
  const saved = useSyncExternalStore(teamKey.subscribe, teamKey.get) !== ''
  const [text, setText] = useState('')
  const [error, setError] = useState('')

  function save(event: React.FormEvent) {
    event.preventDefault()
    const result = teamKey.save(text)
    if (result.ok) { setText(''); setError('') } else setError(result.message)
  }

  return (
    <section className="card form" aria-labelledby="h-clave">
      <h2 id="h-clave">Clave del equipo</h2>
      {saved ? (
        <>
          <p className="field-ok" role="status"><Icon name="circle-check" size={14} /> Clave guardada en esta pestaña.</p>
          <p className="muted small">Se borra al cerrar la pestaña. No se vuelve a mostrar: solo viaja en el encabezado de las peticiones a la API.</p>
          <div><button className="btn btn-secondary" type="button" onClick={teamKey.clear}>Quitar la clave</button></div>
        </>
      ) : (
        <form className="form" onSubmit={save} noValidate>
          <p className="muted small">La API la pide para conectar cuentas y para cualquier cambio. Pídesela a quien despliega la API. Se guarda solo en esta pestaña y se borra al cerrarla.</p>
          <label>Clave
            <input type="password" name="clave-del-equipo" autoComplete="new-password" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} aria-invalid={error !== ''} aria-describedby={error ? 'clave-error' : undefined} />
          </label>
          <div aria-live="polite">{error && <p id="clave-error" className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> {error}</p>}</div>
          <div><button className="btn btn-primary" type="submit"><Icon name="lock" size={16} /> Guardar la clave</button></div>
        </form>
      )}
    </section>
  )
}
