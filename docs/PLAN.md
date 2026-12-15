# Plan de Claudios (v0.1.0, entrega del hackathon)

Qué construimos, cómo y quién responde por cada parte. Las reglas de trabajo están en
[`../CONTRIBUTING.md`](../CONTRIBUTING.md); las decisiones y sus razones, en [`decisions/`](decisions/).

## 1. Qué construimos y por qué

**El problema.** La consola de AWS tiene cientos de servicios, cada uno con su página y sus métricas, y los costos
viven en otra parte. Para saber cómo está tu proyecto saltas entre diez pantallas; si además usas Supabase o
Firebase, entre tres proveedores. Te enteras de un error o de una factura alta cuando ya pasó.

**La herramienta.** Claudios reúne en un solo tablero la salud, las métricas y los registros que ofrece cada
proveedor conectado. El costo real por servicio está disponible para AWS; Supabase y Firebase no entregan costos por
servicio en estas integraciones. Las alertas se evalúan cada minuto y llegan por correo.

**Por qué se puede ver "todo AWS".** Casi todos los servicios de AWS publican sus métricas en CloudWatch, cada uno en
su espacio `AWS/<Servicio>`. Un solo conector **descubre qué servicios usa la cuenta** (`ListMetrics`) y trae
cualquiera de sus métricas (`GetMetricData`), sin código por servicio.

**Por qué no te pierdes como en AWS.** Mostrar todo tal cual recrearía la confusión. Un **catálogo curado** define,
para los servicios más usados (Lambda, API Gateway, DynamoDB, S3, EC2, RDS, SQS, Bedrock…), qué métricas importan,
con nombre claro y un umbral de alerta sugerido. El resto aparece con una vista genérica. Cualquier métrica se puede
fijar en el tablero.

**La pregunta del jurado: "¿por qué no un dashboard de CloudWatch?"** CloudWatch ya descubre los servicios que usas
con paneles automáticos gratuitos y CloudWatch Omni integra cuentas y otras nubes; Datadog y Grafana también cubren
Supabase e incluyen asistentes con IA (ver [`research/herramientas-existentes-y-diferencial.md`](research/herramientas-existentes-y-diferencial.md),
#9). Lo que nuestro tablero aporta, sin afirmar exclusividad ni exigir armar cada panel a mano, es **una sola
pantalla de solo lectura pensada para estudiantes y equipos pequeños**: reúne la salud de los tres proveedores (AWS,
Supabase y Firebase) en un mismo lugar y, en AWS, también el costo por servicio con nombres simples en español,
indica qué revisar ante fallos y marca en cada dato si es `real`, `estimated` o `demo`.

## 2. Arquitectura

```
Navegador (React)  --> API Gateway --> Lambda "api" --> conectores --> AWS (rol de solo lectura en la cuenta del usuario)
  en Amplify Hosting                       |                      \-> Supabase (OAuth)   \-> Google/Firebase (OAuth)
  con escritura protegida por x-claudios-key |-> DynamoDB (conexiones, reglas, tableros, alertas, caché)
                                           |-> Secrets Manager (tokens OAuth cifrados)
                                           \-> Bedrock (asistente que consulta nuestra propia API)
EventBridge (cada minuto) --> Lambda "alerts" --> evalúa reglas --> SNS (correo) + DynamoDB
Botón "simular incidente" --> Lambda "chaos" (errores y latencia reales en nuestra propia cuenta)
```

- **Consultamos en vivo con caché corta;** no copiamos series de tiempo a nuestra base. Menos piezas, menos fallos.
- **Conectar AWS en un clic.** Un enlace de CloudFormation "quick-create" crea en la cuenta del usuario un rol de solo
  lectura (métricas, alarmas, registros, costos) que confía en nuestra cuenta con un `ExternalId` único (un código
  que impide que otro use ese rol). Nuestra Lambda lo asume con STS. Nunca guardamos llaves. Es el método de Datadog
  y Grafana, y muestra buen uso de IAM al jurado.
- **Supabase y Firebase con OAuth.** Botón "Conectar" → el usuario autoriza → recibimos un token de solo lectura, que
  guardamos cifrado en Secrets Manager.
  - Supabase: una OAuth App de la organización y la Management API para proyectos, métricas Prometheus y registros
    SQL; consultar `docs/knowledge/proveedores.md` para rutas, scopes y límites. El scoped access se anunció como
    public alpha, pero hay que comprobar si está habilitado para la OAuth App concreta. El endpoint directo de
    métricas requiere una llave secreta y queda fuera del conector.
  - Firebase/Google: un OAuth Client en modo Testing, con permisos `firebase.readonly`, `monitoring.read` y
    `logging.read`; proyectos por Firebase Management API, métricas por Cloud Monitoring (`timeSeries.list`) y
    registros por Cloud Logging. Los costos de Firebase llegan por la exportación de facturación a BigQuery, sin
    garantía de demora: se muestran como `estimated` o se omiten.
  - Los endpoints, scopes y límites verificados se mantienen en `docs/knowledge/proveedores.md` y en las
    investigaciones de `docs/research/`.
- **Costos de AWS:** Cost Explorer agrupado por servicio. Cada consulta cuesta USD 0.01, así que se guarda en caché
  (DynamoDB con TTL). `GetMetricData` cuesta USD 0.01 por cada 1 000 métricas pedidas.
- **Regiones:** las métricas son por región; cada conexión guarda sus regiones y el descubrimiento las recorre.
- **Alertas:** el evaluador periódico cada minuto, el simulador de incidentes y el envío de correo por SNS (`firing`
  y `resolved`) ya están desplegados y probados en vivo en la pila demo (`#13`, `#66`), y el tablero ya tiene
  el botón del simulador (`#58`). Falta probar una regla de gasto con datos reales (`#31`). También mostramos las alarmas que la cuenta ya tenga en CloudWatch.
- **Asistente de IA:** Bedrock (Converse con herramientas sobre nuestra propia API, `#62`) y su pantalla en el tablero.
  El 14-12 la API publicada respondió 502; el arreglo se sigue en `#15`. Si el jurado valora el "toolkit de
  integración" del reto, se evaluará esa integración por separado.
- **Acceso de escritura:** las lecturas del tablero son públicas; conectar cuentas, cambiar reglas o simular incidentes
  exige la clave del equipo en el encabezado x-claudios-key. Los correos en notify se ocultan al público sin esa clave.

**Tecnologías:** tablero en React + TypeScript (Vite); backend en Python 3.12 con boto3 en Lambda; infraestructura en
AWS SAM; región `us-east-2`. Razones y alternativas en [`decisions/0004-tecnologias.md`](decisions/0004-tecnologias.md).
Los datos de cada API (precios, límites, permisos) están en [`knowledge/proveedores.md`](knowledge/proveedores.md).

## 3. Estructura del repositorio y dueños

| Carpeta | Qué es | Rol dueño |
|---|---|---|
| `apps/web/` | El tablero | Tablero |
| `backend/connectors/`, `backend/catalog/` | Conectores de AWS, Supabase y Firebase, y el catálogo curado | Conexiones |
| `infra/connect-role.yaml` | Plantilla del rol de solo lectura para la cuenta del usuario | Conexiones |
| `backend/functions/alerts/`, `backend/functions/chaos/` | Evaluador de alertas y simulador de incidentes | Alertas |
| `backend/functions/api/`, `backend/functions/copilot/`, `backend/shared/` | API, asistente, utilidades comunes | Plataforma |
| `infra/template.yaml` | Pila SAM de toda la aplicación | Plataforma |
| `contract/` | Formato de datos, fixtures y su validador (cambios por PR pequeño) | Plataforma |
| `.github/`, `scripts/` | Plantillas, etiquetas, checks y automatizaciones del flujo | Plataforma |
| `docs/` | Plan, proceso, decisiones, base de conocimiento, investigaciones | Todos; `docs/research/` es de quien investiga |
| `changes/` | Una nota de cambio por rama | Cada quien la suya |
| `README.md` | La cara del proyecto para el jurado | Plataforma, con todos |

Cada carpeta de código tiene un `README.md` con lo que va ahí.

## 4. Roles

| Rol | Persona | Responde por |
|---|---|---|
| **Tablero** | @danielife05 | Todas las pantallas, contra las fixtures y luego contra la API real |
| **Conexiones** | @braulioc8 | Conectar AWS, Supabase y Firebase; descubrir servicios; métricas, costos y registros normalizados |
| **Alertas** | @sebastiax-dev (propuesto) | Reglas, evaluador cada minuto, correos, simulador de incidentes, registros con datos sensibles ocultos |
| **Plataforma e IA** | @alexanderkholodov1 | Infraestructura, API, login, despliegue, asistente, README y video; integra los PR en la rama del hito |

Un rol dice quién responde por una parte y a quién avisar si tocas sus carpetas. No limita lo que cada uno toma, y
cambiar o compartir un rol es un cambio de una línea en esta tabla (`CONTRIBUTING.md` §3 y §7).

## 5. Trabajo inicial

El trabajo vive en los issues del hito de GitHub **v0.1.0: entrega del hackathon**: **los issues mandan** y estas
tablas no se actualizan. Los issues son generales, uno por dirección de trabajo; estas tablas sirven de desglose
sugerido al dividirlos (`Parte de #N`). La columna "Issue" dice a cuál pertenece cada pieza.

Prioridad 1: la demo lo necesita; 2: la hace ganar; 3: solo si sobra margen. "Depende de" dice qué debe existir
antes; todo lo demás arranca en paralelo contra las fixtures.

### Investigaciones
| # | Pregunta | Área | Proveedor | Prioridad | Issue |
|---|---|---|---|---|---|
| R1 | ¿Cuáles son los criterios de evaluación del jurado y qué es el "toolkit de integración" del reto? (Discord del evento; resultado en `docs/knowledge/competencia.md`) | demo | aws | 1 | #4 |
| R2 | ¿Qué métricas importan en cada servicio principal de AWS, con qué nombre claro, unidad y umbral? (base del catálogo) | conexiones | aws | 1 | #5 |
| R3 | ¿Qué permisos mínimos necesita el rol de solo lectura para métricas, alarmas, registros y costos? | conexiones | aws | 1 | #6 |
| R4 | ¿Cómo usaría el asistente el AWS MCP Server o el Agent Toolkit for AWS, y vale la pena frente a Bedrock con nuestras propias herramientas? | ia | aws | 1 | #7 |
| R5 | ¿Cuánto cuesta nuestra propia infraestructura y qué cubre la capa gratuita? ¿Qué presupuesto y alarma de gasto ponemos? | plataforma | aws | 2 | #8 |
| R6 | ¿Qué métricas, registros y costos obtenemos de Supabase con OAuth y la Management API? | conexiones | supabase | 2 | #14 |
| R7 | ¿Qué métricas y errores de Firebase obtenemos por Cloud Monitoring y Cloud Logging con OAuth de Google? | conexiones | firebase | 2 | #14 |
| R8 | ¿Qué ofrecen Datadog, Grafana y los dashboards de CloudWatch, y cuál es nuestro diferencial para el video? | demo | — | 2 | #9 |

### Tareas
| # | Tarea | Área | Proveedor | Prioridad | Depende de | Issue |
|---|---|---|---|---|---|---|
| T1 | Pila SAM base desplegada: API Gateway, Lambda `api` que sirve las fixtures, DynamoDB, SNS | plataforma | aws | 1 | — | #10 |
| T2 | Esqueleto del tablero: layout, navegación, cliente de API, sello de `provenance`, versión en el pie | tablero | — | 1 | — | #11 |
| T3 | Conectar AWS: plantilla del rol, enlace quick-create, registro de la conexión, STS AssumeRole | conexiones | aws | 1 | T1, R3 | #12 |
| T4 | Descubrir servicios y consultar métricas de AWS, con el catálogo curado | conexiones | aws | 1 | T3, R2 | #12 |
| T5 | Costos de AWS por servicio, con caché | conexiones | aws | 1 | T3 | #12 |
| T6 | Tablero: grilla de servicios y detalle con gráficas | tablero | — | 1 | T2 | #11 |
| T7 | Tablero: costos, alertas, formulario de reglas y pantalla "Conectar cuenta" | tablero | — | 1 | T2 | #11 |
| T8 | Evaluador de alertas, correo por SNS y eventos de alerta | alertas | aws | 1 | T1 | #13 |
| T9 | Simulador de incidentes (Lambda `chaos` y `/simulate`) | alertas | aws | 1 | T1 | #13 |
| T10 | Rutas reales de la API que usan los conectores | plataforma | aws | 1 | T4, T5 | #10 |
| T11 | Tablero en Amplify Hosting con URL pública | plataforma | aws | 1 | T2 | #10 |
| T12 | README para el jurado, guion de la demo y video | demo | aws | 1 | T10, T11 | #16 |
| T13 | Conectar Supabase (OAuth, métricas y registros) | conexiones | supabase | 2 | T3, R6 | #14 |
| T14 | Asistente con Bedrock | ia | aws | 2 | T10, R4 | #15 |
| T15 | Registros de CloudWatch Logs, con datos sensibles ocultos | alertas | aws | 2 | T3 | #13 |
| T16 | Escritura protegida con x-claudios-key en lugar de Cognito | plataforma | aws | 2 | T1 | #10, #51 |
| T17 | Conectar Firebase (OAuth de Google, Cloud Monitoring y Cloud Logging) | conexiones | firebase | 2 | T3, R7 | #14 |
| T18 | Fijar métricas en el tablero y vista de varias cuentas | tablero | — | 2 | T6 | #11 |
| T19 | Costos de Firebase (estimados) | conexiones | firebase | 3 | T17 | #14 |
| T20 | Más proveedores: Vercel, GitHub Actions, Cloudflare | conexiones | — | 3 | T10 | — |

Antes del cierre dejamos un margen sin funciones nuevas: solo arreglos, ensayo de la demo, grabación del video y la
revisión contra `docs/knowledge/competencia.md`.

## 6. La demo y el video (5 minutos como máximo; pasarse descalifica)

1. El problema en 20 segundos: la consola de AWS, diez pestañas, una factura sorpresa.
2. Conecto mi cuenta de AWS sin entregar llaves (rol de solo lectura con CloudFormation); aparecen los servicios que uso
   con su salud y su costo en AWS.
3. Abro un servicio: métricas con nombres claros en español; fijo una en mi tablero.
4. Supabase y Firebase en la misma pantalla, mostrando solo las capacidades verificadas según cada plan (sin prometer
   métricas de Supabase en plan Free si el endpoint no las entrega).
5. Aprieto "simular incidente": los errores reales suben en la función de prueba, salta la alerta en el historial y llega
   el correo de Amazon SNS.
6. Pregunto al asistente de IA qué pasó y qué revisar (condicionado a la verificación en vivo con Amazon Bedrock).
7. Cómo usamos AWS: el diagrama de la sección 2, servicio por servicio, nombrando únicamente los servicios que la demo
   usa de verdad (en línea con `README.md`, como exige el reglamento).

El guion detallado de grabación, con tiempos y plan B por paso, está en [`demo/guion-del-video.md`](demo/guion-del-video.md).
Si la cuenta conectada en la demo aloja la propia pila de Claudios, sus servicios aparecen con datos reales; si no, este
punto se omite dentro de los 5 minutos.

> **Criterios del guion (#9, [`research/herramientas-existentes-y-diferencial.md`](research/herramientas-existentes-y-diferencial.md)):**
> al responder «¿por qué no un dashboard de CloudWatch?», enfocarse en que juntamos en una sola pantalla simple de solo
> lectura la salud de los tres proveedores (AWS, Supabase y Firebase) y, en AWS, también el costo por servicio con nombres
> simples en español. **Evitar** afirmar que somos los únicos que descubren servicios automáticamente, que ninguna otra
> herramienta junta proveedores o tiene IA, competir por precio frente a los planes gratuitos existentes para estudiantes,
> o decir «en un clic» para la conexión de AWS.

## 7. Lo que ya existía

Las ramas `backendAWS` y `frontendAWS` tenían solo carpetas vacías y un `issues.txt`. Este plan divide el trabajo por
piezas demostrables con un contrato común (decisión 0005). El PR #1 llegó a fusionarse en `main` y se retira con el
PR #18. Ambas ramas se borran cuando alguien las revise y rescate lo útil (issue #19).
