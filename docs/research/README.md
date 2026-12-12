# Investigaciones

Cada issue `tipo: investigacion` termina en un archivo aquí: `docs/research/<tema>.md`, en minúsculas y con guiones
(`aws-catalogo-metricas.md`, `supabase-oauth.md`). Se entrega por PR, como cualquier tarea.

## Plantilla

```markdown
# <La pregunta, tal como está en el issue>

Issue: #N · Autor: <persona o agente, y modelo si es un agente> · Fecha: AAAA-MM-DD

## Respuesta corta
Dos o tres frases que alguien sin contexto entienda.

## Evidencia
Lo que encontraste, con la fuente de cada dato (enlace a la documentación oficial o lo que corriste y su resultado).
Distingue lo que probaste tú (**verificado**) de lo que leíste (**documentado**).

## Recomendación
Qué hacer y por qué; las alternativas que descartaste y su razón.

## Qué cambia en el producto
- Datos estables que pasan a `docs/knowledge/` (en este mismo PR).
- Issues nuevos que abriste (#N...).
- Cambios que propones al contrato o a una decisión.
```

## Criterio
- Prefiere la documentación oficial y lo que puedes probar en una cuenta real antes que artículos de terceros.
- Si no encontraste algo, dilo; no lo rellenes con suposiciones.
- Una investigación responde su pregunta. Lo que descubras fuera de ella va a issues nuevos.
