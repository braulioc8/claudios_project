# apps/web: el tablero

React + TypeScript con Vite, publicado en AWS Amplify Hosting. Dueño: rol **Tablero** (ver `docs/PLAN.md` §3).

- Consume solo las rutas y formas de `contract/openapi.yaml`. Mientras la API no exista, usa `contract/fixtures/`.
- La URL de la API se lee de una variable de entorno (`VITE_API_URL`), nunca escrita en el código.
- Cada valor muestra su `provenance`: un sello visible cuando es `demo` o `estimated`, y la antigüedad del dato.
- El pie muestra la versión de la compilación (`git describe --tags`, ver `docs/process/versionado.md`).

## Cómo correrlo

```bash
cd apps/web
npm install
npm run dev        # http://localhost:5173, con los datos de ejemplo del contrato
npm test           # pruebas (Vitest)
npm run typecheck  # tipos
npm run build      # tsc + Vite → dist/
```

- **Sin API (modo demostración):** deja `VITE_API_URL` vacía (ver `.env.example`). El tablero lee `contract/fixtures/` y
  lo dice en el pie y en el menú.
- **Con la API real:** `VITE_API_URL=https://<api>.execute-api.us-east-2.amazonaws.com npm run dev`. No cambia nada más.
- **Si cambia el contrato:** `npm run gen:types` regenera `src/api/schema.d.ts` desde `contract/openapi.yaml`. Los tipos
  nunca se escriben a mano.

## Cómo está organizado

| Carpeta | Qué hay |
|---|---|
| `src/api/` | `client.ts` (cliente tipado, con modo demostración), `fixtures.ts`, `types.ts` y `schema.d.ts` (generado) |
| `src/views/` | Una vista por pantalla: Panel, Servicio, Costos, Alertas, Conectar y Copiloto |
| `src/ui/` | Piezas comunes: sello de `provenance`, estado de salud, gráfica, layout |
| `src/lib/` | Formatos y reglas pequeñas con pruebas (`format.ts`) |
| `src/config.ts` | Qué proveedores ofrece el botón «Conectar» (hoy Supabase y Firebase) |
| `src/styles/tokens.css` | Colores, espacios y esquinas del diseño de Figma |

Diseño: Figma «claudios — mockups del panel». Tipografía DM Sans y DM Mono (OFL, vía `@fontsource`); iconos de Tabler (MIT).
