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
   nunca pedimos llaves. Supabase y Firebase se conectan con OAuth.
2. **El tablero se arma solo.** Descubre los servicios que realmente usas y muestra, para cada uno, las métricas que
   importan con nombres claros, su salud y lo que llevas gastado en el mes.
3. **Ves todo y fijas lo tuyo.** Cualquier métrica de cualquier servicio está a mano; fijas en tu tablero lo que te
   importa.
4. **Alertas en lenguaje claro.** Defines reglas sobre cualquier métrica o sobre el gasto del mes y te llega un correo
   que dice qué pasó y qué revisar.
5. **Un asistente que entiende tu cuenta.** Preguntas "¿por qué subió mi factura?" o "¿qué falló a las 3 pm?".

Cada dato muestra de dónde viene (real, estimado o de demostración) y cuándo se obtuvo.

## Cómo usamos AWS

| Servicio | Para qué | Estado en `v0.1.0` |
|---|---|---|
| AWS Amplify Hosting | Publica el tablero (`#50`) | Desplegado (`apps/web`) |
| Amazon API Gateway + AWS Lambda | La API HTTP (`ANY /{proxy+}`) y conectores | Desplegado (`infra/template.yaml`) |
| Amazon CloudWatch | Fuente de métricas, alarmas y registros de cuentas AWS | Desplegado (`#22`, `#43`, `#49`) |
| AWS Cost Explorer | Costo por servicio | Desplegado (`#23`, `#49`) |
| AWS IAM + AWS STS + AWS CloudFormation | Conexión de cuentas con rol de solo lectura (`connect-role.yaml`) | Desplegado (`#20`, `#49`) |
| Amazon S3 | Aloja la plantilla `connect-role.yaml` y el paquete de despliegue | Desplegado (`infra/template.yaml`) |
| Amazon DynamoDB | Conexiones, reglas, alertas, tableros y caché TTL (`AppTable` + `CacheTable`) | Desplegado (`infra/template.yaml`) |
| Amazon SNS | Envía los correos de alerta (`AlertTopic`) | Desplegado (`infra/template.yaml`) |
| Amazon EventBridge Scheduler | Evalúa las alertas cada minuto (`#31`) | En integración (`#31`) |
| AWS Secrets Manager | Guarda cifrados los tokens OAuth de Supabase y Google (`#14`) | En integración (`#14`) |
| Amazon Bedrock | El asistente de IA (`#15`) | En integración (`#15`) |
| AWS SAM | Toda la infraestructura como código | Desplegado (`infra/template.yaml`) |

> Se retiró **Amazon Cognito** del alcance `v0.1.0`: las lecturas de la demo son públicas y las rutas que modifican estado se protegen con la clave compartida en `x-claudios-key`. Al cierre del hito (`#16`), cualquier servicio que siga sin desplegarse en la demo en vivo se retirará de esta tabla y del guion del video.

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
