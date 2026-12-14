import { api } from '../api/client'
import { useData } from '../lib/useData'
import { monthRange, usd, worstOrigin } from '../lib/format'
import { Async, Empty } from '../ui/State'
import { PageHead } from '../ui/PageHead'
import { Prov, ProvenanceBadge } from '../ui/Badges'
import { providerName } from '../ui/Icon'

export function Costos() {
  const state = useData(async () => {
    const { from, to } = monthRange()
    const [costs, services] = await Promise.all([api.costs(from, to), api.services()])
    return { costs, services, from, to }
  })
  return (
    <>
      <PageHead title="Costos" subtitle="Cuánto llevas gastado este mes en cada servicio" />
      <Async state={state}>
        {({ costs, services, from, to }) => {
          const total = costs.reduce((s, c) => s + c.amountUsd, 0)
          const rows = [...costs].sort((a, b) => b.amountUsd - a.amountUsd)
          const name = (c: (typeof costs)[number]) => services.find((s) => s.connectionId === c.connectionId && s.key === c.service)?.name ?? c.service
          return (
            <>
              <div className="card kpi kpi-wide">
                <div className="kpi-head"><span className="muted small">Total del periodo {from} al {to}</span>{costs.length > 0 && <ProvenanceBadge origin={worstOrigin(costs.map((c) => c.provenance.origin))} />}</div>
                <p className="kpi-value">{rows.length === 0 ? 'Sin dato' : usd(total)}</p>
              </div>
              {rows.length === 0 ? <Empty>Todavía no hay datos de costos de este periodo.</Empty> : (
                <table className="card table">
                  <thead><tr><th scope="col">Servicio</th><th scope="col">Proveedor</th><th scope="col" className="num">Monto</th><th scope="col">Parte del total</th><th scope="col">Origen</th></tr></thead>
                  <tbody>
                    {rows.map((c) => (
                      <tr key={`${c.connectionId}:${c.service}`}>
                        <th scope="row">{name(c)}</th>
                        <td>{providerName(c.provider)}</td>
                        <td className="num">{usd(c.amountUsd)}</td>
                        <td><span className="share" role="img" aria-label={`${total > 0 ? Math.round((c.amountUsd / total) * 100) : 0} % del total`}><span style={{ width: `${total > 0 ? (c.amountUsd / total) * 100 : 0}%` }} /></span></td>
                        <td><Prov p={c.provenance} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <p className="muted small">Según el proveedor, los costos pueden tardar hasta un día en actualizarse. Cada valor muestra su origen y cuándo se obtuvo.</p>
            </>
          )
        }}
      </Async>
    </>
  )
}
