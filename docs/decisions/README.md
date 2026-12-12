# Decisiones

Una decisión por archivo: `NNNN-<tema>.md`, numeradas en orden. Se registra aquí lo que afecta a más de un rol, para
que nadie (persona o agente) lo vuelva a discutir sin un dato nuevo.

Formato: **Estado** (`propuesta`, `aceptada`, `reemplazada por NNNN`), **Contexto** (el problema), **Decisión**,
**Alternativas descartadas** (y por qué), **Consecuencias**. Una decisión reemplazada no se borra: se marca y se
enlaza la que la reemplaza.

Las decisiones `0001` a `0005` llegan con los fundamentos del repositorio: quedan aceptadas cuando el equipo aprueba
y fusiona ese PR en `main`.

| # | Decisión |
|---|---|
| [0001](0001-contrato-unico.md) | El contrato OpenAPI es el único formato entre backend y tablero |
| [0002](0002-consultar-en-vivo.md) | Consultar a los proveedores en vivo con caché, sin copiar series de tiempo |
| [0003](0003-conexion-aws-por-rol.md) | Conectar cuentas de AWS con un rol de solo lectura, nunca con llaves |
| [0004](0004-tecnologias.md) | React + TypeScript, Lambdas en Python, AWS SAM, región us-east-2 |
| [0005](0005-division-por-piezas.md) | Dividir el trabajo por piezas demostrables, no por capas |
