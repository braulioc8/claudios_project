# Claudios

**Todos tus servicios en la nube, en un solo tablero.** Conectas tus cuentas de AWS, Supabase y Firebase y ves cada
servicio que usas con su salud, sus métricas, sus registros y su costo. Las alertas te avisan antes de que algo se
caiga o te cobre de más, y un asistente de IA te explica qué pasó.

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
   nunca pedimos llaves. Supabase y Firebase se conectan con OAuth de lectura.
2. **Descubrimiento sin armar paneles a mano.** Detecta los servicios que usas y muestra, en una sola pantalla, la
   salud y métricas principales en español de los tres proveedores y, en AWS, también el gasto del mes por servicio
   (métricas de Supabase sujetas a disponibilidad del plan).
3. **Ves todo y fijas lo tuyo.** Puedes consultar métricas de cualquier servicio y fijar en el tablero las que te importan.
4. **Alertas en lenguaje claro.** Defines reglas sobre métricas o sobre el gasto del mes y recibes un correo que dice
   qué pasó y qué revisar.
5. **Asistente que consulta tu propia API.** Preguntas "¿por qué subió mi factura?" o "¿qué falló a las 3 pm?" sobre
   los datos reales de tus cuentas conectadas.

Cada dato muestra de dónde viene (real, estimado o de demostración) y cuándo se obtuvo.

## Cómo usamos AWS

| Servicio | Para qué |
|---|---|
| AWS Amplify Hosting | Publica el tablero |
| Amazon API Gateway + AWS Lambda | La API y la lógica de conectores, alertas, simulador y asistente |
| Amazon CloudWatch | Fuente de las métricas, alarmas y registros de las cuentas conectadas |
| AWS Cost Explorer | Costo por servicio |
| AWS IAM + AWS STS + AWS CloudFormation | Conexión de cuentas con un rol de solo lectura, sin llaves |
| Amazon DynamoDB | Conexiones, reglas, alertas, tableros y caché |
| Amazon EventBridge Scheduler | Evalúa las alertas cada minuto |
| Amazon SNS | Envía los correos de alerta |
| AWS Secrets Manager | Guarda cifrados los tokens de Supabase y Google |
| Amazon Bedrock | El asistente de IA |
| Amazon Cognito | Inicio de sesión |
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
