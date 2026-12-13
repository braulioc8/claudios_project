# ¿Cuánto cuesta nuestra infraestructura y qué presupuesto ponemos?

Issue: #8 · Autor: braulioc8 (con Antigravity) · Fecha: 2026-12-13

## Respuesta corta
Con el tráfico de una demo en `us-east-2` (Ohio), la mayor parte de la pila (`Lambda`, `HTTP API`, `DynamoDB` aprovisionado `5+5`, `CloudWatch Logs`, `SNS`, `EventBridge Scheduler` y `AWS Budgets`) cae dentro de la capa gratuita o *Always Free*. El costo real en una cuenta *Paid* proviene casi solo de **Cost Explorer** (`$0.01`/consulta), **CloudWatch `GetMetricData`** (`$0.01`/1,000 métricas) y **Secrets Manager** (`$0.40`/secreto/mes), estimando **`$0.60–$1.50 USD` por una semana de demo** (`$1.50–$3.50 USD` al mes) — o `$0.00` descontado de créditos mientras la cuenta siga en plan *Free* (`infra/README.md`). Conviene fijar **dos presupuestos en AWS Budgets**: alerta temprana de **`$1 USD`** y tope de demo de **`$5 USD`**.

## Evidencia
**Estado:** todos los precios siguientes están **documentados** en las páginas oficiales de precios de AWS (consultadas el 2026-12-13) y contrastados contra la plantilla actual `infra/template.yaml` y las protecciones implementadas en `PR #44`/`#49`. No se ha medido aún una factura real tras el despliegue.

### 1. Plan *Free* con créditos vs. cuenta *Paid*
- Según la [documentación oficial de Free Tier](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) (recogida en `infra/README.md`), una cuenta en plan **Free** (`aws freetier get-account-plan-state --region us-east-1` → `accountPlanType: FREE`) descuenta el consumo de sus créditos sin generar cobros a tarjeta mientras no se pase a *Paid* ni se una a AWS Organizations (si se agotan los créditos, AWS suspende la cuenta).
- En una cuenta **Paid** sí se cobran desde la primera llamada los conceptos fuera de capa gratuita (`GetCostAndUsage`, `GetMetricData`, `Secrets Manager` tras prueba gratuita, `Bedrock`), por lo que la estimación de abajo asume el escenario conservador de cuenta *Paid* en `us-east-2` (Ohio).

### 2. Desglose por servicio de `infra/` (`us-east-2`)

| Servicio | Capa gratuita / Always Free | Precio unitario (`us-east-2`) | Uso esperado (1 semana demo) | Costo estimado (semana / mes) | Estado y fuente |
|---|---|---|---|---|---|
| **AWS Lambda** (`arm64`, 512 MB, `#45`/`#49`) | **Always Free:** 1M solicitudes + 400,000 GB-s/mes | `$0.20`/1M req + cómputo | `< 20k` inv. (`< 5,000` GB-s) | **`$0.00`** / `$0.00` | documentado · [lambda/pricing](https://aws.amazon.com/lambda/pricing/) |
| **API Gateway HTTP API** (`#45`/`#49`) | **12 meses:** 1M req/mes (después `$1.00`/1M) | `$1.00`/1M req (HTTP API) | `< 20k` req | **`$0.00`** (`$0.02` sin 12m FT) | documentado · [api-gateway/pricing](https://aws.amazon.com/api-gateway/pricing/) |
| **Amazon DynamoDB Standard** (`AppTable` + `CacheTable`) | **Always Free:** 25 GB + 25 RCU + 25 WCU aprovisionados | `5+5` + `5+5` = `10 RCU / 10 WCU` (`infra/template.yaml`) | Dentro de `25 RCU / 25 WCU` | **`$0.00`** / `$0.00` | documentado · [dynamodb/pricing](https://aws.amazon.com/dynamodb/pricing/provisioned/) |
| **CloudWatch Logs** (`RetentionInDays: 14`) | **Always Free:** 5 GB ingesta + 5 GB archivo | `$0.50`/GB ingesta; `$0.03`/GB-mes | `< 50 MB` | **`$0.00`** / `$0.00` | documentado · [cloudwatch/pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| **Amazon SNS** (alertas correo) | **Always Free:** 1M req + 1,000 correos/mes | `$0.50`/1M req; `$2.00`/100k correos | `< 200` avisos | **`$0.00`** / `$0.00` | documentado · [sns/pricing](https://aws.amazon.com/sns/pricing/) |
| **EventBridge Scheduler** (`#31`, 1/min) | **Always Free:** 14M invocaciones/mes | `$1.00`/1M inv. extra | `10,080` sem. / `43,200` mes | **`$0.00`** / `$0.00` | documentado · [eventbridge/pricing](https://aws.amazon.com/eventbridge/pricing/) |
| **AWS Amplify Hosting** (`#50`) | **Free Tier:** 1,000 min build, 15 GB servidos, 5 GB storage | `$0.01`/min build; `$0.15`/GB servido | ~15 builds (~15 min), `< 1 GB` | **`$0.00–$0.20`** / `$0.00–$0.50` | documentado · [amplify/pricing](https://aws.amazon.com/amplify/pricing/) |
| **Cost Explorer (`GetCostAndUsage`)** | **Sin capa gratuita** | **`$0.01` por consulta** | 30–60 consultas (TTL 6h + bloqueo mes actual sin clave en `#49`) | **`$0.30–$0.60`** / `$0.80–$1.50` | documentado · [cost-explorer/pricing](https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/) |
| **CloudWatch `GetMetricData`** | **Sin capa gratuita de API** | **`$0.01` por 1,000 métricas** | 5k–20k métricas pedidas | **`$0.05–$0.20`** / `$0.20–$0.60` | documentado · [cloudwatch/pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| **Secrets Manager** (`#14`, Supabase + Google) | **Prueba 30 días** (solo cuentas elegibles) | `$0.40`/secreto/mes + `$0.05`/10k req | 2 secretos | **`$0.20`** / `$0.80` (si ya pasó prueba) | documentado · [secrets-manager/pricing](https://aws.amazon.com/secrets-manager/pricing/) |
| **Amazon Bedrock** (`amazon.nova-lite-v1:0`, `#15`) | Pago por uso (sin capa gratuita permanente) | Ref. `~$0.06`/1M entrada y `~$0.24`/1M salida (perfil estándar; hasta `~$0.096`/`$0.384` cross-region)* | ~200 preguntas (~200k tokens) | **`< $0.10`** / `< $0.30` | documentado · [bedrock/pricing](https://aws.amazon.com/bedrock/pricing/) |
| **AWS Budgets** (2 alertas de gasto) | **Gratis:** alertas por correo/SNS y primeros 2 budgets c/acción | `$0.00` (solo `$0.10`/día desde el 3.er budget con acción) | 2 budgets sin acción o c/aviso SNS | **`$0.00`** / `$0.00` | documentado · [aws-budgets/pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |

> \* **Nota de Bedrock (`us-east-2`):** la referencia estándar de Amazon Nova Lite (`$0.06`/`$0.24` por 1M tokens) puede variar según perfil de inferencia (*in-region* vs *cross-region*). Conviene verificar la tarifa exacta vigente en la consola de `us-east-2` antes de abrir tráfico público al copiloto.

### 3. Resumen del costo estimado de `claudios-demo`
- **Escenario cuenta Free:** `$0.00` cobrados (descuento mínimo de créditos promocionales; verificar saldo con `aws freetier get-account-plan-state --region us-east-1`).
- **Escenario cuenta Paid (1 semana de hackathon y jurado):** **`~$0.60 – $1.50 USD`**.
- **Escenario cuenta Paid (1 mes completo con tráfico moderado):** **`~$1.50 – $3.50 USD`**.
- **Mayor riesgo de fuga de costo:** llamadas repetidas a `GetCostAndUsage` (`$0.01` c/u) y bucles de `GetMetricData` si la API pública permitiera rangos arbitrarios o refrescos sin caché — mitigado ya por `DynamoDBCostCache` (`PR #44`, TTL 6h) y el candado de `x-claudios-key` fuera del mes actual (`PR #49`).

## Recomendación
1. **Configurar dos presupuestos mensuales en AWS Budgets (`$0.00` de costo):**
   - **Budget 1 — Alerta temprana (`$1.00 USD/mes`):** avisos al **80% (`$0.80`)** y **100% (`$1.00`)** por correo al dueño de la cuenta para detectar al instante cualquier consulta repetida de Cost Explorer, bucle en CloudWatch o tráfico anómalo en Bedrock.
   - **Budget 2 — Tope de demo (`$5.00 USD/mes`):** avisos al **50% (`$2.50`)**, **80% (`$4.00`)** y **100% (`$5.00`)**; suficiente para cubrir toda la evaluación del jurado y 1 mes completo de demo con margen holgado.
2. **Mantener las guardas técnicas ya integradas en `infra/`:**
   - Tablas DynamoDB en `BillingMode: PROVISIONED` (`5 RCU / 5 WCU` cada una, sin pasar de `25 + 25` en la cuenta).
   - `RetentionInDays: 14` en `ApiLogGroup` (y aplicarlo igual a la Lambda de alertas `#31` y caos `#32`).
   - Caché de Cost Explorer en `CacheTable` + bloqueo de periodos pasados sin clave + `maxTokens` acotado en Bedrock (`#15`).
   - Borrar cualquier pila personal de pruebas tras validar (`sam delete --stack-name claudios-<nombre>`).
3. **Material para la demo:** al conectar `claudios-demo` sobre su propia cuenta AWS, los costos reales propios (~`$0.60–$1.50` / semana) y estas métricas aparecen en vivo dentro de Claudios.

Alternativas descartadas: usar DynamoDB `PAY_PER_REQUEST` (queda fuera de la capa *Always Free* de 25 RCU/25 WCU aprovisionados) o fijar un presupuesto único alto (`$20+`), que avisaría demasiado tarde ante un bucle de Cost Explorer.

## Qué cambia en el producto
- Se documentan estos datos estables y enlaces oficiales en [`docs/knowledge/costos-infraestructura.md`](../knowledge/costos-infraestructura.md) y se enlaza en [`docs/knowledge/README.md`](../knowledge/README.md).
- No cambia `contract/openapi.yaml` ni requiere abrir issues nuevos (`#44` y `#49` ya implementan la caché TTL y la protección de Cost Explorer; `#51` y `#10` reflejan las guardas).
