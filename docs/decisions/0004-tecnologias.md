# 0004: React + TypeScript, Lambdas en Python, AWS SAM, región us-east-2

**Estado:** propuesta (se acepta con el PR de fundamentos).

**Contexto.** Cuatro personas con sus agentes, un plazo corto y un jurado de AWS.

**Decisión.**
- Tablero: React + TypeScript con Vite, publicado en AWS Amplify Hosting.
- Backend: Python 3.12 con boto3 en AWS Lambda, detrás de API Gateway (HTTP API).
- Datos: DynamoDB. Secretos: Secrets Manager. Correos: SNS. Tareas periódicas: EventBridge. IA: Bedrock.
  Escritura en v0.1.0: clave compartida (`x-claudios-key`; sustituyó a Cognito para la entrega).
- Infraestructura como código: un archivo de AWS SAM (`infra/template.yaml`). Cada integrante puede desplegar su
  copia con `sam deploy --stack-name claudios-<nombre>`.
- Región: `us-east-2` (Cost Explorer responde en `us-east-1`).

**Alternativas descartadas.** AWS CDK: más potente, pero más lento de aprender para un plazo corto. Un solo
lenguaje (TypeScript en todo): boto3 es la vía más directa para AWS, y el contrato OpenAPI ya une ambos lados.

**Consecuencias.** Cada servicio de AWS usado tiene un papel visible en la demo, porque el video debe explicar cómo
los usamos.
