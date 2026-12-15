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
  | Parámetros | `SupabaseClientId`, `SupabaseClientSecretArn` | `FirebaseClientId`, `FirebaseClientSecretArn` |
  | Si hay varios proyectos | `SupabaseProject=<ref>` | `FirebaseProject=<id>` |

  En Google, activa las API de Firebase Management, Cloud Monitoring y Cloud Logging, y agrega como usuario de prueba la
  cuenta que va a autorizar. `DashboardUrl=<dirección del tablero>` hace que la persona vuelva a él al terminar.
- Para Supabase y Firebase, crea en Secrets Manager de la misma cuenta y región un secreto con el valor únicamente del
  client secret de OAuth: `claudios/oauth-clients/supabase/demo` o `claudios/oauth-clients/firebase/demo`. Configura
  `SupabaseClientSecretArn` o `FirebaseClientSecretArn` con el ARN correspondiente. La pila entrega solo esos ARN a las
  Lambdas y limita `secretsmanager:GetSecretValue` al secreto configurado y a las funciones API y evaluadora. Guarda
  estos secretos fuera de `claudios/supabase/demo/*` y `claudios/firebase/demo/*`, que el runtime reserva para tokens
  de conexión. Configura cada ID y ARN juntos; la plantilla rechaza una configuración parcial. No pases el secreto
  como parámetro de CloudFormation ni como variable de entorno. En desarrollo local se puede usar
  `SUPABASE_CLIENT_SECRET` o `FIREBASE_CLIENT_SECRET` en un `.env` ignorado por Git.
  El paso a paso de Google está en [«Configurar Firebase»](#configurar-firebase-paso-a-paso).
- **Lecturas públicas:** cualquiera que tenga la URL puede consultar servicios, métricas, costos del mes y registros
  de la conexión AWS indicada por `PublicAwsConnectionId`. Si el parámetro queda vacío, esa cuenta no se muestra a
  lectores anónimos. Pedir explícitamente una conexión privada devuelve `401`.
- **Mostrar Supabase y Firebase sin clave:** después de conectarlos, copia sus `id` de
  `curl -H "x-claudios-key: <clave>" <ApiUrl>/connections` y actualiza la pila con
  `"PublicConnectionIds=<id de Supabase>,<id de Firebase>"`, conservando los demás parámetros. Cualquiera verá el nombre
  del proyecto, sus servicios, sus métricas y sus alertas. Sus registros siguen pidiendo la clave, porque pueden traer
  datos de la aplicación. No agregues proyectos ajenos. Para ocultarlos, deja el parámetro vacío.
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

## Configurar Firebase, paso a paso

Hecho el 14-12-2026 en el proyecto de la demo (#71). Se hace con la cuenta de Google dueña del proyecto Firebase y sirve
el plan gratuito (Spark). En la consola de Google Cloud, con ese proyecto elegido:

1. **API:** en «APIs & Services», confirma que estén activas Firebase Management, Cloud Monitoring y Cloud Logging. En el
   proyecto de la demo ya lo estaban.
2. **Pantalla de consentimiento:** «Google Auth Platform» → «Get started». Audiencia «External»; la aplicación queda en
   modo «Testing».
3. **Usuario de prueba:** «Audience» → «Add users» → la cuenta que va a autorizar. Comprueba que aparezca en la lista:
   el primer clic en «Save» puede no guardar.
4. **Permisos:** «Data Access» → «Add or remove scopes» → pega estos tres en «Manually add scopes», pulsa «Add to table»,
   «Update» y después «Save»:
   `https://www.googleapis.com/auth/firebase.readonly`, `https://www.googleapis.com/auth/monitoring.read` y
   `https://www.googleapis.com/auth/logging.read`.
5. **Cliente:** «Clients» → «Create client» → «Web application». En «Authorized redirect URIs» va exactamente
   `<ApiUrl>/connections/firebase/callback`, sin barra final. «Authorized JavaScript origins» queda vacío. Google avisa
   que un cambio puede tardar de cinco minutos a unas horas en aplicarse.
6. **Secreto:** guárdalo como valor de un secreto de AWS Secrets Manager llamado
   `claudios/oauth-clients/firebase/demo`, en la misma cuenta y región de la pila. No lo pongas en un issue, captura,
   repositorio, parámetro de CloudFormation ni variable de entorno.
7. **Despliegue:** actualiza la pila con `FirebaseClientId`, `FirebaseClientSecretArn` (el ARN de Secrets Manager),
   `FirebaseProject` y `DashboardUrl`, y conserva los valores de los demás parámetros.
8. **Conexión:** en el tablero, «Conectar cuentas», escribe la clave del equipo, elige Firebase y acepta el permiso de
   Google con el usuario de prueba.

Para comprobarlo, con la clave del equipo: `GET /services` trae los servicios de Firebase, `POST /metrics/query` trae
series y `GET /logs` trae registros. Un proyecto sin uso no tiene series: genera actividad antes (por ejemplo, documentos
en una colección aparte de Firestore). En modo «Testing» la autorización caduca a los 7 días y hay que volver a conectar.

## Sin gastar dinero

Despliega solo en una cuenta de AWS con el **plan Free**: según AWS no genera cobros mientras no se pase al plan Paid ni
se activen servicios de pago; el uso se descuenta de los créditos. Compruébalo antes de desplegar; `accountPlanType`
debe decir `FREE`:

```bash
aws freetier get-account-plan-state --region us-east-1
```

- Si los créditos se agotan o termina el plazo de seis meses, AWS cierra automáticamente la cuenta y revoca el acceso a recursos y datos. Conserva el contenido durante 90 días; dentro de ese plazo puedes actualizar a Paid para mantener el acceso. Revisa el saldo y la fecha de vencimiento antes de la demo.
- No unas esa cuenta a AWS Organizations: la pasa sola al plan Paid.
- En una cuenta Paid no todo es gratis: `GetMetricData` y la API de Cost Explorer (USD 0.01 por consulta) se cobran
  siempre.

Fuentes: [planes](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html),
[preguntas frecuentes](https://aws.amazon.com/free/free-tier-faqs/),
[CloudWatch](https://aws.amazon.com/cloudwatch/pricing/) y
[Cost Explorer](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/), leídas el 13-12-2026.
