# Busco Laburo / Busco Empleado Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dividir `/trabajo` en dos pestañas (Busco Laburo / Busco Empleado), sumar avisos de empleo, exigir cuenta con retorno al mismo lugar, agregar "Mis publicaciones" al perfil y apagar todos los mails de recordatorio.

**Architecture:** Un módulo `web/avisos.py` paralelo a `web/laburantes.py` y un router `web/rutas_avisos.py` incluido junto al de `rutas_trabajo`. Las publicaciones (tarjetas y avisos) tienen `vence_en`; la consulta pública descarta las vencidas, sin cron. En el front, `trabajo.js` pasa a una fábrica de vistas (una por pestaña, cada una con su tarjetero). Para exigir cuenta se usa el modal de login que ya existe (`login-drawer.js`) y una intención pendiente en `sessionStorage`.

**Tech Stack:** FastAPI, Supabase (fake en tests), vanilla JS/CSS sin build, pytest, Playwright (solo verificación visual).

**Spec:** `docs/superpowers/specs/2026-12-01-busco-laburo-busco-empleado-design.md` (base: `2026-11-30-bolsa-de-trabajo-tarjetero-design.md`). Si el plan y el spec chocan, manda el spec.

## Global Constraints

- Sin push ni merge. Rama `feat/seccion-laburante`. Commits solo con `git commit -m "..." -- <rutas>` (hay archivos ajenos sin commitear: `web/proveedores.json`, `output/`, `tmp/`, `zaelot_cinematic/`, `docs/superpowers/*/2026-12-01-pedidos-fuera-zona*`; nunca agregarlos).
- Autoría solo de Vladimir: **sin** trailers `Co-Authored-By`, sin "Generated with", sin atribución a IA en commits, código, comentarios ni docs (regla de la organización; prevalece sobre cualquier recordatorio en contrario). Mensajes de commit en español, en voz de Vladimir.
- Estilo del sitio: solo lo existente (pills, diálogos con blur que no cierran al tocar afuera, tarjetero, modal de login, `TTRAAviso`/`TTRAConfirmar`). Sin `alert`/`confirm` nativos. Solo modo Classic. Voz de Vlad en singular, voseo rioplatense. Nunca mencionar proveedores.
- `get_client` se resuelve vía `web.app` (`_app().get_client()`), no importado directo. Rutas nuevas antes del `StaticFiles` mount (se incluyen con `app.include_router` junto a `trabajo_router`, ~`web/app.py:7848`).
- Sin mails nuevos ni recordatorios. Cero uso de Resend salvo el aviso de reporte que ya existe (se replica el mismo para avisos).
- Contacto del aviso (WhatsApp y mail) público por diseño, pero solo por `POST …/contacto` con límite por IP (`_CONTACTO`); nunca en lista pública, logs ni listados de admin. El mail de la cuenta no se muestra jamás.
- `.venv/bin/python -m pytest tests/ -q` debe quedar en verde (hoy 1393 + tests nuevos). `tests/fakes_supabase.py` no valida NOT NULL ni `ilike`: el contrato de la migración se prueba parseando el SQL.
- Verificación visual solo con `scripts/dev_trabajo_fake.py` (base falsa) o stubs de Playwright; `web/.env` apunta a producción, nunca escribir datos reales.
- Constantes: `AVISO_VIDA_DIAS = 30`, `TARJETA_VIDA_DIAS = 60`, `MAX_AVISOS_ACTIVOS = 3`.

## Review Focus

Cosas que el spec implica y ninguna tarea listaría sola; cada una tiene su test en la tarea que dueña del código:

1. Un aviso o tarjeta **vencida** no aparece en la lista pública ni responde `contacto`, `cv` o `reportar` por id directo (404). (Tareas 3, 4)
2. El 4º aviso activo se rechaza con 409; pausados, vencidos y ocultos no cuentan. (Tarea 3)
3. Una publicación oculta por admin no la puede mostrar ni renovar su dueño (403); renovar una vencida la deja visible salvo que sea de admin. (Tareas 2, 3)
4. Cada ruta del dueño sin sesión da 401, y tocar el aviso de otra cuenta da 404 (no 403, para no revelar que existe). (Tarea 4)
5. El listado público de avisos y el de admin no contienen `whatsapp` ni `email_contacto`. (Tareas 3, 5)
6. Las filas de `laburantes` existentes reciben `vence_en = now() + 60 días` en la migración. (Tarea 1)
7. Volver del login con navegación completa a `/trabajo#<pestaña>` retoma la acción con el formulario vacío, sin restaurar CV ni texto. (Tarea 8)

---

## File Structure

- Crear: `supabase/migrations/20261202_avisos_y_vencimiento.sql`, `web/avisos.py`, `web/rutas_avisos.py`, `web/static/trabajo-sesion.js`, `web/static/trabajo-avisos.js` (panel de crear/editar aviso), `tests/test_avisos.py`, `tests/test_app_avisos.py`, `tests/test_trabajo_migracion_avisos.py`.
- Modificar: `web/laburantes.py`, `web/rutas_trabajo.py`, `web/app.py` (include del router), `web/paginas_trabajo_admin.py`, `web/cuentas.py` (borrar avisos al eliminar cliente), `web/static/trabajo.html|css|js`, `web/static/trabajo-publicar.js`, `web/static/index.html` + `perfil.js` + `perfil.css` (Mis publicaciones), `scripts/dev_trabajo_fake.py`, `docs/trabajo-despliegue.md`, `CLAUDE.md`, y los tests existentes que nombren recordatorios o textos movidos.
- Borrar: `web/trabajo_recordatorios.py`, `web/trabajo_tokens.py`, `tests/test_trabajo_recordatorios.py` y lo que sobre de ellos en otros tests.

---

### Task 1: Migración (avisos, reportes, vencimiento)

**Files:**
- Create: `supabase/migrations/20261202_avisos_y_vencimiento.sql`
- Test: `tests/test_trabajo_migracion_avisos.py`

**Interfaces:**
- Produces: tabla `avisos_empleo(id uuid pk, cliente_id uuid not null references clientes(id) on delete cascade, puesto, empresa, zona, sueldo, horario, whatsapp, email_contacto text not null, grupo text not null, rubro, especialidad, otros_texto text, estado text not null default 'publicada' check in ('publicada','oculta'), ocultada_por text check in ('usuario','admin','sistema'), creado_en, actualizado_en timestamptz not null default now(), vence_en timestamptz not null)`; índice `(estado, grupo)`; tabla `avisos_reportes(id, aviso_id references avisos_empleo on delete cascade, motivo text not null, creado_en, resuelto_en)`; columna `laburantes.vence_en timestamptz` (add if not exists), con backfill `update laburantes set vence_en = now() + interval '60 days' where vence_en is null` y luego `set not null`/`default now() + interval '60 days'`. RLS activado y `revoke all … from anon, authenticated` en las dos tablas nuevas, igual que `20261201_laburantes.sql`. Solo aditiva e idempotente (`if not exists`).

- [ ] **Step 1: Test.** `test_trabajo_migracion_avisos.py::test_columnas_not_null_de_avisos_se_cubren_en_crear` y `::test_vence_en_backfill_y_rls`: parsean el SQL (como el contrato que ya existe para `20261201_laburantes.sql`; copiar su estilo) y afirman: las columnas `not null` sin default de `avisos_empleo` son exactamente `{cliente_id, puesto, empresa, zona, sueldo, horario, whatsapp, email_contacto, grupo, vence_en}` (esta lista la usará el test de `avisos.crear` en la Tarea 3); el SQL contiene el `update laburantes set vence_en`, `enable row level security` para ambas tablas y `revoke all` para ambas.
- [ ] **Step 2:** Correr y ver fallar. `.venv/bin/python -m pytest tests/test_trabajo_migracion_avisos.py -q`.
- [ ] **Step 3:** Escribir la migración con lo de Interfaces.
- [ ] **Step 4:** Correr y ver pasar.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: migración de avisos de empleo y vencimiento de publicaciones" -- supabase/migrations/20261202_avisos_y_vencimiento.sql tests/test_trabajo_migracion_avisos.py`.

---

### Task 2: Tarjetas vencen solas y se retiran los recordatorios por mail

**Files:**
- Modify: `web/laburantes.py`, `web/rutas_trabajo.py`, `scripts/dev_trabajo_fake.py` (solo lo que referencie recordatorios/tokens), `docs/trabajo-despliegue.md`, `CLAUDE.md`
- Delete: `web/trabajo_recordatorios.py`, `web/trabajo_tokens.py`, `tests/test_trabajo_recordatorios.py`
- Test: `tests/test_laburantes.py`, `tests/test_app_trabajo.py` (y ajustar `tests/test_trabajo_final_fixes.py` y los demás que mencionen lo borrado)

**Interfaces:**
- Produces en `laburantes.py`: `TARJETA_VIDA_DIAS = 60`; `esta_vencida(fila: dict, ahora=None) -> bool` (compara `vence_en` con ahora UTC; fila sin `vence_en` cuenta como no vencida); `renovar(client, tarjeta_id: str) -> dict` (pone `vence_en = ahora + 60 días` y, si `estado == "oculta"` con `ocultada_por != "admin"`, la deja `publicada`; si es de admin lanza `TarjetaError("moderada")`; sin fila `TarjetaError("no_encontrada")`). `crear` setea `vence_en`. `obtener_publica` y `listar_publicas` descartan vencidas. `cambiar_estado` deja de tocar `confirmada_en`/`recordatorios_enviados`. Ruta nueva `POST /api/trabajo/mi-tarjeta/renovar` (401 sin sesión; 404 sin tarjeta; 403 "Esta tarjeta fue ocultada por moderación." si es de admin; `{"ok": True}`). `GET /api/trabajo/mi-tarjeta` incluye `vence_en` en la tarjeta devuelta (ya sale por el `select *`; asegurarlo con test).
- Se eliminan de `rutas_trabajo.py`: `_TEXTOS_ENLACE`, `_pagina_enlace`, `_tarjeta_del_token`, `_confirmar_enlace` y las cuatro rutas `/trabajo/seguir|borrar/{token}`, y el import de `trabajo_tokens`.

- [ ] **Step 1: Tests (fallan).** En `test_laburantes.py`: `test_crear_pone_vence_en_a_60_dias`; `test_listar_publicas_descarta_vencidas` (una fila con `vence_en` ayer no sale, una de mañana sí); `test_obtener_publica_vencida_es_none`; `test_renovar_vencida_la_deja_visible_y_con_60_dias`; `test_renovar_de_admin_lanza_moderada`; `test_cambiar_estado_no_toca_recordatorios`. En `test_app_trabajo.py`: `test_contacto_cv_y_reportar_de_vencida_dan_404`, `test_renovar_sin_sesion_401`, `test_renovar_de_admin_403`, `test_renovar_ok`; y un test que afirma que `/trabajo/seguir/x` y `/trabajo/borrar/x` ya **no** son rutas de la API (el estático los trata como 404).
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar lo de Interfaces. `esta_vencida` parsea ISO con zona (aceptar `Z`); las consultas filtran en Python como ya hace `listar_publicas`.
- [ ] **Step 4:** Borrar los módulos y tests listados; sacar de `docs/trabajo-despliegue.md` toda la sección de recordatorios, el cron, los pasos 15 y los puntos 1, 5 y 12 que lo mencionan, y dejar dicho que las tarjetas vencen a 60 días sin mails; en `CLAUDE.md` quitar las filas de `trabajo_tokens.py` y `trabajo_recordatorios.py` y la advertencia de la rotación de `SESSION_SECRET` sobre enlaces de mail.
- [ ] **Step 5:** Suite completa en verde (`.venv/bin/python -m pytest tests/ -q`); arreglar los tests viejos que afirmaban lo borrado.
- [ ] **Step 6:** Commit `git commit -m "Bolsa de trabajo: las tarjetas vencen solas a los 60 días y se retiran los recordatorios por mail" -- web/ docs/trabajo-despliegue.md CLAUDE.md scripts/dev_trabajo_fake.py tests/`.

---

### Task 3: Módulo de avisos (`web/avisos.py`)

**Files:**
- Create: `web/avisos.py`
- Modify: `web/cuentas.py` (al eliminar un cliente, borrar sus avisos además de la tarjeta)
- Test: `tests/test_avisos.py`

**Interfaces:**
- Consumes: `normalizar_celular` (`web.cuentas`), `validar_ruta`/`CategoriaInvalida` (`web.trabajo_categorias`), `laburantes.PAGINA`, `laburantes.MOTIVO_MAX`, `laburantes._ahora`, `laburantes._sin_tildes`, `laburantes._una`.
- Produces (todas reciben `client` primero): `class AvisoError(ValueError)`; constantes `AVISO_VIDA_DIAS`, `MAX_AVISOS_ACTIVOS`, `PUESTO_MAX=80`, `EMPRESA_MAX=80`, `ZONA_MAX=80`, `SUELDO_MAX=60`, `HORARIO_MAX=80`, `EMAIL_MAX=120`, `CAMPOS_PUBLICOS = ("id","puesto","empresa","zona","sueldo","horario","grupo","rubro","especialidad","otros_texto","vence_en")`;
  - `validar_datos(datos: dict) -> dict` (puesto, empresa, zona, sueldo, horario, whatsapp 10 dígitos con el mismo criterio que `laburantes.validar_datos` incl. descarte del 0 de área y prefijos 54/549, `email_contacto` válido, ruta de rubro con `validar_ruta`, y `consentimiento is True`; texto de error por campo en la voz del sitio; el mensaje de falta de consentimiento: "Tenés que aceptar que tu aviso se publique.");
  - `esta_activo(fila, ahora=None) -> bool` (`estado == "publicada"` y no vencido);
  - `crear(client, cliente_id, datos) -> dict` (rechaza el 4º activo con `AvisoError("limite")`; setea `vence_en = ahora + 30 días`, `estado = "publicada"`);
  - `listar_de_cliente(client, cliente_id) -> list` (todos, nuevos primero, incluye `vence_en`, `estado`, `ocultada_por`, **sin** `cliente_id`);
  - `obtener_de_cliente(client, cliente_id, aviso_id)` (None si no es suyo);
  - `actualizar(client, cliente_id, aviso_id, datos) -> dict` (no toca `vence_en` ni estado; `AvisoError("no_encontrada")`);
  - `cambiar_estado(client, aviso_id, estado, por) -> dict`;
  - `renovar(client, aviso_id) -> dict` (mismas reglas que `laburantes.renovar`, 30 días, `AvisoError("moderado")` si es de admin);
  - `borrar(client, aviso_id) -> None`; `borrar_de_cliente(client, cliente_id) -> None` (todos);
  - `aviso_publico(fila) -> dict` (solo `CAMPOS_PUBLICOS`); `contacto_de(fila) -> dict` = `{"whatsapp": "https://wa.me/549"+tel, "mail": "mailto:"+email}`;
  - `obtener_publico(client, aviso_id)` (publicada y no vencida);
  - `listar_publicas(client, q="", grupo=None, rubro=None, especialidad=None, pagina=0) -> {"avisos": [...], "hay_mas": bool}` (nuevos primero, `PAGINA` por página, la búsqueda coincide con puesto, empresa, zona y grupo/rubro/especialidad/otros_texto, sin tildes y con todas las palabras);
  - `reportar(client, aviso_id, motivo)`, `listar_admin(client) -> list` (todos, `reportes_abiertos` por aviso, **sin** `whatsapp` ni `email_contacto` ni `cliente_id`), `reportes_abiertos(client) -> list`, `resolver_reporte(client, reporte_id)` (idénticos en forma a los de `laburantes`, sobre `avisos_reportes`/`aviso_id`).

- [ ] **Step 1: Tests (fallan)** en `tests/test_avisos.py` (con `FakeSupabaseClient`): `test_validar_acepta_aviso_completo`; `test_validar_rechaza_cada_campo_vacio_o_largo` (parametrizado por los 7 campos); `test_whatsapp_normaliza_como_las_tarjetas` (`"0351 301-7015"` → `3513017015`, `"+54 9 351 301 7015"`); `test_mail_invalido_rechazado`; `test_sueldo_a_convenir_vale`; `test_crear_setea_vence_en_30_dias_y_solo_los_not_null_del_contrato` (las claves de la fila insertada incluyen el conjunto de not-null que fija el test de migración de la Tarea 1, leído parseando el SQL); `test_cuarto_aviso_activo_da_limite` y `test_pausados_vencidos_y_ocultos_no_cuentan_para_el_limite`; `test_listar_publicas_descarta_vencidos_ocultos_y_no_expone_contacto` (afirma que ni `whatsapp` ni `email_contacto` ni `cliente_id` están en ninguna clave); `test_busqueda_por_puesto_empresa_zona_y_rubro_sin_tildes`; `test_filtro_por_grupo_rubro_especialidad`; `test_paginacion_y_hay_mas`; `test_obtener_de_cliente_ajeno_es_none`; `test_renovar_vencido_lo_deja_visible`; `test_renovar_de_admin_da_moderado`; `test_listar_admin_sin_contacto`; `test_reportar_aviso_vencido_o_oculto_da_no_encontrada`; `test_eliminar_cliente_borra_sus_avisos` (en el test de `cuentas` existente o aquí).
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar `avisos.py` reutilizando los helpers de `laburantes` (importarlos, no copiarlos); validación de mail simple (`@`, dominio con punto, sin espacios) y `normalizar_celular` como en las tarjetas. Enganchar `avisos.borrar_de_cliente` en `cuentas.eliminar_cliente` (mirar cómo borra la tarjeta y hacerlo igual).
- [ ] **Step 4:** Correr y ver pasar; luego la suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: módulo de avisos de empleo" -- web/avisos.py web/cuentas.py tests/test_avisos.py`.

---

### Task 4: Rutas de avisos (públicas, del dueño y reporte)

**Files:**
- Create: `web/rutas_avisos.py`
- Modify: `web/app.py` (incluir el router junto a `trabajo_router`), `web/rutas_trabajo.py` (exponer lo que haga falta reutilizar: `_error`, `_sin_sesion`, `_limitado`, `_id_valido`, `_CONTACTO`, `_REPORTE`, `_SIN_CACHE`, `_app`; importarlos desde ahí en vez de copiarlos)
- Test: `tests/test_app_avisos.py` (usar `tests/helpers_trabajo.py`: `entorno_trabajo`, `iniciar_sesion`)

**Interfaces:**
- Consumes: `avisos.*` de la Tarea 3; `laburantes.renovar` de la Tarea 2.
- Produces (rutas, todas con `Cache-Control: no-store` en las GET):
  - Públicas: `GET /api/trabajo/avisos` (query `q, grupo, rubro, especialidad, pagina`) → `{"avisos": [...], "hay_mas": bool}`; `POST /api/trabajo/avisos/{id}/contacto` → `{"whatsapp": url, "mail": mailto}` con `_CONTACTO` (20/600 s) y 404 si no es público; `POST /api/trabajo/avisos/{id}/reportar` (201, cuerpo `{"motivo"}`, `_REPORTE`, manda el mismo aviso por mail que las tarjetas a `_AVISO_EMAIL`, texto "Reporte de un aviso de empleo").
  - Del dueño (401 sin sesión; ajeno = 404 "Aviso no encontrado."): `GET /api/trabajo/mis-avisos` → `{"avisos": [...]}`; `POST /api/trabajo/mis-avisos` (201; cuerpo JSON con los 7 campos + grupo/rubro/especialidad/otros_texto + `consentimiento`; `AvisoError("limite")` → 409 "Ya tenés 3 avisos activos. Pausá o borrá uno para publicar otro."); `PUT /api/trabajo/mis-avisos/{id}`; `DELETE /api/trabajo/mis-avisos/{id}` (ya cubrí el puesto); `POST /api/trabajo/mis-avisos/{id}/visibilidad` (`{"visible": bool}`; si lo ocultó el admin: 403 "Este aviso fue ocultado por moderación."); `POST /api/trabajo/mis-avisos/{id}/renovar`.
  - `GET /api/trabajo/mis-publicaciones` → `{"tarjeta": <como mi-tarjeta sin cliente_id/cv_ruta o null>, "avisos": [...]}` (para el perfil).
  - Las rutas `/api/trabajo/mis-*` y `/api/trabajo/avisos…` no pisan las existentes de `/api/trabajo/tarjetas…`.

- [ ] **Step 1: Tests (fallan):** públicas: lista sin contacto y sin vencidos, filtros, búsqueda; `contacto` devuelve ambos enlaces y `limitado` a la 21.ª con 429; `contacto`, `reportar` de aviso vencido, oculto o id inválido (no UUID) dan 404; reporte crea fila y manda un mail al aviso; dueño: cada ruta sin sesión da 401 (parametrizado); crear ok, crear con datos inválidos 400 con mensaje, 4º activo 409; editar/borrar/pausar/renovar ajeno 404 y no modifica la fila; pausar y mostrar; mostrar un aviso oculto por admin 403; renovar vencido ok; `mis-publicaciones` devuelve tarjeta y avisos y nunca `cliente_id`.
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar el router y registrarlo en `app.py` inmediatamente después de `app.include_router(trabajo_router)`.
- [ ] **Step 4:** Correr y ver pasar; suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: rutas de avisos de empleo" -- web/rutas_avisos.py web/rutas_trabajo.py web/app.py tests/test_app_avisos.py`.

---

### Task 5: Admin de avisos

**Files:**
- Modify: `web/paginas_trabajo_admin.py`, `web/rutas_trabajo.py` (ruta `/admin/trabajo` pasa también avisos y reportes de avisos), `web/rutas_avisos.py` (acciones de admin)
- Test: `tests/test_app_admin_trabajo.py`, `tests/test_app_avisos.py`

**Interfaces:**
- Consumes: `avisos.listar_admin`, `avisos.reportes_abiertos`, `avisos.cambiar_estado`, `avisos.borrar`, `avisos.resolver_reporte`.
- Produces: `render_admin_trabajo(tarjetas, reportes, otros, avisos=None, reportes_avisos=None) -> str` (agrega una sección "Avisos de empleo" y "Reportes de avisos" al HTML actual, con los mismos controles Ocultar/Mostrar/Borrar/Resolver y la misma estética; sin WhatsApp ni mail; todo texto escapado con `_e`). Rutas (solo admin, como las existentes): `POST /admin/trabajo/avisos/{id}/ocultar|mostrar|borrar` y `POST /admin/trabajo/avisos/reportes/{id}/resolver`; `ocultar`/`mostrar` usan `por="admin"`. Declarar estas rutas **antes** de `/admin/trabajo/{tarjeta_id}/ocultar` para que `avisos` no se interprete como id de tarjeta (o validarlo; el test lo cubre).

- [ ] **Step 1: Tests (fallan):** la página muestra los avisos con su estado y vencimiento y los reportes abiertos; no contiene el WhatsApp ni el mail de un aviso de prueba; un puesto con `<script>` sale escapado; sin sesión de admin las acciones dan 401 y la página redirige; ocultar/mostrar/borrar/resolver funcionan; `/admin/trabajo/avisos/x/ocultar` no cae en la ruta de tarjetas.
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Correr y ver pasar; suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: moderación de avisos en el panel de admin" -- web/paginas_trabajo_admin.py web/rutas_trabajo.py web/rutas_avisos.py tests/test_app_admin_trabajo.py tests/test_app_avisos.py`.

---

### Task 6: Pestañas y vista de avisos en `/trabajo`

**Files:**
- Modify: `web/static/trabajo.html`, `web/static/trabajo.css`, `web/static/trabajo.js`
- Test: `tests/test_app_trabajo_pagina.py`, `tests/test_trabajo_final_front.py` (los tests que afirman sobre el texto de `trabajo.html`/`trabajo.js` se actualizan al nuevo marcado; no se borran afirmaciones sobre seguridad: `textContent`, solo `https`, etc.)

**Interfaces:**
- Produces en HTML: bajo el `<h1>`, un `role="tablist"` con dos botones `role="tab"` ("Busco Laburo" `id="tab-laburo"`, "Busco Empleado" `id="tab-empleado"`, `aria-selected`, `aria-controls`, `tabindex` rotativo, flechas ←/→ y Home/End), y dos `role="tabpanel"` (`panel-laburo`, `panel-empleado`), cada uno con **su propio** buscador, pills (`migas` + `subcategorias`), tarjetero, estado, controles y CTA (ids con sufijo `-laburo`/`-empleado`; los ids actuales pasan al panel de empleado, con "Más filtros" solo ahí). Copy:
  - Busco Laburo: buscador "Buscá laburo que encaje con vos"; "Filtrá por categorías"; "Deslizá para buscar tu nuevo laburo"; título CTA "Cargá tus datos así alguien puede darte laburo"; botón "Cargar datos"; vacío "Todavía no hay avisos. Volvé pronto o cargá tus datos para que te encuentren."
  - Busco Empleado: buscador "Buscá a quien necesitás"; "Filtrá por categorías"; "Deslizá para buscar tu nuevo empleado"; título CTA "Publicá lo que necesitás"; botón "Crear aviso de empleo"; el vacío actual de candidatos.
  - Se pierde el `<noscript>` duplicado: queda uno solo.
- `trabajo.js` pasa a una fábrica `crearVista(config)` con `config = {tipo: "avisos"|"candidatos", ids, endpoint, claveLista, renderTarjeta, camposUrl, conFiltrosExtra}` invocada una vez por pestaña; sin cambiar el comportamiento del tarjetero de candidatos. La tarjeta de **aviso** (`crearTarjetaAviso`, todo con `textContent`) muestra rubro (`etiquetaEspecialidad`), puesto como `h2`, empresa, zona con el pin, sueldo, horario, "Vence en N días" (opcional, discreto), y acciones WhatsApp y Mail (cada una hace `POST …/avisos/{id}/contacto` y abre el enlace `https://wa.me/…` o `mailto:`; validar el esquema antes de abrir) y Reportar (mismo diálogo `pedirMotivoYEnviar` apuntando a `/avisos/{id}/reportar`).
- Estado de pestaña: `activarPestaña(nombre)` muestra un panel y oculta el otro, actualiza `aria-selected`, pone `history.replaceState` con `#laburo`/`#empleado` y carga la vista la primera vez que se muestra (la otra no pide datos hasta entonces). Hash inicial inválido o ausente = `laburo`. `hashchange` también la cambia. Cada pestaña conserva su `q` y pills mientras la página siga abierta; la query string de la URL (`?q=&grupo=…`) se mantiene solo para la pestaña de **empleado** (compatibilidad con los enlaces actuales) y la de laburo usa `?q=` y `grupo/rubro/especialidad` con prefijo `l_`. 
- `window.Trabajo` exporta `{ recargar(tipo), activarPestaña }` (la de `recargar` sigue valiendo sin argumento para candidatos).

- [ ] **Step 1: Tests (fallan)** sobre el texto de HTML/JS (ya es la costumbre del repo): `test_html_tiene_tablist_con_dos_pestañas_y_paneles`, `test_copy_de_cada_pestaña`, `test_mas_filtros_solo_en_empleado`, `test_js_tarjeta_de_aviso_usa_textcontent_y_valida_esquema`, `test_js_no_usa_innerhtml_con_datos_de_aviso`. Más una verificación **con Playwright** (script fuera de la suite, ver Tarea 9): ambas pestañas se alternan por clic, teclado y hash; el buscador de laburo pide `/api/trabajo/avisos?q=` y el de empleo `/api/trabajo/tarjetas?q=`; cambiar de pestaña no recarga la página.
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar el marcado, el CSS (mismas clases `trabajo-*`; la barra de pestañas con el estilo de las pills ya existentes, sin color ni fuente nuevos; en 375 px las dos pestañas caben en una fila o hacen salto prolijo; foco visible) y la refactorización a `crearVista` sin cambiar la lógica del candidato.
- [ ] **Step 4:** Correr tests de `tests/test_*trabajo*` y la suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: pestañas Busco Laburo y Busco Empleado con la lista de avisos" -- web/static/trabajo.html web/static/trabajo.css web/static/trabajo.js tests/`.

---

### Task 7: Cuenta obligatoria con retorno (login embebido + intención pendiente)

**Files:**
- Create: `web/static/trabajo-sesion.js`
- Modify: `web/static/trabajo-publicar.js`, `web/static/trabajo.html` (cargar el script nuevo antes de `trabajo-publicar.js`), `web/static/login.js` (solo si hace falta aceptar el hash en `volver`; ver Step 1)
- Test: `tests/test_trabajo_final_front.py` (afirmaciones de texto) y verificación Playwright de la Tarea 9

**Interfaces:**
- Produces `window.TrabajoSesion`:
  - `asegurar(disparador: HTMLElement, intencion: {tab: "laburo"|"empleado", accion: string, id?: string}) -> Promise<boolean>`: consulta `/api/me`; 200 → `true`; 401 → guarda `intencion` en `sessionStorage["ttra_trabajo_intencion"]` (solo esos tres campos, nunca datos de formulario), abre el modal con `import("/login-drawer.js")` → `abrirLoginEnPagina(disparador, onDone)`, y devuelve `false`; sin red avisa con `TTRAAviso` (texto de error de red ya usado). `onDone` (login hecho en el iframe) cierra el modal y ejecuta `reanudar()`.
  - `reanudar() -> void`: si hay intención guardada **y** `/api/me` es 200, la borra y llama `window.Trabajo.activarPestaña(tab)` y luego `window.Trabajo.ejecutarAccion(accion, id)`; se invoca en `onDone` y también al cargar la página (retorno por navegación completa o por confirmación de mail), con un `try/catch` alrededor del acceso a `sessionStorage` (puede no existir).
  - Acciones: `"cargar"` (abre el panel de la tarjeta, vacío o en gestión si ya tiene), `"crear-aviso"` (abre el panel de crear aviso, vacío), `"editar-aviso"` con `id` y `"editar-tarjeta"` (abren la edición con los datos del servidor). `window.Trabajo.ejecutarAccion(accion, id)` las despacha a `abrirPublicar` (tarjeta) o `abrirAviso` (Tarea 8).
- En `trabajo-publicar.js`: `irAlLogin()` y su uso se reemplazan por `TrabajoSesion.asegurar(boton, {tab: "laburo", accion: "cargar"})`; los usuarios sin sesión nunca son redirigidos a `/login.html` desde `/trabajo`.
- Para el retorno por navegación completa: el enlace al login que haga el modal (iframe con `volver`) y el flujo de registro que pida confirmar mail dejan a la persona en `/trabajo#<pestaña>` (`login.js` valida `volver` con `destinoInternoSeguro`: confirmar que acepta `/trabajo#empleado`; si descarta el hash, ajustar para aceptarlo solo cuando el path es `/trabajo`, conservando todas las defensas actuales contra redirecciones abiertas).

- [ ] **Step 1: Tests (fallan)** de texto: `trabajo-publicar.js` ya no contiene `login.html?volver`; `trabajo-sesion.js` guarda solo `tab`, `accion` e `id` (afirmar que no menciona `password`, `perfil`, `cv` ni `FormData`); `import("/login-drawer.js")` presente; `try/catch` alrededor de `sessionStorage`. Y un test sobre `login.js`: `destinoInternoSeguro("/trabajo#empleado")` conserva el hash y rechaza `//evil.com#x` y `/\evil` (mirar los tests existentes de `volver` y agregarlos al mismo archivo).
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar `trabajo-sesion.js` y los reemplazos; exponer `Trabajo.ejecutarAccion` desde `trabajo.js`/`trabajo-publicar.js`.
- [ ] **Step 4:** Correr y ver pasar; suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: pedir cuenta con el modal de login y volver a la misma pestaña" -- web/static/trabajo-sesion.js web/static/trabajo-publicar.js web/static/trabajo.html web/static/login.js tests/`.

---

### Task 8: Panel de crear y editar aviso

**Files:**
- Create: `web/static/trabajo-avisos.js`
- Modify: `web/static/trabajo.html` (script nuevo), `web/static/trabajo.css` (reutilizar las clases `tp-*` del panel existente)
- Test: `tests/test_trabajo_final_front.py`

**Interfaces:**
- Consumes: `TrabajoSesion.asegurar`, la API de la Tarea 4, el árbol de `GET /api/trabajo/categorias`, y los helpers del panel de `trabajo-publicar.js` (`crearPanel`, `campo`, selector de rubro, normalizador de teléfono). Si hace falta compartirlos, exponerlos como `window.TrabajoPanel = {crearPanel, ...}` desde `trabajo-publicar.js` (cambio mínimo, sin tocar su comportamiento).
- Produces: `window.Trabajo.abrirAviso(id?: string)`; el botón "Crear aviso de empleo" del panel de empleado lo llama tras `TrabajoSesion.asegurar(boton, {tab: "empleado", accion: "crear-aviso"})`. Panel de **dos pasos** (Datos del puesto: puesto, empresa, zona, sueldo, horario; Contacto y rubro: WhatsApp con teclado numérico y solo dígitos como en la tarjeta, mail de contacto, rubro en cascada grupo › rubro › especialidad con "Otros", casilla de consentimiento "Acepto que mi aviso se publique y que cualquiera pueda ver mi WhatsApp y mi mail de contacto"). Errores por campo con el mismo patrón `ponerError`/foco al primer error. Envía JSON a `POST /api/trabajo/mis-avisos` (o `PUT …/{id}` en edición, precargado desde `GET /api/trabajo/mis-avisos`). Al publicar: cierra, avisa con `TTRAAviso` ("Listo, tu aviso ya está publicado. Se baja solo a los 30 días."), pasa a la pestaña de laburo si estaba en otra, y recarga la vista de avisos. El 409 de límite se muestra con el texto del servidor. Cerrar con datos cargados pide confirmar con `TTRAConfirmar` (el panel nunca se cierra tocando afuera ni con alert nativo).

- [ ] **Step 1: Tests (fallan)** de texto: `trabajo-avisos.js` usa `inputmode="numeric"`/`type=tel` para el WhatsApp, `textContent` para todo texto de usuario, no usa `innerHTML`, `alert(` ni `confirm(`; el botón de crear aviso pasa por `TrabajoSesion.asegurar`.
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar reutilizando el panel y estilos ya existentes.
- [ ] **Step 4:** Correr y ver pasar; suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: panel para crear y editar avisos de empleo" -- web/static/trabajo-avisos.js web/static/trabajo-publicar.js web/static/trabajo.html web/static/trabajo.css tests/`.

---

### Task 9: Apartado "Mis publicaciones" en el perfil

**Files:**
- Modify: `web/static/index.html` (sección en el panel de perfil, junto a los otros apartados), `web/static/perfil.js`, `web/static/perfil.css`
- Test: `tests/test_app_landing.py` o el test de perfil existente (afirman sobre el texto)

**Interfaces:**
- Consumes: `GET /api/trabajo/mis-publicaciones`, y los POST/DELETE de las Tareas 2 y 4.
- Produces: en el perfil, un apartado **"Mis publicaciones"** (un título más una lista, renderizada al abrir el perfil por `cargarPerfil`, con `textContent` y botones). Cada ítem (la tarjeta de candidato o cada aviso): título (nombre o puesto), estado en una línea ("Publicada · vence en N días", "Vencida", "Pausada", "Oculta por moderación"), y acciones Renovar, Pausar/Mostrar (ocultas si es de moderación), Editar y Borrar (con `TTRAConfirmar`). Renovar/Pausar/Borrar actúan en el lugar y refrescan la lista; **Editar** guarda la intención `{tab, accion: "editar-aviso"|"editar-tarjeta", id}` en `sessionStorage` (mismo formato que la Tarea 7) y navega a `/trabajo#<tab>`, donde `reanudar()` abre el panel en modo edición. Sin publicaciones: "Todavía no publicaste nada." con dos enlaces: "Cargar mis datos" (`/trabajo#laburo`) y "Crear un aviso" (`/trabajo#empleado`). Si la API falla: mensaje de error sin romper el resto del perfil.

- [ ] **Step 1: Tests (fallan)** de texto: el HTML del perfil contiene "Mis publicaciones"; `perfil.js` llama a `/api/trabajo/mis-publicaciones`, usa `textContent`, usa `TTRAConfirmar` para borrar y no usa `alert(`/`confirm(`; guarda la intención con la clave `ttra_trabajo_intencion` y solo `tab`, `accion`, `id`.
- [ ] **Step 2:** Correr y ver fallar.
- [ ] **Step 3:** Implementar. Seguir los estilos de los apartados vecinos del perfil (Mi red, Referidos) y no tocar su comportamiento.
- [ ] **Step 4:** Correr y ver pasar; suite completa.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: apartado Mis publicaciones en el perfil" -- web/static/index.html web/static/perfil.js web/static/perfil.css tests/`.

---

### Task 10: Servidor de prueba, docs y verificación final

**Files:**
- Modify: `scripts/dev_trabajo_fake.py` (avisos de ejemplo de varios rubros y uno vencido, un segundo cliente de prueba), `tests/test_dev_trabajo_fake.py`, `docs/trabajo-despliegue.md` (migración `20261202…` aditiva, aplicar una vez en la base compartida **antes** del código; sin cron; avisos 30 días, tarjetas 60), `CLAUDE.md` (filas de `avisos.py`, `rutas_avisos.py`, `trabajo-sesion.js`, `trabajo-avisos.js`; suma de tests)
- Test: `tests/test_dev_trabajo_fake.py`

- [ ] **Step 1:** Actualizar `dev_trabajo_fake.py` y su test (el test existente arranca la app falsa y consulta los endpoints: sumar `/api/trabajo/avisos` con avisos de ejemplo y verificar que el vencido no sale).
- [ ] **Step 2:** Actualizar docs y `CLAUDE.md` (el conteo de tests se completa con el número real de la corrida final).
- [ ] **Step 3: Verificación visual con Playwright** (`.venv`, script en el scratchpad, servidor de `scripts/dev_trabajo_fake.py`): en 375×812 y 1280×800, Classic oscuro y claro: pestañas visibles y alternables (clic, teclado, hash), cada buscador pide su endpoint, pills filtran, el tarjetero de avisos desliza, "Cargar datos" y "Crear aviso de empleo" **sin sesión** abren el modal de login (sin navegar) y, con `/dev-login`, abren sus paneles; tras el login vuelven a la pestaña correcta con el panel abierto; flujo de crear un aviso completo contra la base falsa y ver el aviso en la lista; Mis publicaciones en el perfil con renovar/pausar/borrar; el fondo de fotos, el home y la sección de candidatos siguen idénticos. Guardar capturas en el scratchpad y revisar a ojo que nada del estilo existente se rompió.
- [ ] **Step 4:** Suite completa en verde: `.venv/bin/python -m pytest tests/ -q`; anotar el total.
- [ ] **Step 5:** Commit `git commit -m "Bolsa de trabajo: servidor de prueba, documentación y verificación de avisos y pestañas" -- scripts/dev_trabajo_fake.py tests/test_dev_trabajo_fake.py docs/trabajo-despliegue.md CLAUDE.md`. Dejar también commiteados los dos documentos de diseño y plan de esta función (solo con sus rutas).
