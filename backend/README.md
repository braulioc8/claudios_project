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

## Conector Firebase

`connectors/firebase/` implementa OAuth 2.0 de Google con PKCE (`S256`) y `access_type=offline`, descubrimiento de servicios en Firebase Management API + Cloud Monitoring, series temporales en Cloud Monitoring y lectura redactada de logs en Cloud Logging:

- **OAuth y scopes mínimos (`auth.py`):** solicita exactamente `firebase.readonly` (para listar proyectos Firebase activos), `monitoring.read` y `logging.read` (sin `cloudplatformprojects.readonly` ni scopes de escritura). Usa `DynamoDBOAuthStateStore` (`pk`/`ttl` compatible con `#10`, con consumo atómico en callback; `InMemoryOAuthStateStore` es solo para pruebas locales) y guarda tokens en `SecretsManagerTokenStore` (`claudios/firebase/`).
- **Caducidad de 7 días en modo Testing:** si el OAuth Client sigue en Testing y `refresh_access_token()` falla (`invalid_grant` / `401`), lanza `FirebaseAuthError(code="token_expired")` y `mark_connection_error()` devuelve la `Connection` con `status = "error"` y mensaje claro sin exponer secretos.
- **Métricas (`query`):** consulta `projects.timeSeries/list` con `view=FULL`, escapando etiquetas, paginando por `nextPageToken` y **ordenando los puntos cronológicamente ascendente** (revirtiendo el orden descendente de Cloud Monitoring).
- **Logs (`logs`):** consulta `entries:list` paginando con `nextPageToken` incluso cuando una página llega vacía con token siguiente, acotado al límite de 60 req/min y redactando secretos/correos (`backend.shared.redaction.redact_message` o fallback equivalente).

```bash
PYTHONPATH=. python -m unittest discover -s backend/connectors/firebase/tests -v
```
