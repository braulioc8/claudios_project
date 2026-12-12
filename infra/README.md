# infra/: infraestructura como código

| Archivo | Qué es | Rol dueño |
|---|---|---|
| `template.yaml` | Pila de AWS SAM: API Gateway, Lambdas, DynamoDB, EventBridge Scheduler, SNS, Secrets Manager, Cognito | Plataforma |
| `connect-role.yaml` | Plantilla de CloudFormation del rol de solo lectura que el usuario crea en su cuenta (decisión 0003) | Conexiones |

Cada integrante puede desplegar su propia copia para probar sin pisar a nadie:

```bash
sam build && sam deploy --stack-name claudios-<tu-nombre> --profile <tu-perfil> --region us-east-2
```

La copia pública de la demo es una sola, `claudios-demo`, y la despliega el rol Plataforma desde la rama del hito.
Los permisos de cada Lambda son los mínimos que necesita. Borra tu pila cuando ya no la uses
(`sam delete --stack-name claudios-<tu-nombre>`) para no generar costos.

La plantilla `connect-role.yaml` acepta el ARN del rol concreto de la aplicación y un `ExternalId`
único. Incluye permisos de consulta y excluye `logs:StopQuery`: aunque AWS lo clasifica como lectura,
podría detener una consulta en curso de la cuenta conectada. Esta diferencia respecto a la propuesta
#28 requiere revisión con el responsable de Conexiones. La plantilla y la política de sesión no se
han validado aún mediante despliegue real.
