# Permisos mínimos del rol de solo lectura para conectar una cuenta de AWS

Issue: #6 · Autor: @braulioc8 (con agente Gemini 4) · Fecha: 2026-12-12

## Respuesta corta
La investigación original enumeró **11 acciones de solo lectura** para el alcance planeado. Al compararlas con las llamadas que el backend implementa hoy, solo **seis** se usan; el rol conectado debe conceder esas seis y añadir otras únicamente junto con una función que las necesite. El rol confía en nuestra cuenta mediante `sts:ExternalId` y se crea en un clic con un enlace CloudFormation *quick-create* (`#/stacks/create/review`) cuya plantilla `connect-role.yaml` debe alojarse en Amazon S3.

## Evidencia

> Nota: todos los puntos siguientes están **documentados** a partir de la documentación oficial de AWS; la prueba en vivo contra una cuenta AWS queda para el despliegue en `#10` / `#20`.

### 1. Acciones IAM mínimas de solo lectura (política inline)

Para respetar mínimo privilegio (**documentado** en las referencias IAM de CloudWatch, CloudWatch Logs, Cost Explorer e IAM):

| Capacidad en Claudios | Acciones IAM exactas | Recurso | Motivo |
|---|---|---|---|
| Descubrir servicios activos y leer series (`discover`, `query`) | `cloudwatch:ListMetrics`, `cloudwatch:GetMetricData` | `*` | `ListMetrics` y `GetMetricData` operan sobre métricas de la cuenta/región sin ARN de recurso individual |
| Derivar salud (`ok`/`warning`/`alarm`) y mostrar alarmas existentes | `cloudwatch:DescribeAlarms` | `*` | El backend actual usa `DescribeAlarms`; no llama `DescribeAlarmsForMetric` |
| Leer registros recientes y filtrar eventos | `logs:DescribeLogGroups`, `logs:FilterLogEvents` | `*` | Descubrir log groups y consultar eventos recientes; Logs Insights no está implementado |
| Costos actuales por servicio (`CostItem`) | `ce:GetCostAndUsage` | `*` | Consulta mensual por servicio; el backend no consulta pronósticos |

Acciones documentadas en la investigación original pero **no concedidas al runtime actual**: `cloudwatch:DescribeAlarmsForMetric`, `logs:StartQuery`, `logs:GetQueryResults`, `ce:GetCostForecast` e `iam:ListAccountAliases`. Las capacidades de Logs Insights, pronóstico de costos y alias deben implementarse y revisarse antes de añadirlas a la política. `forecast-month` permanece sin soporte en el evaluador actual.

> **Exclusión intencional de `logs:StopQuery`:** aunque AWS clasifica `logs:StopQuery` como operación de solo lectura, permite cancelar consultas activas en la cuenta conectada. Se excluye tanto de `infra/connect-role.yaml` como de la política de sesión STS (alineado con el PR `#34`).

**Por qué descartamos `CloudWatchReadOnlyAccess` (documentado):**
- La política administrada `CloudWatchReadOnlyAccess` sí incluye consultas de Logs Insights (`logs:Get*`, `logs:StartQuery`, `logs:StopQuery`), pero también otorga permisos que Claudios no necesita o que resultan innecesariamente amplios para el jurado (por ejemplo `autoscaling:Describe*`, `sns:List*` o `logs:StopQuery`).
- Además, **no incluye** Cost Explorer (`ce:GetCostAndUsage`), por lo que igualmente requeriría una política adicional.

Fuentes:
- https://docs.aws.amazon.com/aws-managed-policy/latest/reference/CloudWatchReadOnlyAccess.html
- https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatch.html
- https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazoncloudwatchlogs.html
- https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsbillingandcostmanagement.html (Cost Explorer `ce:*`)

### 2. Política de confianza (*Trust Policy*) con `sts:ExternalId`

Para evitar el problema de *confused deputy* en accesos de terceros (**documentado**):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ClaudiosReadOnlyAssumeRole",
      "Effect": "Allow",
      "Principal": {
        "AWS": "<ClaudiosPrincipalArn>"
      },
      "Action": "sts:AssumeRole",
      "Condition": {
        "StringEquals": {
          "sts:ExternalId": "<ExternalId>"
        }
      }
    }
  ]
}
```

- `MaxSessionDuration`: `3600` segundos (1 hora, valor estándar de STS `AssumeRole`).
- Fuente: https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_common-scenarios_third-party.html
- Fuente: https://docs.aws.amazon.com/IAM/latest/UserGuide/confused-deputy.html

### 3. Formato del enlace CloudFormation *quick-create*

Formato oficial (**documentado**):

```text
https://<region>.console.aws.amazon.com/cloudformation/home?region=<region>#/stacks/create/review?templateURL=<S3_URL_ENCODED>&stackName=claudios-readonly-role&param_ExternalId=<EXTERNAL_ID>&param_ClaudiosPrincipalArn=<PRINCIPAL_ARN_ENCODED>
```

Restricciones documentadas de CloudFormation *quick-create*:
1. **`templateURL` debe vivir en Amazon S3** (`https://<bucket>.s3.<region>.amazonaws.com/connect-role.yaml` codificado como URL); CloudFormation rechaza URLs externas como `raw.githubusercontent.com`.
2. **Parámetros `NoEcho: true` no son compatibles con `param_<Nombre>` en la URL**, por lo que `ExternalId` debe declararse con `NoEcho: false` en `infra/connect-role.yaml` (no es un secreto privado sino un identificador único por conexión generado por Claudios).
3. Como el stack crea un recurso `AWS::IAM::Role`, el usuario debe marcar en consola la casilla *"I acknowledge that AWS CloudFormation might create IAM resources"* antes de pulsar *Create stack*, y luego copiar el `RoleArn` desde la pestaña *Outputs*.

Fuente: https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stacks-quick-create-links.html

### 4. Alcance de Cost Explorer en cuentas con AWS Organizations

- **Documentado:** si el rol se crea en una cuenta miembro estándar de AWS Organizations, `ce:GetCostAndUsage` devuelve únicamente los costos de esa cuenta (los costos consolidados de toda la organización solo viven en la cuenta pagadora o en un administrador delegado).

## Recomendación

1. Usar una **política inline única** con las seis acciones que usa el backend actual en `infra/connect-role.yaml` (sin `CloudWatchReadOnlyAccess`, Logs Insights ni acciones de pronóstico no implementadas).
2. Declarar en `infra/connect-role.yaml` los parámetros `ExternalId` (`String`, `NoEcho: false`) y `ClaudiosPrincipalArn` (`String`), y exponer `Outputs.RoleArn` para facilitar el registro en `POST /connections/aws`.
3. Alojar `infra/connect-role.yaml` en un objeto S3 de lectura pública dentro de la pila base (`#10`, rol Plataforma) para que `start_connect()` construya el enlace `#/stacks/create/review` válido.

## Qué cambia en el producto

- La investigación distingue las acciones planeadas de las que usa el runtime y documenta las reglas del enlace *quick-create* en `docs/knowledge/proveedores.md`.
- Desbloquea el issue `#20` (`infra/connect-role.yaml` + `backend/connectors/aws/auth.py`).
- Coordinación con `#10` (rol Plataforma): exponer la URL S3 de `connect-role.yaml` como variable de entorno para la Lambda `api`.
- No requiere cambios en `contract/openapi.yaml`.
