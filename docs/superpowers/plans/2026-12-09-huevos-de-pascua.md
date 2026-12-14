# Huevos de pascua (secretos) — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Llenar la web de ≥40 huevos de pascua escondidos (algunos dentro de otros), solo para clientes **minoristas** logueados (la web mayorista no tiene ningún huevo); cada hallazgo se guarda en la base y, al encontrar todos, el cliente recibe US$20 de descuento en una compra.

**Calidad:** cada huevo nuevo es una escena con personaje o mini-mundo dibujado a mano (SVG/CSS), con su gracia propia, al nivel del pescador: escondida, que premia la curiosidad, animada y con una frase. Nada de avisos sueltos ni lluvias de emojis solas.

**Architecture:** El catálogo de huevos vive en el servidor (`web/huevos.py`: ids, pistas, padres) y es la única fuente de verdad. El front carga un núcleo chico (`huevos.js`) que, solo con sesión y fuera de las zonas de compra, importa módulos por zona; cada huevo es una función aislada que, al dispararse, reproduce su efecto y avisa `POST /api/huevos/{id}`. El premio es una bolsa más (`secretos`) del cupón único que ya arma `referidos.py`, así reutiliza el consumo, los restos y el mail del recibo.

**Tech Stack:** FastAPI + Supabase (tests con `tests/fakes_supabase.py`), JS vanilla en `web/static/` (módulos ES, sin librerías nuevas), CSS propio, `node --test` para la lógica pura (como `tests/test_catalogo_precios.js`).

**Spec:** el pedido de Vladimir en el chat del 09/12/2026 + el Anexo A de este documento (catálogo de huevos). No hay otro documento de diseño.

## Global Constraints

- **Solo minoristas logueados:** sin sesión **o con un cliente mayorista** no se carga ningún módulo de huevos —tampoco los que ya existen (titán del header, gatitos, pescador, sticker despegable, punto rojo)— ni responde nada. El criterio es `window.TTRASesion` (commit `eeaff04`), que pasa a resolver `false` para mayoristas (Task 6). El servidor lee el tipo de cliente de la base en cada request: sin sesión 401, mayorista 403. Un mayorista ve la web exactamente igual que un visitante sin sesión (logo plano, sin puerta, sin gatitos), también en `/secreto` (404 común) y en el 404 (sin chiste).
- **Estándar del pescador:** todo huevo nuevo es una *escena*: un personaje o mini-mundo propio dibujado en SVG/CSS, escondido donde solo lo ve quien tiene curiosidad (zoom, mantener, combinar, esperar), con una animación de espera y una de reacción, una frase en el tono de la web (voseo, humor de Córdoba) y una salida (se esconde, se va, se cierra). No alcanza con un aviso, un emoji o un confeti: eso es solo el adorno de la escena. Cada zona se muestra a Vladimir en capturas o GIF y se ajusta antes de pasar a la siguiente.
- **Escondites inesperados (nada obvio):** un huevo nunca se dispara desde algo que parezca tocable —ni botón, ni título entero, ni objeto que "pida" un toque—. Los disparadores son detalles mínimos y fuera de lugar, como la tilde de "Buscás": una letra o signo de puntuación suelto, el punto de una "i", una ventana puntual de una foto, un separador, un símbolo de una cifra. Ese detalle no cambia de cursor, no tiene hover ni brillo ni pista visual, y la página se ve y anda idéntica para quien no lo toca. Para el celular el área de toque se agranda a ≥44 px con un relleno invisible (sin afectar el layout ni tapar controles reales). Las pistas del Libro de secretos son acertijos, nunca la ubicación. Un cliente que navega normal no los encuentra por accidente; uno curioso, sí.
- **El agujero negro no se toca:** `ttra-blackhole.js`, `blackhole*.js`, `blackhole.html` (salvo la línea que carga `huevos.js`), sus shaders y estilos no cambian en nada. Sus dos huevos se enganchan desde afuera.
- **Móvil y desktop, sin excepción:** cada huevo se puede encontrar y se ve bien tanto con mouse y teclado (desktop, ≥1024 px) como solo con el dedo (celular, 390×844) —incluido el premio: nadie puede quedar sin poder completar la colección por el aparato que usa—. En celular: sin scroll horizontal, la escena entra entera en la pantalla (`dvh`, `env(safe-area-inset-*)`), el botón ✕/Volver mide ≥44 px, no tapa el dock ni el carrito, no roba el scroll ni el zoom, y usa `pointer events` (no solo `click`/`hover`). Ningún disparador depende de `hover`, clic derecho ni teclado físico sin su equivalente táctil (ver "Equivalentes táctiles" en el Anexo A). Se verifica con tests automáticos en Chromium de escritorio, Chromium móvil y WebKit móvil (iPhone), y con una pasada final en el simulador de iOS.
- **Sin cifras que parezcan precios:** ninguna escena muestra montos, porcentajes ni números con aspecto de precio, ni siquiera de broma (regla del negocio: no inventar descuentos ni ofertas).
- **Nunca rompen un proceso:** no se agrega ningún huevo en login, carrito, checkout, pedido confirmado, pago, `/admin/*`, `/cadete`, `condiciones-mayorista`, `listado-whatsapp`. Ningún huevo llama `preventDefault()`/`stopPropagation()` sobre botones, links ni formularios, ni cambia lo que el cliente escribe, copia o busca. Los detectores de teclado ignoran inputs/textarea/contenteditable y todo evento mientras haya un `dialog[open]`.
- **Aislamiento de errores:** cada huevo corre dentro de `try/catch`; si falla, se loguea con `console.warn` y se apaga solo ese huevo. Un huevo que falla jamás deja la página sin funcionar.
- **Interruptor:** variable de entorno `HUEVOS_ACTIVOS` (por defecto activo; `0` apaga todo: la API responde `activo: false` y el front no inicia nada).
- **Movimiento reducido:** con `prefers-reduced-motion: reduce` cada efecto se reemplaza por un aviso estático; el hallazgo se registra igual.
- **Texto de los huevos:** solo humor y nostalgia. Nunca ofrecen, prometen ni mencionan descuentos, precios, envíos, garantías ni stock (regla del negocio: no inventar ofertas). Voseo rioplatense, sin groserías, sin fútbol ni política.
- **Premio:** US$20, una sola vez por cliente minorista. Un cliente que pasa a mayorista deja de ver y de registrar huevos; sus hallazgos guardados no se borran.
- **Huevos con calendario:** ninguno exige una fecha específica del año; todos se pueden encontrar cualquier día (si no, el premio quedaría bloqueado). El tema de Navidad no cuenta como huevo.
- **Ramas:** una rama nueva desde `origin/staging` (`feat/huevos-de-pascua`); nada de push sin que Vladimir lo pida. Staging comparte base con producción: la migración es solo aditiva.
- **Tests:** `.venv/bin/python -m pytest tests/ -q` debe seguir verde (hoy 1585) y `node --test tests/*.js` también.

## Review Focus

1. **Última pieza disputada:** dos `POST` simultáneos del último huevo no deben otorgar el premio dos veces (update condicional sobre `huevos_premio_ganado_en`, como `fidelidad.registrar_entrega_completada`).
2. **Ids falsos y saltos de nivel:** un id desconocido responde 404 y un hijo sin su padre encontrado responde 409; ninguno crea fila. Un cliente que dispara todos los `POST` con curl está limitado por ritmo (ver Task 4) y es visible en admin (Task 11).
3. **Cliente sin sesión:** `GET`/`POST` responden 401; en el navegador sin `ttra-logueado` no se pide ningún `huevos/*.js`.
4. **Cliente mayorista:** `GET /api/huevos` responde `activo: false`, `POST` responde 403 sin crear fila, no se pide ningún `huevos/*.js` ni se cargan los huevos existentes, y el header no se abre al arrastrarlo. También si el cliente pasa a mayorista con la sesión abierta (el tipo se lee de la base en cada request) y si `/api/me` no trae `tipo_cliente`.
5. **Compra en curso:** con un cupón reservado en un pedido, otorgar el premio no pisa ese pedido (`refrescar_cupon` ya lo respeta); y consumir un cupón con la bolsa `secretos` deja el resto sin gastar para la próxima compra.
6. **Base caída al hallar un huevo:** el efecto se ve igual, el cliente no ve error y el registro se reintenta una vez; no hay toasts de error.
7. **Celular sin teclado físico:** los huevos de palabras, consola y clic derecho tienen su camino táctil (panel "Palabra mágica", mantener apretado); una escena nunca queda cortada, fuera de pantalla ni sin ✕ alcanzable, también con la barra del navegador móvil que sube y baja.
8. **Escribir en el carrito/buscador:** tipear "gato" o "fernet" dentro de un input o con el carrito abierto no dispara nada ni altera la búsqueda.

---

## File Structure

| Archivo | Responsabilidad |
|---|---|
| `web/huevos.py` (crear) | Catálogo `HUEVOS`, reglas de padre/hijo, `encontrados`, `registrar`, `otorgar_premio`. Sin FastAPI. |
| `web/rutas_huevos.py` (crear) | Rutas `GET /api/huevos`, `POST /api/huevos/{id}`, `GET /secreto`, página 404 para logueados. Patrón de `rutas_avisos.py`. |
| `web/static/sesion.js` (modificar) | `TTRASesion` resuelve `true` solo para minoristas con sesión; `ttra-logueado` igual. |
| `web/referidos.py` (modificar) | Bolsa `secretos` en `_desglose`, `aplicar_consumo`, `reiniciar_beneficios`. |
| `web/app.py` (modificar) | `include_router(huevos_router)` antes del `StaticFiles` mount; línea de admin con el conteo. |
| `web/paginas_admin.py` (modificar) | "Secretos: n/total" en el historial del cliente. |
| `supabase/migrations/20261210_huevos.sql` (crear) | Tabla `huevos_encontrados` y columnas de `clientes`. |
| `web/static/huevos.js` (crear) | Núcleo: sesión, `activo`, registro de huevos, `POST`, aviso de hallazgo, carga por zona. |
| `web/static/huevos.css` (crear) | Capa de efectos, aviso, animaciones. |
| `web/static/huevos/deteccion.js` (crear) | Lógica pura: palabras tipeadas, secuencias, toques repetidos, tiempo quieto. |
| `web/static/huevos/efectos.js` (crear) | Capa `#ttra-huevos-capa`, `lluvia`, `confeti`, `mostrarSticker`, `aviso`. |
| `web/static/huevos/zona-*.js` (crear) | Un módulo por zona: `global`, `teclado`, `home`, `catalogo`, `perfil`, `canje`, `trabajo`, `consola`, `nokia`. |
| `web/static/perfil.js`, `index.html` (modificar) | "Libro de secretos" y línea `secretos` en el desglose del cupón. |
| `tests/test_huevos.py`, `tests/test_app_huevos.py`, `tests/test_huevos_front.py`, `tests/huevos_deteccion.test.js` (crear) | Pruebas de cada capa. |

---

## Task 1: Catálogo de huevos en el servidor

**Files:**
- Create: `web/huevos.py`
- Test: `tests/test_huevos.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Huevo: id: str; zona: str; titulo: str; pista: str; padre: str | None = None`; `HUEVOS: tuple[Huevo, ...]` (los del Anexo A); `PREMIO_USD = 20`; `por_id(huevo_id: str) -> Huevo | None`; `total() -> int`.

- [ ] **Step 1: Write the failing test** — `test_catalogo_tiene_al_menos_40_huevos`, `test_ids_unicos_en_kebab_case` (regex `^[a-z0-9]+(-[a-z0-9]+)*$`), `test_todo_padre_existe_y_no_hay_ciclos`, `test_cada_huevo_tiene_titulo_y_pista_sin_ofertas` (rechaza las palabras `descuento`, `precio`, `gratis`, `oferta`, `garantía`, `envío`, `stock`), `test_hay_huevos_de_tres_niveles` (algún huevo cuyo abuelo existe), `test_por_id_desconocido_devuelve_none`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_huevos.py -v` → FAIL (módulo inexistente).
- [ ] **Step 3: Implement** `web/huevos.py` con los 50 huevos del Anexo A (id, zona, titulo, pista, padre). `zona` ∈ `{"existente","teclado","global","home","catalogo","perfil","canje","trabajo","consola","nokia","secreto"}`.
- [ ] **Step 4: Run** el mismo comando → PASS.
- [ ] **Step 5: Commit** `feat(huevos): catálogo de secretos y reglas de padre/hijo`.

## Task 2: Persistencia de hallazgos

**Files:**
- Create: `supabase/migrations/20261210_huevos.sql`
- Modify: `web/huevos.py`
- Test: `tests/test_huevos.py`

**Interfaces:**
- Consumes: `Huevo`, `por_id` (Task 1); `FakeSupabaseClient`.
- Produces: `class HuevoInvalido(Exception)`; `class HuevoBloqueado(Exception)`; `class ClienteNoElegible(Exception)` (mayorista o cliente inexistente); `encontrados(client, cliente_id: str) -> list[str]`; `registrar(client, cliente_id: str, huevo_id: str) -> dict` con claves `estado` (`"nuevo"|"repetido"`), `encontrados: int`, `total: int`, `completo: bool`.

- [ ] **Step 1: Write the failing tests** — `test_registrar_guarda_una_fila_por_huevo`; `test_registrar_dos_veces_es_idempotente` (segunda devuelve `repetido`, una sola fila); `test_id_desconocido_levanta_HuevoInvalido`; `test_hijo_sin_padre_levanta_HuevoBloqueado_y_no_inserta`; `test_hijo_con_padre_encontrado_se_registra`; `test_encontrados_solo_devuelve_los_del_cliente`; `test_completo_es_true_solo_con_todos`; `test_registrar_de_un_mayorista_levanta_ClienteNoElegible_y_no_inserta`; `test_registrar_de_cliente_inexistente_levanta_ClienteNoElegible`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Migración**: `create table huevos_encontrados (cliente_id uuid not null references clientes(id) on delete cascade, huevo_id text not null, encontrado_en timestamptz not null default now(), primary key (cliente_id, huevo_id));` más `alter table clientes add column huevos_premio_ganado_en timestamptz, add column huevos_premio_usd numeric(12,2) not null default 0;`. Implementar las funciones; `registrar` hace lectura-previa + insert y trata el error de clave duplicada como `repetido` (el fake no impone la clave primaria).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): tabla y registro idempotente de hallazgos`. Aviso a Vladimir: la migración se corre en Supabase antes del deploy (staging comparte base con producción).

## Task 3: Premio de US$20 como bolsa del cupón único

**Files:**
- Modify: `web/referidos.py` (`_desglose`, `aplicar_consumo`, `reiniciar_beneficios`), `web/huevos.py`
- Test: `tests/test_huevos.py`, `tests/test_referidos.py` (los existentes, ver Step 1)

**Interfaces:**
- Consumes: `registrar` (Task 2), `referidos.refrescar_cupon(client, cliente_id)`.
- Produces: `otorgar_premio(client, cliente_id: str) -> bool` (True solo la primera vez; `registrar` ya garantiza que el cliente es minorista); `_desglose(cliente)` agrega la clave `"secretos"` (= `huevos_premio_usd`) y la suma a `total`; `registrar` llama a `otorgar_premio` cuando `completo` y devuelve además `premio: "otorgado"|None`.

- [ ] **Step 1: Correr los tests existentes de referidos/fidelidad/saldo** (`pytest tests -k "referid or fidelidad or saldo or descuento or cupon" -q`) y anotar que pasan antes de tocar nada.
- [ ] **Step 2: Write the failing tests** — `test_completar_el_catalogo_otorga_20_una_sola_vez` (segunda llamada devuelve False); `test_el_premio_aparece_en_el_cupon_unico` (`refrescar_cupon` devuelve código y `tope_total_usd == 20`); `test_consumo_parcial_deja_el_resto_en_secretos` (compra que usa US$12 → `huevos_premio_usd == 8`); `test_consumo_total_deja_secretos_en_cero_y_no_regala_otra_vez`; `test_cliente_con_cupon_reservado_no_cambia_su_pedido`; `test_dos_registros_simultaneos_del_ultimo_huevo_otorgan_una_vez` (update condicional con `.is_("huevos_premio_ganado_en","null")`); `test_cambiar_a_mayorista_reinicia_secretos_pero_no_vuelve_a_regalar`.
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 4: Implement**: en `aplicar_consumo` la bolsa `secretos` se gasta después de `fidelidad` y antes de `directos`, y lo no usado vuelve a la bolsa; en `reiniciar_beneficios` se pone `huevos_premio_usd = 0` (no se toca `huevos_premio_ganado_en`). `otorgar_premio` hace el update condicional y, si ganó la carrera, pone `huevos_premio_usd = 20` y llama `refrescar_cupon`.
- [ ] **Step 5: Run** la suite completa de dinero (`-k "referid or fidelidad or saldo or descuento or cupon or huevos"`) → PASS.
- [ ] **Step 6: Commit** `feat(huevos): el premio de US$20 entra como bolsa del cupón único`.

## Task 4: API de huevos

**Files:**
- Create: `web/rutas_huevos.py`
- Modify: `web/app.py` (después de `app.include_router(avisos_router)`, antes del `StaticFiles` mount)
- Test: `tests/test_app_huevos.py`

**Interfaces:**
- Consumes: `huevos.registrar`, `huevos.encontrados`, `huevos.HUEVOS`, `rutas_trabajo._sin_sesion`, `_limitado`, `_error` (leer su firma antes de usarlos).
- Produces: `GET /api/huevos` → `{"activo": bool, "total": int, "premio_usd": 20, "premio": "pendiente"|"otorgado", "huevos": [{"id","zona","titulo"|null,"pista","padre","encontrado": bool}]}` (el `titulo` solo viaja si ya lo encontró); `POST /api/huevos/{huevo_id}` → `{"estado","encontrados","total","completo","premio"}`.

- [ ] **Step 1: Write the failing tests** (patrón de `tests/test_app_descuentos.py`: `TestClient(appmod.app)` y `appmod.get_client` parcheado): `test_get_sin_sesion_401`; `test_post_sin_sesion_401`; `test_get_de_un_mayorista_devuelve_activo_false_sin_catalogo`; `test_post_de_un_mayorista_403_sin_fila`; `test_cliente_que_pasa_a_mayorista_con_la_sesion_abierta_deja_de_registrar`; `test_post_id_desconocido_404_sin_fila`; `test_post_hijo_sin_padre_409`; `test_post_valido_devuelve_nuevo_y_luego_repetido`; `test_get_no_revela_titulo_de_los_no_encontrados`; `test_HUEVOS_ACTIVOS_0_responde_activo_false_y_post_404`; `test_post_demasiado_rapido_429` (más de 1 hallazgo nuevo cada 3 s por cliente); `test_error_de_base_responde_503_sin_stacktrace`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** las rutas con `APIRouter` como `rutas_avisos.py`; el límite de ritmo cuenta solo hallazgos nuevos; los errores de base se loguean con `log.exception` y responden `503 {"error": ...}` sin detalle.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): API de hallazgos con límite de ritmo e interruptor`.

## Task 5: Núcleo del front y efectos comunes

**Files:**
- Create: `web/static/huevos.js`, `web/static/huevos.css`, `web/static/huevos/deteccion.js`, `web/static/huevos/efectos.js`
- Modify: `web/static/index.html`, `catalogo.html`, `comparativa.html`, `plan-canje.html`, `trabajo.html`, `bitu.html`, `fendi.html`, `vaiven.html`, `blackhole.html` (un `<script type="module" src="/huevos.js">` después de `sesion.js`)
- Test: `tests/huevos_deteccion.test.js`, `tests/test_huevos_front.py`

**Interfaces:**
- Produces (JS): `window.TTRAHuevos = { registrar(id, iniciar), encontrar(id), estado() }`; `iniciar(H)` recibe `H = { encontrar, efectos, deteccion, estado }`.
- `deteccion.js`: `crearDetectorPalabras(palabras: string[], alCoincidir: (p: string) => void) -> (tecla: string) => void` (buffer de 16 teclas, ignora mayúsculas/acentos); `crearDetectorSecuencia(teclas: string[], alCoincidir) -> (tecla) => void`; `crearContadorToques(n: number, ventanaMs: number, alCoincidir) -> () => void`; `crearDetectorQuietud(ms: number, alCoincidir, reloj?) -> { tocar(): void }`.
- `efectos.js`: `aviso(texto: string)`, `lluvia(emojis: string[], ms: number)`, `confeti(colores: string[], ms: number)`, `capa(): HTMLElement` (contenedor `pointer-events: none`, `aria-hidden`, `z-index` por debajo de los `dialog`), todos con variante estática si hay movimiento reducido.

- [ ] **Step 1: Write the failing tests** — Node: `"gato"` tras `x,g,a,t,o` coincide; `"gato"` con una tecla ajena en el medio (`g,a,x,t,o`) no; `crearContadorToques(7, 2000, …)` coincide con 7 toques en <2 s y no con 7 en 5 s; `crearDetectorSecuencia` coincide con la secuencia Konami (`ArrowUp ArrowUp ArrowDown ArrowDown ArrowLeft ArrowRight ArrowLeft ArrowRight b a`); `crearDetectorQuietud(60000, …)` con reloj falso. Python (texto de los archivos): `huevos.js` no se carga si falta `ttra-logueado` (espera `window.TTRASesion` y consulta `GET /api/huevos` → `activo`); ningún archivo de `web/static/huevos*` contiene `preventDefault` ni `stopPropagation`; ninguna página de `login.html`, `carrito*`, `/admin` incluye `huevos.js`; `huevos.js` envuelve cada `iniciar` en `try/catch`.
- [ ] **Step 2: Run** `node --test tests/huevos_deteccion.test.js` y `pytest tests/test_huevos_front.py -q` → FAIL.
- [ ] **Step 3: Implement** el núcleo: espera `TTRASesion`; `fetch('/api/huevos')`; si `activo` es falso, corta; importa dinámicamente (`requestIdleCallback`, con `setTimeout` de respaldo) solo los módulos de la zona de la página (`document.body` / `location.pathname`); `encontrar(id)` muestra el aviso "Encontraste un secreto (n/total)" la primera vez, hace `POST` y reintenta una vez a los 3 s si falla; guarda en memoria los ids ya enviados para no repetir `POST`.
- [ ] **Step 4: Run** ambos → PASS.
- [ ] **Step 5: Commit** `feat(huevos): núcleo del front, detectores y efectos comunes`.

## Task 5.1: Kit de escenas (la vara del pescador)

**Files:**
- Create: `web/static/huevos/escena.js`, `web/static/huevos/personajes.js`
- Modify: `web/static/huevos.css`
- Test: `tests/huevos_escena.test.js`, `tests/test_huevos_front.py`

**Interfaces:**
- Consumes: `capa()` de `efectos.js` (Task 5).
- Produces: `crearEscena({ id: string, anclaje: HTMLElement, svg: string, ancho: number, alSalir?: () => void }) -> Escena`; `Escena = { mostrar(): Promise<void>, decir(texto: string, ms?: number): Promise<void>, reaccionar(nombre: string): Promise<void>, salir(): Promise<void>, elemento: HTMLElement }`; `zoomHacia(objetivo: HTMLElement, { escala: number, ms: number }) -> () => void` (devuelve la función que vuelve al estado normal; el patrón es el de `hero-fisherman.js`: zoom a un punto, volver con un botón "Volver"); `globo(texto: string, anclaje: HTMLElement, ms?: number) -> () => void`; en `personajes.js`: `vlad()`, `gatito(color: string)`, `monje()`, `pensamientoProfundo()`, `unicornio()`, `nokia()` → cadenas SVG con clases `idle`/`reaccion` animables.

- [ ] **Step 1: Write the failing tests** — Node: `decir()` encadena globos sin superponerlos; `salir()` quita el elemento y llama `alSalir` una sola vez aunque se invoque dos veces; con movimiento reducido `mostrar()` resuelve de inmediato y deja la escena estática. Python (texto): los SVG de `personajes.js` no incluyen `<script>`, `on*=` ni `href` externos; ninguna escena escribe fuera de su contenedor y la capa de escenas es `pointer-events: none` salvo el botón "Cerrar"/"Volver" de cada escena.
- [ ] **Step 2: Run** `node --test tests/huevos_escena.test.js` y `pytest tests/test_huevos_front.py -q` → FAIL.
- [ ] **Step 3: Implement** el kit leyendo antes `hero-fisherman.js` (zoom, globo y "Volver") sin modificarlo, y `header-cat-art*.js` para reutilizar el estilo de los gatitos. Todo panel con blur lleva botón Aceptar o ✕ y no se cierra tocando afuera (regla de paneles de la web).
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): kit de escenas con personajes, globos y zoom`.

## Task 6: Mayoristas fuera y registro de los huevos que ya existen

**Files:**
- Modify: `web/static/sesion.js`, `web/static/pizarra.css` (solo el comentario de "Sin sesión, nada de easter eggs"), `web/static/header-hinge.js`, `header-cat-play.js` (o el módulo que dispare a los gatitos; ver Step 1), `hero-fisherman.js`, `sticker-peel.js`, `vaiven.js`, `bitu.js`, `fendi.js`, y el módulo del punto rojo de "Buscás". **El agujero negro no se modifica:** se crea `web/static/huevos/zona-blackhole.js` que lo observa desde afuera.
- Test: `tests/test_huevos_front.py`

**Interfaces:**
- Consumes: `window.TTRAHuevos.encontrar(id: string)` (Task 5). Ids del Anexo A: `titan-puerta`, `pescador`, `pescador-fogata`, `sticker-caricatura`, `punto-rojo`, `agujero-negro`, `tunel-gusano`, `vaiven`, `bitu`, `fendi`.

- [ ] **Step 0: Mayoristas** — test primero (`tests/test_huevos_front.py`): el texto de `sesion.js` hace que `window.TTRASesion` resuelva `false` cuando `/api/me` trae `tipo_cliente === 'mayorista'` (o no lo trae), y no agrega la clase `ttra-logueado` en ese caso; `site-header.js`, `hero-fisherman.js` y `sticker-peel.js` siguen esperando `TTRASesion` (sin cambios). Implementar en `sesion.js`: `response.clone().json()` dentro de un `try/catch` (si falla el parseo, resuelve `false`). Los mayoristas conservan su login y sus precios; solo pierden los huevos y el logo queda plano como para un visitante.
- [ ] **Step 1: Auditar** cada archivo con `grep -n` y anotar el momento exacto en que el efecto ya está a la vista (el titán asoma, el zoom del pescador termina, la fogata aparece, la solapa se despega del todo, etc.); si algún huevo existente se dispara distinto de lo que dice el Anexo, corregir el Anexo (no el comportamiento).
- [ ] **Step 2: Write the failing tests** — para cada archivo, el texto contiene `TTRAHuevos?.encontrar('<id>')` (llamada opcional: si el núcleo no está, no pasa nada) y esa llamada está fuera de cualquier handler de click de botón funcional.
- [ ] **Step 3: Run** → FAIL.
- [ ] **Step 3b: Black hole desde afuera** — test primero (texto de `zona-blackhole.js`): `agujero-negro` se registra con un `pointerdown` pasivo sobre `.ttra-blackhole-link` y un `fetch` con `keepalive: true` (la página navega 980 ms después), sin `preventDefault`/`stopPropagation`; `tunel-gusano` se registra solo cuando `/blackhole` terminó el viaje, detectado con un `MutationObserver` sobre el elemento que `blackhole.js` marca como `.visible` al terminar (`humanidad`; confirmar el selector leyendo el archivo) y únicamente si la página estuvo visible todo el viaje (`document.hidden` nunca fue true); un `git diff` de los archivos `blackhole*`/`ttra-blackhole*` debe quedar vacío, salvo la línea que carga `huevos.js` en `blackhole.html`.
- [ ] **Step 4: Implement** una línea por huevo, siempre `window.TTRAHuevos?.encontrar('id')`; sin tocar la lógica visual. Para `vaiven`: solo cuando la página se sirve (no en `vaiven-denied`).
- [ ] **Step 5: Run** `pytest tests/test_huevos_front.py tests/test_app_landing.py tests/test_app_vaiven.py -q` → PASS.
- [ ] **Step 6: Commit** `feat(huevos): los huevos existentes registran su hallazgo`.

## Task 7: Huevos de teclado y globales

**Files:**
- Create: `web/static/huevos/zona-teclado.js`, `web/static/huevos/zona-global.js`, `web/static/huevos/palabra-magica.js`
- Modify: `web/static/huevos.css`
- Test: `tests/test_huevos_front.py`, `tests/huevos_deteccion.test.js`

**Interfaces:**
- Consumes: `H.deteccion.*`, `H.efectos.*`, `H.encontrar`. Cada módulo exporta `export function iniciar(H)` que llama `H.registrar(id, fn)` una vez por huevo.
- Produces: huevos `konami`, `gato`, `mate`, `fernet`, `cuarteto`, `dolar`, `vlad`, `cuarenta-y-dos` (teclado) y `dolar-disparado`, `logo-menu`, `pestana-lloron`, `lupa`, `siesta`, `scroll-loco`, `fondo-del-fondo`, `insomnio` (global), con los disparadores, escenas y equivalentes táctiles del Anexo A; `palabra-magica.js` exporta `abrirPalabraMagica(alPalabra: (p: string) => boolean) -> void` (panel con blur, input, Aceptar y ✕, que devuelve `true` si la palabra era un huevo) y el pie conecta su apertura a mantener apretado el copyright 1 s.

- [ ] **Step 1: Write the failing tests** — Node: el detector de teclado global ignora teclas con foco en `input`/`textarea`/`[contenteditable]` y mientras haya `dialog[open]`; `scroll-loco` coincide con 6 inversiones de dirección en 4 s y no con scroll normal; `insomnio` solo coincide entre 03:30 y 03:40 hora Argentina (UTC-3 fijo). Python: `zona-global.js` restaura exactamente `document.title` al volver a la pestaña (`pestana-lloron`) y no escucha `contextmenu` fuera del logo.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** ambos módulos. Un único `keydown` pasivo en `document` alimenta todos los detectores de palabras; cada huevo es una escena armada con `H.escena` (Task 5.1) y adornada con `H.efectos`; `logo-menu` escucha `contextmenu` solo sobre el logo del header y deja el menú nativo accesible con Shift.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): huevos de teclado y globales`.

## Task 8: Huevos de la home (incluye anidados)

**Files:**
- Create: `web/static/huevos/zona-home.js`, `web/static/huevos/nokia.js`, `web/static/huevos/pip-boy.js`
- Modify: `web/static/huevos.css`, `web/static/sticker-peel.js` (guiño)
- Test: `tests/test_huevos_front.py`, `tests/huevos_deteccion.test.js`, `tests/huevos_pipboy.test.js`

**Interfaces:**
- Produces: `resenas-lluvia`, `categorias-mezcla`, `garantias-casco`, `cordoba-noche`, `mundo-globo`, `nokia-2009`, `snake-diez`, `snake-arcoiris`, `arg-confeti`, `carrusel-mareo`, `noticiero-ultima-hora`, `caricatura-guino`, `pip-boy`. `nokia.js` exporta `iniciarSnake(contenedor: HTMLElement, alPuntos: (n: number) => void, alSecuencia: (s: string) => void) -> () => void` (devuelve la función que lo cierra).

- [ ] **Step 1: Write the failing tests** — Node: la lógica de Snake (movimiento, choque con el borde, comer, puntaje) como funciones puras `paso(estado, direccion) -> estado`; `snake-diez` se dispara al llegar a 10 puntos y `snake-arcoiris` al tipear la secuencia Konami con Snake abierto. Python: los disparadores de la home están sobre elementos que **no** son `<a>`, `<button>` ni un título completo (una letra o signo suelto, un punto de la foto, el ©, un separador, un dígito); cada uno tiene relleno táctil de ≥44 px sin alterar el layout ni cursor ni hover; `carrusel-mareo` cuenta pulsaciones sin interceptarlas; el Nokia se cierra con Esc y con el botón "Cerrar", y no tapa el dock ni el carrito.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**. El Nokia se juega con flechas en desktop y, en celular, con deslizamientos sobre su pantalla más una cruz de botones táctiles de ≥44 px; es un panel flotante con blur y botón Cerrar (regla de los paneles de la web: sin `alert`/`confirm`, no se cierra tocando afuera). Antes de implementar `noticiero-ultima-hora`, verificar en el DOM si cada noticia es un enlace; si lo es, el disparador pasa a "mantener el cursor 3 s encima" (en celular, el huevo se omite y se anota en el Anexo).
- [ ] **Step 3b: Pip-Boy** — tests primero (Node, `tests/huevos_pipboy.test.js`): `armarStat(me, huevos) -> {nivel, barras}`, `armarInventario(huevos) -> items` (solo hallados, sin títulos de los no hallados), `armarMisiones(huevos) -> misiones` (pistas de los pendientes, sin ids ni títulos), `armarMapa(huevos) -> zonas` (marca hallada/no hallada por zona sin revelar cuántos faltan en cada una); Python: `pip-boy.js` no usa `fetch` salvo `GET /api/huevos` y `/api/me`, no incluye cifras con símbolo `$` ni `%`, y respeta `prefers-reduced-motion`. Implementar el módulo con esas funciones puras más la capa visual; la zona home lo carga solo para minoristas y solo después de hallar `caricatura-guino`.
- [ ] **Step 4: Run** `pytest tests/test_huevos_front.py -q`, `node --test tests/huevos_deteccion.test.js tests/huevos_pipboy.test.js` → PASS.
- [ ] **Step 5: Commit** `feat(huevos): huevos de la home, Nokia con Snake y niveles anidados`.

## Task 9: Huevos del catálogo, perfil, canje y trabajo

**Files:**
- Create: `web/static/huevos/zona-catalogo.js`, `zona-perfil.js`, `zona-canje.js`, `zona-trabajo.js`
- Modify: `web/static/huevos.css`
- Test: `tests/test_huevos_front.py`

**Interfaces:**
- Produces: `sentido-de-la-vida`, `unicornio`, `comparativa-frutas` (catálogo/comparativa); `sellos-ola`, `red-luces` (perfil); `canje-adios`; `trabajo-vacaciones`.

- [ ] **Step 1: Write the failing tests** — `sentido-de-la-vida` y `unicornio` leen el valor del buscador con un listener `input` pasivo, no cambian el valor, no cambian los resultados y solo añaden una línea al estado vacío; `trabajo-vacaciones` igual en `/trabajo`; `sellos-ola` no modifica `fidelidad_sellos` ni llama a ninguna API de sellos; ningún módulo de zona escribe en `localStorage` claves que ya use la web.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** los cuatro módulos.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): huevos de catálogo, perfil, canje y trabajo`.

## Task 10: Consola, ruta secreta y 404

**Files:**
- Create: `web/static/huevos/zona-consola.js`, `web/static/secreto.html`, `web/static/404.html`
- Modify: `web/rutas_huevos.py`
- Test: `tests/test_app_huevos.py`

**Interfaces:**
- Produces: huevos `consola` (al abrir la consola o al llamar `ttra.secreto()`), `consola-matrix` (hijo: `ttra.matrix()` tras `ttra.secreto()`), `secreto-ruta` (`GET /secreto` para minoristas logueados; sin sesión o con un mayorista responde 404 común, sin chiste), `pagina-404` (cualquier `GET` HTML inexistente fuera de `/api`, `/admin` y estáticos devuelve `404.html`, que muestra el chiste y registra el hallazgo solo para minoristas logueados; para el resto es una página "No encontrada" sin humor). Pista pública: `GET /humans.txt` con una frase que apunta a `/secreto`.

- [ ] **Step 1: Write the failing tests** — `/secreto` sin sesión → 404; con un mayorista → 404; con un minorista → 200 HTML; ruta inexistente → 404 con `404.html` y `Content-Type: text/html`, pero `/api/inexistente` sigue devolviendo 404 JSON; `/humans.txt` → 200 texto; `ttra.matrix()` no hace nada antes de `ttra.secreto()` (test de texto del módulo).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** las rutas antes del `StaticFiles` mount; `window.ttra` se define solo con sesión.
- [ ] **Step 4: Run** `pytest tests/test_app_huevos.py tests/test_app_seguridad.py -q` → PASS.
- [ ] **Step 5: Commit** `feat(huevos): consola, ruta secreta, humans.txt y 404`.

## Task 11: Libro de secretos y panel de admin

**Files:**
- Modify: `web/static/perfil.js`, `web/static/index.html`, `web/static/perfil.css` (o el CSS del perfil), `web/paginas_admin.py`, `web/app.py` (`/api/me` suma `desglose.secretos`)
- Test: `tests/test_app_huevos.py`, `tests/test_huevos_front.py`

**Interfaces:**
- Consumes: `GET /api/huevos` (Task 4), `referidos._desglose` (Task 3).
- Produces: sección `#seccion-secretos` en el perfil ("Libro de secretos": X/total, lista de pistas de los pendientes y de títulos de los hallados, estado del premio) y la línea `secretos` en el texto del desglose del cupón (junto a `sellos`, `directos`, `red` en `perfil.js`); en `/admin/clientes/{id}/historial`, "Secretos: n/total".

- [ ] **Step 1: Write the failing tests** — el HTML del historial incluye `Secretos: 3/50` para un cliente con 3 hallazgos; `/api/me` incluye `desglose.secretos`; el texto de `perfil.js` incluye `d.secretos`; la sección no muestra títulos de huevos no hallados; `perfil.js` no muestra `#seccion-secretos` para `tipo_cliente === 'mayorista'`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement**. Para un mayorista la sección no se muestra y el historial de admin dice "Secretos: —".
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(huevos): libro de secretos en el perfil y conteo en admin`.

## Task 12: Paridad móvil/desktop y red de seguridad

**Files:**
- Create: `tests/browser/huevos_paridad.py`, `tests/browser/huevos_no_rompen_flujos.py`
- Test: suite completa

**Interfaces:**
- Consumes: el patrón de `tests/browser/cart_flow.py` y `checkout_summary.py`; `huevos.HUEVOS` (lista de ids) y una tabla `DISPARADORES: dict[str, dict[str, Callable]]` en el propio test con una acción por huevo y por perfil (`"desktop"`, `"movil"`).

- [ ] **Step 1: Write the parity test** (Playwright; se corre una vez por perfil: Chromium escritorio 1440×900 con mouse, Chromium móvil 390×844 con `has_touch=True, is_mobile=True` y WebKit con el descriptor de iPhone). Para **cada** id de `HUEVOS`: dispara el huevo con la acción de ese perfil (toques reales con `tap()` en móvil, nunca `click()`), y comprueba: la escena aparece dentro del viewport (su caja está contenida, también en horizontal); `document.documentElement.scrollWidth <= window.innerWidth`; el botón ✕/Volver mide ≥44×44 px en móvil; la escena se cierra con ✕/Esc/Volver y deja el DOM limpio; se hizo exactamente un `POST /api/huevos/{id}` y el catálogo de `GET /api/huevos` lo marca como hallado; ningún error ni warning de consola; guarda una captura en `tests/browser/capturas/<perfil>/<id>.png` (ignorada por git) para que Vladimir las revise. Los huevos hijos se prueban encontrando antes al padre.
- [ ] **Step 2: Write the safety-net test**: con sesión de prueba y los huevos cargados, tipear "gato"/"fernet" dentro del buscador del catálogo no cambia los resultados; agregar un producto al carrito y llegar al resumen del pedido funciona igual en ambos perfiles; con una sesión de **cliente mayorista** no se pide ningún `huevos*` ni `header-hinge.js` ni `header-cat.js`, arrastrar el header hacia abajo no lo abre y `GET /api/huevos` devuelve `activo: false`.
- [ ] **Step 3: Run** `.venv/bin/python tests/browser/huevos_paridad.py` y `huevos_no_rompen_flujos.py` (con el servidor local y `scripts/dev_trabajo_fake.py` para `/trabajo`); arreglar todo lo que falle antes de seguir.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/ -q` y `node --test tests/*.js` → todo verde.
- [ ] **Step 5: Pasada manual final**: abrir la web en el simulador de iOS (herramienta del simulador, iPhone con Safari) y en Chrome de escritorio; recorrer los 50 huevos tildando la columna "Verificado" de una lista que se entrega a Vladimir junto con las capturas; ajustar tamaños y posiciones hasta que ninguno se corte, tape el dock o dependa de un gesto imposible.
- [ ] **Step 6: Commit** `test(huevos): paridad móvil/desktop de los 50 huevos y red de seguridad`. Después, esperar la orden de Vladimir para el push a staging y, más tarde, a main.

---

## Anexo A — Catálogo de huevos (50)

Cada huevo se encuentra con la sesión iniciada y el id es el que viaja a la API. "Padre" = solo se puede registrar si el padre ya fue hallado. Todos los textos de la columna *Efecto* son de humor, sin ofertas.

**Existentes (10)** — Task 6 solo los registra.

| id | Dónde | Disparador (hoy) | Efecto (hoy) | Padre |
|---|---|---|---|---|
| `titan-puerta` | Header | Arrastrar el header hacia abajo hasta abrir la puerta unos 45° | Se abre como puerta y el titán espía por el muro | — |
| `pescador` | Home | Tocar la tilde de "Buscás" | Zoom y aparece el pescador con su frase | — |
| `pescador-fogata` | Home | Sin disparador propio: la fogata forma parte del dibujo del pescador y se registra ~2,5 s después de `pescador` | Se ve la fogata | `pescador` |
| `sticker-caricatura` | Home | Despegar el sticker "Hola soy Vlad" | Aparece la caricatura | — |
| `punto-rojo` | Home | Tocar el punto final de "Lo tenés." (el que salta al piso del header y los gatitos persiguen; solo cuenta el toque, no el arranque automático) | Reacción del punto | — |
| `agujero-negro` | Home | Tocar el agujero negro de la home, como ya funciona hoy (se registra desde afuera con `fetch(..., { keepalive: true })` porque la página navega enseguida) | Sin cambios: se traga la pantalla y arranca el viaje hacia `/blackhole` | — |
| `tunel-gusano` | `/blackhole` | Aguantar todo el viaje sin salir hasta entrar al agujero: se registra cuando `blackhole.js` termina el viaje y muestra "adentro" (detectado desde afuera); si el cliente se va antes o cambia de pestaña, no cuenta | Sin cambios: llega adentro con su frase | `agujero-negro` |
| `vaiven` | Header → `/vaiven` | Tocar al gatito Vaivén cuando pasea por el header (los gatitos salen solos; lo escondido es tocarlos) y abrir su perfil | Se presenta y se abre su álbum | — |
| `bitu` | Header → `/bitu` | Tocar al gatito Bitu y abrir su perfil | Se presenta y se abre su página | — |
| `fendi` | Header → `/fendi` | Tocar al gatito Fendi y abrir su perfil | Se presenta y se abre su página | — |

**Teclado (8)** — se escribe fuera de inputs y sin diálogos abiertos.

| id | Disparador | Escena | Pista |
|---|---|---|---|
| `konami` | ↑↑↓↓←→←→ B A | La página se pixela a 8 bits y Vlad en pixel art cruza el pie con una espada: "¡Subiste de nivel!" y pasa un jefe-celular que lo derrota de un salto | "Los clásicos nunca mueren" |
| `gato` | Escribir "gato" | Un gatito sale corriendo detrás de tu cursor como si fuera un láser, se cansa a los 8 s, se lava la pata y se va | "Llamalo por su nombre" |
| `mate` | Escribir "mate" | Un mate con bombilla se levanta desde abajo; el vapor dibuja un corazón y suena el "chuuu" del último sorbo en un globo: "Lavado" | "Algo se está cebando" |
| `fernet` | Escribir "fernet" | Un vaso largo se llena: primero fernet, después la coca con espuma, caen los hielos; un cartelito: "70/30, no se discute" | "Córdoba tiene su bebida" |
| `cuarteto` | Escribir "cuarteto" | Aparece un escenario con un ecualizador gigante y una silueta bailarina; los títulos de la página rebotan al ritmo y el globo grita "¡Ahí viene la Mona!" | "Se escucha lejos" |
| `dolar` | Escribir "dolar" | Llueven billetes con cara de gato; una mano de dibujo intenta agarrarlos y el globo dice "No son de verdad" (sin números) | "Siempre está en boca de todos" |
| `vlad` | Escribir "vlad" | La caricatura de Vlad (`vlad-caricatura.webp`) asoma por el borde, mira a los costados, saluda, hace pulgar arriba y se esconde | "Decí quién atiende" |
| `cuarenta-y-dos` | Escribir "42" | Una computadora enorme, "Pensamiento Profundo", calcula con luces parpadeando y responde "42… ahora falta la pregunta" | "Una respuesta famosa" |

**Globales (8)**

| id | Disparador | Escena | Pista |
|---|---|---|---|
| `dolar-disparado` | Triple clic / triple toque en el símbolo "$" de la cotización del header | Los dígitos giran como tragamonedas sin números reales (solo símbolos `$ ? ¡`) y de la cotización sale un cohete de dibujo que vuelve en paracaídas: "Ojalá" | "Ojalá" |
| `logo-menu` | Clic derecho en el logo | Se arma un menú de broma con tres opciones que se tachan solas; la última dice "Preguntale a Vlad" y se cierra | "El logo no se toca" |
| `pestana-lloron` | Volver a la pestaña tras ≥60 s oculta | El título dice "Volvé, te extraño" mientras estuvo oculta y, al volver, un gatito con paraguas en una esquina dice "Te esperé" y se va | "Irse sin avisar" |
| `lupa` | Hacer zoom a fondo: pellizcar (celular, `visualViewport.scale ≥ 2.5`) o Ctrl+rueda / Ctrl+"+" cinco veces (desktop) | Una lupa de dibujo recorre la pantalla y, en letra diminuta, aparece un mensaje escondido y un bichito leyéndolo con anteojos: "Estás muy cerca" | "Mirá con más atención" |
| `siesta` | 60 s sin tocar nada en la home | Un gatito sube al título, se hace un bollo y ronca (las letras se mueven con la respiración); al primer movimiento se asusta y huye | "Quedate quieto un rato" |
| `scroll-loco` | 6 cambios de dirección de scroll en 4 s | La página se marea: estrellitas giran alrededor del cursor y un cartel de dibujo dice "Pará, pará…" | "Arriba y abajo y arriba…" |
| `fondo-del-fondo` | Seguir bajando 5 veces al llegar al final | Se abre una trampilla en el pie, baja una escalerita y un topo con linterna dice "¿Qué hacés acá abajo?" y la cierra | "Hay un fondo del fondo" |
| `insomnio` | Abrir la web entre 03:30 y 03:40 (hora Argentina) | La página pasa a modo nocturno con luna; un gatito con ojeras toma café: "¿No podés dormir?" | "Para los trasnochados" |

**Consola, rutas, guiño y Pip-Boy (6)**

| id | Disparador | Escena | Padre |
|---|---|---|---|
| `consola` | Abrir DevTools / llamar `ttra.secreto()` | Arte ASCII grande con el logo y un mensaje con la pista de `ttra.matrix()` | — |
| `consola-matrix` | `ttra.matrix()` tras `ttra.secreto()` | Lluvia de código verde 5 s con el pescador pescando un `0` y la frase "Era una bromita" | `consola` |
| `secreto-ruta` | Visitar `/secreto` (pista en `/humans.txt`) | Una sala de trofeos oscura con velas, puertas numeradas que se abren según cuántos secretos llevás hallados y Vlad de bata detrás de un escritorio | — |
| `pagina-404` | Visitar una ruta inexistente | El pescador, sentado frente a un estanque seco: "Acá no pica nada" y saca una bota | — |
| `caricatura-guino` | Con el sticker despegado, tocar el reflejo del lente izquierdo de la caricatura (un punto de luz diminuto) | La caricatura guiña, se ajusta los lentes, mira su muñeca y se tapa la boca con un "Shhh"; en la muñeca asoma, tenue, un relojito verde | `sticker-caricatura` |
| `pip-boy` | Tocar el relojito verde de la muñeca de la caricatura (≈10 px; área táctil de 44 px) | Ver la escena "Pip-Boy" descrita abajo | `caricatura-guino` |

**Escena `pip-boy`** — módulo `web/static/huevos/pip-boy.js`, cargado por la zona home (+ estilos propios en `huevos.css`). Es una interfaz completa tipo Pip-Boy de Fallout que se enciende al tocar el relojito verde que la caricatura lleva en la muñeca (escondido tres niveles adentro: sticker → guiño → reloj): pantalla de fósforo verde con líneas de barrido y parpadeo, bordes redondeados de CRT, tipografía monoespaciada del sistema (`ui-monospace, Menlo, Consolas, monospace`; sin fuentes externas), secuencia de arranque ("ROBCO INDUSTRIES (TM) TERMLINK… CARGANDO PERFIL…") y cinco pestañas con la navegación del original (STAT · INV · DATA · MAP · RADIO). Todo el contenido sale de datos que el cliente ya puede ver; no hay endpoints nuevos.
- **STAT:** su nombre (`/api/me`), un "NIVEL" igual a la cantidad de secretos hallados, barras de "S.P.E.C.I.A.L." con humor de tienda de tecnología (Suerte, Paciencia, Ejecución…) sin cifras de precios, y los sellos de fidelidad como "XP".
- **INV:** los títulos de los huevos ya hallados como objetos de inventario con peso y descripción corta.
- **DATA:** "misiones": la colección (n/50) y, por cada huevo no hallado, su pista como misión sin resolver.
- **MAP:** un plano de refugio con las zonas de la web (Home, Catálogo, Perfil, Canje, Trabajo…) marcadas según si ya encontró algo en ellas, sin revelar dónde está lo que falta.
- **RADIO:** ecualizador animado y una "emisora" que muestra frases de la web; sin audio.
- **Salida:** botón ✕ siempre visible (el panel no se cierra tocando afuera) y tecla Esc.
- **Escritorio:** se navega con el mouse o con las flechas ←/→ para cambiar de pestaña y ↑/↓ para elegir; **celular:** pestañas de ≥44 px abajo en una barra tipo mando, contenido con scroll interno, fuente ≥14 px, y la pantalla ocupa el alto visible (`dvh`) sin tapar el ✕. Con movimiento reducido no hay parpadeo ni barrido.
- **No toca la web de Fallout abandonada:** el Pip-Boy es autónomo; no depende del modo Fallout de `landing.js` ni de sus estilos.

**Home (11)** — cada disparador es un detalle mínimo que no parece tocable (ver "Escondites inesperados"); nunca un enlace, un botón ni un título entero.

| id | Disparador | Escena | Padre |
|---|---|---|---|
| `resenas-lluvia` | Tocar la tilde de la Ñ en "30 RESEÑAS" (la línea chica sobre las tarjetas) | La tilde se despega de la Ñ, camina como un gusanito por la línea y se cae; la Ñ queda sin tilde y llora un segundo; la tilde vuelve con una reverencia y cae una estrella de más sobre la tarjeta | — |
| `categorias-mezcla` | Tocar los dos puntos de "Categorías:" | Los dos puntos se vuelven ojos que parpadean; las filas se dan vuelta como el tablero de un aeropuerto y una dice "Vuelo demorado"; después se acomodan | — |
| `garantias-casco` | Tocar la "t" de "Garantías:" | La "t" se clava como una espada en una piedra; un caballerito diminuto tira de ella con todo el cuerpo y dice "Casi…" | — |
| `cordoba-noche` | Tocar la ventana más alta del edificio de la derecha en la foto de Córdoba (≈8 px; área táctil de 44 px) | Cae la noche, las ventanas se prenden una a una, cruza un avioncito y, en la ventana tocada, se asoma un gatito | — |
| `mundo-globo` | Tocar el punto final de "PARA EL MUNDO." | El punto se vuelve un planeta diminuto, rueda por la foto y un pin rojo marca Córdoba con rebote: "Estamos acá" | — |
| `nokia-2009` | 7 toques seguidos en cualquier dígito del "2009" del sticker | Aparece un Nokia 1100 de dibujo con pantalla verde y Snake jugable con el teclado o con toques | — |
| `snake-diez` | Llegar a 10 puntos en Snake | El Nokia vibra, la serpiente hace una reverencia: "Snake maestro" | `nokia-2009` |
| `snake-arcoiris` | Konami dentro de Snake | La serpiente se vuelve arcoíris y el Nokia sale volando de la pantalla | `snake-diez` |
| `arg-confeti` | Tocar la ★ de "5,0 ★ EN GOOGLE" (la línea chica sobre las tarjetas de reseñas; el © del pie no existe en runtime) | Una bandera celeste y blanca con sol flamea cruzando la pantalla y suelta confeti | — |
| `carrusel-mareo` | 20 pulsaciones seguidas en las flechas del carrusel de la pizarra | Los dígitos de la pizarra se enloquecen con símbolos (nunca cifras) y un cartelito dice "Estoy mareado"; las pulsaciones nunca se bloquean | — |
| `noticiero-ultima-hora` | Tocar el separador (el punto o la barra) entre dos noticias del noticiero | Un gato reportero con micrófono entra desde un costado: "ÚLTIMA HORA: no hay última hora" | — |

**Catálogo, perfil, canje y trabajo (7)**

| id | Disparador | Escena | Pista |
|---|---|---|---|
| `sentido-de-la-vida` | Buscar "sentido de la vida" (sin cambiar resultados) | En el estado vacío, un monje sobre una montaña de cajas medita y dice "El sentido es cargar la batería" | "Preguntas grandes" |
| `unicornio` | Buscar "unicornio" | Un unicornio galopa dejando arcoíris por el estado vacío y se detiene: "Este animal no se consigue en esta dimensión" | "Existe pero no acá" |
| `comparativa-frutas` | Tocar el separador o el espacio entre los nombres de los dos productos comparados (confirmar el elemento en la página) | Una manzana y una naranja con guantes de box pelean y el árbitro anuncia "Empate técnico" | "Manzanas con naranjas" |
| `sellos-ola` | 3 toques en el quinto sello de fidelidad, el que aún no está sellado | Los sellos cobran vida, hacen la ola y el último guiña un ojo | "El último es el que más brilla" |
| `red-luces` | Tocar el nodo del medio del árbol de "Mi red" (tu propio punto) | La red se ilumina como neuronas y un impulso viaja de nodo en nodo hasta volver al tuyo, que dice "¡Presente!" | "Todo está conectado" |
| `canje-adios` | Tocar la "j" de "Canje" en el título de Plan Canje | La "j" se vuelve un anzuelo que pesca un celu viejo con carita; el celu saluda con la mano, se despide con una lagrimita y se va rodando | "Despedirse es parte del trato" |
| `trabajo-vacaciones` | Escribir "vacaciones" en el buscador de `/trabajo` | Una playa de dibujo con hamaca, el sol se pone y un cartel "Cerrado por descanso" (el buscador sigue funcionando) | "Descansar también es trabajo" |

**Equivalentes táctiles** — todo huevo con disparador de teclado, mouse o consola tiene un camino para el celular; los demás (toques, búsquedas, scroll, quietud, pellizco) funcionan igual en ambos.

| Huevos | Desktop | Celular |
|---|---|---|
| `konami`, `gato`, `mate`, `fernet`, `cuarteto`, `dolar`, `vlad`, `cuarenta-y-dos`, `consola`, `consola-matrix` | Escribir la palabra sin estar en un input (o `ttra.secreto()` / `ttra.matrix()` en la consola) | Panel "Palabra mágica": mantener apretado 1 s la etiqueta "COTIZACIÓN DÓLAR" del header (el pie con © no existe en runtime) abre un cuadro con un input y botón Aceptar/✕; escribir `gato`, `mate`, `fernet`, `cuarteto`, `dolar`, `vlad`, `42`, `konami`, `secreto` o (tras `secreto`) `matrix` dispara el mismo huevo |
| `logo-menu` | Clic derecho en el logo | Mantener apretado 1 s el logo (un toque normal sigue yendo al inicio) |
| `fondo-del-fondo` | 5 vueltas de rueda al llegar al final | 5 arrastres hacia arriba al llegar al final |
| `siesta`, `insomnio`, `pestana-lloron`, `scroll-loco` | Igual | Igual (`visibilitychange` cubre cambiar de app) |
| `snake-diez`, `snake-arcoiris` | Flechas del teclado; Konami con teclas | Deslizar sobre la pantalla del Nokia y cruz de botones en pantalla; Konami como secuencia de deslizamientos ↑↑↓↓←→←→ y dos toques |
| `dolar-disparado` | Triple clic | Triple toque |
| `secreto-ruta` | Visitar `/secreto` | Igual; la pista de `/humans.txt` también se ve en el celular |
| `pagina-404` | Ruta inexistente | Igual |

*Total: 10 + 8 + 8 + 6 + 11 + 7 = 50.* Los gatitos aparecen solos en el header y no cuentan por sí mismos: el huevo es tocarlos para ver su perfil (`vaiven`, `bitu`, `fendi`). El premio se otorga al hallar los 50 (`len(HUEVOS)`); si se agregan huevos después, solo cuentan para quien todavía no lo cobró.

---

## Autorrevisión

- **Cobertura del pedido:** ≥40 huevos (50), anidados de hasta 3 niveles (pescador→fogata, sticker→guiño, agujero→gusano, consola→matrix, nokia→snake→arcoíris), solo minoristas logueados, con los mayoristas totalmente fuera (Global Constraints + Tasks 4/5/6), registro en la base (Task 2), premio de US$20 al completar (Task 3), humor sin romper procesos (Global Constraints + Task 12).
- **Consistencia de nombres:** `Huevo`, `HUEVOS`, `registrar`, `encontrados`, `otorgar_premio`, `TTRAHuevos.encontrar`, bolsa `secretos` / columna `huevos_premio_usd` se usan igual en todas las tareas.
- **Riesgo conocido:** un cliente puede reproducir los `POST` a mano (los ids viajan al navegador); no se puede evitar del todo. Mitigación: límite de ritmo (Task 4), un solo premio por cliente, conteo visible en admin (Task 11) y que el premio solo se gasta en una compra real.
- **Decisiones abiertas para Vladimir** (no bloquean el plan): si los huevos que dependen de fecha u hora (`insomnio`) deben contar para el premio; si un cliente que cambia de minorista a mayorista pierde los US$20 sin cobrar (hoy sí, igual que sellos y saldos); y si al encontrar un huevo se quiere un sonido (hoy no hay audio).
