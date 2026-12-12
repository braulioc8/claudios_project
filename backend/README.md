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
