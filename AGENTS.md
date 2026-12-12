# AGENTS.md: instrucciones para cualquier agente de IA en este repositorio

Vale para cualquier agente (Claude Code, Codex, Gemini CLI, Copilot, Cursor u otro) y también para las personas. Es
la entrada: con este archivo sabes qué es el proyecto, qué leer según tu tarea y cómo trabajar sin chocar con el
resto. Los archivos `CLAUDE.md`, `GEMINI.md` y `.github/copilot-instructions.md` solo apuntan aquí.

## El proyecto en una frase
Claudios es un tablero único donde conectas tus cuentas de AWS, Supabase y Firebase y ves cada servicio que usas con
su salud, sus métricas, sus registros y su costo, con alertas antes de que algo se caiga o te cobre de más.
Competimos en el Hackathon «AWS desde Cero»: **cierre el 14 de diciembre de 2026 a las 23:59 (UTC-6)**.

## Qué leer, según tu tarea
| Cuándo | Qué leer |
|---|---|
| Siempre, antes de tu primera rama | [`CONTRIBUTING.md`](CONTRIBUTING.md): issues, etiquetas, ramas, PR, merge y limpieza |
| Para entender qué construimos | [`docs/PLAN.md`](docs/PLAN.md): arquitectura, dueños de carpetas, roles, alcance, demo |
| Si tocas datos entre backend y tablero | [`contract/`](contract/) |
| Si creas ramas o preparas una entrega | [`docs/process/versionado.md`](docs/process/versionado.md) |
| Si dudas de una decisión de diseño | [`docs/decisions/`](docs/decisions/): lo decidido no se reabre sin un dato nuevo |
| Si necesitas datos de un proveedor o del concurso | [`docs/knowledge/`](docs/knowledge/), incluido el reglamento resumido en `competencia.md` |
| Si tu issue es una investigación | [`docs/research/README.md`](docs/research/README.md) |
| Si trabajas en una carpeta | su `README.md` (`apps/web/`, `backend/`, `infra/`) |

No cargues lo que tu tarea no necesita: tu contexto vale más para el trabajo.

## Cómo es una sesión de trabajo
1. **Al empezar.** `git fetch origin`. Lee tu issue completo, con sus comentarios: el último `AVANCE` dice dónde
   quedó. Si no tienes issue, búscalo o ábrelo (`CONTRIBUTING.md` §1.1). Si otra persona o agente lo tiene asignado
   y ha comentado hace poco, elige otro.
2. **Al tomarlo.** Asígnatelo (o pide a tu persona que lo haga) y comenta `TOMO` con tu rama y los archivos que vas
   a tocar. Si retomas trabajo de otro, comenta `RETOMO` y sigue en su rama. Trabaja en tu propio worktree.
3. **Durante.** Commits pequeños que funcionen; sube la rama a menudo. Mantente dentro del alcance del issue; lo que
   encuentres fuera, ábrelo como issue nuevo.
4. **Al terminar.** Prueba lo que hiciste corriéndolo de verdad, abre el PR hacia la rama del hito con `Closes #N` y
   tu nota en `changes/`, y comenta `HECHO` con el enlace.
5. **Si te detienes sin terminar.** Comenta `AVANCE` en el issue: qué está hecho, qué falta, el siguiente paso
   concreto y cualquier dato que costó encontrar. Sube la rama. Así otro agente de cualquier proveedor la retoma
   sin repetir nada.
6. **Después del merge.** Los issues se cierran y la rama remota se borra solos. Borra tu worktree y tu rama local
   (`CONTRIBUTING.md` §1.6).

## Reglas que no dependen del caso
- **El contrato manda.** El backend devuelve exactamente las formas de `contract/openapi.yaml` y el tablero solo
  depende de ellas. Cambiarlo es un PR propio y pequeño.
- **Los números no mienten.** Todo valor lleva su `provenance` (`real`, `estimated` o `demo`) y su antigüedad, y el
  tablero lo muestra. Un dato de demostración nunca se presenta como real, ni en la demo ni en el video.
- **El repositorio es público.** Ninguna llave, token, contraseña ni ID de cuenta real en código, commits, issues, PR
  o capturas. Secretos en `.env` local (forma en `.env.example`) o en AWS Secrets Manager. A AWS se accede con
  perfiles y roles. `private/` nunca se sube.
- **Solo lectura en cuentas ajenas.** Las conexiones a cuentas de usuarios nunca escriben ni borran nada en ellas.
- **"Hecho" es corrido y visto funcionar.** No digas que algo funciona si no lo ejecutaste; si no pudiste probar
  algo, dilo en el PR.
- **Nada destructivo en git.** Sin force-push, sin rebase de ramas subidas, sin `git add -A` a ciegas: agrega las
  rutas que cambiaste. Nunca hagas commit directo a `main` ni a la rama del hito.
- **Idiomas.** Documentos, issues y PR en español. Código, nombres y commits en inglés.

## Criterio
El proceso sirve al trabajo: si una regla, plantilla o check estorba, propón cambiarlo (`CONTRIBUTING.md` §7) en
lugar de rodearlo. Somos un equipo pequeño con un plazo fijo: prefiere lo simple que funciona de punta a punta a lo grande a medias.
Una herramienta pequeña que resuelve bien un problema vale más que una grande que intenta hacerlo todo. Si ves una
idea mejor que el plan, ábrela como issue `tipo: idea` con tus razones; si ves un riesgo para la entrega, dilo en el
issue de inmediato. Compara con `docs/knowledge/competencia.md` cualquier decisión que afecte lo que se entrega.
