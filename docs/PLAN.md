# Plan de Claudios (v0.1.0, entrega del hackathon)

Propuesta para que el equipo la revise. Lo que se apruebe aquí pasa a `main`, y sus tareas pasan a issues.

## 1. Qué construimos y por qué

**El problema.** La consola de AWS tiene cientos de servicios, cada uno con su página y sus métricas, y los costos
viven en otra parte. Para saber cómo está tu proyecto saltas entre diez pantallas; si además usas Supabase o
Firebase, entre tres proveedores. Te enteras de un error o de una factura alta cuando ya pasó.

**La herramienta.** Conectas tus cuentas una vez y ves en un solo tablero **todo lo que usas**: cada servicio con su
salud, sus métricas, sus registros y su costo. Fijas lo que te importa y defines alertas que te llegan por correo.

**Por qué se puede ver "todo AWS".** Casi todos los servicios de AWS publican sus métricas en CloudWatch, cada uno en
su espacio `AWS/<Servicio>`. Un solo conector **descubre qué servicios usa la cuenta** (`ListMetrics`) y trae
cualquiera de sus métricas (`GetMetricData`), sin código por servicio.

**Por qué no te pierdes como en AWS.** Mostrar todo tal cual recrearía la confusión. Un **catálogo curado** define,
para los servicios más usados (Lambda, API Gateway, DynamoDB, S3, EC2, RDS, SQS, Bedrock…), qué métricas importan,
con nombre claro y un umbral de alerta sugerido. El resto aparece con una vista genérica. Cualquier métrica se puede
fijar en el tablero.

**La pregunta del jurado: "¿por qué no un dashboard de CloudWatch?"** Porque el nuestro (1) se arma solo con lo que
usas, (2) junta salud y costo de cada servicio, (3) junta varias cuentas y proveedores, y (4) explica en español
claro qué pasa y qué revisar.

## 2. Arquitectura

```
Navegador (React)  --> API Gateway --> Lambda "api" --> conectores --> AWS (rol de solo lectura en la cuenta del usuario)
  en Amplify Hosting                       |                      \-> Supabase (OAuth)   \-> Google/Firebase (OAuth)
  con login de Cognito                     |-> DynamoDB (conexiones, reglas, alertas, tableros, caché con TTL)
                                           |-> Secrets Manager (tokens OAuth cifrados)
                                           \-> Bedrock (asistente que consulta nuestra propia API)
EventBridge Scheduler (cada minuto) --> Lambda "alerts" --> evalúa reglas --> SNS (correo) + DynamoDB
Botón "simular incidente" --> Lambda "chaos" (errores y latencia reales en nuestra propia cuenta)
```

- **Consultamos en vivo con caché corta;** no copiamos series de tiempo a nuestra base. Menos piezas, menos fallos.
- **Conectar AWS en un clic.** Un enlace de CloudFormation "quick-create" crea en la cuenta del usuario un rol de solo
  lectura (métricas, alarmas, registros, costos) que confía en nuestra cuenta con un `ExternalId` único (un código
  que impide que otro use ese rol). Nuestra Lambda lo asume con STS. Nunca guardamos llaves. Es el método de Datadog
  y Grafana, y muestra buen uso de IAM al jurado.
- **Supabase y Firebase con OAuth.** Botón "Conectar" → el usuario autoriza → recibimos un token de solo lectura, que
  guardamos cifrado en Secrets Manager.
  - Supabase: una OAuth App de la organización y la Management API (`api.supabase.com/v1`: proyectos, conteo de
    peticiones, registros). Alternativa si la OAuth no alcanza: su endpoint de métricas tipo Prometheus.
  - Firebase/Google: un OAuth Client en modo Testing, con permisos `monitoring.read`, `logging.read` y
    `cloudplatformprojects.readonly`; métricas por Cloud Monitoring (`timeSeries.list`) y errores por Cloud Logging.
    Los costos de Firebase llegan por la exportación de facturación a BigQuery, sin garantía de demora: se muestran
    como `estimated` o se omiten.
  - Los endpoints exactos se verifican al construir cada conector.
- **Costos de AWS:** Cost Explorer agrupado por servicio. Cada consulta cuesta USD 0.01, así que se guarda en caché
  (DynamoDB con TTL). `GetMetricData` cuesta USD 0.01 por cada 1 000 métricas pedidas.
- **Regiones:** las métricas son por región; cada conexión guarda sus regiones y el descubrimiento las recorre.
- **Alertas:** reglas propias sobre cualquier métrica o sobre el gasto del mes, evaluadas cada minuto; correo por SNS
  (cada destinatario confirma su suscripción). También mostramos las alarmas que la cuenta ya tenga en CloudWatch.
- **Asistente de IA:** chat con Bedrock (Converse con herramientas) que consulta nuestra propia API: "¿por qué subió
  mi factura?", "¿qué falló a las 3 pm?". Si el jurado valora el "toolkit de integración" del reto (probablemente
  el Agent Toolkit for AWS / AWS MCP Server), se integra aquí; hay que confirmarlo en el Discord del evento.
- **Login:** Cognito con los usuarios del equipo. Los visitantes ven el espacio de demo; conectar cuentas, crear
  reglas y simular incidentes exige iniciar sesión.

**Tecnologías:** tablero en React + TypeScript (Vite); backend en Python 3.12 con boto3 en Lambda; infraestructura en
un archivo de AWS SAM (`infra/template.yaml`), con el que cada integrante puede desplegar su propia copia
(`sam deploy --stack-name claudios-<nombre>`). Región `us-east-2`.

## 3. Estructura del repositorio y dueños

| Carpeta | Qué es | Rol dueño |
|---|---|---|
| `contract/` | Contrato de datos, fixtures y su validador | Plataforma (cambios por PR pequeño) |
| `apps/web/` | El tablero | Tablero |
| `backend/connectors/aws/`, `supabase/`, `firebase/` | Conectores: autorización, descubrimiento, métricas, costos, registros, normalizados al contrato | Conexiones |
| `backend/catalog/` | Catálogo curado de servicios y métricas | Conexiones |
| `infra/connect-role.yaml` | Plantilla del rol de solo lectura para la cuenta del usuario | Conexiones |
| `backend/functions/alerts/`, `backend/functions/chaos/` | Evaluador de alertas y simulador de incidentes | Alertas |
| `backend/functions/api/`, `backend/functions/copilot/`, `backend/shared/` | API (rutas del contrato), asistente, utilidades | Plataforma |
| `infra/template.yaml` | Pila SAM: API Gateway, Lambdas, DynamoDB, Scheduler, SNS, Cognito | Plataforma |
| `docs/`, `README.md` | Plan, guion de la demo y del video, README para el jurado | Plataforma |
| `changes/` | Una nota de cambio por rama | Cada quien la suya |

## 4. Roles

| Rol | Persona | Entrega, demostrable por sí sola |
|---|---|---|
| **Tablero** | Daniel | Todas las pantallas, contra las fixtures y luego contra la API real |
| **Conexiones** | Braulio | Conectar AWS, Supabase y Firebase; descubrir servicios; métricas, costos y registros normalizados |
| **Alertas** | por definir | Reglas, evaluador cada minuto, correos, simulador de incidentes, registros con datos sensibles ocultos |
| **Plataforma e IA** | por definir | Infraestructura, API, login, despliegue, asistente, README y video; integra los PR en la rama del hito |

## 5. Tareas (pasan a issues al aprobar este plan)

Prioridad 1 es lo que la demo necesita sí o sí; 2, lo que la hace ganar; 3, solo si sobra margen.
"Depende de" indica qué tiene que existir antes; todo lo demás arranca en paralelo contra las fixtures.

| # | Tarea | Rol | Prioridad | Depende de |
|---|---|---|---|---|
| 1 | Contrato, fixtures y validador (esta rama) | Plataforma | 1 | — |
| 2 | Pila SAM base desplegada: API Gateway, Lambda `api` que sirve las fixtures, DynamoDB, SNS | Plataforma | 1 | 1 |
| 3 | Esqueleto del tablero: layout, navegación, cliente de API, sello de `provenance` | Tablero | 1 | 1 |
| 4 | Conectar AWS: plantilla del rol, enlace quick-create, registro de la conexión, STS AssumeRole | Conexiones | 1 | 2 |
| 5 | Descubrir servicios y consultar métricas de AWS, con el catálogo curado | Conexiones | 1 | 4 |
| 6 | Costos de AWS por servicio, con caché | Conexiones | 1 | 4 |
| 7 | Tablero: grilla de servicios y detalle con gráficas | Tablero | 1 | 3 |
| 8 | Tablero: costos, alertas, formulario de reglas y pantalla "Conectar cuenta" | Tablero | 1 | 3 |
| 9 | Evaluador de alertas, correo por SNS y eventos de alerta | Alertas | 1 | 2 |
| 10 | Simulador de incidentes (Lambda `chaos` y `/simulate`) | Alertas | 1 | 2 |
| 11 | Rutas reales de la API que usan los conectores | Plataforma | 1 | 5, 6 |
| 12 | Tablero en Amplify Hosting con URL pública | Plataforma | 1 | 3 |
| 13 | README para el jurado, guion de la demo y video | Plataforma, con todos | 1 | 11, 12 |
| 14 | Conectar Supabase (OAuth, métricas y registros) | Conexiones | 2 | 4 |
| 15 | Asistente con Bedrock | Plataforma | 2 | 11 |
| 16 | Registros de CloudWatch Logs, con datos sensibles ocultos | Alertas | 2 | 4 |
| 17 | Login con Cognito y espacio de demo de solo lectura | Plataforma | 2 | 2 |
| 18 | Conectar Firebase (OAuth de Google, Cloud Monitoring y Cloud Logging) | Conexiones | 2 | 4 |
| 19 | Fijar métricas en el tablero y vista de varias cuentas | Tablero | 2 | 7 |
| 20 | Costos de Firebase (estimados) y más proveedores (Vercel, GitHub Actions, Cloudflare) | Conexiones | 3 | 18 |

Antes del cierre dejamos un margen sin funciones nuevas: solo arreglos, ensayo de la demo y grabación del video.

## 6. La demo y el video (5 minutos como máximo; pasarse descalifica)

1. El problema en 20 segundos: la consola de AWS, diez pestañas, una factura sorpresa.
2. Conecto mi cuenta de AWS en un clic; aparecen solos los servicios que uso, con salud y costo.
3. Abro un servicio: métricas con nombres claros; fijo una en mi tablero.
4. Supabase (y Firebase, si llegó) en el mismo tablero.
5. Aprieto "simular incidente": los errores suben en vivo, salta la alerta y llega el correo.
6. Le pregunto al asistente qué pasó.
7. Cómo usamos AWS: el diagrama de la sección 2, servicio por servicio (las reglas lo piden expresamente).

La aplicación se monitorea a sí misma: sus propias Lambdas, API y tabla aparecen en el tablero, con datos reales.

## 7. Lo que ya existe en el repositorio

Las ramas `backendAWS` y `frontendAWS` tienen solo carpetas vacías y un `issues.txt`. Esta propuesta divide el
trabajo por piezas demostrables con un contrato común, en lugar de back y front por separado. Propuesta: cerrar el
PR #1 sin fusionar y conservar esas ramas como historia, con el acuerdo de Braulio.
