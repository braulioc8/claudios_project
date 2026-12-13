# APIs de Supabase y Firebase para métricas, registros y OAuth

Issue: #24 · Autor: sebastiax-dev con Codex (GPT-6) · Fecha: 2026-12-13

## Respuesta corta

Supabase ofrece proyectos, métricas Prometheus y registros mediante su Management API con OAuth; el alcance mínimo documentado es `projects:read` más `analytics:read`. El acceso OAuth limitado por proyecto está en beta privada y el precio del «Metrics endpoint» excluye Free, por lo que hay que confirmar disponibilidad y permisos en el proyecto de prueba antes de prometer métricas reales. Firebase permite listar proyectos con Firebase Management API y consultar sus métricas y registros mediante Cloud Monitoring y Cloud Logging con tres scopes de lectura y permisos IAM suficientes.

## Evidencia

**Estado:** todos los puntos siguientes están **documentados** en fuentes oficiales consultadas el 2026-12-13. No se han **verificado** llamadas autenticadas porque aún no hay proyectos ni tokens de prueba del compañero. No hay credenciales en este repositorio.

### Supabase

| Necesidad | Endpoint oficial | Permiso OAuth | Detalle operativo |
|---|---|---|---|
| Listar proyectos accesibles | `GET https://api.supabase.com/v1/projects` | `projects:read` | Devuelve `ref`, nombre, región y estado; con acceso OAuth por proyectos solo devuelve los concedidos. [Referencia](https://supabase.com/docs/reference/api/v1-list-all-projects), [selección de proyectos](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration/update-for-scoped-access). |
| Leer métricas de Postgres | `GET https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/metrics` | `analytics:read` | Respuesta en formato de exposición Prometheus. La guía recomienda una lectura por minuto; el límite predeterminado es 10 solicitudes/minuto por usuario y proyecto, compartido entre scrapers. [Referencia](https://supabase.com/docs/reference/api/v1-scrape-project-metrics), [guía](https://supabase.com/docs/guides/observability/metrics). |
| Leer registros | `GET https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/logs` | `analytics:read` | Consulta SQL de ClickHouse sobre la tabla unificada `logs`, filtrada por `source` (`edge_logs`, `postgres_logs`, `function_logs`, etc.). Enviar `iso_timestamp_start` y `iso_timestamp_end`; ventana máxima de 24 horas. Revisar tanto HTTP como el campo `error` de la respuesta. [Referencia](https://supabase.com/docs/reference/api/v1-get-project-logs), [consulta](https://supabase.com/docs/guides/observability/advanced-log-filtering). |

La [guía OAuth](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration) especifica `GET https://api.supabase.com/v1/oauth/authorize` con `client_id`, `redirect_uri`, `response_type=code` y `state`; recomienda PKCE `S256`. El callback debe comparar `state` y canjear `code` en `POST https://api.supabase.com/v1/oauth/token` con `application/x-www-form-urlencoded`, `redirect_uri` idéntico, `code_verifier` si se usó PKCE y credenciales de cliente mediante Basic Auth. El mismo endpoint renueva el token. `scope` en la URL está obsoleto: los permisos se fijan en la OAuth App. El acceso OAuth por scopes y selección de proyectos sigue en **beta privada**; comprobar que esté disponible para la app antes de implementar la conexión de solo lectura. La respuesta del token indica los scopes y proyectos concedidos; `401` requiere renovar y `403` puede significar pérdida de permisos. [Scopes y concesiones](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration/update-for-scoped-access).

La [Metrics API directa](https://supabase.com/docs/guides/observability/metrics) en `https://{ref}.supabase.co/customer/v1/privileged/metrics` exige una llave Secret o `service_role` como contraseña de HTTP Basic: **no acepta el token OAuth** y esa llave evita RLS. No usar esta vía para el conector de solo lectura. La [tabla de precios](https://supabase.com/pricing) indica que «Metrics endpoint» no está incluido en Free, sin distinguir claramente las dos vías; verificar en el plan real del proyecto si el endpoint de Management API responde `200` o `402/403`. Los logs de API y base de datos se conservan 1 día en Free, 7 en Pro y 28 en Team. [Retención](https://supabase.com/docs/guides/observability/logs).

### Firebase y Google Cloud

| Necesidad | Endpoint oficial | Scope OAuth de lectura | Permiso IAM / respuesta |
|---|---|---|---|
| Listar proyectos Firebase | `GET https://firebase.googleapis.com/v1beta1/projects` | `https://www.googleapis.com/auth/firebase.readonly` | Devuelve `results` y `nextPageToken`; solo proyectos Firebase accesibles y activos. [Referencia](https://firebase.google.com/docs/reference/firebase-management/rest/v1beta1/projects/list). |
| Descubrir tipos de métricas | `GET https://monitoring.googleapis.com/v3/projects/{projectId}/metricDescriptors` | `https://www.googleapis.com/auth/monitoring.read` | Requiere acceso de lectura a Monitoring; filtrar descriptores antes de consultar series. [Referencia](https://cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.metricDescriptors/list), [IAM](https://cloud.google.com/monitoring/access-control). |
| Leer series | `GET https://monitoring.googleapis.com/v3/projects/{projectId}/timeSeries` | `https://www.googleapis.com/auth/monitoring.read` | `filter` debe indicar un único tipo de métrica; `interval` y `view` son obligatorios. Paginación con `nextPageToken`; los puntos llegan en orden temporal inverso y hay que ordenarlos para el contrato. [Referencia](https://cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.timeSeries/list). |
| Leer registros | `POST https://logging.googleapis.com/v2/entries:list` | `https://www.googleapis.com/auth/logging.read` | `resourceNames: ["projects/{projectId}"]`, filtro temporal, `orderBy: "timestamp desc"`; paginar incluso si una página llega vacía con `nextPageToken`. Precisa `logging.logEntries.list`; logs privados requieren otro permiso y se excluyen del mínimo. [Referencia](https://cloud.google.com/logging/docs/reference/v2/rest/v2/entries/list), [IAM](https://cloud.google.com/logging/docs/access-control). |

El [flujo OAuth de Google](https://developers.google.com/identity/protocols/oauth2/web-server) usa `https://accounts.google.com/o/oauth2/v2/auth` con `response_type=code`, `state`, `redirect_uri` registrado y `access_type=offline`; el canje y la renovación se hacen en `POST https://oauth2.googleapis.com/token`. Los scopes solicitados no sustituyen permisos IAM: para leer los datos, la persona debe tener acceso apropiado a los proyectos (por ejemplo `roles/monitoring.viewer` y `roles/logging.viewer`). Si la app OAuth externa está en **Testing**, los refresh tokens con estos scopes caducan a los 7 días. [Caducidad](https://developers.google.com/identity/protocols/oauth2).

El scope `cloudplatformprojects.readonly` permite [buscar proyectos de Google Cloud](https://cloud.google.com/resource-manager/reference/rest/v3/projects/search), pero ese listado incluye proyectos que no necesariamente tienen Firebase. Para descubrir **proyectos Firebase** se necesita `firebase.readonly` en la Firebase Management API. El #26 debe ajustar su lista de scopes o justificar un segundo listado. La [cuota documentada de `entries.list`](https://cloud.google.com/logging/quotas) es 60 solicitudes/minuto por proyecto y por usuario; usar ventanas cortas, paginación y retroceso ante `429`.

## Recomendación

1. Implementar #25 por la Management API y pedir solo `projects:read` y `analytics:read`, siempre que la OAuth App disponga de acceso limitado. Mantener el token y `state` fuera de las respuestas públicas, cifrar el refresh token y validar los proyectos concedidos. No pedir ni almacenar llaves Secret o `service_role` para leer métricas.
2. Antes de prometer métricas Supabase en la demo, comprobar con un proyecto de prueba el plan, `GET /v1/projects`, métricas y logs usando un token OAuth real. Si el plan no ofrece métricas, mostrar solo los datos que respondan realmente y etiquetar cualquier estimación según `provenance`.
3. Ajustar #26 para solicitar `firebase.readonly`, `monitoring.read` y `logging.read`, con `access_type=offline`. Probar proyecto visible, permisos IAM y caducidad del token. No solicitar scopes de escritura ni logs privados para el caso inicial.

## Qué cambia en el producto

- Se actualizan los datos estables y pendientes de verificación en `docs/knowledge/proveedores.md`.
- #25 y #26 ya existen; el hallazgo sobre `firebase.readonly` debe reflejarse en #26 antes de implementar su OAuth.
- No se cambia `contract/openapi.yaml`. El mapeo a `Service`, `MetricDescriptor`, `Series` y `LogEntry` queda en los conectores.
