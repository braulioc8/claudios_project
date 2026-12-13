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

## Instalar y probar

Requiere Python 3.12 (`pytest`, `pyyaml` y `jsonschema` para validar contra `contract/openapi.yaml`):

```bash
pip install pytest pyyaml jsonschema
PYTHONPATH=. pytest backend/catalog/tests -v
```

Notas del catálogo (`backend/catalog/`):
- Los `suggestedAlert` son valores sugeridos iniciales a cruzar con la investigación `#5`.
- `AWS/CloudFront` publica sus métricas en `us-east-1` (a considerar en `#22` cuando el conector usa `us-east-2` por defecto).
- `resolve_billing_service_key` conserva sin traducir los nombres de facturación sin alias (según `CostItem.service` en el contrato; `#23` decide filtrado o agrupación adicional).

## Conector Supabase

`connectors/supabase/` implementa OAuth 2.0 con PKCE (`S256`) contra la Management API (sin usar el endpoint directo con `service_role`):

- **OAuth, `state` compartido y scopes:** `DynamoDBOAuthStateStore` guarda `state` + `code_verifier` con TTL y consumo atómico en DynamoDB (`pk`/`ttl` compartido con `#10`); `InMemoryOAuthStateStore` es solo para pruebas locales y no debe usarse entre instancias Lambda. `handle_callback()` valida `redirect_uri`, consume `state` incluso ante `access_denied`, exige el grant de `projects:read` y `analytics:read` (`REQUIRED_OAUTH_SCOPES`) y respeta `project_refs`. Nota: `analytics_logs_read` aplica solo a tokens de permisos finos (*fine-grained*), no es un scope OAuth equivalente; además, *scoped access* sigue en *public alpha* (8-dic-2026) y falta validarlo con una OAuth App real.
- **Métricas (`query`):** el endpoint Prometheus devuelve una captura puntual (sin rango histórico `from`/`to`), por lo que cada serie incluye un único punto fechado con `fetchedAt` cuando `fetchedAt` cae dentro de `[from_dt, to_dt]` (si la ventana pedida queda fuera, devuelve `points: []` sin emitir puntos fuera de rango ni gastar scrape), falla con `malformed_payload` si no hay ninguna muestra válida y hace máximo 1 scrape por proyecto por llamada. Metrics no está incluido en el plan Free (`402`/`403`).
- **Logs (`logs`):** consulta la tabla unificada `logs` (`FROM logs WHERE source ...`) seleccionando `severity_text`, acotada a `<= 24 h` y `LIMIT 500`; falla explícitamente ante `error` en HTTP 200 o `result` ausente/`null`, y redacta secretos/correos.
- **Costos (`costs`):** devuelve `[]` por defecto; solo emite `estimated` si se configura explícitamente `plan_monthly_usd` (tarifa base, sin excedentes).
- **Integración con Plataforma (`#10`):** al integrar las rutas reales, `#10` debe inyectar `DynamoDBOAuthStateStore` (tabla caché `pk`/`ttl`), invocar `refresh_access_token()` al expirar el token o recibir `SupabaseApiError(code="unauthorized")`, y cachear con TTL entre peticiones para respetar el límite global de 10 scrapes/min por proyecto.

```bash
PYTHONPATH=. python -m unittest discover -s backend/connectors/supabase/tests -v
```
