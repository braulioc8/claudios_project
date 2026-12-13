# Proveedores: lo que sabemos de sus APIs

Datos estables que el producto usa. Cada dato dice su fuente y si alguien del equipo ya lo **verificó** en la
práctica (lo corrió y vio el resultado) o solo está **documentado** (leído en una fuente). Una investigación
(`docs/research/`) que confirme o corrija un dato lo actualiza aquí.

## AWS

| Dato | Estado | Fuente |
|---|---|---|
| Casi todos los servicios publican métricas en CloudWatch, cada uno en un espacio `AWS/<Servicio>`. `ListMetrics` descubre las métricas de una cuenta (con `RecentlyActive=PT3H`, solo las activas en las últimas 3 horas) y `GetMetricData` trae sus series. | documentado | https://docs.aws.amazon.com/AmazonCloudWatch/latest/APIReference/API_ListMetrics.html |
| `GetMetricData` cuesta USD 0.01 por cada 1 000 métricas pedidas y no entra en la capa gratuita de API. | documentado | https://aws.amazon.com/cloudwatch/pricing/ |
| Las métricas son por región: hay que consultar cada región que use la cuenta. | documentado | https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch_concepts.html |
| Cost Explorer (`GetCostAndUsage`, agrupable por `SERVICE`) cuesta USD 0.01 por consulta; se guarda en caché. Su endpoint es `us-east-1`. | documentado | https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/ |
| Acceso a otra cuenta sin llaves: un rol IAM de solo lectura que confía en nuestra cuenta con condición `sts:ExternalId`, creado con un enlace de CloudFormation "quick-create"; nuestra Lambda lo asume con STS `AssumeRole`. | documentado | https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_common-scenarios_third-party.html |
| AWS MCP Server: servidor administrado que conecta agentes de IA a una cuenta de AWS; disponible desde mayo de 2026, parte del Agent Toolkit for AWS; acceso con AWS Sign-In por OAuth desde julio de 2026. Candidato al "toolkit de integración" del reto. | documentado | https://aws.amazon.com/blogs/aws/the-aws-mcp-server-is-now-generally-available |

## Supabase

| Dato | Estado | Fuente |
|---|---|---|
| Una OAuth App autoriza en `https://api.supabase.com/v1/oauth/authorize`; canje y renovación en `POST https://api.supabase.com/v1/oauth/token`. El changelog del 8-dic-2026 anuncia el acceso limitado como public alpha, pero las guías operativas aún lo llaman private beta; la disponibilidad se concede por app y debe comprobarse en la nuestra. `state`, PKCE y `redirect_uri` exacto protegen el flujo. | documentado; disponibilidad en nuestra app por verificar | https://supabase.com/changelog/scoped-access-oauth-apps-public-alpha ; https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration |
| `GET https://api.supabase.com/v1/projects` lista proyectos concedidos con scope OAuth `projects:read`. | documentado; prueba OAuth pendiente | https://supabase.com/docs/reference/api/v1-list-all-projects |
| `GET https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/metrics` entrega métricas Prometheus con scope OAuth `analytics:read`; la guía recomienda una lectura/minuto y documenta un límite predeterminado de 10/minuto por usuario y proyecto. La referencia también enumera `analytics_logs_read` para tokens de permisos finos; confirmar qué concesión aplica a la OAuth App. La Metrics API está en beta. | documentado; disponibilidad en el plan y prueba OAuth pendientes | https://supabase.com/docs/guides/observability/metrics ; https://supabase.com/docs/reference/api/v1-scrape-project-metrics |
| El endpoint directo `https://{ref}.supabase.co/customer/v1/privileged/metrics` exige una llave Secret o `service_role` como contraseña Basic, no acepta OAuth y evita RLS; no usarlo para el conector de solo lectura. La tabla de precios indica que «Metrics endpoint» no está incluido en Free, sin distinguir las dos vías. | documentado; alcance exacto del precio por verificar | https://supabase.com/docs/guides/observability/metrics ; https://supabase.com/pricing |
| `GET https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/logs` consulta la tabla unificada `logs` con SQL de ClickHouse y scope OAuth `analytics:read`; la referencia también enumera `analytics_logs_read` para tokens de permisos finos. Ventana máxima 24 horas. Logs de API y base de datos: retención 1 día Free, 7 Pro, 28 Team. | documentado; prueba OAuth pendiente | https://supabase.com/docs/reference/api/v1-get-project-logs ; https://supabase.com/docs/guides/observability/logs |

## Firebase y Google Cloud

| Dato | Estado | Fuente |
|---|---|---|
| `GET https://firebase.googleapis.com/v1beta1/projects` lista proyectos Firebase accesibles y activos; scope OAuth `firebase.readonly`, con paginación. Para listar solo proyectos Firebase no basta `cloudplatformprojects.readonly`, que consulta proyectos de Google Cloud en general. | documentado; prueba OAuth pendiente | https://firebase.google.com/docs/reference/firebase-management/rest/v1beta1/projects/list ; https://cloud.google.com/resource-manager/reference/rest/v3/projects/search |
| Cloud Monitoring expone `GET /v3/projects/{id}/metricDescriptors` y `GET /v3/projects/{id}/timeSeries`; ambos aceptan scope `monitoring.read`. `timeSeries` exige filtro de un único tipo de métrica, intervalo y vista; los puntos llegan del más reciente al más antiguo. | documentado; prueba OAuth e IAM pendiente | https://cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.metricDescriptors/list ; https://cloud.google.com/monitoring/api/ref_v3/rest/v3/projects.timeSeries/list |
| Cloud Logging expone `POST https://logging.googleapis.com/v2/entries:list` con scope `logging.read`, `resourceNames`, filtro y paginación. El scope no sustituye `logging.logEntries.list` en IAM; los logs privados exigen permiso adicional y quedan fuera del mínimo. | documentado; prueba OAuth e IAM pendiente | https://cloud.google.com/logging/docs/reference/v2/rest/v2/entries/list ; https://cloud.google.com/logging/docs/access-control |
| OAuth de Google: autorización en `https://accounts.google.com/o/oauth2/v2/auth`, canje y renovación en `https://oauth2.googleapis.com/token`, scopes de lectura `firebase.readonly`, `monitoring.read` y `logging.read`; `access_type=offline` pide refresh token. En app externa Testing con esos scopes, el refresh token caduca en 7 días. | documentado; prueba real pendiente | https://developers.google.com/identity/protocols/oauth2/web-server ; https://developers.google.com/identity/protocols/oauth2 |
| Los costos llegan por la exportación de facturación a BigQuery, sin garantía de demora; los precios se exportan una vez al día. Por eso los costos de Firebase se muestran como `estimated`. | documentado | https://cloud.google.com/billing/docs/how-to/export-data-bigquery-tables |
