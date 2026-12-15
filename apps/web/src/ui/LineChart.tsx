import type { Series } from '../api/types'
import { clock, num } from '../lib/format'

const W = 640, H = 180, PAD = { l: 44, r: 12, t: 10, b: 24 }

const niceMax = (v: number): number => {
  if (v <= 0) return 1
  const p = 10 ** Math.floor(Math.log10(v))
  return Math.ceil(v / p) * p
}

/** Small SVG line chart with the data also available as a table (for screen readers and for copying). */
export function LineChart({ series }: { series: Series }) {
  const pts = series.points
  if (pts.length === 0) return <p className="muted">Sin datos en este periodo.</p>
  const max = niceMax(Math.max(...pts.map((p) => p.v)))
  const t0 = new Date(pts[0].t).getTime()
  const t1 = new Date(pts[pts.length - 1].t).getTime()
  const x = (t: string) => PAD.l + ((new Date(t).getTime() - t0) / Math.max(1, t1 - t0)) * (W - PAD.l - PAD.r)
  const y = (v: number) => PAD.t + (1 - v / max) * (H - PAD.t - PAD.b)
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)} ${y(p.v).toFixed(1)}`).join(' ')
  const area = `${line} L${x(pts[pts.length - 1].t).toFixed(1)} ${y(0)} L${x(pts[0].t).toFixed(1)} ${y(0)} Z`
  const ticks = [0, max / 2, max]
  const last = pts[pts.length - 1]
  const mid = pts[Math.floor(pts.length / 2)]
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${series.label}: último valor ${num(last.v)} ${series.unit}`}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(v)} y2={y(v)} className="grid" />
            <text x={PAD.l - 8} y={y(v) + 4} textAnchor="end" className="axis">{Number.isInteger(v) ? v : v.toFixed(1)}</text>
          </g>
        ))}
        <path d={area} className="area" />
        <path d={line} className="line" />
        {[pts[0], mid, last].map((p) => (
          <text key={p.t} x={x(p.t)} y={H - 6} textAnchor={p === pts[0] ? 'start' : p === last ? 'end' : 'middle'} className="axis">{clock(p.t)}</text>
        ))}
      </svg>
      <details>
        <summary>Ver los datos en tabla</summary>
        <table>
          <thead><tr><th scope="col">Hora</th><th scope="col">{series.label} ({series.unit})</th></tr></thead>
          <tbody>{pts.map((p) => <tr key={p.t}><td>{clock(p.t)}</td><td className="num">{num(p.v)}</td></tr>)}</tbody>
        </table>
      </details>
    </figure>
  )
}
