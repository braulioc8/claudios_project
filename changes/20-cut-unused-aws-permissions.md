La conexión AWS conserva únicamente los permisos que el backend usa para métricas, alarmas, registros y costos actuales.
Se quitan acciones de Logs Insights, pronósticos, alias de cuenta y `cloudwatch:DescribeAlarmsForMetric`, que no tienen una ruta implementada.
