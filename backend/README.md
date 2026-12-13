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

## La API (`backend/functions/api/`)

Sirve las rutas de `contract/openapi.yaml`. Los datos de proveedores salen de `contract/fixtures/` (sello `demo`); las
reglas de alerta y el tablero se guardan en DynamoDB, y mientras no haya nada guardado se devuelven los de ejemplo.
Conectar cuentas, simular incidentes y el asistente responden 501 hasta que existan.

```bash
pip install -r backend/requirements.txt pyyaml jsonschema
PYTHONPATH=. python -m unittest discover -s backend/functions/api/tests -v
python -m backend.functions.api.local   # http://localhost:3001, sin AWS; clave de escritura: local
```

Para ver el tablero contra ella: `VITE_API_URL=http://localhost:3001`. Las rutas que cambian algo exigen el encabezado
`x-claudios-key` (401 si falta); sin él, `GET /alert-rules` no muestra los correos de `notify`.
