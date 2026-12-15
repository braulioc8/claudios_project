# Claudios

**Todos tus servicios en la nube, en un solo tablero.** Claudios reúne la salud, las métricas y los registros de AWS,
Supabase y Firebase, y en AWS también el costo de cada servicio. Te avisa por correo cuando algo falla y un asistente de
IA te ayuda a entender qué pasó.

Proyecto del **Hackathon «AWS desde Cero»** de Código Facilito, Reto 5: Productividad laboral. Construido del 11 al 14
de diciembre de 2026.

| | |
|---|---|
| **Demo en línea** | <https://v0-0-0-toward-v0-1-0.d3n9ztdf6mm4bv.amplifyapp.com> (AWS Amplify Hosting) |
| **Video de presentación (5 min)** | <https://youtu.be/xVle8QYRHXY> |

La demo se abre sin iniciar sesión y muestra datos reales de una cuenta de AWS, un proyecto de Supabase y uno de
Firebase. Las acciones que escriben (conectar cuentas, crear reglas, fijar métricas y simular incidentes) piden la
clave del equipo para que nadie altere la demo; el video las muestra funcionando.

## El problema

La consola de AWS tiene cientos de servicios, cada uno con su página y sus métricas, y los costos viven en otra
parte. Para saber cómo está tu proyecto saltas entre diez pestañas; si además usas Supabase o Firebase, entre tres
proveedores. Te enteras de un error o de una factura alta cuando ya pasó. Estudiantes, desarrolladores y equipos
pequeños pierden tiempo cada día en eso.

## La solución

1. **Conectas tus cuentas sin entregar llaves.** En AWS, un enlace de CloudFormation crea en tu cuenta un rol de solo
   lectura con un ExternalId único, que Claudios asume con STS. Supabase y Firebase se conectan con OAuth, también de
   solo lectura, y sus tokens se guardan cifrados en Secrets Manager.
2. **Ves lo que usas sin armar paneles a mano.** Claudios detecta tus servicios y muestra su salud y sus métricas
   principales con nombres claros en español. En AWS, también el gasto del mes por servicio.
3. **Fijas lo tuyo.** Consultas las métricas de cada servicio y fijas en tu tablero las que te importan.
4. **Recibes alertas en lenguaje claro.** Defines reglas sobre una métrica o sobre el gasto del mes. EventBridge las
   evalúa cada minuto y SNS te envía un correo que dice qué pasó. Un botón simula un incidente real y controlado en
   nuestra propia cuenta para ver el recorrido completo.
5. **Le preguntas al asistente.** «¿Hubo errores hoy?» o «¿qué servicios de Supabase y Firebase uso?». Amazon Bedrock
   responde consultando los datos de tus cuentas conectadas, sin cambiar nada en ellas.

Cada dato muestra de dónde viene (real, estimado o de demostración) y cuándo se obtuvo. Un dato de demostración nunca
se presenta como real.

**Estado al 14 de diciembre de 2026.** Todo lo anterior funciona en la demo con cuentas reales. Una limitación de
Google: el proyecto de Firebase conectado está en el plan gratuito Spark, y Cloud Monitoring no entrega sus series de
tiempo sin un proyecto con facturación; Claudios muestra sus servicios, métricas disponibles y registros, y marca las
gráficas como «sin dato» en lugar de inventarlas.

## Arquitectura

```mermaid
flowchart LR
  U[Usuario] --> A[AWS Amplify Hosting<br>tablero React]
  A --> G[Amazon API Gateway]
  G --> L[AWS Lambda «api»<br>conectores · asistente · simulador]
  L --> D[(Amazon DynamoDB<br>conexiones · reglas · alertas · caché)]
  L --> SM[AWS Secrets Manager<br>tokens OAuth]
  L --> B[Amazon Bedrock<br>Nova Lite]
  L -- STS AssumeRole --> R[Cuenta AWS del usuario<br>rol de solo lectura]
  R --> CW[CloudWatch · Cost Explorer]
  L -- OAuth --> X[Supabase · Firebase<br>APIs de solo lectura]
  E[Amazon EventBridge<br>cada minuto] --> LA[AWS Lambda «alerts»]
  LA --> D
  LA --> SNS[Amazon SNS<br>correo]
  L --> C[AWS Lambda «chaos»<br>incidente controlado]
```

El detalle, con las decisiones de diseño, está en [`docs/PLAN.md`](docs/PLAN.md#2-arquitectura) y
[`docs/decisions/`](docs/decisions/).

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
| Amazon Bedrock | El modelo del asistente de IA (Converse con herramientas) |
| AWS SAM | Toda la infraestructura como código |

## Por qué es eficiente

- **Consulta en vivo con caché corta**, en lugar de copiar series de tiempo a una base propia: menos almacenamiento y
  datos siempre frescos.
- **Costos en caché**: cada consulta a Cost Explorer cuesta US$0.01, así que se guarda en DynamoDB.
- **Un solo conector para AWS**: descubre cualquier servicio que publique métricas en CloudWatch; agregar uno al
  catálogo es editar un archivo.
- **Serverless de punta a punta**: escala solo y casi no cuesta cuando no se usa. Según Cost Explorer, la demo lleva
  US$0.00 en diciembre.

## Pruébalo o despliégalo

- **Sin instalar nada:** abre la demo en línea.
- **El tablero en tu máquina:** [`apps/web/README.md`](apps/web/README.md).
- **El backend en tu cuenta de AWS** (SAM): [`infra/README.md`](infra/README.md) y [`backend/README.md`](backend/README.md).
- **El contrato entre backend y tablero:** [`contract/openapi.yaml`](contract/openapi.yaml).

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

## Cómo trabajamos

Cuatro personas, cada una con su propio agente de IA, con las mismas reglas escritas en el repositorio:

- [`AGENTS.md`](AGENTS.md): la entrada para cualquier agente de IA y para cualquier persona.
- [`CONTRIBUTING.md`](CONTRIBUTING.md): un issue y una rama por tarea, avances registrados para que cualquiera retome.
- [`contract/`](contract/): un contrato OpenAPI único, para que tablero y backend avanzaran en paralelo.
- [`.github/workflows/checks.yml`](.github/workflows/checks.yml): cada pull request pasa por pruebas y validaciones.

En cuatro días: más de 45 pull requests fusionados, casi 40 issues y más de 450 pruebas automáticas.

## Equipo

| Persona | GitHub | Qué construyó |
|---|---|---|
| Daniel Flores | [@danielife05](https://github.com/danielife05) | El tablero: todas las pantallas, en React y TypeScript |
| Braulio Cajas | [@braulioc8](https://github.com/braulioc8) | Las conexiones con AWS, Supabase y Firebase: servicios, métricas y costos |
| Sebastián Aguirre | [@sebastiax-dev](https://github.com/sebastiax-dev) | Las alertas, el evaluador, los correos, el simulador y el despliegue |
| Alexander Kholodov | [@alexanderkholodov1](https://github.com/alexanderkholodov1) | La plataforma, la API, el asistente con Bedrock y la integración |
