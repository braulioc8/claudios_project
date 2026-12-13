import type { Health, Origin, Provenance } from '../api/types'
import { ORIGIN_LABEL, healthInfo, relativeTime, type Tone } from '../lib/format'
import { Icon } from './Icon'

const ORIGIN_ICON: Record<Origin, string> = { real: 'circle-check', estimated: 'circle-half-2', demo: 'flask' }

/**
 * Where a value comes from. The shape tells them apart, not only the color:
 * real = solid pill, estimated = dashed pill, demo = accent outline with a flask.
 */
export function ProvenanceBadge({ origin, fetchedAt }: { origin: Origin; fetchedAt?: string }) {
  const title = fetchedAt ? `${ORIGIN_LABEL[origin]} · obtenido ${relativeTime(fetchedAt)}` : ORIGIN_LABEL[origin]
  return (
    <span className={`badge badge-${origin}`} title={title}>
      <Icon name={ORIGIN_ICON[origin]} size={14} />
      {ORIGIN_LABEL[origin]}
    </span>
  )
}

export const Prov = ({ p }: { p: Provenance }) => <ProvenanceBadge origin={p.origin} fetchedAt={p.fetchedAt} />

const TONE_ICON: Record<Tone, string> = { ok: 'circle-check', warn: 'alert-triangle', danger: 'alert-triangle', neutral: 'circle-dashed' }

/** Status chip: icon + word + color (never color alone). */
export function Chip({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span className={`chip chip-${tone}`}>
      <Icon name={tone === 'neutral' ? 'clock' : TONE_ICON[tone]} size={14} />
      {children}
    </span>
  )
}

export function HealthChip({ health }: { health: Health }) {
  const { label, tone } = healthInfo(health)
  return <Chip tone={tone}>{label}</Chip>
}
