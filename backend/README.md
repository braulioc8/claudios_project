# backend/: API, conectores, alertas e IA

Python 3.12 con boto3, desplegado como funciones de AWS Lambda por `infra/template.yaml`.

| Carpeta | Qué va ahí | Rol dueño |
|---|---|---|
| `connectors/aws/`, `connectors/supabase/`, `connectors/firebase/` | Autorizar, descubrir servicios, traer métricas, costos y registros, y normalizarlos al contrato | Conexiones |
| `catalog/` | Catálogo curado: por servicio, las métricas que importan, su nombre claro, unidad y umbral sugerido | Conexiones |
| `functions/api/` | La Lambda de la API: las rutas de `contract/openapi.yaml` | Plataforma |
| `functions/alerts/` | Evaluador de reglas (cada minuto) y avisos por SNS | Alertas |
| `functions/chaos/` | Simulador de incidentes para la demo, solo en nuestra propia cuenta | Alertas |
| `functions/copilot/` | Asistente con Bedrock que consulta nuestra propia API | Plataforma |
| `shared/` | Modelos del contrato, utilidades comunes (registros, ocultar datos sensibles) | Plataforma |

Cada conector expone la misma interfaz: `discover(connection)`, `query(refs, from, to)` y, si el proveedor lo
permite, `costs(connection, from, to)` y `logs(connection, ...)`, todos con resultados en las formas del contrato.
Las pruebas viven junto a cada carpeta (`tests/`) y no usan cuentas reales: las respuestas de los proveedores se
simulan. El primer issue de cada carpeta agrega aquí cómo instalar y probar.

Las lecturas anónimas exponen únicamente la conexión AWS configurada con `PublicAwsConnectionId` y las de Supabase y
Firebase nombradas en `PublicConnectionIds`. Con los dos parámetros vacíos no muestran conexiones reales. Pedir
expresamente una conexión privada devuelve `401`. Los registros de Supabase y Firebase requieren siempre la clave del
equipo.

## Registros de AWS (#33)

`backend.connectors.aws.logs.logs(connection, *, client_factory, service=None,
level=None, limit=50, now=None)` lee la última hora de CloudWatch Logs en las
regiones configuradas y devuelve `LogEntry` ordenados del más reciente al más
antiguo. Usa exclusivamente `DescribeLogGroups` y `FilterLogEvents`. Los
mensajes pasan por `backend.shared.redaction.redact_message` antes de salir del
adaptador. Los errores de AWS se normalizan sin exponer el detalle del proveedor;
si una consulta no puede completarse, no se entrega una lista parcial.

El llamador debe autorizar el workspace y la conexión antes de crear los
clientes temporales; `client_factory(connection, region)` debe obtenerlos con
`assume_connected` del #20. La ruta HTTP `/logs` pertenece a la API de #10.
El adaptador limita el escaneo a 100 grupos y 100 páginas por consulta; si se
supera un límite, falla explícitamente. `redact_message` es una última barrera:
ningún proveedor debe registrar secretos deliberadamente.

Pruebas sin cuenta AWS: `python -m unittest discover -s backend/shared/tests -v`
y `python -m unittest discover -s backend/connectors/aws/tests -v`.

## Conector de métricas AWS (#22)

`backend.connectors.aws.discover.discover(connection, *, client_factory, catalog=None)`
descubre servicios con `ListMetrics` en las regiones de la conexión y obtiene su salud de
`DescribeAlarms`. `backend.connectors.aws.metrics.list_service_metrics(connection,
service_id, *, client_factory, catalog=None)` devuelve las métricas observadas de un
servicio, con las curadas primero. `backend.connectors.aws.metrics.query(refs, from_dt,
to_dt, period_seconds=300, *, connections, client_factory, catalog=None)` obtiene las
series con `GetMetricData`.

`client_factory(connection, region)` debe devolver un cliente CloudWatch autorizado con
credenciales temporales. La API que invoca el conector debe comprobar el acceso a cada
conexión antes de pasarla; `query` rechaza referencias a regiones no configuradas. Esta
fábrica se conectará a `assume_connected` del #20 cuando se integre su PR. Si el catálogo
del #21 está disponible se usa automáticamente; mientras tanto, se pueden inyectar sus
funciones o usar etiquetas genéricas. La ruta HTTP y su autorización corresponden al #10.
No hay llamadas a AWS al importar los módulos.

CloudWatch aproxima la actividad de `RecentlyActive=PT3H`. Sin alarmas asociadas, la
salud es `unknown`; `ALARM` prevalece sobre `INSUFFICIENT_DATA` (`warning`) y `OK`.
Si falla una llamada o una página de datos está incompleta, la operación eleva el error
en vez de devolver un resultado parcial como completo. Una serie consultada sin puntos
sí se devuelve vacía. No se infiere `resourceCount` a partir del número de métricas.

Ejecutar las pruebas simuladas, sin cuenta AWS:

```bash
python -m unittest discover -s backend/connectors/aws/tests -v
```

## Conexión AWS (preparación)

`connectors/aws/auth.py` prepara el enlace de CloudFormation y valida el acceso al rol con STS.
El llamador debe aportar el espacio ya autenticado, un cliente STS y un almacén que implemente
`ConnectionStore`. El almacén debe vincular cada identificador externo al espacio, vencer los
pendientes, registrar de forma atómica el ARN y el identificador de manera privada, y garantizar
reintentos coherentes. La conexión devuelta nunca incluye credenciales temporales.

La configuración del principal y la URL S3 de la plantilla procede de Plataforma. Asumir el rol
comprueba su confianza, pero no demuestra que tenga todos los permisos necesarios. Para cada sesión
se aplica una política restrictiva; el acceso completo aún depende del adaptador de persistencia,
la autenticación y las rutas de #10. No se ha probado en una cuenta AWS real.

## Instalar y probar

Requiere Python 3.12 (`boto3`, `pytest`, `pyyaml`, `jsonschema` y `cfn-lint`; `jsonschema` valida contra `contract/openapi.yaml`):

```bash
python -m pip install boto3 pytest pyyaml jsonschema cfn-lint
python -m unittest discover -s backend/connectors/aws/tests -v
PYTHONPATH=. pytest backend/catalog/tests -v
cfn-lint infra/connect-role.yaml
python contract/validate.py
```

Notas del catálogo (`backend/catalog/`):
- Los `suggestedAlert` son valores sugeridos iniciales a cruzar con la investigación `#5`.
- `AWS/CloudFront` publica sus métricas en `us-east-1` (a considerar en `#22` cuando el conector usa `us-east-2` por defecto).
- `resolve_billing_service_key` conserva sin traducir los nombres de facturación sin alias (según `CostItem.service` en el contrato; `#23` decide filtrado o agrupación adicional).

## Conector Firebase

`connectors/firebase/` implementa OAuth 2.0 de Google con PKCE (`S256`) y `access_type=offline`, descubrimiento de servicios en Firebase Management API + Cloud Monitoring, series temporales en Cloud Monitoring y lectura redactada de logs en Cloud Logging:

- **OAuth y scopes mínimos (`auth.py`):** solicita exactamente `firebase.readonly` (para listar proyectos Firebase activos), `monitoring.read` y `logging.read` (sin `cloudplatformprojects.readonly` ni scopes de escritura). Usa `DynamoDBOAuthStateStore` (`pk`/`ttl` compatible con `#10`, con consumo atómico en callback; `InMemoryOAuthStateStore` es solo para pruebas locales) y guarda tokens en `SecretsManagerTokenStore` (`claudios/firebase/`).
- **Secreto OAuth en AWS:** la pila recibe solo `FIREBASE_CLIENT_SECRET_ARN` y carga el valor desde Secrets Manager bajo demanda durante OAuth; el permiso se limita al ARN configurado y a las funciones API/evaluadora. El secreto nunca se pasa como parámetro de CloudFormation ni variable de entorno. `FIREBASE_CLIENT_SECRET` queda disponible solo para desarrollo local mediante `.env` ignorado por Git.
- **Caducidad de 7 días en modo Testing:** si el OAuth Client sigue en Testing y `refresh_access_token()` falla (`invalid_grant` / `401`), lanza `FirebaseAuthError(code="token_expired")` y `mark_connection_error()` devuelve la `Connection` con `status = "error"` y mensaje claro sin exponer secretos.
- **Métricas (`query`):** consulta `projects.timeSeries/list` con `view=FULL`, escapando etiquetas, paginando por `nextPageToken` y **ordenando los puntos cronológicamente ascendente** (revirtiendo el orden descendente de Cloud Monitoring).
- **Logs (`logs`):** consulta `entries:list` paginando con `nextPageToken` incluso cuando una página llega vacía con token siguiente, acotado al límite de 60 req/min y redactando secretos/correos (`backend.shared.redaction.redact_message` o fallback equivalente).

```bash
PYTHONPATH=. python -m unittest discover -s backend/connectors/firebase/tests -v
```

## Conector Supabase

`connectors/supabase/` implementa OAuth 2.0 con PKCE (`S256`) contra la Management API (sin usar el endpoint directo con `service_role`):

- **OAuth, `state` compartido y scopes:** `DynamoDBOAuthStateStore` guarda `state` + `code_verifier` con TTL y consumo atómico en DynamoDB (`pk`/`ttl` compartido con `#10`); `InMemoryOAuthStateStore` es solo para pruebas locales y no debe usarse entre instancias Lambda. `handle_callback()` valida `redirect_uri`, consume `state` incluso ante `access_denied`, exige el grant de `projects:read` y `analytics:read` (`REQUIRED_OAUTH_SCOPES`) y respeta `project_refs`. Nota: `analytics_logs_read` aplica solo a tokens de permisos finos (*fine-grained*), no es un scope OAuth equivalente; además, *scoped access* sigue en *public alpha* (8-dic-2026) y falta validarlo con una OAuth App real.
- **Secreto OAuth en AWS:** el despliegue recibe solo `SUPABASE_CLIENT_SECRET_ARN` y lee el valor desde Secrets Manager bajo demanda durante OAuth; el permiso para el client secret está limitado a ese ARN y a llamadas de la API o el evaluador. Los permisos existentes para tokens de conexión siguen dentro del prefijo `claudios/supabase/demo/*`. Si falla la lectura del client secret, el proveedor queda no conectable y la API y las demás cuentas siguen funcionando; el error categorizado queda visible en CloudWatch. El valor nunca se copia al entorno de Lambda ni se registra. `SUPABASE_CLIENT_SECRET` queda disponible solo para desarrollo local mediante `.env` ignorado por Git.
- **Métricas (`query`):** el endpoint Prometheus devuelve una captura puntual (sin rango histórico `from`/`to`), por lo que cada serie incluye un único punto fechado con `fetchedAt` cuando `fetchedAt` cae dentro de `[from_dt, to_dt]` (si la ventana pedida queda fuera, devuelve `points: []` sin emitir puntos fuera de rango ni gastar scrape), falla con `malformed_payload` si no hay ninguna muestra válida y hace máximo 1 scrape por proyecto por llamada. Metrics no está incluido en el plan Free (`402`/`403`).
- **Logs (`logs`):** consulta la tabla unificada `logs` (`FROM logs WHERE source ...`) seleccionando `severity_text`, acotada a `<= 24 h` y `LIMIT 500`; falla explícitamente ante `error` en HTTP 200 o `result` ausente/`null`, y redacta secretos/correos.
- **Costos (`costs`):** devuelve `[]` por defecto; solo emite `estimated` si se configura explícitamente `plan_monthly_usd` (tarifa base, sin excedentes).
- **Integración con Plataforma (`#10`):** al integrar las rutas reales, `#10` debe inyectar `DynamoDBOAuthStateStore` (tabla caché `pk`/`ttl`), invocar `refresh_access_token()` al expirar el token o recibir `SupabaseApiError(code="unauthorized")`, y cachear con TTL entre peticiones para respetar el límite global de 10 scrapes/min por proyecto.

```bash
PYTHONPATH=. python -m unittest discover -s backend/connectors/supabase/tests -v
```
## Runtime de alertas (#31)

Desde la raíz, ejecuta `python -m unittest discover -s backend/functions/alerts/tests -v`.
`evaluate_rules` acepta únicamente períodos de métricas completos y conserva la procedencia. La
evaluación de costos mensuales suma los `CostItem` del mes en curso, exige `fetchedAt` de no más de
24 horas y combina la procedencia con la categoría menos confiable. Los pronósticos y costos ausentes
quedan como `unavailable`; nunca producen una recuperación falsa.

`integration.py` compara revisiones de regla y estado. `dynamo.py` guarda estado, `AlertEvent` y
outbox dentro de una sola transacción de DynamoDB. `notifications.py` reclama avisos con lease,
requiere que las suscripciones de correo confirmadas coincidan exactamente con `notify` y suprime
eventos de procedencia `demo`. Los reintentos esperan 1, 2, 4… minutos, con máximo de una hora; el
lease dura dos minutos. La entrega es al menos una vez: si SNS acepta el mensaje y falla el registro
de confirmación, el correo puede duplicarse.

`infra/template.yaml` incluye un schedule de un minuto, detrás del parámetro
`EnableAlertEvaluation` (por defecto `false`). El runtime reutiliza `Accounts` de la API, incluidos el
almacén DynamoDB, OAuth y `AssumeRole`, y consulta únicamente la conexión indicada por la regla. AWS
devuelve períodos completos de CloudWatch y Firebase usa los intervalos de Cloud Monitoring; las
capturas puntuales actuales de Supabase no se consideran una ventana completa y esas reglas quedan no
disponibles. Los costos `month-to-date` consultan las cuentas seleccionadas; costos vacíos y pronósticos
no resuelven alertas.

Cada transición, estado y aviso pendiente se guarda en una transacción. El despachador verifica que las
suscripciones de correo estén confirmadas y coincidan exactamente con `notify`, aplica reintentos con
backoff y suprime datos `demo`. La entrega es al menos una vez; si SNS acepta el mensaje y falla el
registro de confirmación, el correo puede duplicarse. Los fallos de despacho provocan una invocación
fallida visible en CloudWatch, no un resultado exitoso falso. Un `AlertEvent` persistido reemplaza las
fixtures en `GET /alerts`; cuando hay cuentas conectadas no se mezclan ejemplos.

El evaluador comparte el rol IAM de la API porque los roles conectados confían en ese principal; la
política concede las acciones DynamoDB de las transacciones y publica/lista suscripciones solo en el
tema SNS de la pila. Activa el schedule únicamente después de validar una cuenta conectada y confirmar
la suscripción de correo. La integración se desplegó y probó en la pila de demo AWS el 14 de diciembre
de 2026: una simulación produjo una transición `firing` y otra `resolved`, y SNS envió ambos avisos.
El usuario confirmó la recepción de los dos correos. Esta comprobación cubre AWS; Supabase y Firebase
requieren configurar y autorizar sus proyectos antes de validar sus conectores en una pila real.
## Costos AWS (Cost Explorer + caché TTL)

`connectors/aws/costs.py` consulta Cost Explorer en `us-east-1` (`GetCostAndUsage` agrupado por `SERVICE`, convirtiendo `to_date` al `End` exclusivo del día siguiente), normaliza aliases con `backend/catalog/` cuando está disponible y cachea los `CostItem[]` mediante `DynamoDBCostCache` (con TTL) o `InMemoryCostCache` en local.

Para correr las pruebas unitarias simuladas desde la raíz (Python 3.12):

```bash
python -m pip install boto3 pyyaml jsonschema
PYTHONPATH=. python -m unittest discover -s backend/connectors/aws/tests -v
```

## La API (`backend/functions/api/`)

Sirve las rutas de `contract/openapi.yaml`:

- **Sin cuentas conectadas,** las lecturas salen de `contract/fixtures/` (sello `demo`), salvo que se filtre `/logs` por
  `service`: en producción ese filtro devuelve `401` si no hay una conexión AWS pública configurada, para no revelar si
  hay proveedores privados conectados. En modo demo local (sin adaptador `Accounts`) se mantienen los fixtures.
- **Con al menos una,** todo es real y los ejemplos desaparecen: nunca se mezclan. `accounts.py` reparte cada lectura
  entre `aws.py` y `oauth.py` (Supabase y Firebase), que llaman a los conectores.
- **Si una cuenta falla,** `/services` y `/logs` muestran las demás y `GET /connections` la marca con `status: error` y
  el motivo. Si fallan todas, la ruta responde 502. `/costs` falla entera, para no mostrar un total incompleto. `GET /alerts` devuelve eventos persistidos del evaluador (#31) y no mezcla fixtures cuando hay cuentas conectadas.
- **Guardado en DynamoDB:** reglas, tablero y conexiones (`connections.py`). El ARN del rol y el identificador externo
  nunca salen por la API.
- **Costo por servicio:** se omite si el servicio está en varias regiones, porque Cost Explorer no lo separa.
- **Simulación (`POST /simulate`):** requiere `x-claudios-key`, invoca el probe `${AWS::StackName}-chaos` de la pila con enfriamiento de cinco minutos; `cost-spike` queda rechazado.
- **Asistente (`POST /copilot`):** consulta datos de solo lectura del tablero con Bedrock y límite diario configurable.

Conectar una cuenta de AWS: `POST /connections/aws/start` devuelve el enlace y el `externalId`; se crea la pila y, con
el `RoleArn` de sus salidas, `POST /connections/aws`. El enlace vale una hora.

Conectar Supabase o Firebase: `POST /connections/<proveedor>/start` devuelve la dirección donde la persona autoriza; el
proveedor la regresa a `/connections/<proveedor>/callback` y de ahí al tablero, en `#/conectar?resultado=<código>`
(`connected` o el motivo del error). Los tokens viven en Secrets Manager y se renuevan solos. Volver a conectar el mismo
proyecto conserva su identificador. Si la cuenta tiene varios proyectos, hay que configurar cuál mostrar: nunca se adivina.
Sus costos no aparecen, porque ninguno de los dos los entrega.

```bash
pip install -r backend/requirements.txt pyyaml jsonschema "moto[dynamodb,secretsmanager]"
PYTHONPATH=. python -m unittest discover -s backend/functions/api/tests -v
python -m backend.functions.api.local   # http://localhost:3001, sin AWS; clave de escritura: local
```

Para ver el tablero contra ella: `VITE_API_URL=http://localhost:3001`. Las rutas que cambian algo exigen el encabezado
`x-claudios-key` (401 si falta); sin él, `GET /alert-rules` no muestra los correos de `notify` y `GET /costs` solo
acepta el mes en curso, porque AWS cobra cada periodo nuevo.

## El asistente (`backend/functions/copilot/`)

`POST /copilot` recibe una pregunta y responde con los datos de las cuentas conectadas. Amazon Bedrock (Converse, modelo
`us.amazon.nova-lite-v1:0`) decide qué consultar; `tools.py` lo lee de nuestra propia API:

| Herramienta | Qué lee |
|---|---|
| `list_services` | Servicios, salud y costo del mes |
| `compare_costs` | Este mes contra el anterior, o los últimos 7 días contra los 7 previos (solo AWS) |
| `read_metrics` | Métricas principales de un servicio, hasta 72 horas atrás |
| `read_logs` | Registros recientes (en AWS, la última hora) |
| `list_alerts` | Alertas y reglas |

- **Solo lee y conserva las mismas reglas de acceso que la API.** El costo del mes en curso es público; las comparaciones con periodos anteriores requieren la clave del equipo, igual que `GET /costs`.
- **La pregunta puede ser pública.** `CopilotDailyQuestions` limita las respuestas diarias entre todos y vale 0 por defecto (apagado); al llegar responde 429. Cada pregunta admite hasta cinco vueltas al modelo, cuatro consultas a herramientas en total, una comparación de costos y 600 tokens de salida por vuelta. El API limita el ritmo de todas sus rutas a 3 solicitudes por segundo y ráfagas de 5 para mantener acotadas las escrituras de la tabla compartida.
- **Costo:** USD 0.06 por millón de tokens de entrada y 0.24 de salida. Cada pregunta deja en los registros sus tokens y su
  costo, nunca el texto. `compare_costs` puede sumar consultas a Cost Explorer (USD 0.01 cada una, en caché 6 horas).
- **Sin cuentas conectadas,** la respuesta empieza con «Con datos de ejemplo:»; lo agrega el código, no el modelo.
- Las horas se leen y se responden en UTC-6, porque el contrato no incluye la zona horaria de la persona.
- `references` son las métricas que de verdad se consultaron.

```bash
PYTHONPATH=. python -m unittest discover -s backend/functions/copilot/tests -v
```

Sin Bedrock (apagado o en el servidor local) responde 503. Si falla, los registros dicen `bedrock failed: <código>`.
