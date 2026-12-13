import { NavLink, Outlet } from 'react-router-dom'
import { api } from '../api/client'
import { Icon } from './Icon'

const NAV = [
  { to: '/', label: 'Panel', icon: 'layout-dashboard', end: true },
  { to: '/costos', label: 'Costos', icon: 'currency-dollar', end: false },
  { to: '/alertas', label: 'Límites y alertas', icon: 'bell-ringing', end: false },
  { to: '/conectar', label: 'Conectar cuentas', icon: 'plug-connected', end: false },
  { to: '/copiloto', label: 'Copiloto de IA', icon: 'sparkles', end: false },
]

export function Layout() {
  return (
    <div className="shell">
      <a className="skip" href="#contenido">Saltar al contenido</a>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark"><Icon name="activity" size={20} /></span>
          <span className="brand-name">Claudios</span>
        </div>
        <nav aria-label="Principal">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className="nav-item">
              <Icon name={n.icon} size={20} />
              {n.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <p>{api.mode === 'demo' ? 'Datos de demostración' : 'Datos de tus cuentas'}</p>
        </div>
      </aside>
      <div className="main">
        <main id="contenido" tabIndex={-1}><Outlet /></main>
        <footer className="footer">
          <span>Versión {__APP_VERSION__}</span>
          <span>{api.mode === 'demo' ? 'Sin API configurada: se usan los datos de ejemplo del contrato' : 'Conectado a la API'}</span>
        </footer>
      </div>
    </div>
  )
}
