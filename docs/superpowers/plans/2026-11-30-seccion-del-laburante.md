# Sección del laburante Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un módulo en el home que lleva a `/trabajo`, una bolsa de trabajo pública: clientes con cuenta publican una tarjeta (datos, categoría, CV) y cualquiera las recorre en un tarjetero giratorio, busca, filtra por árbol de categorías y contacta por WhatsApp.

**Architecture:** Módulos Python chicos (`trabajo_categorias`, `laburantes`, `trabajo_tokens`, `trabajo_recordatorios`) y un `APIRouter` (`rutas_trabajo`) que resuelve el cliente de Supabase a través de `web.app`. Datos en dos tablas nuevas y un bucket privado. El front es vanilla JS/CSS sin build: página `trabajo.html` con un componente `tarjetero.js` (física portada de la maqueta) y un módulo de home que no toca `landing.js`.

**Tech Stack:** FastAPI, Supabase (tablas + Storage), itsdangerous (ya viene con Starlette), pytest con `tests/fakes_supabase.py`, JS/CSS vanilla, Playwright (skill `run-ttra-web`) para verificar en pantalla.

**Spec:** `docs/superpowers/specs/2026-11-30-bolsa-de-trabajo-tarjetero-design.md`. Referencias visuales y de física (no versionadas, están en disco): `.superpowers/brainstorm/80179-1796079727/content/seccion-laburante-home.html` y `tarjetero-giratorio-v2.html`.

## Global Constraints

- Rama nueva desde `staging`: `git switch -c feat/seccion-laburante staging`. **Nunca `git push`** sin que Vladimir lo pida para este cambio. Hay cambios sin commitear ajenos (`web/proveedores.json`, `web/static/blackhole.js`): no se agregan a ningún commit; usar `git add` con rutas explícitas.
- Commits en la voz de Vladimir, **sin** trailers de coautoría ni "Generated with".
- Copy en español rioplatense, voz de Vlad en singular, nunca "nosotros". Nunca mencionar proveedores.
- Ver tarjetas, contacto y CV: sin cuenta. Publicar: sesión de cliente (`request.session["cliente_id"]`), cualquier cliente incluidas cuentas mayoristas.
- Árbol de categorías: 3 niveles (grupo > rubro > especialidad), "Otros" en cada nivel; elegir "Otros" corta el camino y exige `otros_texto` (≤ 60 caracteres), que se muestra como especialidad.
- Límites: descripción ≤ 400, zona ≤ 80, nombre ≤ 80 caracteres; CV solo PDF (empieza con `%PDF-`), ≤ 5 000 000 bytes; una tarjeta por cuenta; páginas de 30 tarjetas.
- Planilla ampliada (spec, sección "Planilla de la tarjeta"): las preguntas viven en `web/trabajo_formulario.py` y el navegador arma el formulario a partir de `GET /api/trabajo/formulario`. Obligatorias: `jornada`, `turnos`, `inicio`, `modalidad`, `movilidad`. Las preguntas marcadas `sensible` (`hijos`, `familia`) solo se guardan y se muestran si la persona las completó.
- LinkedIn obligatorio salvo en los grupos "Oficios y construcción", "Hogar y servicios" y "Gastronomía". GitHub opcional y solo si el grupo es "Tecnología y software". Ambos: solo `https`, host `linkedin.com` / `github.com` (con subdominios `www.`/`ar.`).
- El teléfono **nunca** aparece en listados ni en el HTML: solo lo devuelve `POST /api/trabajo/tarjetas/{id}/contacto`.
- Enlaces de CV: bucket privado `cvs-laburantes`, URL firmada de 300 segundos; nombre de archivo `<uuid>.pdf` generado por el servidor.
- Rutas nuevas antes del `app.mount("/", PublicStaticFiles(...))` final de `web/app.py`. Fechas en UTC. Datos de cliente dentro de `<script>` solo con `_json_para_script()`. Texto de usuario en el DOM solo con `textContent`.
- Mail que no se manda desde tests: mockear `web.email_util.enviar_email`.
- `prefers-reduced-motion`: sin giro ni animaciones, lista simple.
- No tocar el modo Fallout ni `landing.js`.
- Verificación global: `.venv/bin/python -m pytest tests/ -q` (hoy 399 tests, deben seguir pasando).

## Review Focus

1. El teléfono y la ruta del CV no salen en el listado público ni en ninguna respuesta que no sea el POST de contacto, y una respuesta sensible (hijos, familia) que la persona no completó no existe en ninguna respuesta — `test_listado_publico_no_incluye_telefono_ni_ruta_de_cv` (Task 3) y `test_respuestas_sensibles_vacias_no_se_guardan` (Task 2b).
2. Una tarjeta oculta o borrada responde 404 en contacto, CV y reporte; no hay que poder adivinar ids viejos — `test_tarjeta_oculta_da_404_en_contacto_cv_y_reporte` (Task 3).
3. Los enlaces del mail no cambian nada con un GET (los escáneres de mail los abren solos): el GET muestra una confirmación y solo el POST actúa; un token vencido o alterado da 400 — `test_get_de_enlace_del_mail_no_modifica_la_tarjeta` (Task 7).
4. Enlaces `javascript:` o de otro host en LinkedIn/GitHub, y `<script>` en nombre o descripción, no llegan al DOM sin escapar — `test_url_de_perfil_rechaza_javascript_y_hosts_ajenos` (Task 2) y `test_admin_trabajo_escapa_html` (Task 6).
5. Segunda publicación de la misma cuenta, CV que no es PDF o pesa de más, y cuenta borrada con CV en el bucket — `test_segunda_tarjeta_de_la_misma_cuenta_da_409` y `test_cv_que_no_es_pdf_da_400` (Task 4), `test_eliminar_cliente_borra_su_tarjeta_y_su_cv` (Task 5).

---

### Task 1: Árbol de categorías y migración

**Files:**
- Create: `web/trabajo_categorias.json`, `web/trabajo_categorias.py`, `supabase/migrations/20261201_laburantes.sql`, `tests/helpers_trabajo.py`
- Test: `tests/test_trabajo_categorias.py`

**Interfaces:**
- Produces: `trabajo_categorias.cargar_arbol() -> list[dict]` con forma `[{"nombre": str, "rubros": [{"nombre": str, "especialidades": [str]}]}]`; `class CategoriaInvalida(ValueError)`; `validar_ruta(grupo: str, rubro: str | None, especialidad: str | None, otros_texto: str | None) -> tuple[str, str | None, str | None, str | None]` (devuelve la ruta normalizada, con `None` en los niveles omitidos); `es_tecnologia(grupo: str) -> bool`; `linkedin_obligatorio(grupo: str) -> bool`; constante `GRUPOS_SIN_LINKEDIN = {"Oficios y construcción", "Hogar y servicios", "Gastronomía"}`; `TECNOLOGIA = "Tecnología y software"`; `OTROS = "Otros"`.
- Produces (tests): `tests/helpers_trabajo.py` con `FakeStorageTrabajo` (`from_(bucket)` devuelve objeto con `upload(ruta, contenido, opciones=None)`, `remove(rutas: list[str])`, `create_signed_url(ruta, segundos) -> {"signedURL": str}`; atributo `guardados: dict[str, bytes]`) y `entorno_trabajo(monkeypatch) -> (TestClient, FakeSupabaseClient)` que parchea `web.app.get_client` como hace `tests/test_canjes.py:_entorno`, con `fake.storage = FakeStorageTrabajo()`.
- Produces (SQL): tabla `laburantes` (`id uuid pk`, `cliente_id uuid unique not null references clientes(id) on delete cascade`, `nombre`, `telefono`, `zona`, `descripcion`, `grupo`, `rubro`, `especialidad`, `otros_texto`, `linkedin`, `github`, `cv_ruta`, `perfil jsonb not null default '{}'::jsonb` (respuestas de la planilla), `estado text check in ('publicada','oculta')`, `ocultada_por text` (`'usuario'|'admin'|'sistema'`), `creado_en`, `actualizado_en`, `confirmada_en`, `ultimo_recordatorio_en`, `recordatorios_enviados int default 0`); tabla `laburantes_reportes` (`id`, `laburante_id references laburantes on delete cascade`, `motivo text`, `creado_en`, `resuelto_en`); bucket privado `cvs-laburantes`; RLS activado y `revoke all ... from anon, authenticated`, igual que `20261104_canjes.sql`.

- [ ] **Step 1: Test** — `test_arbol_tiene_los_12_grupos_de_la_spec_y_otros_al_final`, `test_validar_ruta_acepta_camino_completo` (`("Oficios y construcción","Carpintería","Muebles a medida",None)`), `test_validar_ruta_otros_en_el_rubro_exige_texto_y_corta_el_camino`, `test_validar_ruta_rechaza_rubro_que_no_es_del_grupo`, `test_linkedin_obligatorio_salvo_oficios_hogar_y_gastronomia`, `test_es_tecnologia_solo_para_el_grupo_de_software`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_trabajo_categorias.py -q` → FAIL (módulo no existe).
- [ ] **Step 3: Implementar** el JSON con los 12 grupos de la spec (rubros y especialidades redactados en español rioplatense: al menos 4 rubros por grupo y 4 a 8 especialidades por rubro; "Otros" no va en el JSON, es implícito en cada nivel) y `trabajo_categorias.py`.
- [ ] **Step 4: Escribir** la migración y `tests/helpers_trabajo.py`.
- [ ] **Step 5: Run** el test → PASS.
- [ ] **Step 6: Commit** `git add web/trabajo_categorias.* supabase/migrations/20261201_laburantes.sql tests/helpers_trabajo.py tests/test_trabajo_categorias.py && git commit -m "Bolsa de trabajo: árbol de categorías y tablas"`.

### Task 2: Validación de la tarjeta

> Orden de ejecución: hacer la Task 2b **antes** que esta, porque `validar_datos` usa `trabajo_formulario.validar_perfil`.

**Files:**
- Create: `web/laburantes.py`
- Test: `tests/test_laburantes.py`

**Interfaces:**
- Consumes: `trabajo_categorias.validar_ruta`, `linkedin_obligatorio`, `es_tecnologia`; `trabajo_formulario.validar_perfil` (Task 2b); `cuentas.normalizar_celular` (importar solo esa función con `from web.cuentas import normalizar_celular` dentro de `laburantes.py`; `cuentas` no puede importar `laburantes` a nivel de módulo, ver Task 5).
- Produces: `class TarjetaError(ValueError)`; `validar_url_perfil(url: str, host: str) -> str` (devuelve `https://...` normalizada; levanta `TarjetaError`); `validar_datos(datos: dict) -> dict` con claves `nombre, telefono, zona, descripcion, grupo, rubro, especialidad, otros_texto, linkedin, github, perfil` (`perfil` sale de `trabajo_formulario.validar_perfil(datos.get("perfil", {}))`; el teléfono queda como 10 dígitos; exige `datos["consentimiento"] is True`; `github` se descarta si el grupo no es tecnología; `linkedin` obligatorio según el grupo); `cv_valido(contenido: bytes) -> bool`; constantes `DESCRIPCION_MAX = 400`, `ZONA_MAX = 80`, `NOMBRE_MAX = 80`, `CV_MAX_BYTES = 5_000_000`, `PAGINA = 30`.

- [ ] **Step 1: Test** — `test_url_de_perfil_rechaza_javascript_y_hosts_ajenos` (`javascript:alert(1)`, `http://`, `https://linkedin.com.evil.com/in/x`), `test_url_de_perfil_acepta_www_y_subdominio_pais`, `test_validar_datos_exige_consentimiento`, `test_validar_datos_telefono_se_normaliza_a_10_digitos` (`"+54 9 351 301-7015"` → `"3513017015"`), `test_linkedin_es_opcional_en_gastronomia_y_obligatorio_en_ventas`, `test_github_se_descarta_fuera_de_tecnologia`, `test_validar_datos_rechaza_descripcion_de_401_caracteres`, `test_cv_valido_exige_cabecera_pdf_y_tope`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: validación de tarjetas"`.

### Task 2b: Planilla de preguntas

**Files:**
- Create: `web/trabajo_formulario.py`
- Test: `tests/test_trabajo_formulario.py`

**Interfaces:**
- Produces: `class PerfilInvalido(ValueError)`; `PREGUNTAS: list[dict]` con forma `{"id": str, "etiqueta": str, "ayuda": str | None, "tipo": "una" | "varias" | "texto", "opciones": list[str] | None, "max": int | None, "obligatoria": bool, "sensible": bool, "seccion": str}`; `preguntas() -> list[dict]` (copia, para el endpoint); `validar_perfil(respuestas: dict) -> dict` (descarta ids desconocidos y respuestas vacías; las de tipo `una` deben estar en `opciones`; las `varias` son una lista no vacía de `opciones` sin repetidos; las de `texto` se recortan y respetan `max`; si falta una obligatoria levanta `PerfilInvalido` con el id).
- Preguntas (ids y opciones exactos de la spec): `jornada` (varias), `turnos` (varias), `inicio` (una), `modalidad` (una), `movilidad` (varias) — todas `obligatoria` —; `se_muda` (una: Sí / No), `viaja` (una), `carnet` (una), `experiencia` (una), `estudios` (una), `idiomas` (texto, `max=80`) opcionales; `hijos` (una) y `familia` (texto, `max=120`) con `sensible=True`. Secciones, en orden: "Disponibilidad", "Zona y movilidad", "Sobre vos", "Si querés contar más". Las etiquetas están en español rioplatense y las de `hijos` y `familia` terminan con "(opcional, se muestra en tu tarjeta)".

- [ ] **Step 1: Test** — `test_validar_perfil_exige_las_cinco_obligatorias`, `test_validar_perfil_rechaza_opcion_que_no_existe`, `test_validar_perfil_varias_no_acepta_vacio_ni_repetidos`, `test_validar_perfil_descarta_ids_desconocidos`, `test_respuestas_sensibles_vacias_no_se_guardan` (`hijos: ""` y `familia: "  "` no quedan en el resultado), `test_texto_largo_se_rechaza` (`familia` de 121 caracteres), `test_preguntas_marca_hijos_y_familia_como_sensibles`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_trabajo_formulario.py -q` → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: planilla de preguntas"`.

### Task 3: Persistencia, listado y lectura pública

**Files:**
- Modify: `web/laburantes.py`
- Test: `tests/test_laburantes.py`

**Interfaces:**
- Consumes: Task 2; `FakeSupabaseClient` + `FakeStorageTrabajo` (Task 1).
- Produces (todas reciben `client` primero): `crear(client, cliente_id: str, datos: dict, cv: bytes) -> dict` (sube a `cvs-laburantes/<uuid>.pdf`, guarda la fila con `estado="publicada"`; levanta `TarjetaError("ya_existe")` si la cuenta ya tiene tarjeta); `obtener_de_cliente(client, cliente_id) -> dict | None`; `obtener_publica(client, tarjeta_id) -> dict | None` (solo `estado == "publicada"`); `actualizar(client, cliente_id, datos, cv: bytes | None) -> dict` (si hay CV nuevo borra el viejo); `cambiar_estado(client, tarjeta_id, estado: str, por: str) -> dict`; `borrar(client, tarjeta_id) -> None` (borra CV y fila); `borrar_de_cliente(client, cliente_id) -> None`; `listar_publicas(client, q: str = "", grupo=None, rubro=None, especialidad=None, jornada=None, modalidad=None, movilidad_propia: bool = False, pagina: int = 0) -> dict` → `{"tarjetas": [tarjeta_publica(...)], "hay_mas": bool}`; `tarjeta_publica(fila: dict) -> dict` con solo `id, nombre, zona, descripcion, grupo, rubro, especialidad, otros_texto, linkedin, github, perfil`; `whatsapp_url(fila: dict) -> str` (`https://wa.me/549` + 10 dígitos); `url_cv_firmada(client, fila: dict, segundos: int = 300) -> str`; `reportar(client, tarjeta_id: str, motivo: str) -> dict` (motivo ≤ 300 caracteres).

El texto de búsqueda filtra en Python sobre nombre, descripción, zona, grupo, rubro, especialidad y `otros_texto` (sin tildes ni mayúsculas); el fake de Supabase no soporta `ilike` y el volumen esperado es de cientos. `jornada` y `modalidad` filtran por pertenencia al valor correspondiente de `perfil`; `movilidad_propia` deja las que tienen "Auto propio", "Moto propia" o "Bicicleta". Orden: más nuevas primero.

- [ ] **Step 1: Test** — `test_crear_guarda_fila_publicada_y_sube_el_cv`, `test_crear_dos_veces_misma_cuenta_levanta_ya_existe`, `test_listado_publico_no_incluye_telefono_ni_ruta_de_cv`, `test_listado_oculta_las_tarjetas_ocultas`, `test_listar_filtra_por_rubro_y_por_texto_sin_tildes`, `test_listar_filtra_por_jornada_modalidad_y_movilidad_propia`, `test_listar_pagina_de_a_30_y_avisa_hay_mas`, `test_obtener_publica_de_tarjeta_oculta_es_none`, `test_borrar_elimina_cv_y_fila`, `test_whatsapp_url_arma_formato_argentino`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: guardado y listado de tarjetas"`.

### Task 4: API pública y de la dueña

**Files:**
- Create: `web/rutas_trabajo.py`
- Modify: `web/app.py` (importar el módulo y `app.include_router(rutas_trabajo.router)` justo antes del `app.mount("/", ...)` final)
- Test: `tests/test_app_trabajo.py`

**Interfaces:**
- Consumes: Tasks 2 y 3; `web.app._sesion_activa`, `web.app._ip_cliente`, `web.app._intentos_login_fallidos.reserve(clave, limite, ventana_seg) -> bool` (accedidos como `appmod.…` dentro de las funciones, para que el aislamiento de `conftest.py` y los parches de tests funcionen); `cuentas.obtener_cliente`; `email_util.enviar_email(destinatario, asunto, html)` (referenciado como `email_util.enviar_email`).
- Produces (JSON salvo indicación): `GET /api/trabajo/categorias`; `GET /api/trabajo/formulario` → `{"preguntas": trabajo_formulario.preguntas()}`; `GET /api/trabajo/tarjetas?q&grupo&rubro&especialidad&jornada&modalidad&movilidad_propia&pagina`; `POST /api/trabajo/tarjetas/{id}/contacto` → `{"whatsapp": url}` (20 por 10 min por IP, 429 si excede); `GET /api/trabajo/tarjetas/{id}/cv` → 302 a la URL firmada (mismo límite); `POST /api/trabajo/tarjetas/{id}/reportar` con `{"motivo"}` → 201 (5 por hora por IP; manda mail a `TRABAJO_AVISO_EMAIL`, default `thetechroomarg@gmail.com`; un fallo del mail no falla el reporte); `GET /api/trabajo/mi-tarjeta` → `{"tarjeta": dict | None, "prefill": {"nombre", "telefono"}}` (401 sin sesión; incluye teléfono propio); `POST /api/trabajo/mi-tarjeta` y `PUT /api/trabajo/mi-tarjeta` (multipart: campos de texto + `perfil` (JSON con las respuestas de la planilla) + `cv` y `consentimiento`; POST da 409 si ya existe, PUT acepta CV opcional); `POST /api/trabajo/mi-tarjeta/visibilidad` con `{"visible": bool}`; `POST /api/trabajo/mi-tarjeta/conseguido` (borra tarjeta y CV). Errores de validación: 400 `{"error": str}`.
- Produces: `GET /trabajo` y `GET /trabajo/` → `FileResponse` de `static/trabajo.html` (el archivo se crea en Task 8; hasta entonces el test de la página queda para esa tarea).

- [ ] **Step 1: Test** — todos los de Review Focus 1, 2 y 5 de esta capa: `test_listado_api_no_incluye_telefono`, `test_contacto_devuelve_whatsapp_y_se_limita_por_ip`, `test_tarjeta_oculta_da_404_en_contacto_cv_y_reporte`, `test_cv_redirige_a_url_firmada`, `test_reportar_manda_mail_a_vlad_y_no_oculta_la_tarjeta`, `test_mi_tarjeta_sin_sesion_da_401`, `test_publicar_sin_consentimiento_da_400`, `test_segunda_tarjeta_de_la_misma_cuenta_da_409`, `test_cv_que_no_es_pdf_da_400`, `test_cv_de_mas_de_5mb_da_400`, `test_conseguido_borra_tarjeta_y_cv`, `test_formulario_devuelve_las_preguntas_de_la_planilla`, `test_publicar_sin_una_pregunta_obligatoria_da_400`, `test_visibilidad_oculta_y_vuelve_a_publicar`. Usar `entorno_trabajo` y simular la sesión como lo hacen los demás `test_app_*.py` (ver `tests/test_canjes.py`).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_app_trabajo.py -q` → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: API pública y de la dueña de la tarjeta"`.

### Task 5: Borrar la cuenta borra la tarjeta y el CV

**Files:**
- Modify: `web/cuentas.py` (`eliminar_cliente`, línea ~309)
- Test: `tests/test_cuentas.py` (agregar)

**Interfaces:**
- Consumes: `laburantes.borrar_de_cliente(client, cliente_id)`.
- Produces: `cuentas.eliminar_cliente` llama a `borrar_de_cliente` **antes** de eliminar el usuario de auth, con `from web import laburantes` dentro de la función (import local: evita el ciclo `cuentas` ↔ `laburantes`). Si borrar el CV falla, se registra con `logging` y se sigue con el borrado de la cuenta.

- [ ] **Step 1: Test** `test_eliminar_cliente_borra_su_tarjeta_y_su_cv` (crea cliente + tarjeta con `FakeStorageTrabajo`, elimina, afirma que `guardados` quedó vacío y la fila no existe) y `test_eliminar_cliente_sin_tarjeta_sigue_funcionando`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** `.venv/bin/python -m pytest tests/test_cuentas.py tests/test_app_admin_eliminar_cliente.py -q` → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: al borrar la cuenta se borra el CV"`.

### Task 6: Panel de admin `/admin/trabajo`

**Files:**
- Create: `web/paginas_trabajo_admin.py`
- Modify: `web/rutas_trabajo.py`
- Test: `tests/test_app_admin_trabajo.py`

**Interfaces:**
- Consumes: `web.ui_helpers._clientes_admin_activo`; `laburantes.cambiar_estado`, `laburantes.borrar`; mismo patrón de guard y redirección que `admin_cadetes` en `web/app.py` (303 a `/admin/clientes` sin sesión de admin).
- Produces: `paginas_trabajo_admin.render_admin_trabajo(tarjetas: list[dict], reportes: list[dict], otros: list[dict]) -> str` (HTML con `html.escape` en todo texto de usuario); `GET /admin/trabajo`; `POST /admin/trabajo/{id}/ocultar`, `/mostrar`, `/borrar`; `POST /admin/trabajo/reportes/{id}/resolver`. La página muestra tarjetas con cantidad de reportes, los reportes sin resolver con su motivo, y la lista de textos de "Otros" con su conteo. Agregar el enlace desde donde hoy se enlaza `/admin/canjes` (buscar con `grep -n "admin/canjes" web/`).

- [ ] **Step 1: Test** — `test_admin_trabajo_sin_sesion_redirige`, `test_admin_trabajo_lista_tarjetas_reportes_y_otros`, `test_admin_trabajo_escapa_html` (nombre `<script>alert(1)</script>` no aparece sin escapar), `test_admin_oculta_muestra_y_borra`, `test_resolver_reporte_lo_marca_resuelto`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: panel de admin"`.

### Task 7: Recordatorios por mail y enlaces de confirmación

**Files:**
- Create: `web/trabajo_tokens.py`, `web/trabajo_recordatorios.py`
- Modify: `web/rutas_trabajo.py`
- Test: `tests/test_trabajo_recordatorios.py`

**Interfaces:**
- Consumes: `SESSION_SECRET` (variable de entorno ya usada por `SessionMiddleware`); `email_util.enviar_email`; helpers de `mail_pedido` que usa `canjes.html_aviso_vlad` para que el mail lleve el logo de la marca y un cierre que agradece e invita a volver (`_documento`, `_boton`, `_logo`, `_pie`).
- Produces: `trabajo_tokens.crear_token(tarjeta_id: str, accion: str) -> str` y `leer_token(token: str, accion: str, max_age_seg: int = 60 * 86400) -> str` (devuelve el `tarjeta_id`; levanta `ValueError` si está vencido o alterado; `accion` ∈ `{"seguir", "borrar"}`, se usa como `salt`). `trabajo_recordatorios`: constantes `PRIMER_AVISO_DIAS = 28`, `INTERVALO_DIAS = 28`, `MAX_RECORDATORIOS = 2`, `ESPERA_FINAL_DIAS = 14` (decisión de Claude: tras el segundo aviso se espera 14 días antes de ocultar); `tarjetas_a_recordar(client, ahora: datetime) -> list[dict]`; `tarjetas_a_ocultar(client, ahora: datetime) -> list[dict]`; `enviar_recordatorios(client, ahora: datetime | None = None, base_url: str = URL_SITIO) -> dict` → `{"enviados": int, "ocultadas": int}`; `main() -> None` ejecutable con `python -m web.trabajo_recordatorios`. Fecha de referencia de una tarjeta: el mayor entre `creado_en`, `confirmada_en` y `ultimo_recordatorio_en`. Enviar un recordatorio suma 1 a `recordatorios_enviados` y fija `ultimo_recordatorio_en`; si el mail falla no se actualiza nada (se reintenta en la próxima corrida). Ocultar pone `estado="oculta"`, `ocultada_por="sistema"` y manda el mail de aviso con el enlace de reactivar.
- Produces (rutas): `GET /trabajo/seguir/{token}` y `GET /trabajo/borrar/{token}` muestran una página de confirmación con un botón (no modifican nada); `POST` a las mismas rutas actúa: seguir → `estado="publicada"`, `confirmada_en=ahora`, `recordatorios_enviados=0`; borrar → `laburantes.borrar`. Token inválido → 400 con página de error amable.

- [ ] **Step 1: Test** — `test_token_vencido_o_alterado_levanta_error`, `test_token_de_otra_accion_no_sirve` (un token `seguir` no vale en `borrar`), `test_no_recuerda_antes_de_28_dias`, `test_recuerda_a_los_28_dias_y_cuenta_el_aviso`, `test_segundo_aviso_a_los_56_dias`, `test_oculta_14_dias_despues_del_segundo_aviso_sin_respuesta`, `test_si_el_mail_falla_no_avanza_el_contador`, `test_confirmar_seguir_reinicia_el_ciclo`, `test_get_de_enlace_del_mail_no_modifica_la_tarjeta` (GET y luego comprobar fila intacta), `test_post_borrar_con_token_valido_borra_tarjeta_y_cv`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `"Bolsa de trabajo: recordatorios y confirmación por mail"`.

### Task 8: Página `/trabajo` y tarjetero giratorio

**Files:**
- Create: `web/static/trabajo.html`, `web/static/trabajo.css`, `web/static/tarjetero.js`
- Test: `tests/test_app_trabajo_pagina.py`

**Interfaces:**
- Produces: `trabajo.html` con `lang="es" data-modo="classic"`, los mismos `<link>` base que `plan-canje.html` (`/theme.css`, `/classic.css`, `/classic-editorial.css`, `/site-pages.css`), `<title>Sección del laburante · The Tech Room Arg</title>`, meta description, y estos hooks: `#trabajo-buscador` (input), `#trabajo-migas`, `#trabajo-subcategorias`, `#trabajo-tarjetero`, `#trabajo-contador`, `#trabajo-publicar` (botón), `#trabajo-vacio`, `<noscript>` con mensaje. `tarjetero.js` expone `window.Tarjetero.crear(contenedor: HTMLElement, opciones: {renderTarjeta: (t) => HTMLElement, alLlegarAlFinal: () => void}) -> {setTarjetas(lista), agregarTarjetas(lista), irA(indice), indice()}`. Física portada de `tarjetero-giratorio-v2.html`: paso de 11° por tarjeta, hasta 4 tarjetas asoman atrás (`ty = d*30`), la que pasa cae (`ty = d*d*70`, se oculta con `d >= 1`), arrastre de 34 px por tarjeta, inercia con fricción 0,955, resorte (0,16 / 0,78) al asentarse, vibración `navigator.vibrate(6)` en cada tarjeta, **sin sonido**. Teclado: flechas arriba/abajo; `role="listbox"`/`aria-live` anunciando "Tarjeta N de M"; con `prefers-reduced-motion` o sin pointer events, lista vertical simple sin giro. Estilo: fondo hueso `#e4ded1`, tarjeta `#fffdf6`, acento rojo `#c0392b`, titulares en la fuente Barlow Condensed que ya usa el sitio (`/fonts/barlow-condensed-latin-700-normal.woff2`; reutilizar el `@font-face`/variable que usa `.ttra-canje-card-titulo`).

- [ ] **Step 1: Test** `test_trabajo_sirve_la_pagina` (`GET /trabajo` y `/trabajo/` → 200, contiene `id="trabajo-tarjetero"` y `Sección del laburante`) y `test_trabajo_html_incluye_los_hooks`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar** los tres archivos.
- [ ] **Step 4: Run** → PASS. **Step 5: Verificar en pantalla** con la skill `run-ttra-web` a 390×844: arrastrar con el mouse, soltar con envión, comprobar que asienta y que no hay scroll horizontal; y con `prefers-reduced-motion` emulado, que muestra la lista simple.
- [ ] **Step 6: Commit** `"Bolsa de trabajo: página y tarjetero giratorio"`.

### Task 9: Búsqueda, categorías, contacto, CV y reporte en la página

**Files:**
- Create: `web/static/trabajo.js`
- Modify: `web/static/trabajo.html`, `web/static/trabajo.css`
- Test: `tests/test_app_trabajo_pagina.py` (agregar)

**Interfaces:**
- Consumes: `window.Tarjetero` (Task 8) y las rutas de la Task 4.
- Produces: `trabajo.js` (sin dependencias, sin variables globales salvo `window.Trabajo = {recargar()}`): carga `/api/trabajo/categorias`; migas "Todos › Grupo › Rubro" tocables; filtros rápidos (botones) por jornada, modalidad y "Con movilidad propia"; botones de subcategoría del nivel actual más "Otros"; buscador con debounce de 300 ms; pide páginas con `?pagina=N` y las agrega al llegar al final; cada tarjeta (renderizada con `textContent`) muestra rubro/especialidad, nombre, descripción, zona, y etiquetas chicas con jornada, modalidad, inicio, movilidad y (si las completó) hijos y situación familiar, botón "WhatsApp" (hace `POST …/contacto` y recién ahí abre `wa.me` con `window.open`), enlace "CV" (abre `/api/trabajo/tarjetas/{id}/cv` en pestaña nueva), LinkedIn y GitHub si existen (`rel="noopener noreferrer"`), y "Reportar" (diálogo con campo de motivo, sin `alert`/`confirm` nativos; panel flotante con blur y botones Aceptar/Cancelar, por la regla de la marca). Textos de estado: vacío, error de red, 429 ("Probá de nuevo en unos minutos").

- [ ] **Step 1: Test** `test_trabajo_js_no_usa_innerhtml_con_datos` (el texto de `trabajo.js` no contiene `innerHTML =` aplicado a campos de tarjeta; usar `textContent`), `test_trabajo_js_no_usa_alert_ni_confirm`, `test_trabajo_js_no_incluye_audio`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verificar en pantalla** con datos de prueba cargados vía el cliente de Supabase local o una tarjeta creada con el flujo de la Task 10: filtrar por rubro, buscar con tildes, tocar WhatsApp (debe abrir el enlace, no mostrarlo antes), reportar.
- [ ] **Step 6: Commit** `"Bolsa de trabajo: filtros, búsqueda y contacto en la página"`.

### Task 10: Publicar, editar y "¡Conseguí trabajo!"

**Files:**
- Create: `web/static/trabajo-publicar.js`
- Modify: `web/static/trabajo.html`, `web/static/trabajo.css`
- Test: `tests/test_app_trabajo_pagina.py` (agregar)

**Interfaces:**
- Consumes: `GET/POST/PUT /api/trabajo/mi-tarjeta`, `/visibilidad`, `/conseguido`; `GET /api/me` para saber si hay sesión (mismo uso que otras pantallas).
- Produces: `trabajo-publicar.js` — el botón `#trabajo-publicar` sin sesión lleva a `/login.html` con retorno a `/trabajo`; con sesión abre un panel flotante (con blur, ✕ para cerrar, no se cierra tocando afuera) con pasos cortos: (1) grupo → rubro → especialidad o "Otros" con texto, (2) nombre, teléfono (precargados de `prefill`, editables), zona, descripción con contador, (3) las preguntas de la planilla, una sección por paso ("Disponibilidad", "Zona y movilidad", "Sobre vos", "Si querés contar más"), dibujadas a partir de `GET /api/trabajo/formulario` con botones tocables (las de tipo `varias` son botones que se prenden y apagan, las de texto llevan contador) y las sensibles con su aviso "se muestra en tu tarjeta", (4) LinkedIn (obligatorio o no según el grupo) y GitHub solo si el grupo es Tecnología y software, (5) CV PDF (valida tipo y 5 MB en el navegador antes de subir) y el tilde de consentimiento con el texto "Mi teléfono y mi CV quedan públicos. Los puedo borrar cuando quiera." Si ya tiene tarjeta, el botón pasa a "Mi tarjeta" y el panel permite editar, ocultar/mostrar y "¡Conseguí trabajo!" (felicitación en voz de Vlad y borrado). Todos los errores del servidor se muestran junto al campo.

- [ ] **Step 1: Test** `test_trabajo_publicar_js_pide_consentimiento_y_valida_pdf` (afirma sobre el texto del archivo: presencia de `consentimiento`, `application/pdf`, `5_000_000` o `5000000`), `test_trabajo_publicar_js_sin_alert_ni_confirm`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verificar en pantalla** a 390×844 con una cuenta de prueba: publicar con CV PDF de prueba, editar, ocultar, "¡Conseguí trabajo!" y comprobar que desaparece del tarjetero. Probar un camino por "Otros" y uno por Tecnología y software (aparece GitHub).
- [ ] **Step 6: Commit** `"Bolsa de trabajo: publicar y gestionar la propia tarjeta"`.

### Task 11: Módulo "Sección del laburante" en el home

**Files:**
- Create: `web/static/trabajo-home.css`, `web/static/trabajo-home.js`
- Modify: `web/static/index.html` (sección nueva entre `.ttra-about` y `.ttra-grid-hover`, y los `<link>`/`<script>` correspondientes siguiendo cómo se carga `plan-canje.css`)
- Test: `tests/test_app_landing.py` (agregar)

**Interfaces:**
- Produces: `<a id="ttra-laburante" class="ttra-laburante ttra-editorial ttra-home-only" href="/trabajo" aria-label="Sección del laburante: gente que quiere laburar, gente que busca laburantes. Entrar">`. Medidas y texto de la maqueta aprobada: alto 205 px, ancho completo, fondo hueso `#e8e3d7`, cinta de rayas rojas de 5 px arriba, título "Sección del laburante" (Barlow Condensed 700, mayúsculas, ~36 px, 2 líneas, `top: 34px`), frase en dos líneas "Gente que quiere laburar," / "gente que busca laburantes...", "Entrar" con una **pala** SVG (línea de 1,7 px, rotada 28°) en lugar del círculo con flecha, y una pila de tres tarjetas ladeadas a la derecha con rubro y nombre de ejemplo ("Oficios · Marcos, 31", "Ventas · Sofía, 27", "Gastronomía · Lucía, 24"; son ilustración, deben llevar `aria-hidden="true"`). Sin etiquetas "Nuevo" ni "Comunidad". Animación (valores de `seccion-laburante-home.html`): palabras de la línea 1 entran desde la izquierda y las de la 2 desde la derecha, con 80 ms de escalonado; resaltado **amarillo** `#ffb81c` (nunca subrayado: parecería el corrector ortográfico) que barre "laburar," y "laburantes"; los tres puntos aparecen de a uno y laten; la pala hace un gesto corto de cavar cada 3,2 s; las tarjetas flotan 5 px desfasadas. `trabajo-home.js` agrega la clase `play` cuando el módulo entra en pantalla (IntersectionObserver, umbral 0,5) y la repite como mucho cada 12 s mientras siga visible. `prefers-reduced-motion`: todo quieto y completo.

- [ ] **Step 1: Test** `test_home_tiene_el_modulo_del_laburante` (en `index.html`: `href="/trabajo"`, `Sección del laburante`, `Gente que quiere laburar`, `gente que busca laburantes`; **no** contiene `NUEVO`/`Comunidad` dentro de la sección; el módulo queda antes de `ttra-grid-hover`), `test_modulo_del_laburante_no_usa_subrayado_para_el_resaltado` (el CSS no define `text-decoration: underline` ni `border-bottom` en `.k`/`.ttra-laburante`).
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_app_landing.py -q` → FAIL. **Step 3: Implementar.** **Step 4: Run** → PASS.
- [ ] **Step 5: Verificar en pantalla** con `run-ttra-web` a 390×844: el módulo mide ~205 px, el título no se pisa con la pila de tarjetas, la animación corre al llegar con el scroll y el toque lleva a `/trabajo`; capturar antes/después del scroll.
- [ ] **Step 6: Commit** `"Home: módulo Sección del laburante"`.

### Task 12: Cierre, documentación y suite completa

**Files:**
- Modify: `CLAUDE.md` (tabla "Dónde está cada cosa": filas para `laburantes.py`, `rutas_trabajo.py`, `trabajo_categorias.*`, `trabajo_recordatorios.py`, `static/trabajo*`)
- Create: `docs/trabajo-despliegue.md`

**Interfaces:**
- Produces: `docs/trabajo-despliegue.md` con los pasos manuales que el código no puede hacer solo: aplicar `supabase/migrations/20261201_laburantes.sql` en Supabase **antes** de desplegar (staging comparte base con producción: la migración se aplica una sola vez); variable opcional `TRABAJO_AVISO_EMAIL`; programar la corrida diaria de `python -m web.trabajo_recordatorios` con la skill `schedule` (mismo patrón que el seguimiento post-venta); cómo ocultar una tarjeta desde `/admin/trabajo`.

- [ ] **Step 1: Correr** `.venv/bin/python -m pytest tests/ -q` → todo en verde (los 399 de antes más los nuevos).
- [ ] **Step 2: Recorrido completo** con `run-ttra-web`: home → módulo → `/trabajo` → publicar → verla en el tarjetero → contacto → reportar → ver el reporte en `/admin/trabajo` → "¡Conseguí trabajo!". Anotar lo que no se pudo verificar sin base real.
- [ ] **Step 3: Escribir** el doc y actualizar `CLAUDE.md`.
- [ ] **Step 4: Commit** `"Bolsa de trabajo: documentación de despliegue"`. **No hacer push**; avisar a Vladimir que la rama está lista para que decida el merge a `staging`.
