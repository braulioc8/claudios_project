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
