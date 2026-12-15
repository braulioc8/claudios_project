import { useState } from 'react'
import { api } from '../api/client'
import { PageHead } from '../ui/PageHead'
import { ProvenanceBadge } from '../ui/Badges'
import { Icon } from '../ui/Icon'

interface Turn { question: string; answer?: string; error?: string }
const SUGGESTIONS = ['¿Qué servicio gasta más?', '¿Hubo errores hoy?', '¿Por qué subió mi gasto esta semana?']

export function Copiloto() {
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)

  async function ask(question: string) {
    const q = question.trim()
    if (!q || busy) return
    setBusy(true); setText('')
    setTurns((t) => [...t, { question: q }])
    try {
      const { answer } = await api.copilot(q)
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, answer } : x)))
    } catch (err) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: err instanceof Error ? err.message : 'No pudimos responder.' } : x)))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHead title="Copiloto de IA" subtitle="Pregunta con tus palabras. Te explico qué pasó con tus datos y qué puedes hacer; no cambio nada en tus cuentas." />
      <div className="chat" role="log" aria-live="polite">
        {turns.length === 0 && <p className="empty">Haz una pregunta o elige una sugerencia.</p>}
        {turns.map((t, i) => (
          <div key={i} className="turn">
            <p className="bubble">{t.question}</p>
            <div className="card answer">
              <div className="answer-head"><Icon name="sparkles" size={20} /><strong>Copiloto</strong>{api.mode === 'demo' && <ProvenanceBadge origin="demo" />}</div>
              {t.error ? <p className="field-error">{t.error}</p> : t.answer ? <p>{t.answer}</p> : <p className="muted" role="status">Pensando…</p>}
            </div>
          </div>
        ))}
      </div>
      <div className="chips">{SUGGESTIONS.map((s) => <button key={s} className="pill" onClick={() => ask(s)} disabled={busy}>{s}</button>)}</div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); void ask(text) }}>
        <label className="sr" htmlFor="pregunta">Tu pregunta</label>
        <input id="pregunta" value={text} onChange={(e) => setText(e.target.value)} placeholder="Escribe tu pregunta…" maxLength={1000} />
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()}><Icon name="send" size={16} /> Enviar</button>
      </form>
    </>
  )
}
