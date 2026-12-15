# Claudios

**Todos tus servicios en la nube, en un solo tablero.** Claudios reúne la salud, las métricas y los registros de AWS,
Supabase y Firebase, y en AWS también el costo de cada servicio. Te avisa por correo cuando algo falla y un asistente de
IA te ayuda a entender qué pasó.

Proyecto del **Hackathon «AWS desde Cero»** de Código Facilito, Reto 5: Productividad laboral.

**Demo en línea:** <https://v0-0-0-toward-v0-1-0.d3n9ztdf6mm4bv.amplifyapp.com> (publicada con AWS Amplify Hosting).

> 🚧 En construcción hacia `v0.1.0`, la entrega del 14 de diciembre de 2026. Aquí se agregará el video.

## El problema

La consola de AWS tiene cientos de servicios, cada uno con su página y sus métricas, y los costos viven en otra
parte. Para saber cómo está tu proyecto saltas entre diez pestañas; si además usas Supabase o Firebase, entre tres
proveedores. Te enteras de un error o de una factura alta cuando ya pasó. Estudiantes, desarrolladores y equipos
pequeños pierden tiempo cada día en eso.

## La solución

1. **Conectas tus cuentas sin entregar llaves.** En AWS, un enlace de CloudFormation crea en tu cuenta un rol de solo
   lectura. Supabase y Firebase se conectan con OAuth, también de solo lectura.
2. **Ves lo que usas sin armar paneles a mano.** Claudios detecta tus servicios y muestra su salud y sus métricas
   principales con nombres claros en español. En AWS, también el gasto del mes. Las métricas de Supabase dependen de tu
   plan.
3. **Fijas lo tuyo.** Consultas las métricas de cada servicio y fijas en tu tablero las que te importan.
4. **Recibes alertas en lenguaje claro.** Defines reglas sobre una métrica o sobre el gasto del mes. Se evalúan cada
   minuto y te llega un correo que dice qué pasó. Puedes simular un incidente y ver el recorrido completo.
5. **Le preguntas al asistente.** "¿Por qué subió mi factura?" o "¿qué falló a las 3 pm?". Responde consultando los datos
   de tus cuentas.

Cada dato muestra de dónde viene (real, estimado o de demostración) y cuándo se obtuvo.

> **Estado al 14 de diciembre de 2026.** Probado en la demo con una cuenta real de AWS: servicios, métricas, registros,
> simulador y correos de alerta. En puesta a punto: las conexiones reales de Supabase y Firebase, las respuestas del
> asistente y los datos de costos.

## Cómo usamos AWS

| Servicio | Para qué |
|---|---|
| AWS Amplify Hosting | Publica el tablero |
| Amazon API Gateway + AWS Lambda | La API y la lógica de conectores, alertas, simulador y asistente |
| Amazon CloudWatch | Fuente de las métricas, alarmas y registros de las cuentas conectadas |
| AWS Cost Explorer | Costo por servicio |
| AWS IAM + AWS STS + AWS CloudFormation | Conexión de cuentas con un rol de solo lectura, sin llaves |
| Amazon S3 | Aloja la plantilla del rol de solo lectura que abre CloudFormation |
| Amazon DynamoDB | Conexiones, reglas, alertas, tableros y caché |
| Amazon EventBridge | Evalúa las alertas cada minuto |
| Amazon SNS | Envía los correos de alerta |
| AWS Secrets Manager | Guarda cifrados los tokens de Supabase y Google |
| Amazon Bedrock | El modelo del asistente de IA |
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
