# ¿Con qué criterios y porcentajes evalúa el jurado, y qué es el «nuevo toolkit de integración» del Reto 5?

Issue: #4 · Autor: Daniel (`danielife05`), con Claude Sonnet 5.5 (agente de IA) y un subagente de búsqueda · Fecha: 2026-12-12

## Respuesta corta
- **Criterios y porcentajes: no son públicos en ninguna fuente que pudimos leer.** El reglamento (§8) dice que se darían a conocer antes del inicio, pero no los incluye, y la página oficial del evento tampoco. Lo más probable es que estén en el Discord oficial o en el video de arranque; no lo pudimos verificar. El «35 % AWS» que circuló en el chat del equipo viene de una respuesta de IA pegada, sin fuente: no sirve para decidir nada. La edición anterior del hackathon sí publicó sus criterios (impacto tecnológico, innovación, software funcional y entregables, más un bono por usar AWS o Kiro), sin porcentajes: sirven de pista, no son un dato de esta edición.
- **El «nuevo toolkit de integración» es casi seguro el Agent Toolkit for AWS**, con el AWS MCP Server como pieza central. AWS lo anunció el 6-5-2026, está en disponibilidad general y no tiene costo adicional. Una clase del bootcamp del evento se llama justo «el nuevo toolkit de integración» y trata de él. Ninguna fuente oficial de Código Facilito lo confirma. Además es **una de tres opciones del reto, no un requisito**: una aplicación web, que es lo que hacemos, cumple.

## Evidencia
Estados: **documentado** = lo leímos en la fuente indicada; **inferido** = deducción nuestra; **sin verificar** = lo reportó la búsqueda y no lo releímos. No probamos nada ejecutándolo: todo es lectura.

### Criterios del jurado
| Dato | Estado | Fuente |
|---|---|---|
| El reglamento (actualización del 25-11-2026), §8, dice que los criterios y porcentajes de cada categoría se darían a conocer antes del comienzo del hackathon. No los incluye. | documentado | Reglamento oficial de participación (PDF que recibió el equipo) |
| La página oficial no trae jurado, criterios ni porcentajes. Trae el calendario (registro hasta el 11-12, entrega el 14-12, ganadores el 17-12), cinco retos y los premios. | documentado | https://codigofacilito.com/aws/hackathon (leída el 12-12-2026) |
| Los cinco retos son Copilotos inteligentes, Inteligencia de datos, Impacto social, Videojuegos y Productividad laboral. La página resume el nuestro como «una herramienta que resuelva un problema real de tu trabajo en tech» y dice «construye tu proyecto con la ayuda de Kiro». | documentado | La misma página |
| Hay **un solo conjunto de premios**: 1.er, 2.º y 3.er lugar y un «Favorito de la audiencia», descrito como «premio especial elegido por la comunidad». No hay premios por reto, así que parece que todos los retos compiten juntos; la página no lo dice expresamente. Los premios son equipo electrónico, membresías de Código Facilito y mercancía; el detalle está en una imagen de la página y se leyó con dificultad, por eso no se copia aquí. | documentado (el reparto por reto, inferido) | La misma página |
| Cómo se vota el «Favorito de la audiencia» no está publicado. | no encontrado | La misma página |
| La edición anterior (el primer hackathon de Código Facilito con Kiro y AWS, terminado a fines de agosto de 2026) evaluó primero con un jurado de Código Facilito y luego con jueces finalistas de AWS, con cuatro criterios: impacto tecnológico, innovación, software funcional y entregables, más un bono por usar servicios de AWS o Kiro. No publicó porcentajes. **Es otra edición, con cuatro retos distintos: solo una pista.** | documentado | https://codigofacilito.com/articulos/hackathon-kiro-aws-2026 (publicado el 5-10-2026, leído el 12-12-2026) |
| De los tres ganadores de esa edición, dos son productos construidos sobre Amazon Bedrock con Claude (VisualQA Inspector, primer lugar, y CloudForge, segundo lugar). El tercero, Nehua, genera diagramas de la arquitectura de un repositorio. | documentado | El mismo artículo |
| El video de arranque del evento («De prototipo a producción y arranque del hackathon», YouTube, ID `HxDNgzYktC4`) puede traer los criterios. Su descripción no los trae y no revisamos el audio. | sin verificar | https://www.youtube.com/watch?v=HxDNgzYktC4 |
| El «35 % AWS» del chat del equipo (9-12) está dentro de una respuesta de IA pegada, sin fuente. | descartado | Chat del equipo |

Buscamos también en YouTube, X, Instagram, LinkedIn y páginas de AWS y de comunidades AWS, sin encontrar nada. El Discord oficial no es accesible para un agente.

### El «nuevo toolkit de integración»
| Dato | Estado | Fuente |
|---|---|---|
| El Reto 5 dice «una aplicación web, una extensión o un agente de IA conectado a tu cuenta con el nuevo toolkit de integración». El toolkit es una de las tres formas posibles, no una exigencia. | documentado | Texto del reto (`docs/knowledge/competencia.md`) |
| Agent Toolkit for AWS, anunciado el 6-5-2026: más de 40 «skills» (procedimientos para el agente), el AWS MCP Server administrado y tres plugins (AWS Core, AWS Data Analytics, AWS Agents). Sucede a los servidores MCP de AWS Labs. Sin costo adicional: solo se pagan los recursos que el agente use. | documentado | https://aws.amazon.com/about-aws/whats-new/2026/05/agent-toolkit/ |
| El AWS MCP Server permite a un agente interactuar con cualquier servicio de AWS con barreras de protección de IAM, observabilidad en CloudWatch y CloudTrail y ejecución de código en un entorno aislado. Está en disponibilidad general desde el 6-5-2026. | documentado | La misma página |
| Hay dos formas de conectarlo. **OAuth**: no instala nada y sirve a clientes web como Claude.ai; exige la política `AWSMCPSignInOAuthAccessPolicy` en el rol o usuario. **SigV4**: usa la AWS CLI y un proxy MCP, sirve a agentes de terminal (Claude Code, Kiro, Codex), permite varias cuentas y un modo de solo lectura que oculta las herramientas de escritura. | documentado | https://docs.aws.amazon.com/agent-toolkit/latest/userguide/getting-started-aws-mcp-server.html (leída el 12-12-2026) |
| **Regiones del AWS MCP Server según esa guía: us-east-1, us-west-2, ap-southeast-1, ap-southeast-2, ap-northeast-1, eu-central-1, eu-west-1 y eu-west-2. No incluye us-east-2**, donde desplegamos (decisión 0004). El anuncio de mayo solo nombraba us-east-1 y eu-central-1. | documentado | La misma guía |
| Si un servidor en otra región puede consultar recursos que están en us-east-2: no lo averiguamos. | por verificar | — |
| Una clase del bootcamp oficial se titula «Agentes de IA + AWS: el nuevo toolkit de integración» (30-11-2026) e instala el Agent Toolkit for AWS en el agente de cada alumno. Es la misma frase del reto. El repositorio es de un tercero, no de Código Facilito. | documentado el contenido; que sea el toolkit del reto, inferido | https://github.com/parraletz/cf-aws-bootcamp (`clase-03/README.md`) |
| El anuncio de AWS pone la disponibilidad general el 6-5-2026; el historial de la guía de usuario la fecha el 30-4-2026. Las dos son fuentes oficiales y no coinciden. | sin verificar | https://docs.aws.amazon.com/aws-mcp/latest/userguide/doc-history.html |
| OAuth 2.1 para el servidor MCP, desde el 8-7-2026; el token dura 1 hora y se renueva hasta 12. | sin verificar | Guía de usuario de AWS (ver arriba) |
| No encontramos otro candidato más probable que este toolkit. | — | — |

## Recomendación
1. **No repartir el esfuerzo según ningún porcentaje.** Los pesos del chat no valen y la edición anterior tampoco publicó porcentajes. Alguien con acceso al Discord oficial (o un organizador) debe pegar los criterios reales, y ahí se agregan a `docs/knowledge/competencia.md` con su fuente y fecha. Mientras tanto vale lo que el reglamento sí exige (usar AWS y explicarlo; repositorio con README, demo en línea y video de 5 minutos o menos) y, como guía, los cuatro criterios de la edición anterior: que el software funcione de punta a punta, que los entregables estén completos, que haya algo innovador y que el impacto sea claro.
2. **Sobre si el asistente de IA sube a prioridad 1:** no hay evidencia de que el jurado premie usar el toolkit, y el reto lo ofrece solo como una opción. Pero sí hay una señal, débil y de otra edición, a favor del asistente: dos de los tres ganadores anteriores giran en torno a un modelo de Bedrock, y la innovación es uno de los cuatro criterios, que es justo lo que nos distingue de un tablero de CloudWatch. Se recomienda que el asistente funcione de punta a punta en la demo (ya es el paso 6 del guion de `docs/PLAN.md`), porque «software funcional» también es un criterio, y que el equipo decida su prioridad con esta evidencia. Si usa el toolkit o Bedrock con herramientas propias (#7) lo decide quien tiene ese issue.
3. **Si #7 elige el AWS MCP Server, ojo con la región.** Nuestra infraestructura está en us-east-2 y el servidor no tiene endpoint ahí. Hay que probar si desde us-east-1 o us-west-2 puede consultar nuestros recursos antes de apostar por él.
4. **El «Favorito de la audiencia» sí está documentado** y premia lo que la comunidad ve. Por eso la demo en línea y el video tienen que entenderse solos y verse bien. Cómo se vota no está publicado: conviene preguntarlo junto con los criterios.
5. **Preguntar a los organizadores, en el Discord, tres cosas:** los criterios y porcentajes, cómo se elige el «Favorito de la audiencia» y si usar Kiro suma, como en la edición anterior.

Alternativas descartadas: tomar los criterios de la edición anterior como definitivos para esta, y dar por hecho que el toolkit es obligatorio.

## Qué cambia en el producto
- Pasan a `docs/knowledge/` en este mismo PR: los criterios (qué se sabe y qué no), los retos y premios de la página oficial, el toolkit con su carácter opcional (`competencia.md`) y las regiones del AWS MCP Server (`proveedores.md`).
- Este PR no cierra el issue #4 (`Refs #4`): la pregunta de los criterios reales de esta edición sigue abierta hasta que alguien los consiga en el Discord oficial. Cuando estén, se agregan a `competencia.md` y se cierra #4.
- Cambios al contrato o a una decisión: ninguno. Si #7 concluye que el servidor MCP sirve, habrá que revisar la decisión 0004 (región).
