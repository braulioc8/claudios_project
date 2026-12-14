# Claudios

**Todos tus servicios en la nube, en un solo tablero.** Claudios reúne la salud, las métricas y los registros que
ofrecen AWS, Supabase y Firebase; el costo real por servicio corresponde a AWS. Las alertas por correo y el
asistente de IA siguen en desarrollo y no están disponibles en la demo desplegada.

Proyecto del **Hackathon «AWS desde Cero»** de Código Facilito, Reto 5: Productividad laboral.

> 🚧 En construcción hacia `v0.1.0`, la entrega del 14 de diciembre de 2026. Aquí se agregarán el enlace a la demo
> en línea y el video.

## El problema

La consola de AWS tiene cientos de servicios, cada uno con su página y sus métricas, y los costos viven en otra
parte. Para saber cómo está tu proyecto saltas entre diez pestañas; si además usas Supabase o Firebase, entre tres
proveedores. Te enteras de un error o de una factura alta cuando ya pasó. Estudiantes, desarrolladores y equipos
pequeños pierden tiempo cada día en eso.

## La solución

1. **Conectas una cuenta en un clic.** En AWS, un enlace de CloudFormation crea en tu cuenta un rol de solo lectura:
   nunca pedimos llaves. Supabase y Firebase se conectan con OAuth.
2. **Descubrimiento sin armar paneles a mano.** Detecta los servicios que usas y muestra la salud y las métricas
   principales en español de los tres proveedores y, en AWS, también el gasto del mes por servicio.
3. **Ves todo y fijas lo tuyo.** Cualquier métrica de cualquier servicio está a mano; fijas en tu tablero lo que te
   importa.
4. **Alertas en lenguaje claro.** La versión prevista permite definir reglas sobre métricas o sobre el gasto del mes
   y recibir un correo que explica qué pasó y qué revisar. La integración y la prueba del envío siguen pendientes
   (#31).
5. **Asistente que consulta tu propia API.** La versión prevista permitirá preguntar "¿por qué subió mi factura?"
   o "¿qué falló a las 3 pm?" sobre las cuentas conectadas. El PR del asistente sigue pendiente de desplegar y
   probar (#15).

Cada dato muestra de dónde viene (real, estimado o de demostración) y cuándo se obtuvo.

## Cómo usamos AWS

| Servicio | Para qué |
|---|---|
| AWS Amplify Hosting | Publica el tablero |
| Amazon API Gateway + AWS Lambda | API y conectores; faltan integrar y probar el evaluador de alertas (#31), el simulador (#32) y el asistente (#15) |
| Amazon CloudWatch | Fuente de las métricas, alarmas y registros de las cuentas conectadas |
| AWS Cost Explorer | Costo por servicio |
| AWS IAM + AWS STS + AWS CloudFormation | Conexión de cuentas con un rol de solo lectura, sin llaves |
| Amazon S3 | Aloja la plantilla `connect-role.yaml` en el bucket de despliegue (`infra/README.md`) |
| Amazon DynamoDB | Conexiones, reglas, tableros y caché; el estado de alertas depende de #31 |
| Amazon EventBridge Scheduler | El evaluador periódico está pendiente de integrar y desplegar (#31) |
| Amazon SNS | El tema existe en la plantilla; faltan configurar y confirmar el correo de alertas (#31) |
| AWS Secrets Manager | Guarda cifrados tokens OAuth; faltan configurar y probar las credenciales del proveedor (#14) |
| Amazon Bedrock | El asistente está pendiente de despliegue y prueba (#15) |
| AWS SAM | Toda la infraestructura como código |

La arquitectura completa está en [`docs/PLAN.md`](docs/PLAN.md#2-arquitectura).

## Estructura del repositorio

```
apps/web/        el tablero (React + TypeScript)
backend/         API, conectores, catálogo, alertas, simulador y asistente (Python en Lambda)
infra/           infraestructura como código (AWS SAM y la plantilla del rol de solo lectura)
contract/        el formato de datos entre backend y tablero, con datos de ejemplo
docs/            plan, proceso, decisiones, base de conocimiento e investigaciones
changes/         una nota de cambio por rama
scripts/, .github/   etiquetas, plantillas, checks y automatizaciones del flujo de trabajo
```

## Para el equipo y sus agentes

- [`AGENTS.md`](AGENTS.md): la entrada para cualquier agente de IA y para cualquier persona. Empieza aquí.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): cómo se abre, se toma, se entrega y se cierra un issue.
- [`docs/PLAN.md`](docs/PLAN.md): qué construimos, roles, alcance y guion de la demo.
- [`docs/knowledge/competencia.md`](docs/knowledge/competencia.md): el reto y las reglas del concurso.

## Equipo

[@braulioc8](https://github.com/braulioc8), [@danielife05](https://github.com/danielife05), [@sebastiax-dev](https://github.com/sebastiax-dev) y [@alexanderkholodov1](https://github.com/alexanderkholodov1).
