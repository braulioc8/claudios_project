# AGENTS.md: cómo trabajamos en Claudios

Lo leen todas las personas del equipo y todos sus agentes (Claude, Codex, Gemini, Cursor…) antes de tocar el repo.
El plan completo (arquitectura, alcance, roles, demo) está en [`docs/PLAN.md`](docs/PLAN.md): abre solo la parte que
tu tarea necesita.

## La meta
Un tablero único donde conectas tus cuentas de AWS, Supabase y Firebase y ves, en un solo lugar, cada servicio que
usas con su salud, sus métricas, sus registros y su costo, con alertas que avisan antes de que algo se caiga o cobre
de más. Competimos en el Hackathon «AWS desde Cero» (Código Facilito). **Cierre: 14 de diciembre de 2026, 23:59
(UTC-6).** Entregamos el repositorio público con README, la demo en línea y un video de 5 minutos como máximo que
explica cómo usamos AWS.

## El contrato manda
- [`contract/openapi.yaml`](contract/openapi.yaml) es el único formato de datos entre el backend y el tablero. El
  backend devuelve exactamente esas formas y el tablero solo depende de ellas.
- [`contract/fixtures/`](contract/fixtures/) tiene datos de ejemplo válidos: el tablero se construye contra ellos
  desde el primer momento, sin esperar al backend.
- Para cambiar el contrato: un PR pequeño solo con ese cambio, avisado en el issue de cada afectado, y
  `python contract/validate.py` en verde.
- **Los números no mienten.** Todo valor lleva `provenance`: `real`, `estimated` (estimado) o `demo`, y cuándo se
  obtuvo. El tablero lo muestra. Un dato de ejemplo nunca se presenta como real.

## Cómo tomamos y entregamos trabajo
- **Las tareas son issues de GitHub.** Al tomar una: asígnatela y comenta `TOMO` con la rama y los archivos que vas
  a tocar. Comenta `AVANCE` cuando haya algo útil para otros y `HECHO` con el enlace al PR. El estado vive en los
  issues, no en archivos del repo.
- **Ramas.** `main` recibe solo entregas completas y aprobadas. El trabajo del hito se integra en
  `v0.0.0/toward-v0.1.0`. Cada tarea va en su rama, creada desde la del hito: `v0.0.0/<issue>-<verbo>-<parte>`, por
  ejemplo `v0.0.0/12-add-aws-discovery`. Verbos: `add` (nuevo), `redo` (rehecho de cero), `rework` (otro enfoque),
  `polish` (mejorar lo que funciona), `fix` (arreglar), `cut` (quitar).
- **Un worktree por persona o agente en paralelo** (`git worktree add ../claudios-<tarea> <rama>`): nunca cambies de
  rama en una carpeta que otra sesión está usando.
- **Archivos.** Cada rol es dueño de sus carpetas (tabla en `docs/PLAN.md`). Si necesitas tocar un archivo de otro
  rol o uno compartido (el contrato, `infra/template.yaml`), avísalo en tu issue y haz el cambio pequeño.
- **Para traer lo nuevo del hito**, haz merge de `v0.0.0/toward-v0.1.0` en tu rama. Nunca rebase ni force-push de una
  rama ya subida.
- **PR de tu tarea hacia `v0.0.0/toward-v0.1.0`**, con el issue enlazado (`Closes #N`) y una nota de cambio en
  `changes/<nombre-corto-de-tu-rama>.md`: qué gana el usuario, en una o dos frases. Antes de abrirlo, corre las
  pruebas y la compilación de lo que tocaste.
- **Commits** pequeños y que funcionen, en inglés (`feat(web): ...`, `fix(alerts): ...`). Sin números de versión.

## Seguridad (el repo es público)
- Ninguna llave, token, contraseña ni ID de cuenta real entra en el código, en commits, en issues ni en capturas.
  Los secretos viven en tu `.env` local (ignorado; la forma está en `.env.example`) o en AWS (Secrets Manager).
- A AWS se accede con perfiles y roles, nunca con llaves de acceso escritas en archivos.
- Las conexiones a cuentas de usuarios son **de solo lectura**. Los registros que mostramos ocultan tokens,
  contraseñas, llaves y correos.
- `private/` es material local del equipo y nunca se sube.

## Criterio
Somos un equipo pequeño contra un plazo corto: prefiere lo simple que funciona de punta a punta antes que lo grande a
medias. "Hecho" significa que lo corriste y lo viste funcionar. Si encuentras una idea mejor que el plan, proponla en
el issue con tus razones.
