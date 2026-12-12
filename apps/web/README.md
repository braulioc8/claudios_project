# apps/web: el tablero

React + TypeScript con Vite, publicado en AWS Amplify Hosting. Dueño: rol **Tablero** (ver `docs/PLAN.md` §3).

- Consume solo las rutas y formas de `contract/openapi.yaml`. Mientras la API no exista, usa `contract/fixtures/`.
- La URL de la API se lee de una variable de entorno (`VITE_API_URL`), nunca escrita en el código.
- Cada valor muestra su `provenance`: un sello visible cuando es `demo` o `estimated`, y la antigüedad del dato.
- El pie muestra la versión de la compilación (`git describe --tags`, ver `docs/process/versionado.md`).

El esqueleto del proyecto lo crea el primer issue del tablero; este README se completa entonces con cómo instalar,
correr y compilar.
