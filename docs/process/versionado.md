# Versiones, ramas y entregas

## Versiones publicadas
- Una versión publicada es una etiqueta de git `vX.Y.Z` sobre `main`. Se crea en el momento en que el hito se fusiona
  en `main`.
- `v0.0.0` es la base: estos fundamentos. **`v0.1.0` es la entrega del hackathon.**
- Cómo se elige el número: el dígito del medio sube cuando hay capacidades nuevas (`0.2.0`); el último, solo para
  arreglos de lo que ya está publicado (`0.1.1`). El equipo lo decide al fusionar el hito.
- Cualquier otra compilación se nombra con `git describe --tags` desde la última versión, por ejemplo
  `v0.0.0-21-g1a2b3c4` (21 commits después de `v0.0.0`, en el commit `1a2b3c4`). Se calcula al compilar y se muestra
  en el pie del tablero. Nadie escribe un número de versión a mano en el código ni en documentos.

## Ramas

| Rama | Para qué | Nombre | Nace de | Se fusiona en |
|---|---|---|---|---|
| `main` | Solo versiones publicadas | `main` | — | — |
| Hito | Integra todo el trabajo hacia la próxima versión | `<origen>/toward-<destino>`: `v0.0.0/toward-v0.1.0` | la etiqueta de origen | `main`, con un PR aprobado por el equipo |
| Tarea | Un issue | `<origen>/<issue>-<verbo>-<parte>`: `v0.0.0/12-add-aws-discovery` | la rama del hito | la rama del hito |
| Arreglo de lo publicado | Algo roto en una versión ya entregada | `<etiqueta>-<issue>-fix-<parte>`: `v0.1.0-40-fix-alerts` | la etiqueta publicada | `main`; después, `main` se fusiona en el hito |

- `<origen>` es la última versión publicada; `<issue>`, el número del issue.
- `<verbo>`, uno de: `add` (nuevo), `redo` (rehecho de cero porque estaba mal de raíz), `rework` (misma idea con
  otro enfoque), `polish` (mejorar lo que funciona), `fix` (arreglar algo roto), `cut` (quitar), `research`
  (investigación), `docs` (documentación).
- `<parte>`: una o dos palabras con el nombre de la pieza: `web`, `aws-discovery`, `alerts`, `copilot`, `catalog`...
- Si una rama crece y pasa a ser otra cosa, se renombra a lo que es; si cambia de objetivo, se cierra y se abre otra.

## Notas de cambio y CHANGELOG
- Cada rama agrega `changes/<nombre-corto>.md`, donde `<nombre-corto>` es el nombre de la rama sin el prefijo de
  versión (`changes/12-add-aws-discovery.md`): qué gana el usuario, en una o dos frases. Como cada rama escribe su
  propio archivo, nunca hay conflictos.
- Al publicar una versión, las notas se juntan en una sección de `CHANGELOG.md` con su número, y los archivos de
  `changes/` se borran en ese mismo PR.
- Nada sensible en las notas: ni vulnerabilidades, ni datos de cuentas, ni lo que está "por ahora".

## Commits
En inglés, pequeños, que compilen, con prefijo de tipo y área: `feat(web): add service grid`. Sin números de
versión: la versión la da la etiqueta.
