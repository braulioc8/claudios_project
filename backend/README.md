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

## Evaluador de alertas (avance)

Desde la raíz, ejecuta `python -m unittest discover -s backend/functions/alerts/tests -v`.
La función pura `evaluate_rules` recibe reglas, series, hora y si cada marca de tiempo representa el
inicio o el fin de su período. Solo evalúa períodos completos de la misma duración que la ventana;
reporta datos ausentes, ambiguos o inválidos y objetivos de costo como no disponibles. Su resultado
incluye la procedencia de la serie. Genera eventos al entrar en alerta o recuperarse, sin repetirlos mientras el estado no cambie.
La integración debe conservar el estado por regla y origen, usar la misma hora lógica en los
reintentos y guardar estado y eventos de forma atómica. El envío requiere reintentos recuperables;
todavía no hay almacenamiento ni notificaciones. La entrada numérica usa tipos JSON (`int` o
`float`); los valores `Decimal` deben convertirse explícitamente en el adaptador.

## Preparación de integración de alertas

`backend/functions/alerts/integration.py` coordina una evaluación con interfaces para leer reglas,
consultar métricas, guardar resultados e informar cada evaluación. Cada regla lleva un ámbito y una revisión; el almacenamiento
separa los estados por ámbito, regla y origen. La operación de guardado debe comprobar las revisiones
de regla y estado, guardar el nuevo estado y los eventos, y registrar los avisos pendientes en una
misma transacción. Un conflicto o error debe propagarse para reintento con la misma hora lógica.

Las interfaces aún necesitan adaptadores reales de #10 y #12, un ejecutor programado y un proceso
que envíe los avisos pendientes. Los errores y resultados no evaluables deben hacerse visibles en esa
integración. Una confirmación de SNS perdida puede producir un correo duplicado al reintentar; no se
garantiza entrega exactamente una vez. No hay configuración SAM ni llamadas AWS en esta preparación.

El adaptador de métricas debe comprobar que la conexión pertenece al ámbito de la regla antes de
consultarla. Una revisión nueva de una regla inicia una condición nueva; una evaluación no disponible
no resuelve una alerta anterior. El adaptador de observabilidad debe registrar los resultados no
evaluables y los errores sin incluir secretos. Un reintento puede consultar de nuevo al proveedor antes
de detectar un resultado previamente guardado.
