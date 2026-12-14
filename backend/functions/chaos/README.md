# Simulador de incidentes (#32)

Este paquete contiene el simulador de la demo. `POST /simulate` acepta solo `lambda-errors` y `lambda-latency`, requiere `x-claudios-key`, adquiere un enfriamiento de cinco minutos por workspace en la tabla de la aplicación y ejecuta una cantidad fija de invocaciones síncronas. `cost-spike` se rechaza para evitar cargos. El probe se llama `${AWS::StackName}-chaos` (por ejemplo, `claudios-demo-chaos`) y solo se puede invocar desde la Lambda `${AWS::StackName}-api` en la misma cuenta y región. La política IAM de API autoriza únicamente el ARN exacto del probe creado por la pila.

`lambda-errors` ejecuta seis fallos controlados para superar el umbral de ejemplo de cinco errores en cinco minutos. `lambda-latency` duerme cinco segundos fijos. `cost-spike` se rechaza: no se crean recursos ni consumo facturable para representar un aumento de costo.

La ruta devuelve `202` con `scenario` y `startedAt` si las invocaciones terminaron como se esperaba; escenarios inválidos devuelven `400`, el enfriamiento activo `429` y una configuración ausente `503`. Un fallo a mitad de la secuencia devuelve `502` con el conteo de invocaciones aceptadas e intentadas para que el operador no repita una acción con efectos posibles. La clave `WRITE_KEY` no debe incluirse en el código del navegador. La regla de alertas de errores debe usar la dimensión CloudWatch `FunctionName` con el nombre físico del probe desplegado, como `claudios-demo-chaos`.

La carga interna tiene el formato exacto `{"scenario":"...","sequence":1}` y no incluye identificadores, ARN ni datos de cuenta. El handler no registra el evento ni los valores de la solicitud.

Pruebas sin AWS real:

```bash
python -m unittest discover -s backend/functions/chaos/tests -v
```
