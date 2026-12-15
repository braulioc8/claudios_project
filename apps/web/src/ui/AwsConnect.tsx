import { useState } from 'react'
import { api } from '../api/client'
import type { Connection } from '../api/types'
import { DEFAULT_REGION, EXPIRED_MESSAGE, beginAwsConnection, clearPending, expiresAt, finishAwsConnection, loadPending, type PendingConnect } from '../lib/awsConnect'
import { clock } from '../lib/format'
import { tabStorage } from '../lib/tabStorage'
import { ProvenanceBadge } from './Badges'
import { Icon } from './Icon'

const READS = ['Costos del mes', 'Métricas y errores de tus servicios']
// The account id AWS uses in its own documentation: it belongs to no one.
const EXAMPLE_ROLE = 'arn:aws:iam::123456789012:role/claudios-demo'

/**
 * The AWS card of "Conectar cuentas". Unlike Supabase and Firebase, AWS does not send the person back to us:
 * they create a read-only role in their own console and bring its identifier here, so this card has two steps.
 */
export function AwsConnect({ onConnected }: { onConnected: (connection: Connection) => void }) {
  const demo = api.mode === 'demo'
  // The demo leaves nothing in the tab: reloading starts it over.
  const store = demo ? undefined : tabStorage()
  const [first] = useState(() => loadPending(store, Date.now()))
  const [pending, setPending] = useState<PendingConnect | undefined>(first.pending)
  const [busy, setBusy] = useState(false)
  // A link that ran out of time while the page was closed is said, not silently dropped.
  const [error, setError] = useState(first.expired ? EXPIRED_MESSAGE : '')
  const [errorField, setErrorField] = useState<'roleArn' | 'regions' | undefined>()
  const [done, setDone] = useState('')
  const [roleArn, setRoleArn] = useState('')
  const [name, setName] = useState('')
  const [regions, setRegions] = useState(DEFAULT_REGION)

  async function start() {
    setBusy(true); setError(''); setErrorField(undefined); setDone('')
    const result = await beginAwsConnection(api, store, Date.now())
    if (result.ok) setPending(result.pending); else setError(result.message)
    setBusy(false)
  }

  async function register(event: React.FormEvent) {
    event.preventDefault()
    if (!pending) return
    setBusy(true); setError(''); setErrorField(undefined)
    const result = await finishAwsConnection(api, store, pending, { roleArn, name, regions })
    if (result.ok) {
      setPending(undefined); setRoleArn(''); setName('')
      setDone(demo
        ? `Listo: «${result.connection.name}» quedó conectada como cuenta de ejemplo. En modo demostración no se guarda nada.`
        : `Listo: «${result.connection.name}» quedó conectada. Ya puedes ver sus servicios en el Panel.`)
      onConnected(result.connection)
    } else { setError(result.message); setErrorField(result.field) }
    setBusy(false)
  }

  function startOver() {
    clearPending(store)
    setPending(undefined); setError(''); setErrorField(undefined); setRoleArn('')
  }

  return (
    <li className="card connect connect-wide">
      <div className="service-top"><span className="service-name"><Icon name="brand-aws" size={24} />Amazon Web Services</span></div>
      <div><p className="label">Qué leemos</p><ul className="checks">{READS.map((r) => <li key={r}><Icon name="check" size={16} />{r}</li>)}</ul></div>
      <div>
        <p className="label">Cómo se conecta</p>
        <p>Sin llaves: creas en tu cuenta de AWS un rol que solo puede leer, y nos pasas su identificador.</p>
        <ol className="steps">
          <li>Pulsa «Empezar»: te damos un enlace a tu consola de AWS que prepara ese rol. Vale una hora.</li>
          <li>Crea la pila y espera a que termine (unos minutos).</li>
          <li>En la pestaña «Salidas» de la pila copia el valor «RoleArn», pégalo aquí y pulsa «Conectar cuenta».</li>
        </ol>
      </div>

      {done && <p className="field-ok" role="status"><Icon name="circle-check" size={14} /> {demo && <ProvenanceBadge origin="demo" />} {done}</p>}

      {!pending ? (
        <div><button className="btn btn-primary" type="button" onClick={start} disabled={busy}>Empezar a conectar AWS</button></div>
      ) : (
        <form className="form" onSubmit={register} noValidate aria-labelledby="h-aws-pegar">
          <h3 id="h-aws-pegar">Paso 2 · Pega el rol que creaste</h3>
          {demo ? (
            <p className="notice notice-info">
              Modo demostración: aquí se abriría tu consola de AWS en otra pestaña, y la cuenta de ejemplo se pierde al recargar.
              {' '}<button className="btn btn-secondary" type="button" onClick={() => setRoleArn(EXAMPLE_ROLE)}>Usar un rol de ejemplo</button>
            </p>
          ) : (
            <div>
              <a className="btn btn-secondary" href={pending.url} target="_blank" rel="noopener noreferrer"><Icon name="cloud" size={16} /> Abrir la consola de AWS</a>
              <p className="muted small">Se abre en otra pestaña. El enlace vence hacia las {clock(expiresAt(pending))}.</p>
            </div>
          )}
          <label>Identificador del rol (RoleArn)
            <input value={roleArn} onChange={(e) => setRoleArn(e.target.value)} placeholder="arn:aws:iam::<12 dígitos>:role/…" autoComplete="off" spellCheck={false} aria-invalid={errorField === 'roleArn'} aria-describedby={errorField === 'roleArn' ? 'aws-error' : undefined} />
          </label>
          <div className="fields">
            <label>Nombre (opcional)<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Mi cuenta de pruebas" maxLength={80} /></label>
            <label>Regiones<input value={regions} onChange={(e) => setRegions(e.target.value)} spellCheck={false} aria-invalid={errorField === 'regions'} aria-describedby={errorField === 'regions' ? 'aws-error' : undefined} /></label>
          </div>
          <div aria-live="polite">{error && <p id="aws-error" className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> {error}</p>}</div>
          <div className="actions">
            <button className="btn btn-primary" type="submit" disabled={busy}><Icon name="plug-connected" size={16} /> Conectar cuenta</button>
            <button className="btn btn-secondary" type="button" onClick={startOver} disabled={busy}>Empezar de nuevo</button>
          </div>
        </form>
      )}
      {!pending && error && <p className="field-error" role="alert"><Icon name="alert-triangle" size={14} /> {error}</p>}
    </li>
  )
}
