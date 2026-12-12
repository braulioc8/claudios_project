# 0002: Consultar a los proveedores en vivo con caché, sin copiar series de tiempo

**Estado:** propuesta (se acepta con el PR de fundamentos).

**Contexto.** Hay que mostrar métricas de cientos de servicios posibles. Copiarlas todas a nuestra base exige
colectores, colas y almacenamiento, con más piezas que pueden fallar antes del cierre.

**Decisión.** Cada pantalla pide las métricas a la fuente (CloudWatch, Supabase, Cloud Monitoring) a través de la
API, con una caché corta en DynamoDB (TTL). Guardamos solo lo nuestro: conexiones, reglas, eventos de alerta,
tableros y costos en caché (Cost Explorer cobra cada consulta).

**Alternativas descartadas.** Ingesta periódica con EventBridge, SQS y DynamoDB de todas las métricas: más costosa
de construir y de operar, y la fuente ya guarda el historial.

**Consecuencias.** El evaluador de alertas consulta solo las métricas que tienen reglas. Si un proveedor no responde,
la pantalla lo dice con la antigüedad del último dato.
