# 0003: Conectar cuentas de AWS con un rol de solo lectura, nunca con llaves

**Estado:** propuesta (se acepta con el PR de fundamentos).

**Contexto.** Para leer métricas y costos de la cuenta de un usuario hay que tener acceso a ella. Pedir llaves de
acceso es inseguro y AWS lo desaconseja.

**Decisión.** Un enlace de CloudFormation "quick-create" crea en la cuenta del usuario un rol IAM de solo lectura
(métricas, alarmas, registros, costos) que confía en nuestra cuenta con un `ExternalId` único por conexión. Nuestra
Lambda lo asume con STS `AssumeRole`. Es el método de Datadog y Grafana.

**Alternativas descartadas.** Llaves de acceso del usuario: riesgo si se filtran y mala práctica de IAM.

**Consecuencias.** La plantilla vive en `infra/connect-role.yaml` con permisos mínimos. Supabase y Firebase usan
OAuth, y sus tokens se guardan cifrados en Secrets Manager.
