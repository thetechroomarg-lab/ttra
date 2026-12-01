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
3. Desplegar como siempre (rama a `staging`, probar, y recién ahí `main`). Nada de push sin que lo pidas.

## Recordatorios por mail

Cada 28 días se le pregunta a la persona si sigue buscando (con botones "seguir publicada" y "ya conseguí, borrar"). Si pasan 2 recordatorios sin respuesta y 14 días más, la tarjeta se oculta sola y se le avisa. Todo eso lo hace este comando, que hay que correr **una vez por día**:

```bash
python -m web.trabajo_recordatorios
```

Es seguro correrlo de más: solo actúa sobre las tarjetas que ya les toca.

**Programación: todavía no está hecha.** En el proyecto la única rutina automática documentada es la del mailing semanal (`.claude/skills/mailing/SKILL.md`), que corre en la nube con la skill `schedule` y ejecuta un script con `./.venv/bin/python` desde esta carpeta. El comando de arriba necesita las variables de producción (`SUPABASE_*`, `SESSION_SECRET`, `RESEND_API_KEY`), así que hay tres caminos reales:

- Un cron de Railway (servicio aparte con el mismo repo y las mismas variables, comando `python -m web.trabajo_recordatorios`, una vez al día).
- Una rutina con la skill `schedule`, igual que el mailing, **solo si ese entorno tiene las variables de producción**.
- A mano: `railway ssh` al servicio de producción y correr el comando.

Hasta que se programe, correrlo a mano cada tanto. No se rompe nada si se atrasa: simplemente los avisos salen más tarde.

## Cómo moderar (`/admin/trabajo`)

- **Reportes sin resolver**: arriba, con el motivo y la tarjeta. "Resolver" lo marca como visto. Cada reporte también te llega por mail.
- **Tarjetas**: lista completa con su estado y cuántos reportes abiertos tiene.
  - **Ocultar** la saca de la sección pero no borra nada. La persona no puede volver a mostrarla sola (solo la puede reactivar si la ocultó ella o el sistema).
  - **Mostrar** la vuelve a publicar.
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

- Origen: fotos de Pexels (licencia Pexels, uso comercial sin atribución obligatoria). Autores y enlaces en `web/static/trabajo-fondos/CREDITOS.txt`.
- Las imágenes ya vienen desenfocadas y livianas (WebP). En celular no se descarga ninguna.
- Regenerarlas: `.venv/bin/python scripts/generar_fondos_trabajo.py` (lee los originales y escribe en `web/static/trabajo-fondos/`; mirá el encabezado del script para la carpeta de originales).
- Desenfoque: constante `RADIO_BLUR` al principio del script (hoy 6). Más alto = más borroso. Volver a correr el script después de cambiarlo.

## Lista de verificación manual en staging

Probar con una cuenta de prueba, en celular y en compu:

1. Abrir el home en el celular: el módulo "Sección del laburante" aparece entre "Estoy cerca" y "Estrés?" y al tocarlo lleva a `/trabajo`.
2. En `/trabajo`: se ven el título, el buscador, "Filtrá por categorías", las tarjetas y el botón "Cargar datos".
3. Buscar por nombre y filtrar por una categoría: la lista cambia.
4. Publicar una tarjeta de prueba (pasos 1 a 5) con un PDF chico.
5. En el celular, tocar el campo Teléfono: tiene que abrirse el **teclado numérico** y no aceptar letras.
6. Dejar LinkedIn vacío en una prueba y probar `www.linkedin.com/in/tu-nombre` sin "https://" en otra: ambos valen.
7. Desde otra sesión, tocar WhatsApp en la tarjeta: abre `wa.me` con el teléfono.
8. Tocar "CV": abre el PDF; el enlace deja de andar pasados 5 minutos.
9. Reportar la tarjeta: confirmar que llega el mail y que aparece en `/admin/trabajo`.
10. Desde el admin: ocultar (desaparece de `/trabajo`), mostrar, resolver el reporte.
11. Desde "Mi tarjeta": editar, ocultar, mostrar y "¡Conseguí trabajo!" (borra la tarjeta).
12. Con otra cuenta de prueba: borrarla y confirmar en Supabase (Storage › `cvs-laburantes`) que el CV desapareció.
13. Activar "reducir movimiento" en el sistema y recargar el home y `/trabajo`: no tiene que haber animaciones.
14. En compu: se ve el fondo de fotos; en el celular (pestaña Red de las herramientas del navegador) no se descarga ninguna foto de `trabajo-fondos/`.
15. Correr `python -m web.trabajo_recordatorios` y revisar que no falle.

Para ensayar sin tocar datos reales: `.venv/bin/python scripts/dev_trabajo_fake.py` (base falsa en memoria; instrucciones en el encabezado del script).

## Limitaciones conocidas y pendientes

Por orden de importancia:

1. **Programar la corrida diaria** de `python -m web.trabajo_recordatorios` (ver arriba).
2. **Probado solo con mouse emulado, nunca con dedo real.** El escenario del tarjetero (unos 500 px en celulares) captura el deslizamiento vertical: con el dedo encima, gira las tarjetas en vez de hacer scroll de la página. Probar en un celular real; el teclado numérico del teléfono tampoco se verificó en dispositivo, y el autocompletado de Chrome con prefijo `0351` da 11 dígitos y error.
3. **No verificado contra la base real** ni el envío real de mails: todo se probó con base y mails falsos.
4. El panel `/admin/trabajo` y el cron leen las tablas completas (`select *`, sin paginar) y PostgREST corta en 1000 filas: sin problema con cientos de tarjetas.
5. Si dos personas publican a la vez desde la misma cuenta, el segundo intento puede dar error crudo en vez de "ya tenés una tarjeta".
6. `dialogo-confirmar.js` (diálogo compartido en todo el sitio) se puede cerrar con un segundo Escape; el diálogo de Reportar, al cerrarse, deja el foco en la página.
7. La meta description de `/trabajo` conserva la frase del subtítulo viejo (decidir si se cambia).
8. El tema claro de `/trabajo` no está soportado (la página es oscura/classic).
9. Con "ahorro de datos" activado el navegador igual baja la foto 01 del fondo (17 KB, precarga estática).
10. El mail de motivo de reporte no tiene tope de largo y el cron no tiene lock si se corren dos a la vez.

## Cómo deshacer u ocultar la función

- Sacar el módulo del home: borrar la sección `#ttra-laburante` de `web/static/index.html` (y, si querés, los dos scripts/estilos `trabajo-home`).
- Dejar de mostrar tarjetas: ocultarlas desde `/admin/trabajo` (o borrarlas).
- Las tablas y el bucket pueden quedar vacíos; no molestan. La ruta `/trabajo` sigue existiendo pero sin tarjetas.
