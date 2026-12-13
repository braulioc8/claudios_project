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

`connectors/supabase/` implementa OAuth 2.0 con PKCE (`S256`) contra la Management API (`projects:read` y `analytics:read`, sin usar el endpoint directo con `service_role`), `state` de un solo uso, validación estricta de `redirect_uri`, persistencia/verificación de `scope` y `project_refs` concedidos y renovación con `refresh_access_token()`. Nota: el acceso granular por proyecto (*scoped access*) figura en *public alpha* (8-dic-2026) y requiere verificar scopes (`analytics:read` vs `analytics_logs_read`) al probar la OAuth App real.

- **Métricas (`query`):** el endpoint Prometheus devuelve una captura puntual (sin rango histórico `from`/`to`), por lo que cada serie devuelve un único punto fechado con `fetchedAt` y hace como máximo 1 scrape por proyecto (límite de 10 req/min); además, Metrics no está incluido en Free (verificado con errores `402`/`403`).
- **Logs (`logs`):** usa SQL fijo y acotado (`LIMIT 500`) con ventana máxima de 24 horas, verifica el campo `error` dentro de respuestas HTTP 200 y redacta secretos/correos.
- **Costos (`costs`):** devuelve `[]` por defecto si no se configura tarifa verificada de plan; si se configura `plan_monthly_usd`, emite la tarifa base marcada como `estimated` (sin incluir excedentes por uso).

```bash
PYTHONPATH=. python -m unittest discover -s backend/connectors/supabase/tests -v
```
