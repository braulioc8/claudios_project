# infra/: infraestructura como código

| Archivo | Qué es | Rol dueño |
|---|---|---|
| `template.yaml` | Pila de AWS SAM: API Gateway, Lambda `api`, dos tablas DynamoDB (datos y caché) y el tema SNS de alertas | Plataforma |
| `build.py` | Arma el paquete de las Lambdas (`infra/build/`); reemplaza a `sam build` y no necesita Docker ni Python 3.12 | Plataforma |
| `connect-role.yaml` | Plantilla de CloudFormation del rol de solo lectura que el usuario crea en su cuenta (decisión 0003) | Conexiones |

Cada integrante puede desplegar su propia copia para probar sin pisar a nadie:

```bash
cd infra
python3 build.py
export CLAUDIOS_KEY=$(openssl rand -hex 24)   # guárdala: es la clave del equipo, nunca va al repositorio
sam deploy --template-file template.yaml --stack-name claudios-<tu-nombre> --region us-east-2 \
  --resolve-s3 --capabilities CAPABILITY_IAM --parameter-overrides "WriteKey=$CLAUDIOS_KEY"
```

- Desde tu máquina agrega `--profile <tu-perfil>`. Sin nada instalado, sirve **AWS CloudShell** (consola de AWS, región
  us-east-2), que ya trae SAM y tus permisos: clona el repositorio, cambia a la rama y corre lo de arriba.
- Para recibir alertas agrega `"AlertEmail=<correo>"` a `--parameter-overrides` y confirma el correo que llega.
- Al terminar, `ApiUrl` es el valor de `VITE_API_URL`. Compruébala con `curl <ApiUrl>/services`.
- Para poder conectar cuentas de AWS, sube la plantilla del rol a un bucket S3 y agrega su dirección a
  `--parameter-overrides` como `"ConnectTemplateUrl=https://<bucket>.s3.us-east-2.amazonaws.com/connect-role.yaml"`:
  `aws s3 cp connect-role.yaml s3://<bucket>/connect-role.yaml`. Para conectar la misma cuenta dueña del bucket debería
  bastar un objeto privado (falta comprobarlo); para cuentas ajenas el objeto tiene que ser de lectura pública.
- Después de registrar la cuenta mediante `POST /connections/aws`, configura `PublicAwsConnectionId` con el `id`
  devuelto por esa operación y actualiza la pila. No uses el ID de cuenta AWS; el parámetro selecciona una conexión
  concreta y evita publicar otras cuentas conectadas.
- Para poder conectar **Supabase y Firebase**, crea una aplicación OAuth en cada uno y agrega sus datos:

  | | Supabase | Firebase |
  |---|---|---|
  | Dónde se crea | Organización → OAuth Apps | Google Cloud → APIs y servicios → Credenciales → ID de cliente OAuth (aplicación web) |
  | Dirección de retorno | `<ApiUrl>/connections/supabase/callback` | `<ApiUrl>/connections/firebase/callback` |
  | Permisos | Lectura de Projects y de Analytics | `firebase.readonly`, `monitoring.read` y `logging.read` |
  | Parámetros | `SupabaseClientId`, `SupabaseClientSecretArn` | `FirebaseClientId`, `FirebaseClientSecret` |
  | Si hay varios proyectos | `SupabaseProject=<ref>` | `FirebaseProject=<id>` |

  En Google, activa las API de Firebase Management, Cloud Monitoring y Cloud Logging, y agrega como usuario de prueba la
  cuenta que va a autorizar. `DashboardUrl=<dirección del tablero>` hace que la persona vuelva a él al terminar.
- Para Supabase, crea en Secrets Manager de la misma cuenta y región un secreto `claudios/oauth-clients/supabase/demo`
  cuyo valor sea únicamente el client secret de la OAuth App. Configura `SupabaseClientSecretArn` con su ARN; la pila
  entrega solo ese ARN a las Lambdas y les concede `secretsmanager:GetSecretValue` para ese ARN, condicionado a las
  funciones API y evaluadora. Guarda el secreto fuera de `claudios/supabase/demo/*`, que el runtime reserva para los
  tokens de conexión. Configura `SupabaseClientId` y `SupabaseClientSecretArn` juntos; la plantilla rechaza una
  configuración parcial. No pases el secreto como parámetro de CloudFormation ni como variable de entorno. En
  desarrollo local se puede usar `SUPABASE_CLIENT_SECRET` en un `.env` ignorado por Git.
- **Lecturas públicas:** cualquiera que tenga la URL puede consultar servicios, métricas, costos del mes y registros
  únicamente de la conexión AWS indicada por `PublicAwsConnectionId`. Si el parámetro queda vacío, las cuentas reales
  no se muestran a lectores anónimos. Pedir explícitamente otra conexión devuelve `401`. Supabase y Firebase solo se
  devuelven en lecturas con la clave del equipo; no conectes proyectos ajenos a una demo pública hasta que exista
  autenticación de usuario.
- El asistente usa Amazon Bedrock y se puede preguntar sin clave. `"CopilotDailyQuestions=<n>"` limita las preguntas por día
  entre todos (200 si no se indica; 0 lo apaga).
- Leer es público. Todo lo que cambia algo exige la clave en el encabezado `x-claudios-key`.

La copia pública de la demo es una sola, `claudios-demo`, y la despliega el rol Plataforma desde la rama del hito.
Los permisos de cada Lambda son los mínimos que necesita. Borra tu pila cuando ya no la uses
(`sam delete --stack-name claudios-<tu-nombre>`) para no generar costos.

La plantilla `connect-role.yaml` acepta el ARN del rol concreto de la aplicación y un `ExternalId`
único. Incluye permisos de consulta y excluye `logs:StopQuery`: aunque AWS lo clasifica como lectura,
podría detener una consulta en curso de la cuenta conectada. Esta diferencia respecto a la propuesta
#28 requiere revisión con el responsable de Conexiones. La plantilla y la política de sesión no se
han validado aún mediante despliegue real.

## Sin gastar dinero

Despliega solo en una cuenta de AWS con el **plan Free**: según AWS no genera cobros mientras no se pase al plan Paid ni
se activen servicios de pago; el uso se descuenta de los créditos. Compruébalo antes de desplegar; `accountPlanType`
debe decir `FREE`:

```bash
aws freetier get-account-plan-state --region us-east-1
```

- Si se acaban los créditos, AWS suspende la cuenta: conviene revisar el saldo antes de la demo.
- No unas esa cuenta a AWS Organizations: la pasa sola al plan Paid.
- En una cuenta Paid no todo es gratis: `GetMetricData` y la API de Cost Explorer (USD 0.01 por consulta) se cobran
  siempre.

Fuentes: [planes](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html),
[preguntas frecuentes](https://aws.amazon.com/free/free-tier-faqs/),
[CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) y
[Cost Explorer](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/), leídas el 13-12-2026.
