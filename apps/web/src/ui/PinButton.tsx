import { Icon } from './Icon'

/** Pin a metric to the dashboard or take it off. The state lives in `usePins`; this only draws it. */
export function PinButton({ pinned, busy, onClick }: { pinned: boolean; busy: boolean; onClick: () => void }) {
  return (
    <button className="btn btn-secondary" type="button" onClick={onClick} disabled={busy}>
      <Icon name={pinned ? 'x' : 'plus'} size={16} /> {pinned ? 'Quitar del tablero' : 'Fijar en mi tablero'}
    </button>
  )
}
