# La competencia: Hackathon «AWS desde Cero» (Código Facilito)

Fuente: el reglamento oficial de participación (última actualización: 25 de noviembre de 2026) y el texto del reto
que recibió el equipo. Este archivo los resume para que cualquier persona o agente compare el producto con lo que se
pide. Ante una duda de interpretación, manda el reglamento original y el Discord oficial del evento.

## El reto que elegimos (texto recibido, sin cambios)

> **RETO 5: Productividad laboral**
> Todos repetimos tareas que podrían automatizarse, como organizar archivos, revisar documentos, coordinar a un
> equipo o configurar un proyecto desde cero. Muchas de esas tareas existen simplemente porque nadie ha construido la
> herramienta adecuada. Entonces ¿Qué herramienta te gustaría que existiera para hacer tu trabajo o tus estudios más
> fáciles?
>
> El reto: Construir una herramienta que resuelva un problema real para estudiantes, desarrolladores, equipos o tu
> comunidad. Puede ser una aplicación web, una extensión o un agente de IA conectado a tu cuenta con el nuevo toolkit
> de integración.
>
> 💡Tip: Piensa en algo que tú o alguien cercano usaría todos los días. Una herramienta pequeña que resuelve bien un
> problema vale más que una grande que intenta hacerlo todo

El "nuevo toolkit de integración" no está definido en el reglamento. Casi seguro es el Agent Toolkit for AWS con su
AWS MCP Server (ver `proveedores.md` y `docs/research/criterios-jurado-y-toolkit.md`): una clase del bootcamp del
evento, publicada en un repositorio de terceros, lo presenta con ese mismo nombre. Ninguna fuente oficial de Código
Facilito lo confirma. Es **una de tres opciones** del reto (aplicación web, extensión o agente con el toolkit), no un
requisito: una aplicación web cumple.

## Retos y premios (página oficial, leída el 12-12-2026)
Fuente: https://codigofacilito.com/aws/hackathon
- Cinco retos: Copilotos inteligentes, Inteligencia de datos, Impacto social, Videojuegos y Productividad laboral. La
  página resume el nuestro como una herramienta que resuelve un problema real del trabajo en tech, e invita a
  construir "con la ayuda de Kiro".
- Un solo conjunto de premios, no uno por reto: 1.er, 2.º y 3.er lugar y un **"Favorito de la audiencia"**, "elegido por
  la comunidad". Parece que todos los retos compiten juntos (la página no lo dice expresamente). Cómo se vota no está
  publicado.

## Fechas (hora UTC-6)
| Momento | Fecha |
|---|---|
| Inicio | 11 de diciembre de 2026, 17:00 |
| **Cierre de entregas** | **14 de diciembre de 2026, 23:59**. Lo entregado después no es elegible |
| Ganadores | 17 de diciembre de 2026, en vivo en el canal de YouTube de Código Facilito |

## Qué hace elegible una propuesta (§6)
1. Desarrollada durante el periodo oficial (11 al 14 de diciembre de 2026).
2. Usa servicios de AWS.
3. Cumple los requisitos de entrega y documentación oficiales (pueden cambiar; se avisan por escrito).
4. Entregada por el canal oficial de Código Facilito antes del cierre.
5. Trabajo original del equipo: nada publicado antes ni presentado en otro concurso.
6. Sin infringir derechos de autor, propiedad intelectual ni derechos de terceros.
7. Sin contenido ofensivo, ilegal o discriminatorio.

Se puede usar cualquier lenguaje de programación.

## Entregables (§6)
- **Repositorio público en GitHub con el código y un README.**
- **Enlace a la demo en línea.**
- **Un video de presentación por equipo**, que muestre los objetivos de la solución, sus componentes principales y
  una demo funcional:
  - **5 minutos como máximo. Si se excede, el proyecto queda descalificado** para la elección del ganador.
  - Debe **explicar cómo se usaron los servicios de AWS**.
  - Puede mostrar fragmentos de código sin información sensible.

## Evaluación (§8)
El reglamento dice que los criterios y sus porcentajes se darían a conocer antes del comienzo del hackathon, pero no
los incluye, y **no aparecen en la página oficial del evento ni en otra fuente pública que pudimos leer** (12-12-2026).
Lo más probable es que estén en el Discord oficial o en el video de arranque del evento; sin verificar. La decisión del
jurado (designado por AWS y Código Facilito) es final.
- **No usar** el "35 % AWS" que circuló en el chat del equipo: viene de una respuesta de IA pegada, sin fuente.
- Pista de otra edición (el primer hackathon de Código Facilito con Kiro y AWS, agosto de 2026): evaluó primero un jurado
  de Código Facilito y luego jueces finalistas de AWS, con cuatro criterios (impacto tecnológico, innovación, software
  funcional y entregables) y un bono por usar servicios de AWS o Kiro, sin porcentajes. Dos de los tres ganadores se
  construyeron sobre Amazon Bedrock con Claude. Fuente: https://codigofacilito.com/articulos/hackathon-kiro-aws-2026.
  No es un dato de esta edición.
- Cuando alguien consiga los criterios reales, se escriben aquí con su fuente y fecha.
- Detalle y fuentes: `docs/research/criterios-jurado-y-toolkit.md`.

## Otros puntos que nos afectan
- Equipos de 1 a 4 personas (§2). Los premios son individuales e iguales para cada integrante (§10).
- La propiedad intelectual es 100 % del equipo; Código Facilito puede usar la propuesta con fines promocionales (§7).
- El uso de bots o programas automatizados *para vulnerar la integridad del concurso* es motivo de sanción (§12).
  Construir el proyecto con agentes de IA no es eso.
- Código de conducta: https://github.com/codigofacilito/codigo-conducta (§11).

## Cómo nos medimos contra esto
Antes de cerrar el hito `v0.1.0`, alguien recorre esta lista: README completo, demo en línea funcionando, video de 5
minutos o menos que explica cada servicio de AWS usado, la tabla "Cómo usamos AWS" del README con solo los servicios
que la demo desplegada usa de verdad, y nada sensible en el repositorio ni en el video.
