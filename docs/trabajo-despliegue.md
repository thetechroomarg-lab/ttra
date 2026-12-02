# Sección del laburante: despliegue y operación

## Qué es y dónde vive

Una bolsa de trabajo dentro del sitio, con dos pestañas en `/trabajo`: **Busco Laburo** (la lista de avisos de empleo; ahí el candidato carga sus datos: cada cliente con cuenta publica **una** tarjeta, con rubro, datos, planilla de preguntas y CV en PDF) y **Busco Empleado** (el tarjetero de candidatos; ahí se crea el aviso de empleo: hasta **3 activos** por cuenta, con puesto, empresa, zona, sueldo, horario, WhatsApp y mail de contacto). Cualquiera puede buscar y contactar; para publicar hace falta cuenta (el modal de login se abre ahí mismo).

- Pública: `/trabajo` (la sección) y el módulo `#ttra-laburante` del home, entre "Estoy cerca" y "Estrés?".
- Panel de moderación: `/admin/trabajo` (se entra con la sesión del admin de `/admin/clientes`).
- Código: `web/laburantes.py`, `web/rutas_trabajo.py`, `web/avisos.py`, `web/rutas_avisos.py`, `web/trabajo_*.py`, `web/paginas_trabajo_admin.py`; frontend `web/static/trabajo*.{html,css,js}`, `tarjetero.js`, `login-dialog.css`. Tabla completa en `CLAUDE.md`.
- Base: `supabase/migrations/20261201_laburantes.sql` (tablas `laburantes` y `laburantes_reportes`, bucket privado `cvs-laburantes`) y `supabase/migrations/20261202_avisos_y_vencimiento.sql` (tablas `avisos_empleo` y `avisos_reportes`, y `laburantes.vence_en`).

## Antes de desplegar (manual, en este orden)

1. **Migración.** En Supabase (SQL Editor) pegar y correr `supabase/migrations/20261201_laburantes.sql`. Staging y producción comparten base: se corre **una sola vez**. Para comprobar:
   ```sql
   select count(*) from laburantes;
   ```
   Tiene que devolver `0` (sin error). Después, en Storage, tiene que existir el bucket `cvs-laburantes` y figurar como **privado**.
2. **Migración de avisos y vencimiento.** Después, pegar y correr `supabase/migrations/20261202_avisos_y_vencimiento.sql`. Es solo aditiva e idempotente (crea `avisos_empleo` y `avisos_reportes`, y agrega `laburantes.vence_en`; las tarjetas ya publicadas vencen a los 60 días desde que corrés la migración). Se corre **una sola vez** en la base compartida y **antes** de desplegar el código: sin ella `/api/trabajo/avisos` y las tarjetas (que leen `vence_en`) dan error. No hay nada que programar. Para comprobar:
   ```sql
   select count(*) from avisos_empleo;
   select count(*) from laburantes where vence_en is null;
   ```
   La primera tiene que devolver `0` y la segunda `0`.
   **Orden importante:** si el código sale antes que las dos migraciones, la página `/trabajo` carga (es un archivo estático) pero las APIs `/api/trabajo/*` dan error 500 (faltan las tablas de tarjetas y avisos, la columna `vence_en` y el bucket): se ve "No pude cargar las tarjetas…" o "No pude cargar los avisos…" y publicar falla. Como staging y producción comparten base, las tablas tienen que existir antes de desplegar cualquiera de los dos.
3. **Variables de entorno (Railway).**
   - `SESSION_SECRET`: ya existe (firma la sesión).
   - `RESEND_API_KEY`: ya existe (mail de reporte).
   - `TRABAJO_AVISO_EMAIL`: opcional. A dónde llegan los avisos de reportes. Si no está, usa `thetechroomarg@gmail.com`.
4. Desplegar como siempre (rama a `staging`, probar, y recién ahí `main`). Nada de push sin que lo pidas.

## Vencimiento de tarjetas y avisos

Cada **tarjeta** vence a los 60 días de publicada (`laburantes.vence_en`) y cada **aviso** a los 30 (`avisos_empleo.vence_en`). Dejan de verse solos, sin mails ni rutinas (no hay recordatorios). La persona renueva desde "Mis publicaciones" en su perfil, y vuelve a tener 60 o 30 días ("Mi tarjeta" le avisa que venció y la manda ahí). Si ya tiene 3 avisos activos, no puede renovar ni volver a mostrar otro hasta pausar o borrar uno. También puede pausar y volver a mostrar, o borrar. Las columnas `confirmada_en`, `ultimo_recordatorio_en` y `recordatorios_enviados` quedan en la base pero ya no se usan.

## Cómo moderar (`/admin/trabajo`)

- **Reportes sin resolver**: arriba, con el motivo y la tarjeta. "Resolver" lo marca como visto. Cada reporte también te llega por mail.
- **Tarjetas**: lista completa con su estado y cuántos reportes abiertos tiene.
  - **Ocultar** la saca de la sección pero no borra nada. La persona no puede volver a mostrarla sola (solo la puede reactivar si la ocultó ella o el sistema).
  - **Mostrar** la vuelve a publicar (si ya había vencido, la persona tiene que renovarla desde "Mis publicaciones" en su perfil).
  - **Borrar** elimina tarjeta y CV, sin vuelta atrás.
- **Otros**: las tarjetas que eligieron "Otros" como rubro y escribieron su oficio a mano; mirá esa lista de vez en cuando por si conviene sumar un rubro nuevo en `web/trabajo_categorias.json`.

## Moderación de avisos (`/admin/trabajo`)

La misma página tiene el apartado de avisos: reportes sin resolver y la lista completa con su estado. **Ocultar**, **Mostrar** y **Borrar** funcionan como con las tarjetas. "Mostrar" sobre un aviso ya vencido no le extiende el plazo: el dueño lo renueva desde "Mis publicaciones". El contacto (WhatsApp y mail) no aparece en la lista pública ni en el admin; se entrega solo por el POST de contacto, con límite por IP.

## Crear cuenta desde `/trabajo` (confirmación por mail)

Quien toca "Cargar datos" o "Crear aviso de empleo" sin sesión ve el modal de login (o de alta) sin salir de `/trabajo`; al entrar, vuelve al panel que quería. La acción pendiente se guarda 30 minutos en `sessionStorage` de **esa pestaña**. Si el alta exige confirmar el mail, el enlace del mail se abre en **otra** pestaña (`sessionStorage` no se comparte) y entra por `/`: la persona tiene que volver a `/trabajo` (la pestaña original sigue con el modal abierto) para continuar. Si confirma desde otro dispositivo, cae en el home y tiene que volver a `/trabajo` a mano.

## Datos personales y privacidad

- **Público**: nombre, zona, descripción, respuestas de la planilla que la persona completó, rubro y links (LinkedIn/GitHub si los puso).
- **Teléfono**: no viaja en la lista. Se entrega solo al tocar el botón de WhatsApp (un POST, con límite por IP).
- **CV**: bucket privado. Quien toca "CV" recibe un enlace firmado que vence a los 5 minutos.
- **Hijos y situación familiar**: son opcionales y solo se muestran si la persona los completa. Las respuestas sensibles no completadas no se guardan.
- **Consentimiento**: el formulario exige tildar que teléfono y CV quedan públicos, y que se pueden borrar cuando quiera.
- **Al borrar** la tarjeta (la persona, el admin, o "¡Conseguí trabajo!") se borran también sus reportes y el CV del bucket. **Al borrar la cuenta** se borra la tarjeta y el CV.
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
10. Desde el admin: ocultar (desaparece de `/trabajo`), mostrar, resolver el reporte.
11. Desde "Mi tarjeta": editar, ocultar, mostrar y "¡Conseguí trabajo!" (borra la tarjeta).
12. Con otra cuenta de prueba: borrarla y confirmar en Supabase (Storage › `cvs-laburantes`) que el CV desapareció.
13. Activar "reducir movimiento" en el sistema y recargar el home y `/trabajo`: no tiene que haber animaciones.
14. En compu: se ve el fondo de fotos; en el celular (pestaña Red de las herramientas del navegador) no se descarga ninguna foto de `trabajo-fondos/`.
15. Con el dedo sobre el tarjetero: deslizar en **vertical** tiene que hacer scroll de la página (las tarjetas no se mueven) y deslizar en **horizontal** (hacia la izquierda para avanzar) tiene que girar las tarjetas sin mover la página. Los botones ↑/↓ y el teclado siguen andando. Con mouse el comportamiento no cambia: arrastrar en vertical gira las tarjetas.
16. Pestañas de `/trabajo`: alternar Busco Laburo / Busco Empleado con clic, teclado (flechas) y los enlaces `/trabajo#laburo` (avisos) y `/trabajo#empleado` (candidatos); cada buscador filtra su propia lista.
17. Sin sesión, tocar "Cargar datos" y "Crear aviso de empleo": se abre el modal de login (sin navegar); tras entrar, se abre el panel correcto en la pestaña correcta.
18. Crear un aviso de prueba (desde Busco Empleado): aparece en Busco Laburo; WhatsApp y Mail del aviso abren el contacto y la lista pública (`/api/trabajo/avisos`) no trae teléfono ni mail.
19. Perfil › "Mis publicaciones": editar, pausar, volver a mostrar, renovar y borrar un aviso; renovar la tarjeta.
20. Desde el admin: ocultar y mostrar un aviso, reportarlo y resolver el reporte.

Para ensayar sin tocar datos reales: `.venv/bin/python scripts/dev_trabajo_fake.py` (base falsa en memoria; instrucciones en el encabezado del script).

## Limitaciones conocidas y pendientes

Por orden de importancia:

1. **Nunca probado con un dedo real.** En celulares el tarjetero deja pasar el scroll vertical (`touch-action: pan-y` con puntero grueso) y gira las tarjetas solo con el deslizamiento horizontal (el eje se decide a los 5 px). Se verificó con toques sintéticos de Chromium (emulación móvil, CDP), no en un dispositivo; tampoco se verificó el teclado numérico del teléfono ni la física a 120 Hz en una pantalla real (el paso se escala por el tiempo del cuadro, con tope de 50 ms).
2. **No verificado contra la base real** ni el envío real del mail de reporte: todo se probó con base y mails falsos.
3. El panel `/admin/trabajo` (`laburantes.listar_admin` y los reportes sin resolver) y la lista pública leen con `select("*")` sin paginar, y PostgREST corta en 1000 filas: sin problema con cientos de tarjetas.
4. **Límites de uso detrás de Railway: NO verificado.** Los límites de contacto/CV (20 cada 10 min, compartidos) y de reportes (5 por hora) se cuentan por IP con `_ip_trabajo` (`web/rutas_trabajo.py`). El `Procfile` arranca uvicorn con `--no-proxy-headers`, así que la dirección del par detrás del borde de Railway es la del proxy (igual para todos): si el límite usara esa, valdría para todo el sitio junto. Por eso, cuando existe `RAILWAY_ENVIRONMENT` o `RAILWAY_PROJECT_ID`, se usa la ÚLTIMA entrada de `X-Forwarded-For` (lo que inyecta quien llama queda a la izquierda; la que agrega el borde, a la derecha) si es una IP válida; si falta o es inválida, cae a la dirección del par. Fuera de Railway se usa el par y el header se ignora. No se comprobó contra el comportamiento real de Railway. Para verificarlo: agregar un log temporal con la clave calculada (o mirar las IPs en los logs de producción) y confirmar que distintas personas dan IPs distintas y públicas; si todas dan la misma, los límites son globales. El límite de login (`_ip_cliente`) no se tocó.
5. El `limite de subidas por cuenta` de la especificación **no está implementado**: una persona puede volver a subir su CV sin límite (el viejo se borra, así que solo está en juego el ancho de banda).
6. `dialogo-confirmar.js` (diálogo compartido en todo el sitio) se puede cerrar con un segundo Escape.
7. La meta description de `/trabajo` conserva la frase del subtítulo viejo (decidir si se cambia).
8. El tema claro de `/trabajo` no está soportado (la página es oscura/classic).
9. Con "ahorro de datos" activado el navegador igual baja la foto 01 del fondo (17 KB, precarga estática).
10. `await request.form()` carga todo el multipart en memoria antes de chequear el tope de 5 MB del CV; el pedido ya está acotado a 16 MB por el middleware `limitar_tamano_cuerpo` de `web/app.py`.
11. Si falla la creación del enlace firmado del CV, la API responde 500.
12. Las 10 capas del fondo pueden quedar decodificadas (~6,8 MB cada una, 1600×1067×4 bytes; la 07 ~5,7 MB) en máquinas modestas.

## Cómo deshacer u ocultar la función

- **Código nuevo, base vieja:** volver al deploy anterior es seguro: la migración `20261202` solo agrega tablas y una columna, y el código viejo las ignora. No hace falta revertirla (`avisos_empleo` y `avisos_reportes` pueden quedar; `laburantes.vence_en` tiene valor por defecto).
- **Ocultar solo los avisos:** ocultarlos todos desde `/admin/trabajo` o borrar el apartado de avisos de `web/static/trabajo.html`.

- Sacar el módulo del home: borrar la sección `#ttra-laburante` de `web/static/index.html` (y, si querés, los dos scripts/estilos `trabajo-home`). Hace falta un redeploy para que se note.
- La página `/trabajo` sigue pública y accesible por URL (y por buscadores) aunque saques el módulo del home.
- Vaciar `/trabajo` sin deploy: la forma más simple es ocultar **todas** las tarjetas desde `/admin/trabajo` (o borrarlas); también se puede editar `estado` directo en la base.
- Las tablas y el bucket pueden quedar; no molestan.
