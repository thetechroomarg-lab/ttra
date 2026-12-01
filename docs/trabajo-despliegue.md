# Sección del laburante: despliegue y operación

## Qué es y dónde vive

Una bolsa de trabajo dentro del sitio: cada cliente con cuenta puede publicar **una** tarjeta (rubro, datos, planilla de preguntas y CV en PDF) y cualquiera puede buscarlas y contactar por WhatsApp.

- Pública: `/trabajo` (la sección) y el módulo `#ttra-laburante` del home, entre "Estoy cerca" y "Estrés?".
- Panel de moderación: `/admin/trabajo` (se entra con la sesión del admin de `/admin/clientes`).
- Enlaces de los mails: `/trabajo/seguir/<token>` y `/trabajo/borrar/<token>`.
- Código: `web/laburantes.py`, `web/rutas_trabajo.py`, `web/trabajo_*.py`, `web/paginas_trabajo_admin.py`; frontend `web/static/trabajo*.{html,css,js}`, `tarjetero.js`. Tabla completa en `CLAUDE.md`.
- Base: `supabase/migrations/20261201_laburantes.sql` (tablas `laburantes` y `laburantes_reportes`, bucket privado `cvs-laburantes`).

## Antes de desplegar (manual, en este orden)

1. **Migración.** En Supabase (SQL Editor) pegar y correr `supabase/migrations/20261201_laburantes.sql`. Staging y producción comparten base: se corre **una sola vez**. Para comprobar:
   ```sql
   select count(*) from laburantes;
   ```
   Tiene que devolver `0` (sin error). Después, en Storage, tiene que existir el bucket `cvs-laburantes` y figurar como **privado**.
2. **Variables de entorno (Railway).**
   - `SESSION_SECRET`: ya existe. Firma los enlaces de los mails; si la cambiás, los enlaces ya enviados dejan de andar.
   - `RESEND_API_KEY`: ya existe (mails de reporte y recordatorios).
   - `TRABAJO_AVISO_EMAIL`: opcional. A dónde llegan los avisos de reportes. Si no está, usa `thetechroomarg@gmail.com`.
   **Orden importante:** si el código sale antes que la migración, la página `/trabajo` carga (es un archivo estático) pero las APIs `/api/trabajo/*` dan error 500 (faltan las tablas y el bucket): se ve "No pude cargar las tarjetas…" y publicar falla. Como staging y producción comparten base, las tablas tienen que existir antes de desplegar cualquiera de los dos.
3. Desplegar como siempre (rama a `staging`, probar, y recién ahí `main`). Nada de push sin que lo pidas.

## Recordatorios por mail

Cada 28 días se le pregunta a la persona si sigue buscando (con botones "seguir publicada" y "ya conseguí, borrar"). Si pasan 2 recordatorios sin respuesta y 14 días más, la tarjeta se oculta sola y se le avisa. Todo eso lo hace este comando, que hay que correr **una vez por día**:

```bash
python -m web.trabajo_recordatorios
```

Correrlo una segunda vez después de la primera es seguro: cada envío exitoso anota `recordatorios_enviados` y `ultimo_recordatorio_en`, así que dentro del intervalo no manda nada de nuevo. Lo que **no** es seguro es correrlo al mismo tiempo desde dos lugares (ver abajo).

**Programación: todavía no está hecha.**

**IMPORTANTE: programarlo en UN solo ambiente (producción).** Staging comparte base y mails con producción. Corridas una detrás de otra no duplican nada, pero dos corridas **superpuestas** (staging y producción a la vez, o dos instancias al mismo tiempo) pueden mandar el mismo mail dos veces a la misma gente: no hay ningún lock entre corridas.

La única rutina automática documentada es la del mailing semanal (`.claude/skills/mailing/SKILL.md`): corre en la nube con la skill `schedule` y ejecuta scripts que usan `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` y `RESEND_API_KEY` (cargadas a mano en Environments de claude.ai) y también leen la API pública del sitio. Es decir, esa vía ya existe con variables de producción en la nube; para este comando haría falta lo mismo (`SUPABASE_*`, `SESSION_SECRET`, `RESEND_API_KEY`) en el entorno donde corra. Opciones reales:

- Un cron de Railway **solo en el proyecto/entorno de producción**, con las variables de producción, comando `python -m web.trabajo_recordatorios`, una vez al día.
- A mano: `railway ssh` al servicio de producción y correr el comando.
- Una rutina con la skill `schedule`, cargando esas variables en su entorno (ver el pendiente de exponerlo como POST de admin para no necesitar variables de producción).

Hasta que se programe, correrlo a mano cada tanto. No se rompe nada si se atrasa: simplemente los avisos salen más tarde.

## Cómo moderar (`/admin/trabajo`)

- **Reportes sin resolver**: arriba, con el motivo y la tarjeta. "Resolver" lo marca como visto. Cada reporte también te llega por mail.
- **Tarjetas**: lista completa con su estado y cuántos reportes abiertos tiene.
  - **Ocultar** la saca de la sección pero no borra nada. La persona no puede volver a mostrarla sola (solo la puede reactivar si la ocultó ella o el sistema).
  - **Mostrar** la vuelve a publicar y reinicia su ciclo de recordatorios (lo mismo pasa si la persona la reactiva desde "Mi tarjeta" o desde el enlace del mail): no se vuelve a ocultar por la inactividad anterior.
  - **Borrar** elimina tarjeta y CV, sin vuelta atrás.
- **Otros**: las tarjetas que eligieron "Otros" como rubro y escribieron su oficio a mano; mirá esa lista de vez en cuando por si conviene sumar un rubro nuevo en `web/trabajo_categorias.json`.

## Datos personales y privacidad

- **Público**: nombre, zona, descripción, respuestas de la planilla que la persona completó, rubro y links (LinkedIn/GitHub si los puso).
- **Teléfono**: no viaja en la lista. Se entrega solo al tocar el botón de WhatsApp (un POST, con límite por IP).
- **CV**: bucket privado. Quien toca "CV" recibe un enlace firmado que vence a los 5 minutos.
- **Hijos y situación familiar**: son opcionales y solo se muestran si la persona los completa. Las respuestas sensibles no completadas no se guardan.
- **Consentimiento**: el formulario exige tildar que teléfono y CV quedan públicos, y que se pueden borrar cuando quiera.
- **Al borrar** la tarjeta (la persona, el admin, "¡Conseguí trabajo!" o el enlace del mail) se borran también sus reportes y el CV del bucket. **Al borrar la cuenta** se borra la tarjeta y el CV.
- No loguear ni sumar a respuestas públicas teléfono o CV.

## Fondo de fotos (solo desktop)

- Origen: fotos de Pexels; ver la licencia en https://www.pexels.com/license/. Autores y enlaces en `web/static/trabajo-fondos/CREDITOS.txt`.
- Las imágenes ya vienen desenfocadas y livianas (WebP). En celular no se descarga ninguna.
- Regenerarlas: los originales (JPEG `pexels-<id>.jpg` de Pexels) **no están versionados** y hay que volver a bajarlos a mano; el script no descarga nada. Con los originales en una carpeta: `.venv/bin/python scripts/generar_fondos_trabajo.py <carpeta-originales> web/static/trabajo-fondos`.
- Desenfoque: constante `RADIO_BLUR` al principio del script (hoy 6). Más alto = más borroso. Volver a correr el script después de cambiarlo.

## Lista de verificación manual en staging

Probar con una cuenta de prueba, en celular y en compu:

1. Abrir el home en el celular: el módulo "Sección del laburante" aparece entre "Estoy cerca" y "Estrés?" y al tocarlo lleva a `/trabajo`.
2. En `/trabajo`: se ven el título, el buscador, "Filtrá por categorías", las tarjetas y el botón "Cargar datos".
3. Buscar por nombre y filtrar por una categoría: la lista cambia.
4. Publicar una tarjeta de prueba (pasos 1 a 5) con un PDF chico.
5. En el celular, tocar el campo Teléfono: tiene que abrirse el **teclado numérico** y no aceptar letras. Nunca se verificó en un dispositivo real. Si el autocompletado o el pegado trae `0351 301-7015` (11 dígitos con 0 adelante), se acepta: se descarta ese 0 (en el navegador y en el servidor). Con prefijo `15` (`0351 15 301-7015`) sigue dando el error "Poné el código de área y el número, sin 0 ni 15". En el celular, además, al pasar de paso el teclado NO tiene que abrirse solo: el foco va al título del paso.
6. Dejar LinkedIn vacío en una prueba y probar `www.linkedin.com/in/tu-nombre` sin "https://" en otra: ambos valen.
7. Desde otra sesión, tocar WhatsApp en la tarjeta: abre `wa.me` con el teléfono.
8. Tocar "CV": abre el PDF; el enlace deja de andar pasados 5 minutos.
9. Reportar la tarjeta: confirmar que llega el mail y que aparece en `/admin/trabajo`.
9. Desde el admin: ocultar (desaparece de `/trabajo`), mostrar, resolver el reporte.
10. Desde "Mi tarjeta": editar, ocultar, mostrar y "¡Conseguí trabajo!" (borra la tarjeta).
11. Con otra cuenta de prueba: borrarla y confirmar en Supabase (Storage › `cvs-laburantes`) que el CV desapareció.
12. Activar "reducir movimiento" en el sistema y recargar el home y `/trabajo`: no tiene que haber animaciones.
13. En compu: se ve el fondo de fotos; en el celular (pestaña Red de las herramientas del navegador) no se descarga ninguna foto de `trabajo-fondos/`.
14. Con el dedo sobre el tarjetero: deslizar en **vertical** tiene que hacer scroll de la página (las tarjetas no se mueven) y deslizar en **horizontal** (hacia la izquierda para avanzar) tiene que girar las tarjetas sin mover la página. Los botones ↑/↓ y el teclado siguen andando. Con mouse el comportamiento no cambia: arrastrar en vertical gira las tarjetas.
15. Correr `python -m web.trabajo_recordatorios` y revisar que no falle (solo desde un ambiente: ver la advertencia de los recordatorios).

Para ensayar sin tocar datos reales: `.venv/bin/python scripts/dev_trabajo_fake.py` (base falsa en memoria; instrucciones en el encabezado del script).

## Limitaciones conocidas y pendientes

Por orden de importancia:

1. **Programar la corrida diaria** de `python -m web.trabajo_recordatorios` (ver arriba).
2. **Nunca probado con un dedo real.** En celulares el tarjetero deja pasar el scroll vertical (`touch-action: pan-y` con puntero grueso) y gira las tarjetas solo con el deslizamiento horizontal (el eje se decide a los 5 px). Se verificó con toques sintéticos de Chromium (emulación móvil, CDP), no en un dispositivo; tampoco se verificó el teclado numérico del teléfono ni la física a 120 Hz en una pantalla real (el paso se escala por el tiempo del cuadro, con tope de 50 ms).
3. **No verificado contra la base real** ni el envío real de mails: todo se probó con base y mails falsos.
4. El panel `/admin/trabajo` (`laburantes.listar_admin` y los reportes sin resolver) y la lista pública leen con `select("*")` sin paginar, y PostgREST corta en 1000 filas: sin problema con cientos de tarjetas. El cron solo lee las tarjetas `publicada`, también con `select("*")`: el tope de 1000 filas también le aplica, y pasadas 1000 tarjetas publicadas algunas nunca recibirían recordatorio.
5. Pendiente a futuro: exponer el recordatorio como un POST de admin (como hace el mailing) para poder programarlo con la skill `schedule` sin variables de producción.
6. **Límites de uso detrás de Railway: NO verificado.** Los límites de contacto/CV (20 cada 10 min, compartidos) y de reportes (5 por hora) se cuentan por IP con `_ip_trabajo` (`web/rutas_trabajo.py`). El `Procfile` arranca uvicorn con `--no-proxy-headers`, así que la dirección del par detrás del borde de Railway es la del proxy (igual para todos): si el límite usara esa, valdría para todo el sitio junto. Por eso, cuando existe `RAILWAY_ENVIRONMENT` o `RAILWAY_PROJECT_ID`, se usa la ÚLTIMA entrada de `X-Forwarded-For` (lo que inyecta quien llama queda a la izquierda; la que agrega el borde, a la derecha) si es una IP válida; si falta o es inválida, cae a la dirección del par. Fuera de Railway se usa el par y el header se ignora. No se comprobó contra el comportamiento real de Railway. Para verificarlo: agregar un log temporal con la clave calculada (o mirar las IPs en los logs de producción) y confirmar que distintas personas dan IPs distintas y públicas; si todas dan la misma, los límites son globales. El límite de login (`_ip_cliente`) no se tocó.
7. El `limite de subidas por cuenta` de la especificación **no está implementado**: una persona puede volver a subir su CV sin límite (el viejo se borra, así que solo está en juego el ancho de banda).
8. `dialogo-confirmar.js` (diálogo compartido en todo el sitio) se puede cerrar con un segundo Escape.
9. La meta description de `/trabajo` conserva la frase del subtítulo viejo (decidir si se cambia).
10. El tema claro de `/trabajo` no está soportado (la página es oscura/classic).
11. Con "ahorro de datos" activado el navegador igual baja la foto 01 del fondo (17 KB, precarga estática).
12. El cron de recordatorios no tiene lock: dos corridas superpuestas pueden mandar mails duplicados. (El motivo del reporte ya se corta a 300 caracteres antes de armar el mail.)
13. `await request.form()` carga todo el multipart en memoria antes de chequear el tope de 5 MB del CV; el pedido ya está acotado a 16 MB por el middleware `limitar_tamano_cuerpo` de `web/app.py`.
14. Si falla la creación del enlace firmado del CV, la API responde 500.
15. Las 10 capas del fondo pueden quedar decodificadas (~6,8 MB cada una, 1600×1067×4 bytes; la 07 ~5,7 MB) en máquinas modestas.

## Cómo deshacer u ocultar la función

- Sacar el módulo del home: borrar la sección `#ttra-laburante` de `web/static/index.html` (y, si querés, los dos scripts/estilos `trabajo-home`). Hace falta un redeploy para que se note.
- Si el cron de recordatorios está programado, hay que frenarlo también.
- La página `/trabajo` sigue pública y accesible por URL (y por buscadores) aunque saques el módulo del home.
- Vaciar `/trabajo` sin deploy: la forma más simple es ocultar **todas** las tarjetas desde `/admin/trabajo` (o borrarlas); también se puede editar `estado` directo en la base.
- Las tablas y el bucket pueden quedar; no molestan.
