# Cómo contribuir: el flujo de trabajo

Una sola forma de trabajar para personas y agentes de IA de cualquier proveedor. Permite que muchos avancen en
paralelo y que todo converja en un solo producto. Las versiones y los nombres de rama están en
[`docs/process/versionado.md`](docs/process/versionado.md).

## 0. Arranque (una sola vez, al fusionar los fundamentos en `main`)

**Hecho el 2026-12-12** (pasos 1 a 4: etiqueta `v0.0.0`, rama del hito, etiquetas e issues #3 a #16 en el hito de
GitHub "v0.1.0: entrega del hackathon"). Los pasos 5 y 6 están en el issue #3. Se conserva como referencia para el
próximo hito: lo hace el integrador (rol Plataforma), en este orden.

1. Etiquetar el commit de merge como la versión base y subir la etiqueta:
   `git fetch origin && git tag v0.0.0 origin/main && git push origin v0.0.0`.
2. Crear la rama del hito desde esa etiqueta: `git push origin "v0.0.0^{commit}:refs/heads/v0.0.0/toward-v0.1.0"`.
3. Crear las etiquetas: `python scripts/sync_labels.py` (con `--prune` solo si el equipo acepta borrar las que GitHub
   trae por defecto).
4. Abrir como issues las investigaciones y tareas de `docs/PLAN.md` §5, cada una con sus etiquetas.
5. Pedir a quien administra el repositorio (Braulio) estos ajustes de GitHub (Settings):
   - **General → Pull Requests:** permitir "Squash merging" y "Merge commits"; activar "Automatically delete head
     branches" (refuerza la limpieza automática).
   - **Rules → Rulesets** para `main` y `v*/toward-*`: exigir PR, exigir los checks `PR follows CONTRIBUTING.md` y
     `Fixtures match the contract`, y bloquear force-push y borrado.
6. Cerrar el PR #1 sin fusionar, con el acuerdo de Braulio (decisión 0005).

## 1. El ciclo de una tarea

```
issue (abierto) -> TOMO (asignado, rama, worktree) -> commits -> PR a la rama del hito -> revisión -> merge
     -> automático: se cierran los issues del PR y se borra la rama remota -> tú: borras worktree y rama local
```

### 1.1 Abrir un issue
- Todo trabajo empieza en un issue, también una investigación o una idea. Ábrelo con una de las plantillas (GitHub
  las ofrece al pulsar "New issue"): **Tarea**, **Bug**, **Investigación**, **Idea**.
- Antes de abrir uno, busca si ya existe (abiertos y cerrados). Si existe, comenta ahí.
- Un issue es una pieza que una persona termina sola y que se puede revisar sola. Si es más grande, divídelo y
  enlaza las partes (`Parte de #N`).
- Etiquetas: un `tipo:`, al menos un `area:`, y `prioridad:` cuando se conozca (ver §2). Las plantillas ponen el tipo.
- Hito de GitHub: todo lo que entra en la entrega va en **v0.1.0: entrega del hackathon** (su barra de avance muestra
  cuánto falta). Lo que queda para después, sin hito.
- Un agente que abre issues por línea de comandos o API no recibe las etiquetas de la plantilla: las pasa él
  (`gh issue create --title "..." --body "..." --label "tipo: tarea" --label "area: tablero" --milestone "v0.1.0: entrega del hackathon"`) y sigue la estructura
  de la plantilla en el cuerpo.

### 1.2 Tomar un issue
1. Asígnatelo y comenta `TOMO`, con la rama y los archivos o carpetas que vas a tocar.
2. Crea la rama desde la del hito, en tu propio worktree:
   ```bash
   git fetch origin
   git worktree add ../claudios-<issue> -b v0.0.0/<issue>-<verbo>-<parte> origin/v0.0.0/toward-v0.1.0
   ```
   Nunca cambies de rama en una carpeta que usa otra sesión: cada sesión en paralelo, su worktree.
3. Si el issue depende de otro que no está listo, ponle `estado: bloqueado` y di de cuál en un comentario.

### 1.3 Mientras trabajas
- Commits pequeños que funcionen, en inglés, con prefijo: `feat(web): ...`, `fix(alerts): ...`,
  `docs(research): ...`, `chore(infra): ...`.
- Sube tu rama a menudo (`git push -u origin <rama>`), para que nada viva solo en tu máquina.
- Para traer lo nuevo del hito, haz merge de `origin/v0.0.0/toward-v0.1.0` en tu rama. Nunca rebase ni force-push
  de una rama ya subida.
- Comenta `AVANCE` en el issue cuando haya algo que otros necesiten saber: una decisión, un hallazgo, un cambio de
  plan.
- **Si te detienes sin terminar** (fin de sesión, se acabó la cuota del agente), comenta `AVANCE` con qué está hecho,
  qué falta y el siguiente paso concreto, y sube la rama. Así cualquier persona o agente la retoma: comenta `RETOMO`,
  se asigna y sigue en esa misma rama.

### 1.4 Abrir el PR
- Destino: la rama del hito, `v0.0.0/toward-v0.1.0`. Solo la rama del hito abre PR hacia `main`.
- Título en español, claro: qué gana el usuario o el equipo.
- En la descripción, `Closes #N` por cada issue que el PR termina, y `Refs #N` para los que solo toca. Un cambio
  pequeño que no merece issue (una errata, un ajuste de documentación) puede ir sin él: escribe en la descripción
  `Sin issue:` y la razón. La plantilla del PR guía el resto.
- Incluye tu nota de cambio, `changes/<rama-sin-el-prefijo-de-version>.md`: qué gana el usuario, en una o dos frases.
- Antes de abrirlo, corre las pruebas y la compilación de lo que tocaste, y `python contract/validate.py` si tocaste
  `contract/`. Los checks del PR repiten parte de esto, y un PR en rojo no se fusiona.
- Comenta `HECHO` en el issue, con el enlace al PR.

### 1.5 Revisar y fusionar
- Revisa otra persona, o el integrador (rol Plataforma). Quien revisa prueba lo que el PR dice que hace.
- Los PR de tarea se fusionan con **Squash and merge**: un commit por tarea en la rama del hito.
- El PR del hito hacia `main` se fusiona con **Create a merge commit**, solo con la aprobación del equipo.

### 1.6 Después del merge
- **Automático** (`.github/workflows/after-merge.yml`): se cierran los issues de `Closes #N` (GitHub solo lo hace
  solo cuando el destino es `main`) y se borra la rama remota, solo si su nombre sigue `docs/process/versionado.md` (tarea o arreglo). `main`, las ramas
  `*/toward-*` y cualquier rama con otro nombre nunca se borran.
- **Tú**, en tu máquina:
  ```bash
  git worktree remove ../claudios-<issue>
  git fetch --prune
  git branch -D v0.0.0/<issue>-<verbo>-<parte>
  ```
  Con "Squash and merge", el commit que entra al hito es nuevo, así que `git branch -d` responde que la rama "no está
  fusionada". Usa `-D` solo después de ver el PR como **Merged** en GitHub.
- Si el trabajo dejó algo pendiente, ábrelo como issue nuevo antes de cerrar la sesión. Lo pendiente vive en
  issues, nunca en un comentario de código ni en tu memoria.

### 1.7 Trabajo rechazado o abandonado
Un PR que no se va a fusionar se cierra con un comentario que explique por qué. Su issue se cierra como
"not planned" con la misma razón, o vuelve a quedar libre si la tarea sigue en pie.

## 2. Etiquetas

La lista completa, con colores y descripciones, está en [`.github/labels.yml`](.github/labels.yml). Para crearlas o
actualizarlas en GitHub: `python scripts/sync_labels.py` (requiere `gh` con sesión iniciada).

| Grupo | Etiquetas | Regla |
|---|---|---|
| `tipo:` | `tarea`, `bug`, `investigacion`, `idea`, `docs` | exactamente una |
| `area:` | `tablero`, `conexiones`, `alertas`, `plataforma`, `ia`, `contrato`, `demo` | una o más |
| `proveedor:` | `aws`, `supabase`, `firebase` | cuando aplique |
| `prioridad:` | `1` (la demo lo necesita), `2` (la hace ganar), `3` (si sobra margen) | una, cuando se decida |
| `estado:` | `bloqueado`, `necesita-decision` | solo mientras sea cierto |

El estado "en curso" no es etiqueta: es un issue asignado con su `TOMO`. "En revisión" es su PR abierto.

## 3. Roles y trabajo variado

Los roles de [`docs/PLAN.md`](docs/PLAN.md) §4 dicen quién responde por cada parte del producto y a quién avisar si
tocas sus carpetas. Son una guía para coordinarnos, no permisos:
- Cualquiera toma cualquier issue libre (investigaciones, documentación, demo, un bug de otra área) y avisa en el
  issue a quien responde por los archivos que toque.
- **Cambiar de rol, compartirlo o sumar uno:** se dice en el chat del equipo o en un issue y se actualiza la tabla de
  `docs/PLAN.md` §4 en un PR pequeño (`Sin issue:` vale). No hace falta nada más.
- Si alguien deja una tarea, comenta `AVANCE` con el estado y se desasigna: queda libre para cualquiera.

## 4. Investigaciones

Un issue `tipo: investigacion` hace una pregunta concreta y termina en un archivo, `docs/research/<tema>.md`, con la
plantilla de [`docs/research/README.md`](docs/research/README.md): pregunta, respuesta corta, evidencia con fuentes,
recomendación y qué cambia en el producto. Lo que quede como dato estable pasa a
[`docs/knowledge/`](docs/knowledge/), y lo que pida trabajo se abre como issues nuevos.

## 5. Decisiones

Una decisión que afecta a más de un rol (una tecnología, una forma del contrato, un cambio de alcance) se discute en
un issue con `estado: necesita-decision` y, una vez tomada, se registra en `docs/decisions/` (formato en su
README). Lo decidido no se vuelve a discutir sin un dato nuevo.

## 6. Seguridad
El repositorio es público. Ninguna llave, token, contraseña ni ID de cuenta real entra en código, commits, issues,
PR ni capturas. Los secretos viven en tu `.env` local (ignorado; forma en `.env.example`) o en AWS Secrets Manager.
`private/` es local y nunca se sube.

## 7. Cambiar este ecosistema

Las reglas, plantillas, etiquetas y checks existen para que avancemos rápido sin chocar. Si alguno estorba, se cambia;
no se rodea en silencio.
- **Cualquier regla o plantilla** (este archivo, `AGENTS.md`, `docs/process/`, `.github/`): un PR con el cambio y su
  razón, etiquetado `area: plataforma`. Si afecta a todos, se avisa en el chat del equipo.
- **Una etiqueta nueva:** se agrega a `.github/labels.yml` y se corre `python scripts/sync_labels.py`.
- **Un área o rol nuevo:** una fila en la tabla de roles y la de carpetas de `docs/PLAN.md`, su etiqueta `area:` y, si
  tiene carpeta propia, un `README.md` en ella.
- **Un check que no sirve o falla sin razón:** se corrige su script en `scripts/` o se quita del workflow. Un check en
  rojo nunca se ignora: o se arregla el trabajo, o se arregla el check.
- **Una decisión que ya no sirve:** una nueva en `docs/decisions/` que la reemplace, con el dato que cambió.
