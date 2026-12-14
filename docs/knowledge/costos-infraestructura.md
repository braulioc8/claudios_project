# Costos de nuestra infraestructura y presupuesto recomendado

Datos estables del stack propio (`infra/template.yaml` en `us-east-2`) extraídos de [`docs/research/costos-infraestructura-y-presupuesto.md`](../research/costos-infraestructura-y-presupuesto.md), consultados el 2026-12-13.

| Componente | Modelo / capa gratuita | Costo clave (`us-east-2`) | Estado | Fuente |
|---|---|---|---|---|
| **AWS Lambda (`arm64`, 512 MB)** | Always Free: 1M req + 400,000 GB-s/mes | `$0.20`/1M req extra | documentado | https://aws.amazon.com/lambda/pricing/ |
| **API Gateway (HTTP API)** | 12 meses FT: 1M req/mes | `$1.00`/1M req tras FT | documentado | https://aws.amazon.com/api-gateway/pricing/ |
| **DynamoDB Standard (`PROVISIONED`)** | Always Free: 25 GB + 25 RCU + 25 WCU (`AppTable`+`CacheTable` usan 10+10) | `$0.00` dentro de 25+25 | documentado | https://aws.amazon.com/dynamodb/pricing/provisioned/ |
| **CloudWatch Logs** | Always Free: 5 GB ingesta + 5 GB archivo | `$0.50`/GB ingesta; `$0.03`/GB-mes | documentado | https://aws.amazon.com/cloudwatch/pricing/ |
| **Amazon SNS (correo)** | Always Free: 1M req + 1,000 correos/mes | `$2.00`/100k correos extra | documentado | https://aws.amazon.com/sns/pricing/ |
| **EventBridge** | Always Free: 14M invocaciones/mes | `$1.00`/1M inv. extra | documentado | https://aws.amazon.com/eventbridge/pricing/ |
| **Amplify Hosting** | Planes (p. ej. Basic `$0`) / FT: 1,000 min build, 15 GB salida, 5 GB storage | `$0.01`/min build (pay-as-you-go); `$0.15`/GB | documentado | https://aws.amazon.com/amplify/pricing/ |
| **Cost Explorer (`GetCostAndUsage`)** | Sin capa gratuita | `$0.01` por consulta (mitigado con `CacheTable` TTL) | documentado | https://aws.amazon.com/aws-cost-management/aws-cost-explorer/pricing/ |
| **CloudWatch `GetMetricData`** | Sin capa gratuita de API | `$0.01`/1,000 métricas (`~$0.10/sem` = `~$0.43/mes` por regla cada min; lecturas públicas sin caché) | documentado | https://aws.amazon.com/cloudwatch/pricing/ |
| **Secrets Manager** | Prueba gratis 30 días en cuentas elegibles | `$0.40`/secreto/mes + `$0.05`/10k req | documentado | https://aws.amazon.com/secrets-manager/pricing/ |
| **Amazon Bedrock (Nova Lite)** | Pago por uso | Ref. `~$0.06`/1M entrada y `~$0.24`/1M salida (perfil estándar; hasta `~$0.096`/`$0.384` cross-region) | documentado | https://aws.amazon.com/bedrock/pricing/ |
| **AWS Budgets** | Alertas estándar + primeros 2 budgets con acción/mes gratis (actualiza hasta 3 veces/día; sin acción solo avisa) | `$0.00` para nuestros 2 avisos (`$1` temprano y `$5` demo) | documentado | https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/ |

- **Presupuesto recomendado para `claudios-demo`:** cuenta en plan **Free** (`aws freetier get-account-plan-state --region us-east-1` → `FREE`; dura 6 meses o hasta agotar créditos y entonces se cierra) + dos avisos en AWS Budgets: **`$1 USD`** (80%/100%) y **`$5 USD`** (50%/80%/100%). En cuenta *Paid*, el uso esperado ronda **`~$0.70–$1.70 USD/semana`** con 1–2 reglas activas (`~$1.60–$2.50/sem` o `~$5.50–$7.50/mes` con 10 reglas cada minuto).
