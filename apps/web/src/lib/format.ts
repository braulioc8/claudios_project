import type { AlertEvent, Health, Origin } from '../api/types'

const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })
export const usd = (n: number): string => money.format(n)

const metric = new Intl.NumberFormat('es-MX', { maximumFractionDigits: 2 })
/** A metric value as people read it: at most two decimals and thousands separators (1532.89377 → "1,532.89"). */
export const num = (n: number): string => metric.format(n)

/** "hace 2 min", "hace 3 h", "hace 2 d". Anything under 45 s reads as "justo ahora". */
export function relativeTime(iso: string, now: Date = new Date()): string {
  const seconds = Math.round((now.getTime() - new Date(iso).getTime()) / 1000)
  if (!Number.isFinite(seconds)) return 'fecha desconocida'
  if (seconds < 45) return 'justo ahora'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  if (hours < 48) return `hace ${hours} h`
  return `hace ${Math.round(hours / 24)} d`
}

export const clock = (iso: string): string =>
  new Date(iso).toLocaleTimeString('es-EC', { hour: '2-digit', minute: '2-digit', hour12: false })

/** A group of values is only as trustworthy as its weakest one: demo > estimated > real. */
export function worstOrigin(origins: Origin[]): Origin {
  if (origins.includes('demo')) return 'demo'
  if (origins.includes('estimated')) return 'estimated'
  return 'real'
}

export const ORIGIN_LABEL: Record<Origin, string> = { real: 'Real', estimated: 'Estimado', demo: 'Demo' }

export type Tone = 'ok' | 'warn' | 'danger' | 'neutral'
export function healthInfo(h: Health): { label: string; tone: Tone } {
  switch (h) {
    case 'ok': return { label: 'Normal', tone: 'ok' }
    case 'warning': return { label: 'Aviso', tone: 'warn' }
    case 'alarm': return { label: 'Crítico', tone: 'danger' }
    default: return { label: 'Sin datos', tone: 'neutral' }
  }
}

/** Alert rules whose most recent event is still "firing". `events` is newest first (contract). */
export function firingRuleIds(events: AlertEvent[]): string[] {
  const latest = new Map<string, AlertEvent>()
  for (const e of events) {
    const seen = latest.get(e.ruleId)
    if (!seen || new Date(e.at) > new Date(seen.at)) latest.set(e.ruleId, e)
  }
  return [...latest.values()].filter((e) => e.state === 'firing').map((e) => e.ruleId)
}

/** First day of the current month and today, as YYYY-MM-DD (the /costs query). */
export function monthRange(now: Date = new Date()): { from: string; to: string } {
  const day = (d: Date) => d.toISOString().slice(0, 10)
  return { from: day(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1))), to: day(now) }
}
