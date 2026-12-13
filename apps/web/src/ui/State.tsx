import { ApiError } from '../api/client'
import type { DataState } from '../lib/useData'

/** The three states every view must show: loading, error (with retry) and empty. */
export function Async<T>({ state, children }: { state: DataState<T>; children: (data: T) => React.ReactNode }) {
  if (state.error) {
    return (
      <div className="notice notice-danger" role="alert">
        <p><strong>No pudimos cargar los datos.</strong> {state.error instanceof ApiError ? state.error.message : 'Revisa tu conexión e inténtalo de nuevo.'}</p>
        <button className="btn btn-secondary" onClick={state.reload}>Reintentar</button>
      </div>
    )
  }
  if (state.data === undefined) return <p className="muted" role="status">Cargando…</p>
  return <>{children(state.data)}</>
}

export const Empty = ({ children }: { children: React.ReactNode }) => <p className="empty">{children}</p>
