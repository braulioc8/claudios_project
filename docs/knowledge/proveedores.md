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
| AWS MCP Server, conexión y regiones: dos formas de conectar, OAuth (política `AWSMCPSignInOAuthAccessPolicy`) o SigV4 con un proxy MCP (varias cuentas y modo de solo lectura). Regiones con endpoint (guía de usuario, 12-12-2026): us-east-1, us-west-2, ap-southeast-1, ap-southeast-2, ap-northeast-1, eu-central-1, eu-west-1 y eu-west-2. **No incluye us-east-2**, donde desplegamos (decisión 0004); si desde otra región puede consultar recursos de us-east-2, no se ha comprobado. Sin costo adicional. | documentado | https://docs.aws.amazon.com/agent-toolkit/latest/userguide/getting-started-aws-mcp-server.html · `docs/research/criterios-jurado-y-toolkit.md` |
| Permisos IAM mínimos de solo lectura (11 acciones, sin usar `CloudWatchReadOnlyAccess`): `cloudwatch:ListMetrics`, `cloudwatch:GetMetricData`, `cloudwatch:DescribeAlarms`, `cloudwatch:DescribeAlarmsForMetric`, `logs:DescribeLogGroups`, `logs:FilterLogEvents`, `logs:StartQuery`, `logs:GetQueryResults`, `ce:GetCostAndUsage`, `ce:GetCostForecast`, `iam:ListAccountAliases` (excluye `logs:StopQuery` para no detener consultas activas de la cuenta conectada). Ver detalle en `docs/research/aws-readonly-role.md`. | documentado | https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatch.html |
| CloudFormation quick-create: usa `#/stacks/create/review?templateURL=<S3_URL>&stackName=...&param_<Nombre>=<Valor>`; `templateURL` debe apuntar a Amazon S3 y los parámetros pasados en la URL no pueden usar `NoEcho: true`. | documentado | https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stacks-quick-create-links.html |

## Supabase

| Dato | Estado | Fuente |
|---|---|---|
| Metrics API: cada proyecto alojado expone unas 200 métricas de Postgres en formato Prometheus en `https://<ref>.supabase.co/customer/v1/privileged/metrics`, con autenticación básica (`service_role` y una llave secreta). Se consulta cada minuto. Parte de la documentación aún la llama beta. | documentado | https://supabase.com/docs/guides/telemetry/metrics |
| OAuth para apps de terceros: una OAuth App de la organización; autorización en `https://api.supabase.com/v1/oauth/authorize` y token en `https://api.supabase.com/v1/oauth/token`. La Management API (`https://api.supabase.com/v1`) lista proyectos y expone analítica (`/v1/projects/{ref}/analytics/endpoints/...`: registros, conteo de peticiones). Nombres exactos de endpoints y permisos por verificar. | por verificar | propuesta de otra IA; confirmar en https://supabase.com/docs/reference/api |

## Firebase y Google Cloud

| Dato | Estado | Fuente |
|---|---|---|
| Las métricas de Firebase (Firestore, Functions, Hosting…) están en Cloud Monitoring (`monitoring.googleapis.com/v3/projects/{id}/timeSeries`) y los errores en Cloud Logging (`logging.googleapis.com/v2/entries:list`). | por verificar | https://cloud.google.com/monitoring/api/v3 |
| Conexión con OAuth de Google: un OAuth Client en modo Testing (no requiere revisión de Google para usuarios de prueba), permisos `monitoring.read`, `logging.read` y `cloudplatformprojects.readonly`, con `access_type=offline` para recibir un refresh token. | por verificar | https://developers.google.com/identity/protocols/oauth2/web-server |
| Los costos llegan por la exportación de facturación a BigQuery, sin garantía de demora; los precios se exportan una vez al día. Por eso los costos de Firebase se muestran como `estimated`. | documentado | https://cloud.google.com/billing/docs/how-to/export-data-bigquery-tables |
