# Guion del video de 5 minutos

Paso de entrega del issue #16. Actualizado el **14-12-2026 (noche, corte hacia `v0.1.0`)** sobre el estado real de `v0.0.0/toward-v0.1.0`: cada paso dice qué se ve, qué se hace, qué se dice, su estado real hoy y su Plan B. Alineado con [`docs/PLAN.md`](../PLAN.md) §6 y la investigación #9.

**Duración: 4:35 (versión completa) · 3:55 (versión solo AWS en vivo).** El reglamento pone el límite en 5:00 y quien lo excede queda descalificado, así que ambas versiones dejan margen suficiente. Cada texto, incluidas las variantes, está medido a un ritmo cómodo de locución (~130 palabras por minuto, no más de 2,2 por segundo), dejando aire en los pasos con acciones en pantalla (3, 5 y 7).

## Lo que manda el reglamento

Según [`docs/knowledge/competencia.md`](../knowledge/competencia.md) (reglamento §6), el video:

- Muestra los **objetivos** de la solución, sus **componentes principales** y una **demo funcional**.
- Dura **5:00 como máximo**; si se excede, el proyecto queda **descalificado** para elegir al ganador.
- Explica **cómo se usaron los servicios de AWS**.
- Puede mostrar fragmentos de **código** sin información sensible.

Los criterios y porcentajes del jurado no son públicos (#4 sigue abierto), así que el guion no se reparte según ningún peso. El «Favorito de la audiencia» sí está documentado y premia lo que la comunidad ve: el video tiene que entenderse solo.

| Lo que pide el reglamento | Dónde se cubre |
|---|---|
| Objetivos de la solución | Paso 2 |
| Componentes principales | Paso 9 (el diagrama) y los pasos 3 a 7, donde se ven funcionando |
| Demo funcional | Pasos 3 a 8, según lo que esté verificado al momento de grabar |
| Cómo se usan los servicios de AWS | Paso 9 (coincide 1:1 con la tabla del `README.md`) |
| 5:00 como máximo | Versión completa: 4:35 · Versión solo AWS en vivo: 3:55 |
| Código sin información sensible | Opcional: ningún paso lo muestra |

## Qué decimos del producto, y qué no

La idea que defendemos, según la investigación #9: **una sola pantalla, de solo lectura y sin configurar cada pieza, para AWS, Supabase y Firebase, con la salud y el costo de cada servicio, nombres simples y qué revisar.** Cada dato dice si es `real`, `estimated` o `demo`.

La pregunta del jurado, «¿por qué no un dashboard de CloudWatch?», se responde con honestidad **dentro del paso 2**: CloudWatch ve muy bien AWS; lo nuestro es una pantalla simple que junta lo de AWS con su costo y lo de Supabase y Firebase.

**No decir** (la evidencia está en contra, ver `docs/research/herramientas-existentes-y-diferencial.md`):

- que somos los únicos que se arman solos, que juntan proveedores o que explican con IA;
- nada de precio ni de «gratis» frente a Datadog, Grafana o CloudWatch;
- «en un clic»: el flujo real de AWS es abrir un enlace, crear la pila, copiar el identificador del rol y pegarlo; se dice «sin entregar llaves» o «sin llaves»;
- métricas en vivo de Supabase en plan Free: el endpoint no las promete (#14, #24);
- servicios que no estén activos en la demo (Amazon Cognito quedó retirado y reemplazado por `x-claudios-key`; Amazon Bedrock y Secrets Manager solo se nombran si sus pasos entran en el video final).

## Resumen de los pasos

| # | Tiempo | Qué se ve | Qué se hace | Estado hoy (14-12 noche) | Plan B |
|---|---|---|---|---|---|
| 1 | 0:00–0:20 | La consola de AWS con muchas pestañas | Se recorre rápido de una a otra | No depende del producto | Un collage fijo de capturas |
| 2 | 0:20–0:50 | El Panel de Claudios | Se muestra la pantalla completa y se responde «¿por qué no CloudWatch?» | En vivo con los servicios AWS activos detectados (`origin: real`; el número cambia según la actividad reciente), reintentos 429 (#68), fallos parciales (#69) y etiquetas de salud/costo (#76) fusionados; falta redesplegar API + sincronizar Amplify (#50) | Modo demo con los sellos «Demo» visibles si cayera la API |
| 3 | 0:50–1:30 | Conectar cuentas y el enlace de CloudFormation | Se muestra el mecanismo de rol sin llaves con la cuenta ya conectada y capturas con IDs tapados | `#20` cerrado, UI `#63` y recorte a 6 acciones `#65` fusionados; `AssumeRole` verificado en vivo en `claudios-demo` | Omitir la espera en vivo y usar la variante «cuenta ya conectada antes de grabar» |
| 4 | 1:30–1:55 | El Panel con servicios, salud y costo | Se muestran los servicios reales detectados, su salud y costo del mes con sello `Real` | Servicios activos detectados en vivo; Cost Explorer hoy devuelve `[]` en la cuenta demo (#31/#75, `#76` pendiente de redespliegue y caché 6h) | Texto neutro que funciona tanto con `$0` / `Sin dato` como con servicios en aviso/gasto |
| 5 | 1:55–2:25 | La página de un servicio (Lambda) | Se abren las gráficas por recurso y se fija una métrica en el Panel | `#59` (`#38`) y `#72` (etiquetas por recurso y métricas por turnos) fusionados; falta sincronizar Amplify | Mostrar solo las gráficas y alerta sugerida, sin fijar |
| 6 | 2:25–2:45 | Supabase y Firebase junto a AWS | Se señalan los proveedores adicionales conectados | Firebase (#74, #80, #84) fusionado y #71 en prueba OAuth; Supabase en borrador #82 (#73). Ojo: sin `x-claudios-key` en la pestaña solo se ve la cuenta pública AWS | Omitir el paso (Versión B) y dejarlo fuera del video |
| 7 | 2:45–3:20 | Límites y alertas | Se pulsa «Simular incidente» (`lambda-errors`), se muestra la alerta en historial y los correos | `#58`, `#66`, `#13` y `#32` fusionados/cerrados; flujo completo `firing` → `resolved` + ambos correos SNS verificados en vivo (falta sync de Amplify) | Mostrar historial y correos reales ya disparados si el botón no sincronizó a tiempo |
| 8 | 3:20–3:40 | Copiloto de IA | Se hace una pregunta sobre la cuenta | Backend `#62` y UI listos, pero `POST /copilot` hoy dio 502 en vivo (PR borrador `#77` pendiente de validar `bedrock failed:` en logs) | Omitir el paso (Versión B) y quitar Bedrock del Paso 9 y del `README.md` (#51) |
| 9 | 3:40–4:25 | El diagrama de la arquitectura | Se nombran los servicios de AWS en el orden de `docs/PLAN.md` §2 | Tabla del `README.md` ya integrada en `#78` (sin Cognito, con S3 y Amazon EventBridge) | Variante «solo AWS en vivo» (sin Bedrock ni Secrets Manager) |
| 10 | 4:25–4:35 | La URL de la demo y el repositorio | Se muestran ambos enlaces quietos | URL actual del hito en Amplify (#50); la final sale de `main` al fusionar `v0.1.0` | Mostrar el repositorio y el `README.md` |

## Antes de grabar

1. **Redesplegar la API y sincronizar Amplify:** verificar que la pila `claudios-demo` (#10, Sebastián) tenga los últimos merges (`#76`, `#80`, `#84`, y si entran, `#77` / `#82`) y sincronizar el fork de Amplify (#50, Daniel) comprobando en el pie de página que aparece el último commit del hito (`#58`, `#59`, `#68`, `#69`, `#72`, `#76`).
2. **Probar el asistente (`#15`, `#77`) y OAuth (`#71`, `#73`):** si antes de grabar `POST /copilot` sigue en 502 o Supabase/Firebase no están conectados en vivo (recuerda que sin `x-claudios-key` las lecturas anónimas solo muestran la cuenta pública de AWS), usa directamente la **Versión B (Solo AWS en vivo)** del teleprompter y actualiza la tabla de `README.md` (#51) para que nombre exactamente los mismos servicios.
3. **Clave del equipo cargada fuera de cámara:** antes de pulsar «Fijar en mi tablero» (paso 5) o «Simular incidente» (paso 7), escribe `x-claudios-key` en «Conectar cuentas» fuera de cámara. La clave vive solo en la pestaña del navegador; recargar la pestaña la borra.
4. **Enfriamiento del simulador:** `POST /simulate` (`lambda-errors`) tiene un cooldown de 5 minutos en DynamoDB (#32). Si acabas de probarlo en el ensayo, espera a que venza antes de grabar la toma real del paso 7 (y ten abiertos en otra ventana/pestaña los correos `firing` / `resolved` de SNS ya recibidos, con direcciones personales tapadas).
5. **Confirmar qué versión de guion se graba:** elige **Versión A** o **Versión B** en bloque antes de iniciar; nunca mezcles texto principal con variantes ni prometas un servicio que no salió en pantalla.
6. **Pantalla:** 1920×1080, zoom del navegador entre 110 % y 125 %, sin marcadores, sin notificaciones y una sola ventana.
7. **Cronometrar la locución completa en voz alta:** comprobar que Versión A quede por debajo de 4:40 (o Versión B por debajo de 4:05).
8. **Revisar «Qué tapar»**, abajo.

## Cuándo decidir qué entra

- Después del ensayo general, cada paso que no respondió en vivo pasa a su Plan B (o se usa la Versión B completa). No se depura en plena grabación.
- El límite de entrega es el **14-12 a las 23:59, hora de México** (15-12 a las 00:59 en Ecuador). Conviene terminar de grabar con margen suficiente para editar, tapar IDs, exportar, subir y verificar que el video dure **5:00 o menos**.
- Un video de **3:55** donde todo lo que se muestra funciona en vivo con datos reales es mucho más sólido ante el jurado que uno de 4:40 con pasos fallidos o simulados.

## Qué tapar al grabar y al subir

| Qué | Dónde aparece | Qué hacer |
|---|---|---|
| El número de cuenta de AWS (12 dígitos) | En el identificador del rol (`arn:aws:iam::<ID>:role/…`), en los IDs de servicio si se ven en URLs o en la barra de la consola | Taparlo con un recuadro en la edición; no pausar el video sobre esa pantalla |
| El identificador externo (`ExternalId`) | En el enlace de creación rápida de CloudFormation y en su pantalla de parámetros | Taparlo en edición junto con los parámetros del stack |
| Correos personales | La bandeja al mostrar los avisos `firing`/`resolved` de SNS | Usar un correo de demostración y recortar/tapar la lista de otros mensajes y remitentes/destinatarios |
| La clave del equipo (`x-claudios-key`) | Cualquier pantalla de configuración o del terminal | Escribirla antes de grabar; nunca mostrarla ni pegarla en cámara |
| Tokens de OAuth, llaves y secretos | Pantallas de Supabase, Google o la consola de AWS | No abrir esas páginas en cámara |
| El nombre de otras cuentas o proyectos | Selectores de cuenta, pestañas | Cerrar todo lo que no sea de la demo |

Si se muestra código, que sea un fragmento corto y sin secretos (el reglamento lo permite).

## Lista de revisión antes de entregar

Resumen de `docs/knowledge/competencia.md` («Entregables» y «Cómo nos medimos»):

- Repositorio público en GitHub (`main` actualizado desde `v0.0.0/toward-v0.1.0` como `v0.1.0`) con código y `README.md` completo, con la tabla «Cómo usamos AWS» alineada 1:1 con los servicios nombrados en el video (#51).
- Demo en línea funcionando en Amplify apuntando a `main` (#50) y conectada a la API desplegada.
- Video de 5:00 o menos que explica cada servicio de AWS usado.
- Nada sensible en el repositorio ni en el video.
- Entregado por el canal oficial antes del 14-12 a las 23:59, hora de México.

## Dónde difiere este guion de `docs/PLAN.md` §6

- Los siete pasos de `docs/PLAN.md` §6 se dividen en diez escenas operativas para la grabación: se separan el problema y la solución, «conectar» y «ver el panel», y se agrega un cierre con la URL de la demo y el repositorio.
- Tanto `docs/PLAN.md` §6 como este guion evitan decir «en un clic» y reflejan el flujo real sin llaves (CloudFormation + rol de solo lectura).
- Los pasos 6 (Supabase y Firebase) y 8 (Asistente con Bedrock) tienen una **Versión B** que los omite limpiamente si no quedan validados en vivo antes del corte, manteniendo la coherencia con la tabla de AWS del `README.md` (#51).

## Los pasos (detalle, estado y variantes)

### Paso 1 · 0:00–0:20 · El problema

**Qué se ve:** la consola de AWS con muchas pestañas abiertas, una por servicio (Lambda, CloudWatch, Cost Explorer, DynamoDB).

**Qué se hace:** pasar rápido de una pestaña a otra, y mostrar sin detenerse una pantalla de costos.

**Estado hoy:** no depende del producto. Se graba con una cuenta de prueba y sin ningún identificador de cuenta visible.

**Plan B:** un collage de capturas fijas, con el mismo texto.

> Tienes un proyecto en AWS y, para saber cómo va, saltas entre diez pestañas de la consola. Los costos viven en otra parte, y la factura te sorprende cuando ya pasó. Nosotros lo juntamos en una sola pantalla.

### Paso 2 · 0:20–0:50 · La solución, y por qué no CloudWatch

**Qué se ve:** el Panel de Claudios completo en Amplify, con el menú de la izquierda y los sellos `Real`.

**Qué se hace:** una pasada lenta por la pantalla, sin hacer clic todavía.

**Estado hoy:** el tablero está publicado en Amplify (#50) conectado a la API real (`claudios-demo`, servicios activos detectados con `origin: real`). Ya están fusionados en el hito los reintentos ante `429` (#68), la tolerancia a fallos parciales (#69) y la distinción entre salud/cero y «sin dato» (#76); falta sincronizar Amplify tras los últimos merges.

**Plan B:** si la API fallara al momento de grabar, modo demo con los sellos «Demo» visibles y aclarando que son datos de demostración.

> Esto es Claudios. Conectas tus cuentas una vez y ves, en un solo tablero, cada servicio con su salud, sus métricas y su costo, de solo lectura y con nombres simples. ¿Por qué no CloudWatch? CloudWatch ve muy bien AWS; nosotros juntamos en una pantalla simple lo de AWS, con su costo, y lo de Supabase y Firebase.

*(Si en Versión B se omiten Supabase y Firebase, cambiar la última frase por: «nosotros reunimos en una pantalla simple salud, métricas, costos y alertas en español, sin armar cada panel a mano.»)*

### Paso 3 · 0:50–1:30 · Conectar AWS

**Qué se ve:** la pantalla «Conectar cuentas» con la tarjeta de AWS en dos pasos y la cuenta real ya conectada (más captura breve del enlace de CloudFormation con el número de cuenta y `ExternalId` tapados).

**Qué se hace:** explicar el flujo sin llaves mostrando el enlace rápido y la conexión ya registrada.

**Estado hoy:** `#20` cerrado, la UI de conexión en dos pasos (`#63`) y el recorte a las 6 acciones IAM usadas (`#65`) están fusionados; `AssumeRole` con `ExternalId` está probado en vivo en `claudios-demo` con servicios reales detectados. Se recomienda usar la variante «cuenta ya conectada antes de grabar» para no gastar 3 minutos esperando CloudFormation ni exponer IDs reales.

**Plan B:** si hace falta mostrar la creación en vivo, acelerar la espera de CloudFormation en edición, avisar en pantalla («acelerado») y tapar `AccountId`, `RoleArn` y `ExternalId`.

> **Variante recomendada (cuenta ya conectada antes de grabar):** Para conectar AWS no pedimos llaves. Un enlace de CloudFormation crea, en tu cuenta, un rol con permisos de solo lectura que únicamente nuestra aplicación puede usar. Esta cuenta ya la conectamos antes de grabar, porque tarda unos minutos. Solo puede leer métricas, costos y registros.

### Paso 4 · 1:30–1:55 · Servicios, salud y costo

**Qué se ve:** el Panel con «Gasto del mes», «Servicios» y la lista de servicios AWS activos detectados con su estado y sello `Real`.

**Qué se hace:** recorrer la lista mostrando los servicios descubiertos automáticamente, su estado de salud y su gasto del mes.

**Estado hoy:** los servicios activos detectados en `claudios-demo` aparecen con `origin: real`. **Importante:** Cost Explorer devuelve `[]` actualmente en la cuenta demo (`#31` y `#75` abiertos; `#76` ya distingue `$0` de «Sin dato» pero falta redesplegar y esperar la expiración del caché de 6 horas). Por eso el texto no debe señalar un servicio «en rojo» ni una factura específica si en pantalla todos están sanos o dicen `Sin dato`.

**Plan B:** usar la redacción neutra de abajo, que es verdadera tanto si hay servicios en rojo/con costo como si todos están en verde o `Sin dato`.

> En cuanto se conecta, aparecen los servicios que la cuenta usa, cada uno con su salud y su gasto del mes cuando el proveedor entrega facturación. De un vistazo ves qué está sano y qué requiere atención, y cada dato lleva su sello de origen y la hora en que se consultó.

### Paso 5 · 1:55–2:25 · Una métrica, fijada

**Qué se ve:** la página del servicio **Lambda**, con sus métricas por recurso y sus nombres claros, y luego el regreso al Panel.

**Qué se hace:** señalar los nombres claros en español, los recursos diferenciados y la alerta sugerida; pulsar «Fijar en mi tablero» en una métrica y volver al Panel para verla en «Fijadas en tu tablero».

**Estado hoy:** el catálogo curado (#35), «Fijar en mi tablero» (`#59` / `#38`) y las gráficas diferenciadas por recurso con métricas por turnos (`#72`) están fusionados en el hito; falta sincronizar Amplify. **Requisito al grabar:** haber escrito `x-claudios-key` en «Conectar cuentas» fuera de cámara para que `PUT /dashboard` guarde la métrica.

**Plan B:** mostrar las métricas de Lambda y su alerta sugerida sin pulsar «Fijar», con la variante corta.

> Abrimos Lambda. Las métricas que importan tienen nombres claros en español, separadas por función y con una alerta sugerida. Si una nos interesa, la fijamos en el tablero y queda visible en el panel principal.
>
> **Variante, sin fijar:** Abrimos Lambda. Las métricas que importan tienen nombres claros en español, separadas por función y con una alerta sugerida.

### Paso 6 · 2:25–2:45 · Supabase y Firebase

**Qué se ve:** el Panel con servicios de Supabase y Firebase junto a los de AWS.

**Qué se hace:** señalar un proyecto de Supabase y uno de Firebase en la misma lista de servicios.

**Estado hoy:** conectores e integración API fusionados (`#46`, `#47`, `#57`) y mejoras de Firebase fusionadas (`#74`, `#80`, `#84`). Faltan completar pruebas en vivo de OAuth: Firebase en `#71` y Supabase (Secrets Manager) en borrador `#82` (`#73`). **Nota crítica:** en la configuración actual (#66), las lecturas anónimas sin `x-claudios-key` solo devuelven la conexión pública de AWS; para mostrar Supabase y Firebase en la grabación hay que tener `x-claudios-key` cargada en la pestaña (o habilitar lectura pública para esos conectores). Con el plan Free de Supabase no se prometen métricas.

**Plan B (Versión B):** omitir este paso por completo si `#71` o `#73` no quedaron probados en vivo antes del corte. No se muestra nada no verificado.

> Y no solo AWS: Supabase y Firebase entran en el mismo tablero, también en solo lectura con OAuth. Mostramos lo que cada proveedor permite leer según su plan.

### Paso 7 · 2:45–3:20 · Un incidente simulado

**Qué se ve:** «Límites y alertas», la tarjeta «Simular incidente», el historial de alertas y los correos recibidos por SNS.

**Qué se hace:** elegir «Errores en Lambda» (`lambda-errors`), pulsar «Simular incidente», cortar la espera en edición (avisando en pantalla) hasta ver la alerta `firing` en el historial, y mostrar el correo de aviso (y la recuperación `resolved` si corresponde).

**Estado hoy:** **probado en vivo de punta a punta en `claudios-demo`** (`#13` y `#32` cerrados, `#66` y `#58` fusionados). `POST /simulate` genera 6 errores reales, EventBridge evalúa cada minuto, registra transiciones `firing` y `resolved` y SNS envía los correos reales confirmados. Nota: `cost-spike` se rechaza por diseño para evitar cargos; falta sincronizar Amplify para ver la tarjeta `#58` en el sitio publicado y tener `x-claudios-key` cargada fuera de cámara.

**Plan B:** si la UI en Amplify no se actualizara a tiempo o estuviera en cooldown, mostrar el historial con las alertas reales ya registradas y la captura de los correos recibidos (con correos personales tapados).

> Ahora simulamos un incidente real en una función propia de prueba. Los errores suben, EventBridge evalúa la regla cada minuto, salta la alerta en el historial y nos llega un correo por Amazon SNS. Aquí cortamos la espera.

### Paso 8 · 3:20–3:40 · El asistente

**Qué se ve:** la pantalla «Copiloto de IA».

**Qué se hace:** escribir una pregunta («¿qué servicios tienen actividad o qué alertas se dispararon?») y mostrar la respuesta citando los datos consultados.

**Estado hoy:** el backend (`#62`) y la vista existen, pero **`POST /copilot` respondió 502 en vivo hoy** (el PR borrador `#77` cambia al perfil `us.amazon.nova-lite-v1:0`, pendiente de confirmar `bedrock failed:` en logs).

**Plan B (Versión B):** omitir este paso por completo si el 502 no queda resuelto en vivo antes de grabar, y retirar Bedrock del Paso 9 y de la tabla del `README.md` (#51).

> Y podemos preguntarle al asistente qué pasó y qué revisar. Consulta nuestras rutas de lectura con Amazon Bedrock y responde citando exactamente de qué servicio salió cada dato.

### Paso 9 · 3:40–4:25 · Cómo usamos AWS

**Qué se ve:** el diagrama de arquitectura de `docs/PLAN.md` §2, servicio por servicio.

**Qué se hace:** señalar cada servicio mientras se nombra, en el orden del diagrama.

**Estado hoy:** la tabla «Cómo usamos AWS» del `README.md` ya fue unificada en `#78` (sin Cognito, con S3 y Amazon EventBridge). **Regla obligatoria del reglamento y `#51`:** el video solo debe nombrar los servicios que la demo usa de verdad en la versión grabada.

**Regla modular para no mentir:**
- Si entran Bedrock (paso 8) **y** OAuth con Secrets Manager (paso 6): usar **Variante completa**.
- Si no entra ninguno de los dos (Versión B): usar **Variante solo AWS en vivo**.
- Si entra **solo uno** (por ejemplo Bedrock sí pero OAuth no, o viceversa): usar la **Variante solo AWS en vivo** y sumar únicamente la frase del servicio que sí funcionó (`«Bedrock responde al asistente.»` o `«Secrets Manager cifra los tokens de Supabase y Google.»`), ajustando igual el `README.md` (#51).

> **Variante completa (Versión A):** Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer entregan métricas, registros y costos. IAM, STS y CloudFormation crean la conexión sin llaves con la plantilla guardada en S3. DynamoDB guarda conexiones, reglas, alertas y caché; EventBridge evalúa cada minuto y SNS envía los correos. Bedrock responde al asistente y Secrets Manager cifra los tokens de OAuth. Todo se despliega con SAM.
>
> **Variante solo AWS en vivo (Versión B — todo ya probado hoy):** Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer entregan métricas, registros y costos. IAM, STS y CloudFormation crean la conexión sin llaves con la plantilla guardada en S3. DynamoDB guarda conexiones, reglas, alertas y caché; EventBridge evalúa cada minuto y SNS envía los correos. Todo se despliega con SAM.

### Paso 10 · 4:25–4:35 · Dónde probarlo

**Qué se ve:** la dirección de la demo en Amplify y el repositorio en GitHub (`github.com/braulioc8/claudios_project`).

**Qué se hace:** mostrar ambos enlaces quietos unos segundos.

**Estado hoy:** la URL final saldrá de `main` cuando `v0.0.0/toward-v0.1.0` se fusione como `v0.1.0`.

**Plan B:** si la demo estuviera caída, mostrar el repositorio y el `README.md`.

> Pruébalo en el enlace de la demo; el código abierto y la arquitectura están en nuestro repositorio de GitHub. Gracias.

---

## Guion corrido listo para grabar (teleprompter)

Elige **una sola versión** completa antes de empezar a grabar. Todas las marcas de tiempo son de referencia para mantener un ritmo tranquilo (~130 palabras por minuto).

### Versión A — Completa (si OAuth #71/#73 y Bedrock #15/#77 quedan validados en vivo · ~4:35)

- **[0:00–0:20]** `[PANTALLA: consola de AWS con varias pestañas abiertas: Lambda, CloudWatch, Cost Explorer, DynamoDB]` `[TAPAR: ID de cuenta arriba a la derecha]`
  Tienes un proyecto en AWS y, para saber cómo va, saltas entre diez pestañas de la consola. Los costos viven en otra parte, y la factura te sorprende cuando ya pasó. Nosotros lo juntamos en una sola pantalla.

- **[0:20–0:50]** `[PANTALLA: Panel principal de Claudios en Amplify, vista completa con sellos Real]`
  Esto es Claudios. Conectas tus cuentas una vez y ves, en un solo tablero, cada servicio con su salud, sus métricas y su costo, de solo lectura y con nombres simples. ¿Por qué no CloudWatch? CloudWatch ve muy bien AWS; nosotros juntamos en una pantalla simple lo de AWS, con su costo, y lo de Supabase y Firebase.

- **[0:50–1:30]** `[PANTALLA: pestaña «Conectar cuentas» con AWS conectado + captura breve del quick-create de CloudFormation]` `[TAPAR: AccountId, RoleArn y ExternalId]`
  Para conectar AWS no pedimos llaves. Un enlace de CloudFormation crea, en tu cuenta, un rol con permisos de solo lectura que únicamente nuestra aplicación puede usar. Esta cuenta ya la conectamos antes de grabar, porque tarda unos minutos. Solo puede leer métricas, costos y registros.

- **[1:30–1:55]** `[PANTALLA: Panel principal mostrando servicios AWS descubiertos, salud y gasto del mes]`
  En cuanto se conecta, aparecen los servicios que la cuenta usa, cada uno con su salud y su gasto del mes cuando el proveedor entrega facturación. De un vistazo ves qué está sano y qué requiere atención, y cada dato lleva su sello de origen y la hora en que se consultó.

- **[1:55–2:25]** `[PANTALLA: detalle de Lambda -> gráficas por función -> clic en «Fijar en mi tablero» -> volver al Panel]`
  Abrimos Lambda. Las métricas que importan tienen nombres claros en español, separadas por función y con una alerta sugerida. Si una nos interesa, la fijamos en el tablero y queda visible en el panel principal.

- **[2:25–2:45]** `[PANTALLA: Panel mostrando servicios de Supabase y Firebase junto a los de AWS]`
  Y no solo AWS: Supabase y Firebase entran en el mismo tablero, también en solo lectura con OAuth. Mostramos lo que cada proveedor permite leer según su plan.

- **[2:45–3:20]** `[PANTALLA: «Límites y alertas» -> «Simular incidente» (lambda-errors) -> corte en edición -> historial con alerta firing -> correo real SNS]` `[TAPAR: correos personales]`
  Ahora simulamos un incidente real en una función propia de prueba. Los errores suben, EventBridge evalúa la regla cada minuto, salta la alerta en el historial y nos llega un correo por Amazon SNS. Aquí cortamos la espera.

- **[3:20–3:40]** `[PANTALLA: «Copiloto de IA» -> escribir pregunta y mostrar respuesta citando fuentes]`
  Y podemos preguntarle al asistente qué pasó y qué revisar. Consulta nuestras rutas de lectura con Amazon Bedrock y responde citando exactamente de qué servicio salió cada dato.

- **[3:40–4:25]** `[PANTALLA: diagrama de arquitectura de docs/PLAN.md §2, señalando cada servicio]`
  Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer entregan métricas, registros y costos. IAM, STS y CloudFormation crean la conexión sin llaves con la plantilla guardada en S3. DynamoDB guarda conexiones, reglas, alertas y caché; EventBridge evalúa cada minuto y SNS envía los correos. Bedrock responde al asistente y Secrets Manager cifra los tokens de OAuth. Todo se despliega con SAM.

- **[4:25–4:35]** `[PANTALLA: tarjeta/diapositiva final con URL de la demo en Amplify y URL del repo en GitHub]`
  Pruébalo en el enlace de la demo; el código abierto y la arquitectura están en nuestro repositorio de GitHub. Gracias.

### Versión B — Solo AWS probado en vivo hoy (si OAuth o Bedrock no cierran antes de grabar · ~3:55)

- **[0:00–0:20]** `[PANTALLA: consola de AWS con varias pestañas abiertas]` `[TAPAR: ID de cuenta]`
  Tienes un proyecto en AWS y, para saber cómo va, saltas entre diez pestañas de la consola. Los costos viven en otra parte, y la factura te sorprende cuando ya pasó. Nosotros lo juntamos en una sola pantalla.

- **[0:20–0:50]** `[PANTALLA: Panel principal de Claudios en Amplify, vista completa con sellos Real]`
  Esto es Claudios. Conectas tu cuenta una vez y ves, en un solo tablero, cada servicio con su salud, sus métricas y su costo, de solo lectura y con nombres simples. ¿Por qué no CloudWatch? CloudWatch ve muy bien AWS; nosotros reunimos en una pantalla simple salud, métricas, costos y alertas en español, sin armar cada panel a mano.

- **[0:50–1:30]** `[PANTALLA: «Conectar cuentas» con AWS conectado + captura del quick-create de CloudFormation]` `[TAPAR: AccountId, RoleArn y ExternalId]`
  Para conectar AWS no pedimos llaves. Un enlace de CloudFormation crea, en tu cuenta, un rol con permisos de solo lectura que únicamente nuestra aplicación puede usar. Esta cuenta ya la conectamos antes de grabar, porque tarda unos minutos. Solo puede leer métricas, costos y registros.

- **[1:30–1:55]** `[PANTALLA: Panel principal con los servicios reales, salud y gasto del mes]`
  En cuanto se conecta, aparecen los servicios que la cuenta usa, cada uno con su salud y su gasto del mes cuando el proveedor entrega facturación. De un vistazo ves qué está sano y qué requiere atención, y cada dato lleva su sello de origen y la hora en que se consultó.

- **[1:55–2:25]** `[PANTALLA: detalle de Lambda -> gráficas por función -> «Fijar en mi tablero» -> volver al Panel]`
  Abrimos Lambda. Las métricas que importan tienen nombres claros en español, separadas por función y con una alerta sugerida. Si una nos interesa, la fijamos en el tablero y queda visible en el panel principal.

- **[2:25–3:00]** `[PANTALLA: «Límites y alertas» -> «Simular incidente» (lambda-errors) -> corte en edición -> historial con alerta firing -> correo real SNS]` `[TAPAR: correos personales]`
  Ahora simulamos un incidente real en una función propia de prueba. Los errores suben, EventBridge evalúa la regla cada minuto, salta la alerta en el historial y nos llega un correo por Amazon SNS. Aquí cortamos la espera.

- **[3:00–3:45]** `[PANTALLA: diagrama de arquitectura de docs/PLAN.md §2, señalando los servicios activos]`
  Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer entregan métricas, registros y costos. IAM, STS y CloudFormation crean la conexión sin llaves con la plantilla guardada en S3. DynamoDB guarda conexiones, reglas, alertas y caché; EventBridge evalúa cada minuto y SNS envía los correos. Todo se despliega con SAM.

- **[3:45–3:55]** `[PANTALLA: tarjeta/diapositiva final con URL de la demo en Amplify y URL del repo en GitHub]`
  Pruébalo en el enlace de la demo; el código abierto y la arquitectura están en nuestro repositorio de GitHub. Gracias.
