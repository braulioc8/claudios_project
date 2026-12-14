# Guion del video de 5 minutos

Primer paso del issue #16. Borrador del 13-12-2026, con el «Estado hoy» actualizado el 14-12 a mediodía, escrito con lo que funciona **ese día**: cada paso dice qué se ve, qué se hace, qué se dice, en qué estado está hoy y qué se hace si no funciona al grabar, con su texto alterno cuando el Plan B cambia lo que se dice. Parte de [`docs/PLAN.md`](../PLAN.md) §6 y no lo cambia (lo cambian #55 y #56).

**Duración: 4:40.** El reglamento pone el límite en 5:00 y quien lo excede queda descalificado, así que el guion deja 20 segundos de margen. Cada texto, incluidas las variantes, está medido a un ritmo cómodo de locución, de unas 130 palabras por minuto (no más de 2,2 por segundo). Los pasos con acciones en pantalla (3, 5 y 7) llevan menos texto a propósito, para dejar aire a lo que se ve.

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
| Demo funcional | Pasos 3 a 8, según lo que funcione el día de grabar |
| Cómo se usan los servicios de AWS | Paso 9 |
| 5:00 como máximo | El guion suma 4:40 |
| Código sin información sensible | Opcional: ningún paso lo muestra |

## Qué decimos del producto, y qué no

La idea que defendemos, según la investigación #9: **una sola pantalla, de solo lectura y sin configurar cada pieza, para AWS, Supabase y Firebase, con la salud y el costo de cada servicio, nombres simples y qué revisar.** Cada dato dice si es real, estimado o demo.

La pregunta del jurado, «¿por qué no un dashboard de CloudWatch?», se responde con honestidad **dentro del paso 2**: CloudWatch ve muy bien AWS; lo nuestro es una pantalla simple que junta lo de AWS con su costo y lo de Supabase y Firebase.

**No decir** (la evidencia está en contra, ver `docs/research/herramientas-existentes-y-diferencial.md`):

- que somos los únicos que se arman solos, que juntan proveedores o que explican con IA;
- nada de precio ni de «gratis» frente a Datadog, Grafana o CloudWatch;
- «en un clic»: el flujo real de AWS es abrir un enlace, crear la pila, copiar el identificador del rol y pegarlo; se dice «sin llaves», no «en un clic»;
- métricas en vivo de Supabase en plan Free: el endpoint no las promete (#14, #24).

## Resumen de los pasos

| # | Tiempo | Qué se ve | Qué se hace | Estado hoy | Plan B |
|---|---|---|---|---|---|
| 1 | 0:00–0:20 | La consola de AWS con muchas pestañas | Se recorre rápido de una a otra | No depende del producto | Un collage fijo de capturas |
| 2 | 0:20–0:50 | El Panel de Claudios | Se muestra la pantalla completa y se responde «¿por qué no CloudWatch?» | Funciona en modo demo; con datos reales falta conectar una cuenta y apuntar el sitio a la API (#50) | Modo demo, con los sellos «Demo» a la vista |
| 3 | 0:50–1:35 | Conectar cuentas y el enlace de CloudFormation | Se conecta AWS y se pega el identificador del rol | La pantalla ya existe (#63); sin probar de punta a punta en la pila publicada (#66) | Cuenta ya conectada y capturas con el ID tapado, o se omite |
| 4 | 1:35–2:00 | El Panel con servicios, salud y costo | Se señala un servicio en rojo y uno con aviso | Funciona en modo demo; con datos reales falta conectar una cuenta | Modo demo |
| 5 | 2:00–2:30 | La página de un servicio | Se abren las métricas y se fija una | Fijar está en #59, sin fusionar | Solo las métricas, sin fijar |
| 6 | 2:30–2:50 | Supabase y Firebase junto a AWS | Se muestran los tres proveedores en el tablero | Conectores listos; sin probar con cuentas reales (#14) | Omitir el paso |
| 7 | 2:50–3:25 | Límites y alertas | Se pulsa «Simular incidente» y salta la alerta | La tarjeta está en #58, sin fusionar; en vivo falla hasta #31 y #32 | Modo demo con su variante de texto |
| 8 | 3:25–3:45 | Copiloto de IA | Se hace una pregunta | Fusionado (#62), sin probar en la pila publicada; en demo contesta un ejemplo | Variante de demo, u omitir el paso |
| 9 | 3:45–4:30 | El diagrama de la arquitectura | Se nombran los servicios de AWS uno por uno | Basado en el README de hoy; #55 y #56 lo ajustan | Variante reducida: solo lo desplegado ese día |
| 10 | 4:30–4:40 | La URL de la demo y el repositorio | Se muestran los dos enlaces | La URL de hoy es del hito; la final sale de `main` | Mostrar el repositorio y el README |

## Antes de grabar

1. **La API publicada al día** (#10, Sebastián). `OPTIONS /services` ya responde 204 (comprobado el 14-12 a las 12:58), así que el arreglo de CORS (#48) está publicado. La última actualización de la pila se revirtió porque al rol de despliegue le falta un permiso de SQS (#66, borrador): hasta que eso se arregle, lo fusionado después puede no estar publicado.
2. **#58 y #59 fusionados** y el sitio de la demo reconstruido (#50), para que existan «Simular incidente» y «Fijar en mi tablero».
3. **Un ensayo general de punta a punta** con la cuenta real: conectar, ver, fijar, simular, recibir el correo, preguntar al asistente. Lo que falle ahí se resuelve con su Plan B de la tabla, antes de grabar, y se elige para cada paso **el texto principal o su variante**: no se mezclan.
4. **Confirmar la suscripción del correo** de las alertas en SNS: sin esa confirmación el correo del paso 7 no llega.
5. **Las cuentas ya conectadas** antes de empezar a grabar el paso 3; la espera de CloudFormation se corta o se acelera, y se dice en pantalla («acelerado»). Conectar una cuenta pide la clave del equipo: el tablero ya tiene el campo donde se escribe y la pantalla de AWS en dos pasos (#63, fusionado). La clave solo vive en la pestaña del navegador.
6. **Pantalla:** 1920×1080, zoom del navegador entre 110 % y 125 %, sin marcadores, sin notificaciones y una sola ventana.
7. **Cronometrar la locución completa en voz alta:** tiene que durar 4:40 o menos, no solo caber en el papel.
8. **Revisar «Qué tapar»**, abajo.

## Cuándo decidir qué entra (propuesta, no es una decisión del equipo)

- Después del ensayo general, cada paso que falló pasa a su Plan B. No se intenta arreglar durante la grabación.
- El límite de entrega es el 14-12 a las 23:59, hora de México (15-12 a las 00:59 en Ecuador). Se propone **terminar de grabar con al menos tres horas de margen**, porque editar, exportar y subir también toman tiempo.
- Si al final solo funcionan los pasos 1, 2, 4, 5 y 9 en modo demo, el video dura unos 2:40 con el cierre. Es más fuerte un video honesto y corto que uno de 5 minutos con algo fingido.

## Qué tapar al grabar y al subir

| Qué | Dónde aparece | Qué hacer |
|---|---|---|
| El número de cuenta de AWS (12 dígitos) | En el identificador del rol (`arn:aws:iam::<ID>:role/…`) y en la barra de la consola | Taparlo con un recuadro en la edición; no pausar el video sobre esa pantalla |
| El identificador externo (`ExternalId`) | En el enlace de creación rápida de CloudFormation y en su pantalla de parámetros | No es un secreto de la cuenta, pero conviene taparlo |
| Correos personales | La bandeja al mostrar el aviso, la barra del navegador | Usar un correo de demostración y ocultar la lista de otros mensajes |
| La clave del equipo (`x-claudios-key`) | Cualquier pantalla de configuración o del terminal | No mostrarla ni pegarla; si se enseña código, que no la contenga |
| Tokens de OAuth, llaves y secretos | Pantallas de Supabase, Google o la consola de AWS | No abrir esas páginas en cámara |
| El nombre de otras cuentas o proyectos | Selectores de cuenta, pestañas | Cerrar todo lo que no sea de la demo |

Si se muestra código, que sea un fragmento corto y sin secretos (el reglamento lo permite).

## Lista de revisión antes de entregar

Resumen de `docs/knowledge/competencia.md` («Entregables» y «Cómo nos medimos»):

- Repositorio público en GitHub con el código y un README completo, con la tabla «Cómo usamos AWS» solo con los servicios que la demo usa de verdad (#51).
- Demo en línea funcionando.
- Video de 5:00 o menos que explica cada servicio de AWS usado.
- Nada sensible en el repositorio ni en el video.
- Entregado por el canal oficial antes del 14-12 a las 23:59, hora de México.

## Dónde difiere este guion de `docs/PLAN.md` §6

- Los siete pasos del plan se vuelven diez: se separan el problema y la solución, «conectar» y «ver el panel», y se agrega un cierre con la dirección de la demo.
- El plan dice «en un clic»; el guion dice «sin llaves» y muestra los pasos reales.
- El plan da por hecho que «llega el correo» y que el asistente responde: ambos pasos dependen de #31 y de que la pila publicada se actualice (#66), y tienen su variante de texto y su Plan B.
- El plan propone Supabase y Firebase siempre; el guion los condiciona a que se hayan probado con cuentas reales.
- La frase final del plan, «la aplicación se monitorea a sí misma… con datos reales», se deja fuera de los cinco minutos: solo sería cierta si se conecta la cuenta de `claudios-demo`, y no hay tiempo para explicarla.
- #55 reescribe §6 con los mismos siete pasos y agrega criterios sobre qué decir. Este guion es compatible; al fusionar #55 hay que releer los dos juntos.
- Dato para el paso 9: retirado de la tabla por #56: Cognito.

## Los pasos

### Paso 1 · 0:00–0:20 · El problema

**Qué se ve:** la consola de AWS con muchas pestañas abiertas, una por servicio.

**Qué se hace:** pasar rápido de una pestaña a otra, y mostrar sin detenerse una pantalla de costos.

**Estado hoy:** no depende del producto. Se graba con una cuenta de prueba y sin ningún identificador de cuenta visible.

**Plan B:** un collage de capturas fijas, con el mismo texto.

> Tienes un proyecto en AWS y, para saber cómo va, saltas entre diez pestañas de la consola. Los costos viven en otra parte, y la factura te sorprende cuando ya pasó. Nosotros lo juntamos en una sola pantalla.

### Paso 2 · 0:20–0:50 · La solución, y por qué no CloudWatch

**Qué se ve:** el Panel de Claudios completo, con el menú de la izquierda.

**Qué se hace:** una pasada lenta por la pantalla, sin hacer clic todavía.

**Estado hoy:** el tablero está publicado en modo demo (#50) y funciona con datos de ejemplo marcados «Demo». La API publicada ya responde al navegador (CORS, #48). Para datos reales falta poner la dirección de la API en el sitio (#50) y conectar una cuenta.

**Plan B:** modo demo, con los sellos «Demo» a la vista y diciendo que son datos de demostración.

> Esto es Claudios. Conectas tus cuentas una vez y ves, en un solo tablero, cada servicio con su salud, sus métricas y su costo, de solo lectura y con nombres simples. ¿Por qué no CloudWatch? CloudWatch ve muy bien AWS; nosotros juntamos en una pantalla simple lo de AWS, con su costo, y lo de Supabase y Firebase.

### Paso 3 · 0:50–1:35 · Conectar AWS

**Qué se ve:** la pantalla «Conectar cuentas» y, al pulsar, el enlace de CloudFormation que crea el rol.

**Qué se hace:** iniciar la conexión, crear la pila (la espera se acelera y se dice en pantalla), copiar el identificador del rol y pegarlo.

**Estado hoy:** la pantalla existe: «Conectar cuentas» ya ofrece AWS en dos pasos (abrir el enlace de CloudFormation y pegar el identificador del rol) y tiene el campo de la clave del equipo (#63, fusionado). **Falta probarlo de punta a punta en la pila publicada:** según el borrador #66 de Sebastián, la última actualización de la pila se revirtió por un permiso de SQS que le falta al rol de despliegue, y todavía no se registró una cuenta real (#13 sigue abierto).

**Plan B:** la cuenta ya conectada antes de grabar (antes de grabar, punto 5), más capturas del enlace de CloudFormation con el número de cuenta tapado; se cuenta el mecanismo sin mostrar la espera, con la variante de texto. Requiere la pila al día (#66) y a alguien con la clave. Si no se puede, se omite el paso: el video dura 45 segundos menos.

> Para conectar AWS no pedimos llaves. Se abre un enlace de CloudFormation que crea, en tu cuenta, un rol con permisos de solo lectura, que únicamente nuestra aplicación puede usar. Esperamos a que termine; aquí lo aceleramos. Copiamos el identificador del rol, lo pegamos, y la cuenta queda conectada. Solo puede leer métricas, costos y registros.
>
> **Variante, cuenta ya conectada antes de grabar:** Para conectar AWS no pedimos llaves. Un enlace de CloudFormation crea, en tu cuenta, un rol con permisos de solo lectura, que únicamente nuestra aplicación puede usar. Esta cuenta ya la conectamos antes de grabar, porque tarda unos minutos. Solo puede leer métricas, costos y registros.

### Paso 4 · 1:35–2:00 · Servicios, salud y costo

**Qué se ve:** el Panel con «Gasto del mes», «Servicios» y la lista de servicios con su estado.

**Qué se hace:** señalar un servicio en estado crítico y otro con aviso, su costo del mes, y un sello «Demo» o «Real».

**Estado hoy:** funciona hoy en modo demo (resumen de gasto, servicios con salud y sellos «Demo»). Con una cuenta real falta conectarla (paso 3).

**Plan B:** modo demo, diciendo que los datos son de ejemplo.

> En cuanto se conecta, aparecen solos los servicios que la cuenta usa, cada uno con su salud y su costo del mes. Un servicio en rojo y otro con aviso se ven de un vistazo. Y cada dato lleva su sello: real, estimado o demostración.

### Paso 5 · 2:00–2:30 · Una métrica, fijada

**Qué se ve:** la página de un servicio, por ejemplo Lambda, con sus métricas.

**Qué se hace:** señalar los nombres claros y la alerta sugerida, pulsar «Fijar en mi tablero» en una métrica y volver al Panel para verla ahí.

**Estado hoy:** abrir un servicio con métricas curadas funciona en demo (catálogo de #35). «Fijar en mi tablero» está en el PR #59, sin fusionar. Contra la API real, fijar escribe y pide la clave del equipo, que ya se escribe en el tablero (#63). Quien fusione el segundo de #58 y #59 tiene que resolver un choque en `client.ts` y `client.test.ts`.

**Plan B:** mostrar solo las métricas y la alerta sugerida, sin fijar, con la variante de texto.

> Abrimos un servicio, por ejemplo Lambda. Las métricas que importan tienen nombres claros y una alerta sugerida. Si una nos interesa, la fijamos en el tablero, y aparece en el panel principal.
>
> **Variante, sin fijar:** Abrimos un servicio, por ejemplo Lambda. Las métricas que importan tienen nombres claros y una alerta sugerida.

### Paso 6 · 2:30–2:50 · Supabase y Firebase

**Qué se ve:** el Panel con los servicios de los tres proveedores en la misma lista.

**Qué se hace:** señalar un servicio de Supabase y uno de Firebase junto a los de AWS.

**Estado hoy:** los conectores y su integración en la API están fusionados (#46, #47 y #57). Faltan crear las apps de OAuth en Supabase y Google y probarlas con cuentas reales (#14). En modo demo, «Conectar cuentas» solo muestra un aviso: no hay conexión real que mostrar. Con el plan Free de Supabase no se prometen métricas.

**Plan B:** omitir el paso por completo y repartir sus 20 segundos entre los pasos 7 y 9. No se muestra nada que no se haya probado.

> Y no solo AWS: Supabase y Firebase entran en el mismo tablero, también en solo lectura. Mostramos lo que cada proveedor nos permite leer con su plan.

### Paso 7 · 2:50–3:25 · Un incidente simulado

**Qué se ve:** «Límites y alertas», la tarjeta «Simular incidente» y el historial de alertas.

**Qué se hace:** elegir un incidente, pulsar el botón, esperar a que aparezca la alerta (la espera se corta en la edición y se dice) y mostrar el correo.

**Estado hoy:** la tarjeta está en el PR #58, sin fusionar, y funciona en modo demo (alerta de ejemplo marcada «Demo» y el aviso de que no se envía correo). En vivo, el tablero ya envía la clave del equipo (#63), pero `POST /simulate` responde 501 hasta que llegue #32 (borrador #53), y `GET /alerts` con una cuenta conectada da una lista vacía hasta que llegue #31 (borrador #52). El correo lo envía SNS (#31). Ambos dependen además de que la pila se actualice (#66).

**Plan B:** mostrar la tarjeta en modo demo con la variante de texto, que dice que es de demostración; enseñar un correo real solo si #31 ya llegó a enviar uno.

> Ahora simulamos un incidente: una función que falla varias veces seguidas. Los errores suben, salta la alerta en el historial y nos llega un correo, enviado por Amazon SNS. Detrás hay una regla que se evalúa cada minuto. Aquí cortamos la espera.
>
> **Variante, modo demo:** Ahora simulamos un incidente: una función que falla varias veces seguidas. En esta demostración la alerta es de ejemplo y no se envía correo. Así está diseñado: una regla se evalúa cada minuto y Amazon SNS envía el aviso.

### Paso 8 · 3:25–3:45 · El asistente

**Qué se ve:** la pantalla «Copiloto de IA».

**Qué se hace:** escribir una pregunta, por ejemplo qué pasó con la alerta, y mostrar la respuesta.

**Estado hoy:** el asistente con Bedrock está fusionado en el hito (#62) y el tablero ya envía la clave del equipo (#63). No se probó en la pila publicada, que no se ha podido actualizar (#66). En modo demo el tablero contesta con un texto de ejemplo marcado «Demo».

**Plan B:** la variante de demo, o omitir el paso y su frase; el tiempo se reparte entre los pasos 7 y 9.

> Y podemos preguntarle al asistente qué pasó y qué revisar. Responde con los datos de la cuenta conectada.
>
> **Variante, modo demo:** Y podemos preguntarle al asistente qué pasó y qué revisar. Aquí responde con datos de ejemplo.

### Paso 9 · 3:45–4:30 · Cómo usamos AWS

**Qué se ve:** el diagrama de arquitectura de `docs/PLAN.md` §2, servicio por servicio.

**Qué se hace:** señalar cada servicio mientras se nombra, en el orden del diagrama.

**Estado hoy:** el texto sale de la tabla «Cómo usamos AWS» del README de hoy y la compara un verificador; #55 y #56 (sin fusionar) la ajustan, y #56 retira Cognito. EventBridge depende de #31; Bedrock está fusionado (#62), sin probar en la pila publicada; Secrets Manager, de #14. Regla del README: solo los servicios que la demo usa de verdad.

**Plan B:** la variante reducida: nombrar únicamente los servicios que ese día estén desplegados y se usen, y no decir los demás.

> Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer son la fuente de las métricas y los costos. IAM, STS y CloudFormation hacen la conexión sin llaves, con la plantilla guardada en S3. DynamoDB guarda reglas y alertas, EventBridge las evalúa y SNS envía los correos. Bedrock responde al asistente y Secrets Manager guarda los tokens de Supabase y Google. Todo se despliega con SAM.
>
> **Variante reducida, solo lo desplegado:** Así usamos AWS. Amplify publica el tablero. API Gateway y Lambda corren la lógica. CloudWatch y Cost Explorer son la fuente de las métricas y los costos. IAM, STS y CloudFormation hacen la conexión sin llaves. DynamoDB guarda reglas y alertas. Todo se despliega con SAM.

### Paso 10 · 4:30–4:40 · Dónde probarlo

**Qué se ve:** la dirección de la demo y la del repositorio en GitHub.

**Qué se hace:** mostrar las dos, quietas, unos segundos.

**Estado hoy:** la URL de la demo de hoy es la del hito en Amplify (#50); la final saldrá de `main` cuando el hito se fusione como `v0.1.0`.

**Plan B:** si la demo estuviera caída, mostrar el repositorio y el README.

> Pruébalo en el enlace de la demo; el código está en nuestro repositorio de GitHub. Gracias.
