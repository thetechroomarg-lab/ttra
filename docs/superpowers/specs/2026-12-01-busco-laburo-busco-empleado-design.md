# Busco Laburo / Busco Empleado: dos pestañas y avisos de empleo

Rama de trabajo: `feat/seccion-laburante` (sigue de la sección del laburante ya construida). Spec de base: `2026-11-30-bolsa-de-trabajo-tarjetero-design.md`.

## Intención y por qué

Vladimir quiere que la Sección del laburante sirva a los dos lados: quien busca trabajo y quien busca gente. Hoy solo existe el lado de los candidatos (tarjetas con CV). Se agrega el lado de las empresas (avisos de empleo) y se separa todo en dos pestañas bajo el título.

El motivo de fondo es **generar usuarios registrados para la web**. Mirar es libre y sin cuenta, y cargar algo (datos propios o un aviso) exige cuenta. Cada intento de publicar sin sesión es una oportunidad de registro y no debe perderse nunca: la persona vuelve exactamente a donde estaba.

## Qué ve cada persona

Bajo el título "Sección del laburante" hay dos pestañas: **Busco Laburo** y **Busco Empleado**.

**Busco Laburo** (el visitante busca trabajo):
- Buscador que busca SOLO entre avisos de empleo. Placeholder: "Buscá laburo que encaje con vos".
- Pills "Filtrá por categorías" (el mismo árbol de rubros de hoy).
- Tarjetero de avisos. Debajo: "Deslizá para buscar tu nuevo laburo" (copy propuesto).
- Debajo: título "Cargá tus datos así alguien puede darte laburo" y botón **Cargar datos**. Es lo único que puede hacer ahí además de mirar.

**Busco Empleado** (el visitante busca gente):
- Buscador que busca SOLO entre candidatos publicados. Placeholder propuesto: "Buscá a quien necesitás".
- Las mismas pills y el tarjetero de candidatos de hoy, con su "Más filtros" (jornada, modalidad, movilidad). Debajo: "Deslizá para buscar tu nuevo empleado".
- Debajo: título propuesto "Publicá lo que necesitás" y botón **Crear aviso de empleo**.

Las pestañas cambian sin recargar. La pestaña activa vive en la URL (`/trabajo#empleado`; sin hash = Busco Laburo), así que un enlace abre la pestaña correcta, y las pills y la búsqueda se reinician al cambiar de pestaña (cada pestaña recuerda sus filtros mientras la página siga abierta; decisión del builder si es costoso).

## Aviso de empleo

Campos, todos obligatorios, solo para la publicación:

| Campo | Regla |
|---|---|
| Puesto | texto, máx. 80 |
| Empresa | texto, máx. 80 |
| Zona | texto, máx. 80 |
| Sueldo | texto libre, máx. 60 (admite "A convenir") |
| Horario | texto, máx. 80 |
| WhatsApp | mismo normalizador y validación que el celular de las tarjetas |
| Mail de contacto | mail válido, máx. 120 |
| Rubro | grupo obligatorio, rubro y especialidad opcionales, con "Otros" implícito (mismo árbol y validación que las tarjetas). Es un campo agregado por el diseño para que funcionen las pills. |

Datos de contacto: el WhatsApp y el mail del aviso son públicos por diseño (sin cuenta se pueden ver). Se entregan, igual que el teléfono de las tarjetas, solo por el POST de contacto con límite por IP, nunca en la lista pública ni en logs. El mail de la **cuenta** del publicador nunca se muestra.

Vida del aviso:
- Vence solo a los **30 días** de publicarse (o de renovarse). **Sin ningún mail** (Vladimir no quiere gastar cuota de Resend).
- El vencimiento se resuelve al consultar: las consultas públicas descartan filas con `vence_en` pasado. No hace falta cron ni proceso programado.
- Quien publicó puede **Renovar** (vuelve a contar 30 días), **Pausar/Mostrar**, **Editar** y **Borrar** ("ya cubrí el puesto").
- Máximo 3 avisos activos por cuenta (decisión mía, anti-spam).
- Moderación: el aviso sale al instante; hay botón "Reportar" (mismo diálogo y límites que las tarjetas) y el admin lo oculta, muestra o borra desde `/admin/trabajo` (que gana una sección de avisos y sus reportes).

## Recordatorios por mail: se apagan

Decisión de Vladimir: sin recordatorios por mail en ningún lado.

- Se retira el envío de recordatorios de tarjetas (`web/trabajo_recordatorios.py` y su rutina programada), las páginas de enlace firmado `/trabajo/seguir/{token}` y `/trabajo/borrar/{token}` y `trabajo_tokens.py` si nada más los usa.
- Las tarjetas de candidatos pasan al mismo esquema: `vence_en`, y vencen solas a los **60 días** (decisión mía: un CV dura más que un puesto) con botón Renovar. Se retira de la documentación de despliegue la rutina del cron.
- Las columnas `confirmada_en`, `ultimo_recordatorio_en` y `recordatorios_enviados` de `laburantes` quedan sin uso (no se borran: migración de solo agregar).
- Las filas existentes reciben `vence_en = now() + 60 días` en la migración.

## Cuenta y apartado "Mis publicaciones"

Dentro del perfil del cliente (`perfil.html`/`perfil.js`) se agrega el apartado **Mis publicaciones**: la tarjeta de candidato (hoy se gestiona dentro del panel de `/trabajo`) y los avisos, cada uno con su estado ("Vence en N días" / "Vencido" / "Pausado") y sus acciones (Renovar, Pausar/Mostrar, Editar, Borrar). Es el lugar al que se vuelve y la razón para entrar a la cuenta. El panel de `/trabajo` conserva el flujo de carga y edición ya construido y lo reutiliza.

## Cuenta obligatoria para publicar y retorno

- Mirar (ambas pestañas) no requiere cuenta.
- Al tocar **Cargar datos** o **Crear aviso de empleo** sin sesión se abre el **modal flotante de login que ya existe** (`login-drawer.js`, `abrirLoginEnPagina`), con la misma lógica que el carrito al hacer checkout sin cuenta. Hoy `trabajo-publicar.js` redirige a `/login.html?volver=%2Ftrabajo`; eso se reemplaza.
- Como `login-drawer.js` es un módulo ES, `trabajo-publicar.js` (script clásico) lo carga con `import()` dinámico.
- Al registrarse e iniciar sesión, el modal se cierra y la persona queda en la **misma pestaña** y con el formulario de esa acción **ya abierto**. La intención pendiente (pestaña y acción) se guarda en `sessionStorage` y se reanuda cuando hay sesión.
- Caso borde que el builder debe cubrir: registro que exige confirmar el mail, o login que navega la página entera (el iframe no llega a avisar `ttra:login-done`). La intención guardada debe permitir volver a `/trabajo#<pestaña>` y retomar la acción. Se prueba con el flujo real de `login.js` (`volver`, `registro=1`).
- Nunca guardar contraseñas ni datos del formulario a medio llenar en el almacenamiento del navegador; solo la pestaña y el nombre de la acción.

## Metas, no metas, antimetas

Metas: dos pestañas claras; avisos de empleo con los 7 datos pedidos; cuenta obligatoria para publicar con retorno al mismo lugar; "Mis publicaciones" en el perfil; cero mails nuevos y cero recordatorios.

No metas: postulaciones o mensajes dentro del sitio (el contacto es WhatsApp y mail directo); pagos o avisos destacados; fotos o logos de empresa; verificación de empresas; alertas por mail; rediseñar el estilo del sitio.

Antimetas (fallaría aunque funcione): que alguien pierda lo que estaba haciendo al registrarse; que el WhatsApp o mail de un aviso queden en la lista pública, en logs o en respuestas de admin sin necesidad; que se rompa el modo Classic, el tarjetero, el fondo de fotos o la vista móvil existentes; que se mencione proveedores.

## Restricciones

- Estilo: solo lo que ya existe (pills, diálogos con blur que no cierran al tocar afuera, tarjetero, modal de login). Sin `alert`/`confirm` nativos. Voz de Vlad en singular, voseo rioplatense.
- Solo modo Classic. Fallout no se verifica ni se toca.
- Móvil primero: el tarjetero ya tiene bloqueo de eje y `touch-action: pan-y`; no romperlo.
- Backend: `get_client` se resuelve vía `web.app` (los tests lo parchean). Rutas nuevas antes del `StaticFiles` mount (el router de `rutas_trabajo.py` ya se incluye antes).
- Base: migración nueva de solo agregar (tabla `avisos_empleo`, tabla `avisos_reportes`, columna `vence_en` en `laburantes`), con RLS activado y permisos revocados a `anon`/`authenticated`, igual que `20261201_laburantes.sql`. La base es compartida entre staging y producción: aplicarla una sola vez.
- Verificación visual solo con `scripts/dev_trabajo_fake.py` (base falsa en memoria) o stubs de Playwright. `web/.env` apunta a producción: nunca escribir datos reales.
- Suite completa en verde (`.venv/bin/python -m pytest tests/ -q`, hoy 1393) más los tests nuevos. `tests/fakes_supabase.py` no valida NOT NULL ni `ilike`: el contrato de la migración se prueba parseando el SQL, como ya se hace.
- Sin push ni merge. Commits solo con autoría de Vladimir, sin trailers de coautoría ni atribución.

## Enfoques considerados

- **A. Una página `/trabajo` con dos pestañas (elegido por Vladimir).** Pestañas que cambian sin recargar, pestaña en el hash de la URL, avisos en tabla nueva, buscador, pills y tarjetero generalizados para servir a los dos tipos. Lo más cercano a lo pedido, comparte código y es el cambio más chico. Costo: hay que tocar `tarjetero.js` y `trabajo.js`, pensados hoy solo para candidatos.
- B. Dos páginas separadas. Descartada: duplica código y rompe "pestañas bajo un solo título".
- C. Avisos como lista en vez de tarjetero. Descartada: rompe la identidad visual que Vladimir eligió y no lo pidió.

## Calls tomados al revisar el diseño (marcados como decisión mía)

- **Producción:** la sección del laburante nunca se desplegó (la rama no está en el remoto, la migración no se aplicó, no salió ningún mail). Por eso los recordatorios, las páginas de enlace firmado y `trabajo_tokens.py` se **borran por completo**, sin páginas de "enlace ya no usado". El orden de despliegue futuro: migración (aditiva) primero y código después; no hay cron que quitar.
- **Estado de una publicación:** se mantienen `estado` (publicada/oculta), `ocultada_por` (usuario/admin/sistema) y `vence_en`. Una publicación está "activa" si `estado = publicada` y `vence_en` es futuro. "Conseguido" es lo mismo que Borrar (hoy borra la fila). Si la oculta el admin, el dueño no puede mostrarla ni renovarla (hoy ya es así para "visibilidad": 403). Renovar una vencida la deja visible, salvo que esté oculta por admin. Se agregan acciones análogas para avisos.
- **Editar desde el perfil:** el perfil lista y ofrece Renovar, Pausar/Mostrar y Borrar en el lugar; **Editar** lleva a `/trabajo#<pestaña>` con el panel correspondiente abierto en modo edición, con el mismo mecanismo de intención pendiente. Nada de duplicar el formulario dentro del perfil.
- **Límite de 3 avisos:** cuenta los activos (publicados y no vencidos); los pausados y vencidos no cuentan. Los reportes no ocultan automáticamente a ninguna publicación (hoy tampoco pasa con las tarjetas): solo los resuelve el admin.
- **Cuenta con tarjeta ya cargada:** "Cargar datos" abre el panel en modo gestión/edición, como hoy. Una cuenta puede tener una sola tarjeta y hasta 3 avisos activos.
- **Filtros de avisos:** solo pills (rubro). "Más filtros" no se muestra en Busco Laburo. Sueldo y horario no se filtran.
- **Búsqueda de avisos:** coincide con puesto, empresa, zona y el nombre del rubro. En candidatos sigue igual que hoy.
- **Retorno por navegación completa:** vuelve a `/trabajo#<pestaña>` y abre el formulario **vacío** (o la edición con los datos guardados en el servidor); nunca se restaura un CV ni texto a medio llenar.

## Qué queda para quien construye

- Cómo generalizar `trabajo.js` y `tarjetero.js` (un módulo por tipo, o una configuración por tipo): decisión del builder, con la condición de no regresar el comportamiento del tarjetero de candidatos.
- La forma exacta de las respuestas JSON de avisos, los nombres de rutas (`/api/trabajo/avisos…`, `/api/trabajo/mis-avisos…`, `/admin/trabajo/avisos…`) y de las funciones de un módulo `avisos.py` paralelo a `laburantes.py`.
- Dónde exactamente vive "Mis publicaciones" dentro del perfil, siguiendo el diseño y la estructura que ya tiene `perfil.html`.
- Copy final de textos vacíos, errores y botones, en la voz del sitio.
- Qué hacer con el módulo de home `trabajo-home` (`#ttra-laburante`): no se toca salvo que el copy del enlace lo requiera.
- Tests: contrato de migración, validación de campos del aviso, vencimiento a 30/60 días en la consulta pública, límite de 3 avisos, contacto solo por POST, rutas de admin, y los textos de `trabajo.html`/`trabajo.js` que ya se afirman en `tests/`.
