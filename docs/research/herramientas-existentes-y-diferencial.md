# ¿Qué ofrecen Datadog, Grafana y los dashboards de CloudWatch, y cuál es nuestro diferencial?

Issue: #9 · Autor: Daniel (`danielife05`), con Claude Sonnet 5.5 (agente de IA) y un subagente de búsqueda · Fecha: 2026-12-12 · Corregido el 2026-12-13 tras la revisión de Sebastián (vías de lectura de Supabase, regiones y precio de Omni, y nubes que abarca Omni)

## Respuesta corta
- **Las tres herramientas ya cubren, en parte, tres de las cuatro razones con las que `docs/PLAN.md` §1 describe nuestro diferencial.** CloudWatch ya muestra solo los servicios que usas y, desde el 23-9-2026, su nueva experiencia **Omni** descubre los servicios sin configuración, junta cuentas, regiones y otras nubes (Azure y GCP), y responde en lenguaje natural. Datadog y Grafana tienen integraciones con Supabase, y a los estudiantes Datadog les regala un plan.
- **Lo que queda en pie, con matices:** no encontramos en la documentación una vista por servicio que junte salud y costo, y ninguna herramienta que leímos junta **AWS, Supabase y Firebase** en una sola pantalla sin armar cada pieza por separado (Omni abarca AWS y GCP, así que podría cubrir Firebase; Supabase no aparece en lo que leímos). «No encontramos» no es «no existe»: no probamos ninguna herramienta con una cuenta real.
- **Para el video:** no decir que somos los únicos que se arman solos, que juntan proveedores o que explican con IA, porque es falso. Se puede decir qué juntamos y para quién (más abajo, en la recomendación).

## Evidencia
Estados: **documentado** = lo leí yo en la página oficial el 12-12-2026; **documentado, sin releer** = lo reportó el subagente de búsqueda y no lo abrí; **inferido** = deducción nuestra; **no encontrado** = se buscó y no apareció. Nada se **verificó** en el sentido de la plantilla (probarlo en una cuenta real). Las páginas de precios no muestran fecha de vigencia, solo © 2026.

### Amazon CloudWatch y Omni
| Dato | Estado | Fuente |
|---|---|---|
| Los paneles automáticos son gratuitos, y cada mes hay 3 paneles personalizados de hasta 50 métricas sin costo. | documentado | https://aws.amazon.com/cloudwatch/pricing/ |
| La página de inicio de CloudWatch ya muestra métricas y alarmas de cada servicio que usas; esos paneles automáticos solo ven la cuenta actual. | documentado, sin releer | https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/GettingStarted.html |
| Con «observabilidad entre cuentas» se arman paneles propios con métricas, logs y alarmas de varias cuentas y regiones. | documentado, sin releer | https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Dashboards.html |
| El precio de cada panel personalizado adicional no se pudo leer (la página lo carga por región). Un tercero dice 3 USD al mes. | no encontrado / sin verificar | https://www.cloudzero.com/blog/cloudwatch-pricing (tercero) |
| Costos: existe la métrica `EstimatedCharges` (total y por servicio), solo en us-east-1 y con las alertas de facturación activadas. Cost Explorer es otro servicio. | documentado, sin releer | https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/monitor_estimated_charges_with_cloudwatch.html |
| **CloudWatch investigations** es un asistente de IA generativa con explicaciones en lenguaje natural y análisis de causa raíz; hasta 150 investigaciones por cuenta y mes. La documentación remite ya a AWS Ops Agent. | documentado | https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Investigations.html |
| **CloudWatch Omni**, disponible de forma general desde el 23-9-2026: crea espacios que ven la telemetría entre cuentas y regiones **y otras nubes**: el anuncio de septiembre menciona Azure y el del 19-10-2026, **Azure y GCP**; «descubre automáticamente los servicios» y mapea dependencias; chat en lenguaje natural con investigación de causa raíz. | documentado | https://aws.amazon.com/about-aws/whats-new/2026/09/amazon-cloudwatch-omni-ai/ · https://aws.amazon.com/about-aws/whats-new/2026/10/amazon-cloudwatch-omni-8-regions/ |
| Omni dice que la topología «se crea automáticamente sin necesidad de configuración ni etiquetado manuales». | documentado | https://aws.amazon.com/cloudwatch/omni/ |
| **Regiones de Omni:** al lanzarse (23-9-2026) estaba en tres; desde el 19-10-2026 está en **12, incluida us-east-2 (Ohio)**, donde desplegamos Claudios. La lista vigente es la de la documentación. | documentado | https://aws.amazon.com/about-aws/whats-new/2026/10/amazon-cloudwatch-omni-8-regions/ · https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/omni-supported-regions.html |
| Precio de Omni (us-east-1): 0,50 USD por GB de logs o métricas OpenTelemetry ingeridos, 0,030 USD por GB-mes almacenado, 0,005 USD por GB analizado, pero las consultas de logs y trazas tienen una **cuota incluida de hasta cinco veces el volumen mensual de logs y trazas ingeridos**; las consultas PromQL son gratis en la consola de Omni y por API cuestan 0,01 USD por millón de muestras analizadas. Paneles, alertas y el agente de investigación van incluidos dentro de las cuotas del servicio. 1 000 USD de crédito durante 30 días. | documentado | https://aws.amazon.com/cloudwatch/omni/pricing/ |
| Omni trae un panel de costos **en vista previa**, pero estima dólares por agente de IA, modelo o sesión; no es la factura por servicio de AWS. | documentado | https://aws.amazon.com/cloudwatch/omni/ |
| Idiomas de Omni y de investigations (¿español?): no se documentan. Supabase y Firebase no se mencionan en las páginas de Omni que leí. | no encontrado | — |

### Datadog
| Dato | Estado | Fuente |
|---|---|---|
| Se conecta a AWS con una plantilla de CloudFormation que crea un rol IAM (7 pasos; los datos tardan hasta unos 10 min). | documentado, sin releer | https://docs.datadoghq.com/getting_started/integrations/aws/ |
| Infraestructura Pro: 15 USD por host al mes con pago anual (18 en demanda); Enterprise: 23 (27). Plan gratuito: hasta 5 hosts Basic con 1 día de retención de métricas. | documentado | https://www.datadoghq.com/pricing/ |
| Gestión de costos de la nube y «Bits AI» son productos aparte. Cloud Cost Management Pro: 5 USD por cada 1 000 USD de gasto al mes (anual). Bits AI se cobra por créditos, desde 500 USD por 500 créditos al mes. | documentado, sin releer | https://www.datadoghq.com/pricing/list/ |
| **Estudiantes:** gratis hasta dos años mientras seas estudiante, solo para proyectos no comerciales. Cada mes incluye 10 hosts, 500 GB de logs, 50 contenedores, 10 funciones Lambda y 5 tareas Fargate, con 15 meses de retención de métricas. | documentado | https://studentpack.datadoghq.com/ |
| Integración oficial con Supabase (OAuth, métricas y logs). Firebase va por la integración de Google Cloud, sin panel listo. | documentado, sin releer | https://docs.datadoghq.com/integrations/supabase-cloud/ · https://docs.datadoghq.com/integrations/google-cloud-firebase/ |
| Bits AI SRE, agente que investiga incidentes, disponible de forma general desde el 2-12-2025. | documentado, sin releer | https://www.datadoghq.com/newsroom/press-releases/datadog-launches-bits-ai-sre-agent-to-resolve-incidents-faster/ |

### Grafana Cloud
| Dato | Estado | Fuente |
|---|---|---|
| **Plan gratuito:** 10 000 series activas al mes, 14 días de retención, 50 GB de logs al mes, 3 usuarios activos y 3 usuarios de IA activos (40 millones de tokens cada uno). **Pro:** 19 USD al mes de cuota más uso; 6,50 USD por 1 000 series; 13 meses de métricas. | documentado | https://grafana.com/pricing/ |
| Se conecta a AWS por la fuente de datos de CloudWatch (rol asumido); esto lo leyó el subagente en la documentación. La integración propia con CloudFormation, ARN, «scrape job» y 5 paneles listos (EC2, EBS, Lambda, CloudWatch Logs y RDS) solo se vio en el resumen de un buscador. | documentado, sin releer (la integración, solo resumen de buscador) | https://grafana.com/docs/grafana/latest/datasources/aws-cloudwatch/ · https://grafana.com/docs/grafana-cloud/monitor-infrastructure/monitor-cloud-provider/aws/cloudwatch-metrics/config-cw-metric-scrape |
| Supabase: integración de un clic con Grafana Cloud y paneles listos, a partir de su Metrics API compatible con Prometheus. | documentado | https://supabase.com/docs/guides/telemetry/metrics |
| Firebase: fuente de datos de Google Cloud Monitoring. No hay guía específica de Firebase; que sirva es una deducción. | inferido | — |
| No se encontró integración oficial para ver costos de AWS; existe un plugin de la comunidad (solo se vio en el resumen de un buscador). | sin releer (solo resumen de buscador) | https://grafana.com/grafana/plugins/ivlabsdev-awscostexplorer-datasource/ |

### Lo que limita a Supabase, y por tanto también a nosotros
| Dato | Estado | Fuente |
|---|---|---|
| La Metrics API de Supabase está en **beta**: los nombres de las métricas y las etiquetas pueden cambiar. | documentado | https://supabase.com/docs/guides/observability/metrics |
| Se puede leer por **dos vías**. **(1) Management API**, `https://api.supabase.com/v1/projects/{ref}/analytics/endpoints/metrics`: acepta un access token como Bearer, es la vía que Supabase recomienda, su referencia declara el alcance OAuth `analytics:read` (la guía dice que necesita acceso a Logs) y tiene un tope por defecto de 10 solicitudes por minuto por usuario y proyecto, compartido por todos los scrapes del mismo proyecto. **(2) Endpoint directo del proyecto**, `https://{ref}.supabase.co/customer/v1/privileged/metrics`: exige una llave secreta (o la `service_role`) como contraseña de autenticación básica y **rechaza los access tokens**. | documentado | https://supabase.com/docs/guides/observability/metrics · https://supabase.com/docs/reference/api/v1-scrape-project-metrics |
| Si un token OAuth real, con los permisos de nuestro conector, funciona en la vía 1: la referencia lo declara, pero no se probó. Queda para #24. | por verificar | — |
| La tabla de precios dice que el «Metrics endpoint» **no está incluido en el plan gratuito** (sí en Pro, Team y Enterprise); no aclara a cuál de las dos vías se refiere. La retención de logs de API y base de datos es de 1 día en Free, 7 en Pro y 28 en Team. | documentado | https://supabase.com/pricing |

### Las cuatro razones del plan §1, una por una
| Razón del plan | Veredicto | Por qué |
|---|---|---|
| 1. Se arma solo con lo que usas | **No es exclusiva** | CloudWatch ya muestra los servicios que usas con paneles automáticos gratuitos, y Omni crea la topología sin configuración ni etiquetado. Solo se sostiene frente a Datadog y Grafana, que según el subagente piden elegir qué integrar (sin releer). |
| 2. Junta salud y costo de cada servicio | **Parcialmente defendible; la más sólida** | Hay piezas sueltas: `EstimatedCharges` por servicio, el módulo aparte de Datadog y el panel de costos de Omni solo para agentes de IA. En lo leído no aparece una vista por servicio que junte salud y costo. Es «no encontrado», no «no existe». |
| 3. Junta varias cuentas y proveedores | **Contradicha en buena parte** | CloudWatch y Omni juntan cuentas y regiones (Omni, también otras nubes: Azure y GCP, según su anuncio del 19-10-2026; como Firebase corre sobre Google Cloud, Omni podría verlo, lo que es una deducción sin probar); Datadog tiene integración oficial con Supabase; Grafana, con Supabase en un clic y con Google Cloud Monitoring. Lo que no encontramos es una sola vista de AWS + Supabase + Firebase sin armar cada pieza (inferido). |
| 4. Explica en español claro | **No refutada, pero la IA en lenguaje natural ya existe** | CloudWatch investigations y Omni, Bits AI SRE y Grafana Assistant explican en lenguaje natural. Ninguna documenta si soporta español, lo que no prueba que no lo soporte. |

### No encontrado ni verificado
- Precio de cada panel personalizado adicional de CloudWatch.
- Si CloudWatch investigations, Omni, Bits AI y Grafana Assistant responden bien en español.
- Si un token OAuth real funciona en la vía de la Management API para las métricas de Supabase (se declara en su referencia, no se probó).
- Si alguna herramienta muestra salud y costo juntos por servicio: no se probó ninguna con una cuenta real.
- Las consolas propias de Supabase y Firebase: qué muestran de costo junto a métricas y logs (solo lectura de documentación, sin releer).

## Recomendación
1. **Reformular el diferencial, sin «somos los únicos».** Una frase defendible con lo que sabemos: *una sola pantalla, solo lectura y sin configurar cada pieza, para lo que un estudiante o un equipo pequeño realmente usa (AWS, Supabase y Firebase), con la salud y el costo de cada servicio y con nombres simples y qué revisar.* Que cada dato diga si es real, estimado o demo es un rasgo de nuestro diseño; no comprobamos que otros no lo tengan.
2. **En el video (#16), responder «¿por qué no CloudWatch?» con honestidad:** CloudWatch ve muy bien AWS (y Omni mucho más); lo nuestro es juntar en una pantalla simple lo que sale de AWS, con costo. **No decir:** que CloudWatch no se arma solo, que ninguna herramienta junta proveedores, que las demás no tienen IA o que son caras para estudiantes.
3. **No competir por precio.** Datadog es gratis para estudiantes durante dos años, Grafana tiene plan gratuito (con asistente de IA) y los paneles básicos de CloudWatch no cuestan.
4. **Supabase: hay una vía con OAuth, pero con límites.** Las métricas se pueden leer por la Management API con un token de acceso (alcance `analytics:read`), con un tope de 10 solicitudes por minuto por usuario y proyecto; el endpoint de métricas está en beta y, según la tabla de precios, no está en el plan gratuito. Falta probarlo con un token OAuth real (#24). Hasta confirmarlo, no prometer en el video métricas de Supabase para un proyecto en plan gratuito.
5. **Revisar el plan y el guion con esta evidencia.** `docs/PLAN.md` §1 («La pregunta del jurado») y el guion del video enumeran las cuatro razones como si fueran exclusivas. Queda registrado en el issue #41; esta investigación no toca el plan.

Alternativas descartadas: basar el mensaje en que «se arma solo», en el precio o en la IA, porque las tres tienen evidencia en contra.

## Qué cambia en el producto
- Pasan a `docs/knowledge/herramientas-existentes.md`, en este mismo PR, los precios, planes gratuitos y funciones de las tres herramientas, con su fuente y estado.
- Issue nuevo: #41, reformular `docs/PLAN.md` §1 y el guion del video (#16) con esta evidencia. Avisos con lo que les afecta en #16, #24 y #25.
- La fila «Metrics API» de `docs/knowledge/proveedores.md` debería recoger las dos vías de lectura de Supabase; queda para #24, que lo confirma con un token OAuth real.
- Cambios al contrato o a una decisión: ninguno.
