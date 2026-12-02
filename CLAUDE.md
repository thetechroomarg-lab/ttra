# TTRA Project — mapa para Claude

Negocio: THE TECH ROOM ARG. Vladimir trabaja solo. Dos mitades:
1. **Pipeline de precios** (raíz del repo): toma listas de proveedores y arma los listados.
2. **Web** (`web/`): FastAPI con catálogo, cuentas de cliente, pedidos y paneles de admin/cadete.

Ramas: `main` = producción, `staging` = staging (Railway despliega cada una en su ambiente; staging comparte base y mails con producción). Todo cambio va en una rama nueva desde `staging`, se mergea a `staging` y después a `main`, y la rama se borra. **Nunca hacer push sin que Vladimir lo pida para ese cambio puntual.**

## Reglas de trabajo

- Antes de leer un archivo grande, buscá con `grep -n`. Ver "Dónde está cada cosa".
- Todo cambio en `web/` se verifica con `.venv/bin/python -m pytest tests/ -q` (1493 tests, ~1 min).
- Para levantar la app o sacar screenshots, usar la skill `run-ttra-web`.
- Para precios y presupuestos, usar la skill `Precios`. Para cargar clientes/pedidos, `pedido`.

## Dónde está cada cosa

### Web — backend (`web/`)

| Archivo | Qué tiene |
|---|---|
| `app.py` | La app FastAPI y **todas las rutas JSON/API**: auth, perfil, domicilios, pedidos, entregas, tareas, descuentos, códigos promo, catálogo, cotización, noticias, acciones de admin (mailing, recibos, borrado). Middlewares y el `StaticFiles` mount al final. |
| `paginas_admin.py` | Las **páginas HTML** del panel de admin: `/admin/clientes`, `/admin/clientes/lista`, `/admin/clientes/{id}/historial`. Son f-strings gigantes. |
| `paginas_cadete.py` | La página HTML del panel de entregas del cadete: `/admin/cadete`. |
| `ui_helpers.py` | Lo compartido por los paneles: guards de sesión, formateo (`_formatear_entero_ar`, `_formatear_fecha_ar`), `_json_para_script`, íconos SVG, constantes de estilo/PWA, `CADETE_SLUG`. |
| `ui/*.css.html` | El CSS de los paneles, en archivos aparte para que no infle el código. Se inyecta inline, igual que antes. **No** se sirve público (no está en `static/`). |
| `productos.py` | Carga del catálogo, resolución de proveedor, hash del manifest. |
| `catalogo.py` `buscador.py` `chat.py` | Secciones del catálogo, búsqueda sin IA, respuesta del chat. |
| `cuentas.py` `domicilios.py` | Alta/login de clientes, contraseñas, domicilios. |
| `pedidos.py` `entregas.py` `recibos.py` | Modelo de pedido, agenda de entregas (hora Argentina), PDF de recibo. |
| `laburantes.py` | Sección del laburante: tarjetas (crear/editar/listar/borrar), CV en bucket privado, estados y reportes. |
| `rutas_trabajo.py` | Rutas de `/trabajo`: API pública, `/api/trabajo/mi-tarjeta`, `/admin/trabajo`. |
| `avisos.py` | Avisos de empleo (se crean desde "Busco Empleado" y se listan en "Busco Laburo"): validación, crear/editar/renovar/ocultar/borrar, lista pública sin contacto, reportes. Vencen a los 30 días, máx. 3 activos por cuenta. |
| `rutas_avisos.py` | Rutas de los avisos: `/api/trabajo/avisos` (pública), `/api/trabajo/mis-avisos` (de la cuenta) y `/admin/trabajo/avisos/*`. |
| `trabajo_categorias.py` `trabajo_categorias.json` | Árbol grupo › rubro › especialidad y su validación. |
| `trabajo_formulario.py` | Preguntas de la planilla del formulario y su validación. |
| `paginas_trabajo_admin.py` | Página HTML `/admin/trabajo` (moderación). |
| `mayoristas.py` | Precios mayoristas. |
| `interacciones.py` | Tracking de qué mira cada cliente (alimenta el ranking del historial). |
| `reglas.py` `slugs.py` `email_util.py` `supabase_client.py` | WhatsApp y reglas de negocio, slugs de `/p/<slug>`, envío de mails, cliente Supabase. |
| `generar_datos.py` | Genera `productos.json` desde `entrada.json` + cotización. |

Datos que lee la app: `web/productos.json`, `web/costos.json`, `web/proveedores.json`, `web/catalogo-manifest.json`.

### Web — frontend (`web/static/`)

| Archivo | Qué tiene |
|---|---|
| `index.html` + `landing.js` + `landing.css` | La landing. `landing.js` son ~5400 líneas en scope global: modo visual Fallout/Classic, carrito, geolocalización, menú de perfil, carrousel, noticias. **Buscá con grep, no lo leas entero.** |
| `boot.js` | Corre antes que `landing.js`: evita el flash de pantalla al cargar. |
| `classic.css` `theme.css` | Modo Classic y tokens de tema. |
| `trabajo.html` `trabajo.css` `trabajo.js` | La página `/trabajo`: buscador, filtros y tarjetas. |
| `tarjetero.js` | El tarjetero (pila de tarjetas con arrastre). |
| `trabajo-publicar.js` | Panel de 5 pasos para cargar/editar la tarjeta propia. |
| `trabajo-sesion.js` | Cuenta obligatoria en `/trabajo`: modal de login, acción pendiente (30 min en `sessionStorage`) y retorno al panel correcto. |
| `trabajo-avisos.js` | Panel para crear/editar un aviso (se abre desde Busco Empleado; la lista de avisos sale en Busco Laburo, armada por `trabajo.js`). |
| `login-dialog.css` | Estilos del modal de login que usa `/trabajo` (única fuente; `site-header.css` y `plan-canje-pagina.css` tienen copias). |
| `perfil.js` + `index.html` | Apartado "Mis publicaciones" del perfil: tarjeta y avisos propios, con renovar, pausar y borrar. |
| `trabajo-fondo.js` `trabajo-fondo.css` `trabajo-fondos/` | Fondo de fotos desenfocadas, solo desktop. Créditos en `CREDITOS.txt`. |
| `trabajo-home.js` `trabajo-home.css` | Módulo del laburante en el home (`#ttra-laburante` en `index.html`). |
| `login.*` `perfil.*` `catalogo.*` | Pantallas propias, cada una con su js/css/html. |
| `sw.js` | Service worker de las PWA de admin y cadete. |

### Pipeline de precios (raíz)

`generar_lista.py` orquesta; `normalize.py` parsea listas de proveedores; `consolidate.py` unifica; `bands.py` aplica el margen por bandas; `xlsx_writer.py` escribe el Excel; `imagelink.py` resuelve imágenes. Entradas: `entrada_*.json` (una por proveedor: az, ba, em, fr, mike, oh, va, master). `mike` corresponde al chat “Lista mayorista” y es independiente de `master`.

## Tests

`tests/` — 1493 tests, corren en ~1 min sin red (Supabase va mockeado en `tests/fakes_supabase.py`).
Los `test_app_*.py` parchean `web.app.get_client`, así que **cualquier módulo nuevo que use Supabase
debe resolverlo a través de `web.app`**, no importando `get_client` directo (ver `paginas_admin.py`).
Los `test_app_landing.py` afirman sobre el **texto** de `landing.js`, no lo ejecutan.

## Cosas que muerden

- `app.mount("/", StaticFiles(...))` va **último** en `app.py`: cualquier ruta nueva tiene que quedar antes.
- Las fechas se guardan en UTC y se muestran en hora Argentina (UTC-3 fijo, sin horario de verano).
- Usar `_json_para_script()` y no `json.dumps()` para meter datos de cliente dentro de un `<script>`.
- `ADMIN_CLIENTES_PASSWORD` no tiene default: sin ella el server no arranca, a propósito. El cadete entra con cuenta propia (email + contraseña, tabla `cadetes`, la aprueba el admin en `/admin/cadetes`); la vieja `CADETE_PASSWORD` ya no existe.
- Las cards con imagen salen de `web/static/catalog-images/index.json` (por nombre y color). Antes de publicar un catálogo nuevo correr `python scripts/check_catalog_images.py <productos nuevo> <productos anterior>`: lista los productos que pierden la card con imagen.
- La cotización es una sola para todo el sistema: sale de `/data/cotizacion-admin.json` (o del manifest) vía `_cargar_cotizacion_catalogo()` en `web/app.py`; catálogo, envíos, mails y recibos la usan. Al cambiar el dólar hay que actualizar `web/productos.json` y sus archivos hermanos, los outputs en pesos, y dejar `COTIZACION_DOLAR` (solo fallback) igual a la cotización vigente.
- La app local lee `web/.env`, que apunta a la base de **producción**. Para probar la sección del laburante usá `.venv/bin/python scripts/dev_trabajo_fake.py` (base falsa en memoria, sin mails). Las fotos de fondo se regeneran con `scripts/generar_fondos_trabajo.py`.
- Los datos de `/trabajo` son públicos por diseño: nunca loguear teléfono ni CV ni sumarlos a respuestas públicas (el teléfono sale solo por el POST de contacto, el CV por enlace firmado).
- Despliegue y moderación: `docs/trabajo-despliegue.md`.
