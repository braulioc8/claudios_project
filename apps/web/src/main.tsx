import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter, Route, Routes } from 'react-router-dom'
import '@fontsource-variable/dm-sans'
import '@fontsource/dm-mono/400.css'
import '@fontsource/dm-mono/500.css'
import './styles/tokens.css'
import './styles/app.css'
import { Layout } from './ui/Layout'
import { Panel } from './views/Panel'
import { Servicio } from './views/Servicio'
import { Costos } from './views/Costos'
import { Alertas } from './views/Alertas'
import { Conectar } from './views/Conectar'
import { Copiloto } from './views/Copiloto'

// HashRouter: the app is static hosting (Amplify) and needs no server-side rewrite rules.
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Panel />} />
          <Route path="servicios/:serviceId" element={<Servicio />} />
          <Route path="costos" element={<Costos />} />
          <Route path="alertas" element={<Alertas />} />
          <Route path="conectar" element={<Conectar />} />
          <Route path="copiloto" element={<Copiloto />} />
          <Route path="*" element={<p className="empty">Esta página no existe.</p>} />
        </Route>
      </Routes>
    </HashRouter>
  </StrictMode>,
)
