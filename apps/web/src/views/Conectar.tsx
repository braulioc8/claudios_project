import { useState } from 'react'
import { api } from '../api/client'
import type { Connection, Provider } from '../api/types'
import { CONNECTABLE } from '../config'
import { useData } from '../lib/useData'
import { relativeTime } from '../lib/format'
import { safeRedirectUrl } from '../lib/safeUrl'
import { Async } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { AwsConnect } from '../ui/AwsConnect'
import { TeamKeyField } from '../ui/TeamKeyField'
import { Chip, ProvenanceBadge } from '../ui/Badges'
import { Icon, providerIcon, providerName } from '../ui/Icon'

// AWS has its own card (ui/AwsConnect.tsx): its connection has two steps and does not go through a redirect.
const HOW: Record<string, { reads: string[]; how: string }> = {
  supabase: { reads: ['Uso y consultas de tu base de datos', 'Errores y logs de tus funciones', 'Conexiones activas'], how: 'Autorizas con tu cuenta de Supabase. Pedimos solo permisos de lectura.' },
  firebase: { reads: ['Lecturas y escrituras de Firestore', 'Inicios de sesión (Auth)', 'Tráfico de Hosting'], how: 'Autorizas con Google. Pedimos solo permisos de lectura.' },
}

const statusChip = (c: Connection) =>
  c.status === 'connected' ? <Chip tone="ok">Conectado</Chip> : c.status === 'error' ? <Chip tone="danger">Error</Chip> : <Chip tone="neutral">Pendiente</Chip>

export function Conectar() {
  const state = useData(() => api.connections())
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState<Provider | ''>('')

  async function connect(p: Provider) {
    setBusy(p); setNotice('')
    try {
      const start = await api.startConnection(p)
      if (api.mode === 'demo') setNotice(`Modo demostración: aquí se abriría la autorización de ${providerName(p)} (${start.kind === 'oauth' ? 'OAuth' : 'CloudFormation'}).`)
      else {
        const target = safeRedirectUrl(start.url)
        if (!target) throw new Error('La API devolvió una dirección de conexión que no es segura (https). No la abrimos.')
        window.location.assign(target)
      }
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'No pudimos iniciar la conexión.')
    } finally {
      setBusy('')
    }
  }

  return (
    <>
      <PageHead title="Conectar cuentas" subtitle="Elige qué servicios quieres vigilar. Solo leemos datos: no cambiamos nada en tus cuentas." />
      <div className="notice"><Icon name="lock" size={20} /><div><strong>Solo lectura, siempre</strong><p className="muted small">Pedimos permisos de lectura y nunca guardamos tus contraseñas. Puedes desconectar una cuenta cuando quieras.</p></div></div>
      {api.mode === 'live' && <TeamKeyField />}
      <Async state={state}>
        {(connections) => (
          <>
            {connections.length > 0 && (
              <section aria-labelledby="h-conectadas">
                <h2 id="h-conectadas">Tus cuentas</h2>
                <ul className="grid grid-2">
                  {connections.map((c) => (
                    <li key={c.id} className="card">
                      <div className="service-top"><span className="service-name"><Icon name={providerIcon(c.provider)} size={20} />{c.name}</span><span className="chips">{api.mode === 'demo' && <ProvenanceBadge origin="demo" />}{statusChip(c)}</span></div>
                      <p className="muted small">{providerName(c.provider)}{c.lastSyncAt ? ` · última lectura ${relativeTime(c.lastSyncAt)}` : ''}</p>
                      {c.error && <p className="field-error"><Icon name="alert-triangle" size={14} /> {c.error}</p>}
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <section aria-labelledby="h-nueva-cuenta">
              <h2 id="h-nueva-cuenta">Conectar una cuenta nueva</h2>
              <ul className="grid grid-2">
                <AwsConnect onConnected={state.reload} />
                {CONNECTABLE.map((p) => (
                  <li key={p} className="card connect">
                    <div className="service-top"><span className="service-name"><Icon name={providerIcon(p)} size={24} />{providerName(p)}</span></div>
                    <div><p className="label">Qué leemos</p><ul className="checks">{HOW[p].reads.map((r) => <li key={r}><Icon name="check" size={16} />{r}</li>)}</ul></div>
                    <div><p className="label">Cómo se conecta</p><p>{HOW[p].how}</p></div>
                    <button className="btn btn-primary" onClick={() => connect(p)} disabled={busy === p}>Conectar {providerName(p)}</button>
                  </li>
                ))}
              </ul>
              <div aria-live="polite">{notice && <p className="notice notice-info">{notice}</p>}</div>
            </section>
          </>
        )}
      </Async>
    </>
  )
}
