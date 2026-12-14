# ¿Cuánto cuesta nuestra infraestructura y qué presupuesto ponemos?

Issue: #8 · Autor: braulioc8 (con Antigravity) · Fecha: 2026-12-13

## Respuesta corta
Con el tráfico de una demo en `us-east-2` (Ohio), `Lambda`, `HTTP API`, `DynamoDB` aprovisionado `5+5`, `CloudWatch Logs`, `SNS`, `EventBridge` y los avisos de `AWS Budgets` entran en la capa gratuita o *Always Free*. El costo real en una cuenta *Paid* proviene de **Cost Explorer** (`$0.01`/consulta), **CloudWatch `GetMetricData`** (`$0.01`/1,000 métricas, **incluyendo `~$0.10/sem` o `~$0.43/mes` por cada métrica vigilada con alertas cada minuto**) y **Secrets Manager** (`$0.40`/secreto/mes): **`~$0.70–$1.70 USD` por una semana de demo con 1–2 reglas activas** (sube a `~$1.60–$2.50/sem` o `~$5.50–$7.50/mes` si hay 10 reglas cada minuto) — o `$0.00` descontado de créditos mientras la cuenta siga en plan *Free* (`infra/README.md`). Conviene fijar **dos avisos en AWS Budgets** (hasta 3 actualizaciones al día, sin detener el gasto): **`$1 USD`** y **`$5 USD`**.

## Evidencia
**Estado:** todos los precios siguientes están **documentados** en las páginas oficiales de precios de AWS (consultadas el 2026-12-13) y contrastados contra la plantilla actual `infra/template.yaml` y las protecciones implementadas en `PR #44`/`#49`. No se ha medido aún una factura real tras el despliegue.

### 1. Plan *Free* con créditos vs. cuenta *Paid*
- Según la [documentación oficial de Free Tier](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) (recogida en `infra/README.md`), una cuenta en plan **Free** (`aws freetier get-account-plan-state --region us-east-1` → `accountPlanType: FREE`) descuenta el consumo de sus créditos durante **6 meses o hasta agotar los créditos, lo que ocurra primero** — momento en el cual AWS **cierra la cuenta** si no se pasa a *Paid* (tampoco se debe unir a AWS Organizations porque la pasa sola a *Paid*).
- En una cuenta **Paid** sí se cobran desde la primera llamada los conceptos fuera de capa gratuita (`GetCostAndUsage`, `GetMetricData`, `Secrets Manager` tras prueba gratuita, `Bedrock`), por lo que la estimación de abajo asume el escenario conservador de cuenta *Paid* en `us-east-2` (Ohio).

### 2. Desglose por servicio de `infra/` (`us-east-2`)

| Servicio | Capa gratuita / Always Free | Precio unitario (`us-east-2`) | Uso esperado (1 semana demo) | Costo estimado (semana / mes) | Estado y fuente |
|---|---|---|---|---|---|
| **AWS Lambda** (`arm64`, 512 MB, `#45`/`#49`) | **Always Free:** 1M solicitudes + 400,000 GB-s/mes | `$0.20`/1M req + cómputo | `< 20k` inv. (`< 5,000` GB-s) | **`$0.00`** / `$0.00` | documentado · [lambda/pricing](https://aws.amazon.com/lambda/pricing/) |
| **API Gateway HTTP API** (`#45`/`#49`) | **12 meses:** 1M req/mes (después `$1.00`/1M) | `$1.00`/1M req (HTTP API) | `< 20k` req | **`$0.00`** (`$0.02` sin 12m FT) | documentado · [api-gateway/pricing](https://aws.amazon.com/api-gateway/pricing/) |
| **Amazon DynamoDB Standard** (`AppTable` + `CacheTable`) | **Always Free:** 25 GB + 25 RCU + 25 WCU aprovisionados | `5+5` + `5+5` = `10 RCU / 10 WCU` (`infra/template.yaml`) | Dentro de `25 RCU / 25 WCU` | **`$0.00`** / `$0.00` | documentado · [dynamodb/pricing](https://aws.amazon.com/dynamodb/pricing/provisioned/) |
| **CloudWatch Logs** (`RetentionInDays: 14`) | **Always Free:** 5 GB ingesta + 5 GB archivo | `$0.50`/GB ingesta; `$0.03`/GB-mes | `< 50 MB` | **`$0.00`** / `$0.00` | documentado · [cloudwatch/pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| **Amazon SNS** (alertas correo) | **Always Free:** 1M req + 1,000 correos/mes | `$0.50`/1M req; `$2.00`/100k correos | `< 200` avisos | **`$0.00`** / `$0.00` | documentado · [sns/pricing](https://aws.amazon.com/sns/pricing/) |
| **EventBridge** (`#31`, `Schedule` 1/min) | **Always Free:** 14M invocaciones/mes | `$1.00`/1M inv. extra | `10,080` sem. / `43,200` mes | **`$0.00`** / `$0.00` | documentado · [eventbridge/pricing](https://aws.amazon.com/eventbridge/pricing/) |
| **AWS Amplify Hosting** (`#50`) | **Free Tier / Plan Basic (`$0`):** 1,000 min build, 15 GB servidos, 5 GB storage (comprobar plan de `#50`) | `$0.01`/min build; `$0.15`/GB servido | ~15 builds (~15 min), `< 1 GB` | **`$0.00–$0.20`** / `$0.00–$0.50` | documentado · [amplify/pricing](https://aws.amazon.com/amplify/pricing/) |
| **Cost Explorer (`GetCostAndUsage`)** | **Sin capa gratuita** | **`$0.01` por consulta** | 30–60 consultas (TTL 6h + bloqueo mes actual sin clave en `#49`) | **`$0.30–$0.60`** / `$0.80–$1.50` | documentado · [cost-explorer/pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/) |
| **CloudWatch `GetMetricData`** (tablero + alertas 1/min) | **Sin capa gratuita de API** | **`$0.01` por 1,000 métricas** | Tablero (`5k–15k`) + **`10,080` sem. (`~$0.10/sem`, `$0.43/mes`) por cada métrica con alerta** | **`$0.15–$0.35`** c/1–2 reglas (`$1.00`/sem c/10 reglas) | documentado · [cloudwatch/pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| **Secrets Manager** (`#14`, Supabase + Google) | **Prueba 30 días** (solo cuentas elegibles) | `$0.40`/secreto/mes + `$0.05`/10k req | 2 secretos | **`$0.20`** / `$0.80` (si ya pasó prueba) | documentado · [secrets-manager/pricing](https://aws.amazon.com/secrets-manager/pricing/) |
| **Amazon Bedrock** (`amazon.nova-lite-v1:0`, `#15`) | Pago por uso (sin capa gratuita permanente) | Ref. `~$0.06`/1M entrada y `~$0.24`/1M salida (perfil estándar; hasta `~$0.096`/`$0.384` cross-region)* | ~200 preguntas (~200k tokens) | **`< $0.10`** / `< $0.30` | documentado · [bedrock/pricing](https://aws.amazon.com/bedrock/pricing/) |
| **AWS Budgets** (2 alertas de gasto) | **Gratis:** alertas por correo/SNS y primeros 2 budgets c/acción | `$0.00` (solo `$0.10`/día desde el 3.er budget con acción) | 2 budgets sin acción o c/aviso SNS | **`$0.00`** / `$0.00` | documentado · [aws-budgets/pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |

> \* **Nota de Bedrock (`us-east-2`):** la referencia estándar de Amazon Nova Lite (`$0.06`/`$0.24` por 1M tokens) puede variar según perfil de inferencia (*in-region* vs *cross-region*). Conviene verificar la tarifa exacta vigente en la consola de `us-east-2` antes de abrir tráfico público al copiloto.

### 3. Resumen del costo estimado de `claudios-demo`
- **Escenario cuenta Free:** `$0.00` cobrados (descuenta de créditos durante 6 meses o hasta agotarlos, cuando AWS cierra la cuenta; verificar estado con `aws freetier get-account-plan-state --region us-east-1`).
- **Escenario cuenta Paid con 1–2 reglas activas (1 semana / 1 mes):** **`~$0.70 – $1.70 USD` / semana** (`~$2.00 – $4.00 USD` / mes).
- **Escenario cuenta Paid con 10 reglas cada minuto (`#31`):** solo las evaluaciones periódicas suman `~$1.00 USD` / semana (`~$4.30 USD` / mes), llevando la pila a **`~$1.60 – $2.50 USD` / semana** (`~$5.50 – $7.50 USD` / mes).
- **Riesgos de fuga de costo:**
  - `GetCostAndUsage` (`$0.01` c/u): mitigado con `DynamoDBCostCache` (`PR #44`, TTL 6h) y el candado de `x-claudios-key` fuera del mes actual (`PR #49`).
  - `GetMetricData` (`$0.01`/1,000 métricas): **la caché de DynamoDB solo cubre Cost Explorer**; hoy `GET /services/.../metrics` y `POST /metrics/query` son públicos y llaman a CloudWatch en cada petición (frenados únicamente por el límite de API Gateway de `20 req/s` / ráfaga `50` y `MAX_POINTS = 1500`), a lo que se suma `~$0.43/mes` por cada métrica vigilada en `#31`.

## Recomendación
1. **Configurar dos avisos mensuales en AWS Budgets (`$0.00` de costo; sin acciones automáticas solo avisan y no detienen el gasto):**
   - AWS actualiza los datos de consumo en Budgets [hasta tres veces al día](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html), no en tiempo real.
   - **Budget 1 — Aviso temprano (`$1.00 USD/mes`):** notificaciones al **80% (`$0.80`)** y **100% (`$1.00`)** por correo al dueño de la cuenta para detectar bucles en CloudWatch, llamadas repetidas a Cost Explorer o tráfico anómalo en Bedrock (si superan ~3 reglas activas cada minuto en `#31`, este aviso se activará por uso normal).
   - **Budget 2 — Aviso de demo (`$5.00 USD/mes`):** notificaciones al **50% (`$2.50`)**, **80% (`$4.00`)** y **100% (`$5.00`)**; cubre con margen una semana de demo con 1–10 reglas y el uso moderado del jurado.
2. **Mantener las guardas técnicas e ir un paso más allá en `GetMetricData`:**
   - Tablas DynamoDB en `BillingMode: PROVISIONED` (`5 RCU / 5 WCU` cada una, sin pasar de `25 + 25` en la cuenta).
   - `RetentionInDays: 14` en `ApiLogGroup` (y aplicarlo igual a la Lambda de alertas `#31` y caos `#32`).
   - Caché de Cost Explorer en `CacheTable` + bloqueo de periodos pasados sin clave + `maxTokens` acotado en Bedrock (`#15`), evaluando si conviene añadir caché TTL corta para `GetMetricData` o mantener pocas reglas activas en la demo.
   - Comprobar en la cuenta de `#50` qué plan de Amplify Hosting aplica (Basic `$0` vs pay-as-you-go).
   - Borrar cualquier pila personal de pruebas tras validar (`sam delete --stack-name claudios-<nombre>`).
3. **Material para la demo:** al conectar `claudios-demo` sobre su propia cuenta AWS, los costos reales propios (`~$0.70–$1.70` / semana con 1–2 reglas) y estas métricas aparecen en vivo dentro de Claudios.

Alternativas descartadas: usar DynamoDB `PAY_PER_REQUEST` (queda fuera de la capa *Always Free* de 25 RCU/25 WCU aprovisionados) o fijar un presupuesto único alto (`$20+`), que avisaría demasiado tarde ante un bucle de Cost Explorer.

## Qué cambia en el producto
- Se documentan estos datos estables y enlaces oficiales en [`docs/knowledge/costos-infraestructura.md`](../knowledge/costos-infraestructura.md) y se enlaza en [`docs/knowledge/README.md`](../knowledge/README.md).
- No cambia `contract/openapi.yaml` ni requiere abrir issues nuevos (`#44` y `#49` ya implementan la caché TTL y la protección de Cost Explorer; `#51` y `#10` reflejan las guardas).
