# Simulador de incidentes (#32)

Este paquete contiene el núcleo aislado del simulador. `start_simulation` acepta solo `lambda-errors` y `lambda-latency`, exige que la función objetivo sea `claudios-chaos` en la misma cuenta y región del runtime, adquiere un enfriamiento por workspace en la tabla de la aplicación y ejecuta una cantidad fija de invocaciones síncronas. El probe no acepta nombres de cuenta, ARN ni recursos en su carga. Las invocaciones síncronas evitan que los errores intencionales activen los reintentos automáticos de Lambda.

`lambda-errors` ejecuta seis fallos controlados para superar el umbral de ejemplo de cinco errores en cinco minutos. `lambda-latency` duerme cinco segundos fijos. `cost-spike` se rechaza: no se crean recursos ni consumo facturable para representar un aumento de costo.

La API todavía responde `501` en `POST /simulate`. Plataforma debe integrar el paquete con una ruta autenticada, la Lambda `claudios-chaos` y una política `lambda:InvokeFunction` limitada al ARN exacto de esa función. La clave `WRITE_KEY` no debe incluirse en el código del navegador. La regla de alertas de errores debe usar la dimensión `FunctionName: claudios-chaos`.

Pruebas sin AWS real:

```bash
python -m unittest discover -s backend/functions/chaos/tests -v
```
