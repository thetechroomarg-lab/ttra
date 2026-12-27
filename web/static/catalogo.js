const MARCAS = [
  "Apple", "Samsung", "Xiaomi", "Motorola", "Realme", "Oppo", "Honor",
  "Infinix", "Nokia", "PlayStation", "Nintendo", "JBL", "Logitech",
];

const SECCIONES = [
  "Celulares", "Accesorios Celulares", "Tablets", "Notebooks y Macbooks", "Gaming", "Electro", "Merchandising",
];

function pintarCarrousel() {
  const el = document.getElementById("carrousel");
  const marcas = [...MARCAS, ...MARCAS]; // duplicado para el loop visual
  el.innerHTML = marcas.map((m) => `<span>${m}</span>`).join("");
}

// Match the existing product-view history used by the administration panel.
const productosConsultados = new Set();
function registrarConsultaProducto(producto) {
  if (!producto?.nombre || productosConsultados.has(producto.nombre)) return;
  productosConsultados.add(producto.nombre);
  let anonId;
  try {
    anonId = localStorage.getItem('ttra_anon_id');
    if (!anonId) {
      anonId = crypto.randomUUID();
      localStorage.setItem('ttra_anon_id', anonId);
    }
  } catch {
    anonId = `ttra-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }
  fetch('/api/interacciones', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-TTRA-ANON-ID': anonId},
    body: JSON.stringify({tipo_evento: 'view_item', producto_nombre: producto.nombre, session_id: anonId}),
    keepalive: true,
  }).catch(() => {});
}

let SECCIONES_DATA = {};
let catalogoListo = false; // hasta que baja /api/catalogo no hay nada que filtrar
let categoriaActiva = "Todos";
let marcaActiva = "";
let condicionActiva = "";
// Solo en "Notebooks y Macbooks": "" (todos), "Notebook" o "Mac", igual que la categoría del producto.
let tipoActivo = "";

const SECCION_NOTEBOOKS = "Notebooks y Macbooks";
const SECCION_ELECTRO = "Electro";
const TIPOS_NOTEBOOKS = [["Notebook", "Notebooks"], ["Mac", "Macbooks"]];

// Filtros por especificación (RAM, memoria, procesador...), leídos del nombre
// del producto en especificaciones.js. Clave -> valor elegido, como texto.
let filtrosEspec = {};
let seccionEspec = null;
const ESPEC = window.TTRAEspecificaciones;

// Orden y rango de precio (en dólar contado, el precio principal de la card).
// null = sin límite de ese lado.
let ordenActivo = "destacados";
// "En cuotas": solo productos con alguna línea de financiación (Plan Z / MP).
let soloCuotas = false;
const calificaCuotas = (producto) => cuotasDe(preciosDe(producto)).length > 0;
let precioMin = null;
let precioMax = null;
// El slider recorre los precios en escala logarítmica: el catálogo va de
// cables de US$10 a Macs de US$3.000 y en escala lineal todo lo accesible
// quedaría apretado en el primer centímetro.
const PRECIO_PASOS = 1000;
const PRECIO_BARRAS = 32;
let dominioPrecio = { min: 0, max: 0 };

const precioUsd = (producto) => (Number.isFinite(producto.usd) ? producto.usd : null);
const formatoUsd = (valor) => `US$ ${Math.round(valor).toLocaleString("es-AR")}`;

function redondearPrecio(valor) {
  const paso = valor < 100 ? 5 : valor < 1000 ? 10 : 50;
  return Math.round(valor / paso) * paso;
}

function precioEnPosicion(pos) {
  const { min, max } = dominioPrecio;
  if (max <= min) return min;
  if (pos <= 0) return min;
  if (pos >= PRECIO_PASOS) return max;
  return Math.min(max, Math.max(min, redondearPrecio(min * (max / min) ** (pos / PRECIO_PASOS))));
}

function posicionDePrecio(precio) {
  const { min, max } = dominioPrecio;
  if (max <= min) return 0;
  const acotado = Math.min(max, Math.max(min, precio));
  return Math.round(PRECIO_PASOS * Math.log(acotado / min) / Math.log(max / min));
}

const hayFiltroPrecio = () => precioMin != null || precioMax != null;

function dentroDelRango(producto) {
  const usd = precioUsd(producto);
  if (usd == null) return !hayFiltroPrecio();
  return (precioMin == null || usd >= precioMin) && (precioMax == null || usd <= precioMax);
}

function ordenarPorPrecio(productos) {
  if (ordenActivo === "destacados") return productos;
  const signo = ordenActivo === "precio-asc" ? 1 : -1;
  // Los productos sin precio van siempre al final, en cualquier sentido.
  return [...productos].sort((a, b) => {
    const pa = precioUsd(a), pb = precioUsd(b);
    if (pa == null || pb == null) return (pa == null) - (pb == null);
    return signo * (pa - pb);
  });
}

let candidatosPrecio = [];
// Dólar implícito del catálogo (mediana de pesos/usd): así los pesos del
// slider coinciden con el "Pesos contado" de las cards sin otro pedido.
let cotizacionCatalogo = null;
const formatoPesos = (usd) => `$ ${(Math.round(usd * cotizacionCatalogo / 100) * 100).toLocaleString("es-AR")}`;

function textoContador(visibles, total) {
  const unidad = (n) => `${n} ${n === 1 ? "producto" : "productos"}`;
  return visibles < total ? `${visibles} de ${unidad(total)}` : unidad(visibles);
}

// Recalcula el dominio con los productos que dejan pasar los demás filtros,
// y repinta histograma, manijas, cajas de texto y lectura.
function pintarFiltroPrecio(candidatos) {
  candidatosPrecio = candidatos;
  const cotizaciones = candidatos.filter((p) => precioUsd(p) > 0 && Number.isFinite(p.pesos))
    .map((p) => p.pesos / p.usd).sort((a, b) => a - b);
  if (cotizaciones.length) cotizacionCatalogo = cotizaciones[Math.floor(cotizaciones.length / 2)];
  const precios = candidatos.map(precioUsd).filter((v) => v != null && v > 0);
  const panel = document.getElementById("catalog-price");
  panel.hidden = precios.length < 2;
  if (panel.hidden) return;
  dominioPrecio = {
    min: Math.max(1, Math.floor(Math.min(...precios))),
    max: Math.ceil(Math.max(...precios)),
  };
  const hist = document.getElementById("price-hist");
  const cuentas = new Array(PRECIO_BARRAS).fill(0);
  precios.forEach((v) => {
    const i = Math.min(PRECIO_BARRAS - 1, Math.floor(posicionDePrecio(v) / PRECIO_PASOS * PRECIO_BARRAS));
    cuentas[i] += 1;
  });
  const pico = Math.max(...cuentas);
  if (hist.children.length !== PRECIO_BARRAS) {
    hist.replaceChildren(...cuentas.map(() => document.createElement("span")));
  }
  cuentas.forEach((n, i) => {
    hist.children[i].style.setProperty("--alto", n ? Math.max(0.08, n / pico) : 0);
  });
  sincronizarControlesPrecio();
}

// Refleja precioMin/precioMax en todos los controles sin redibujar la grilla.
function sincronizarControlesPrecio() {
  const { min, max } = dominioPrecio;
  const desde = precioMin ?? min;
  const hasta = precioMax ?? max;
  const rMin = document.getElementById("price-min-range");
  const rMax = document.getElementById("price-max-range");
  // Solo se reubica una manija si su precio cambió por otra vía (cajas,
  // restablecer, otra sección): si no, el redondeo la haría volver atrás.
  const precioDeManija = (rango, extremo) => {
    const pos = Number(rango.value);
    return pos === extremo ? null : precioEnPosicion(pos);
  };
  if (precioDeManija(rMin, 0) !== precioMin) rMin.value = precioMin == null ? 0 : posicionDePrecio(precioMin);
  if (precioDeManija(rMax, PRECIO_PASOS) !== precioMax) rMax.value = precioMax == null ? PRECIO_PASOS : posicionDePrecio(precioMax);
  rMin.setAttribute("aria-valuetext", formatoUsd(desde));
  rMax.setAttribute("aria-valuetext", formatoUsd(hasta));
  const panel = document.getElementById("catalog-price");
  panel.style.setProperty("--desde", Number(rMin.value) / PRECIO_PASOS);
  panel.style.setProperty("--hasta", Number(rMax.value) / PRECIO_PASOS);
  [...document.getElementById("price-hist").children].forEach((barra, i) => {
    const centro = (i + 0.5) / PRECIO_BARRAS;
    barra.classList.toggle("fuera", centro < Number(rMin.value) / PRECIO_PASOS || centro > Number(rMax.value) / PRECIO_PASOS);
  });
  // "Desde"/"Hasta" van en su propio span: el CSS los muestra solo en desktop.
  const etiqueta = (texto) => Object.assign(document.createElement("span"), { className: "catalog-price-tag", textContent: texto });
  document.getElementById("price-readout").replaceChildren(
    etiqueta("Desde "), formatoUsd(desde), " — ", etiqueta("Hasta "), formatoUsd(hasta));
  document.getElementById("price-readout-pesos").textContent = cotizacionCatalogo
    ? `${formatoPesos(desde)} — ${formatoPesos(hasta)} pesos contado`
    : "";
  document.getElementById("price-reset").hidden = !hayFiltroPrecio();
  panel.classList.toggle("activo", hayFiltroPrecio());
}

// Mismos logos que la "Búsqueda por Marca" de la landing (landing-base.js).
const MARCA_LOGO = {
  "Apple": "apple", "Samsung": "samsung", "Xiaomi": "xiaomi",
  "Motorola": "motorola", "Realme": "realme", "Oppo": "oppo",
  "Honor": "honor", "Infinix": "infinix", "Nokia": "nokia",
  "PlayStation": "sony", "Nintendo": "nintendo", "JBL": "jbl",
  "Logitech": "logitech", "Itel": "itel", "HP": "hp", "Lenovo": "lenovo",
  "Asus": "asus", "Acer": "acer", "Dell": "dell", "MSI": "msi",
  "Gigabyte": "gigabyte", "Xtrem": "xtrem", "Otras marcas": "otras-marcas",
};
const MARCA_ETIQUETA = { "PlayStation": "Sony" };
const etiquetaMarca = (marca) => MARCA_ETIQUETA[marca] || marca;
const marcaDe = (producto) => producto.marca || "Otras marcas";

// Marcas presentes en los productos, alfabéticas y con "Otras marcas" al final.
function marcasDe(productos) {
  const marcas = [...new Set(productos.map(marcaDe))].filter((m) => m !== "Otras marcas")
    .sort((a, b) => etiquetaMarca(a).localeCompare(etiquetaMarca(b), "es"));
  return productos.some((p) => marcaDe(p) === "Otras marcas") ? [...marcas, "Otras marcas"] : marcas;
}

function productosDeCategoria(nombre) {
  const base = nombre === "Todos"
    ? Object.values(SECCIONES_DATA).flat()
    : (SECCIONES_DATA[nombre] || []);
  if (!tipoActivo) return base;
  if (nombre === SECCION_NOTEBOOKS) return base.filter((producto) => producto.categoria === tipoActivo);
  if (nombre === SECCION_ELECTRO) return base.filter((producto) => producto.tipo_electro === tipoActivo);
  return base;
}

// Tipos de electrodoméstico presentes, alfabéticos y con "Otros electro" al final.
function tiposElectro() {
  const cuenta = new Map();
  (SECCIONES_DATA[SECCION_ELECTRO] || []).forEach((p) => {
    if (p.tipo_electro) cuenta.set(p.tipo_electro, (cuenta.get(p.tipo_electro) || 0) + 1);
  });
  const otros = "Otros electro";
  return [...cuenta.keys()]
    .sort((a, b) => (a === otros) - (b === otros) || a.localeCompare(b, "es"))
    .map((tipo) => [tipo, `${tipo} (${cuenta.get(tipo)})`]);
}

// El select "Tipo" es de Notebooks y de Electro: cada sección carga sus opciones.
function pintarTipos(nombre) {
  const selector = document.getElementById("tipo-filter");
  const opciones = nombre === SECCION_NOTEBOOKS ? TIPOS_NOTEBOOKS : nombre === SECCION_ELECTRO ? tiposElectro() : [];
  if (!opciones.some(([valor]) => valor === tipoActivo)) tipoActivo = "";
  selector.replaceChildren(new Option("Todos", ""), ...opciones.map(([valor, texto]) => new Option(texto, valor)));
  selector.value = tipoActivo;
  document.querySelector('label[for="tipo-filter"]').textContent =
    nombre === SECCION_ELECTRO ? "Tipo de electrodoméstico" : "Tipo";
  document.getElementById("tipo-filter-field").hidden = opciones.length === 0;
}

function permiteFiltroCondicion(categoria, marca) {
  return categoria === "Celulares" && marca.toLocaleLowerCase("es") === "apple";
}

function condicionProducto(producto) {
  const descripcion = [producto.nombre, ...(producto.colores || [])].join(" ");
  if (/\bcpo\b/i.test(descripcion)) return "cpo";
  return /\b(usad[oa]s?|reacondicionad[oa]s?|refurbished|renewed)\b|\d{1,3}\s*%/i.test(descripcion)
    ? "usado" : "nuevo";
}


// El dropdown solo ofrece las marcas de la sección (y del tipo, en notebooks).
function pintarMarcas(productos) {
  const selector = document.getElementById("marca-filter");
  const marcas = marcasDe(productos);
  if (!marcas.includes(marcaActiva)) marcaActiva = "";
  selector.replaceChildren(new Option("Todas las marcas", ""),
    ...marcas.map((marca) => new Option(etiquetaMarca(marca), marca)));
  selector.value = marcaActiva;
}

// En Notebooks y Macbooks primero se elige el tipo; la marca aparece solo para Notebooks.
function pintarFiltrosDeSeccion(nombre) {
  const esNotebooks = nombre === SECCION_NOTEBOOKS;
  pintarTipos(nombre);
  const mostrarMarca = !esNotebooks || tipoActivo === "Notebook";
  document.getElementById("marca-filter-field").hidden = !mostrarMarca;
  if (!mostrarMarca) marcaActiva = "";
  const base = productosDeCategoria(nombre);
  pintarMarcas(base);
  return base;
}

// Mismos nombres que el menú de Categorías.
const TITULOS_SECCION = { "Todos": "Todo el catálogo", "Accesorios Celulares": "Accesorios" };

// El título refleja dónde está el cliente: la categoría, o la marca si vino
// desde "Búsqueda por marca" (catálogo completo filtrado por una marca).
function pintarTitulo(nombre) {
  const titulo = nombre === "Todos" && marcaActiva
    ? etiquetaMarca(marcaActiva)
    : nombre === SECCION_NOTEBOOKS && tipoActivo
      ? (tipoActivo === "Mac" ? "Macbooks" : "Notebooks")
      : (TITULOS_SECCION[nombre] || nombre);
  const h1 = document.getElementById("catalog-title");
  h1.textContent = titulo;
  const punto = document.createElement("span");
  punto.textContent = ".";
  h1.append(punto);
  document.title = `THE TECH ROOM ARG — ${titulo}`;
}

function cumpleEspec(producto, seccion, excepto = null) {
  const espec = ESPEC.especificacionesDe(producto, seccion);
  return Object.entries(filtrosEspec).every(([clave, valor]) =>
    clave === excepto || (espec[clave] != null && String(espec[clave]) === valor));
}

// Los filtros de especificación van en cascada: cada menú aparece recién cuando
// se eligió el anterior. Orden y alcance por sección:
//  - Celulares y Tablets: marca > memoria > RAM. En Celulares con Apple no hay
//    memoria ni RAM (solo el filtro de estado).
//  - Notebooks y Macbooks: tipo primero. Macbook: procesador > RAM > almacenamiento.
//    Notebook: marca > procesador > RAM > almacenamiento > pantalla > gráfica.
const CASCADA_MOVIL = ["almacenamiento", "ram"];
const CASCADA_MAC = ["procesador", "ram", "disco"];
const CASCADA_NOTEBOOK = ["procesador", "ram", "disco", "pantalla", "grafica"];
const ETIQUETA_CASCADA = { disco: "Almacenamiento" };
const OPCION_CASCADA = { grafica: { dedicada: "Con gráfica", integrada: "Sin gráfica" } };

function cascadaDe(seccion) {
  if (seccion === "Celulares") return marcaActiva && !permiteFiltroCondicion(seccion, marcaActiva) ? CASCADA_MOVIL : [];
  if (seccion === "Tablets") return marcaActiva ? CASCADA_MOVIL : [];
  if (seccion === SECCION_NOTEBOOKS) {
    if (tipoActivo === "Mac") return CASCADA_MAC;
    return tipoActivo === "Notebook" && marcaActiva ? CASCADA_NOTEBOOK : [];
  }
  return [];
}

// Cada menú ofrece solo los valores que tienen los productos que quedan con los
// demás filtros; un menú con una sola opción no filtra nada y se salta.
function filtrarPorEspec(productos, seccion) {
  const claves = cascadaDe(seccion);
  const cont = document.getElementById("spec-filters");
  if (seccion !== seccionEspec) { filtrosEspec = {}; seccionEspec = seccion; }
  const enfocado = document.activeElement?.dataset?.spec || null;
  const campos = [];
  let cortada = false;
  for (const clave of claves) {
    if (cortada) { delete filtrosEspec[clave]; continue; }
    const opciones = ESPEC.opcionesDe(productos.filter((p) => cumpleEspec(p, seccion, clave)), seccion, clave);
    if (filtrosEspec[clave] && !opciones.some((o) => String(o.valor) === filtrosEspec[clave])) delete filtrosEspec[clave];
    if (opciones.length < 2 && !filtrosEspec[clave]) continue;
    const campo = document.createElement("div");
    campo.className = "catalog-filter-field";
    const label = document.createElement("label");
    label.htmlFor = `spec-${clave}`;
    label.textContent = ETIQUETA_CASCADA[clave] || ESPEC.FILTROS[clave].etiqueta;
    const select = document.createElement("select");
    select.id = `spec-${clave}`;
    select.dataset.spec = clave;
    select.append(new Option("Todas", ""), ...opciones.map((o) =>
      new Option(`${OPCION_CASCADA[clave]?.[o.valor] || o.etiqueta} (${o.cantidad})`, String(o.valor))));
    select.value = filtrosEspec[clave] || "";
    campo.append(label, select);
    campos.push(campo);
    // Hasta que no elija este, no se muestra el siguiente.
    if (!filtrosEspec[clave]) cortada = true;
  }
  for (const clave of Object.keys(filtrosEspec)) if (!claves.includes(clave)) delete filtrosEspec[clave];
  cont.replaceChildren(...campos);
  cont.hidden = campos.length === 0;
  if (enfocado) document.getElementById(`spec-${enfocado}`)?.focus();
  return Object.keys(filtrosEspec).length
    ? productos.filter((p) => cumpleEspec(p, seccion))
    : productos;
}

function pintarSeccion(nombre) {
  categoriaActiva = nombre;
  const base = pintarFiltrosDeSeccion(nombre);
  pintarTitulo(nombre);
  const filtrarCondicion = permiteFiltroCondicion(nombre, marcaActiva);
  document.getElementById("condition-filter-field").hidden = !filtrarCondicion;
  if (!filtrarCondicion) {
    condicionActiva = "";
    document.getElementById("condition-filter").value = "";
  }
  const el = document.getElementById("secciones");
  const porMarca = marcaActiva
    ? base.filter((producto) => (producto.marca || "Otras marcas") === marcaActiva)
    : base;
  // Saca emojis y s\u00edmbolos (quedan letras/n\u00fameros/espacios) para que pegar una l\u00ednea
  // de un listado (que arranca con un emoji por producto) no rompa la b\u00fasqueda.
  const normalizarBusqueda = (texto) => texto.toLocaleLowerCase('es').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9\s]/g, ' ').replace(/\s+/g, ' ').trim();
  const palabrasBusqueda = normalizarBusqueda(document.getElementById('catalog-search').value.trim())
    .split(' ').filter(Boolean);
  const porCondicion = filtrarCondicion && condicionActiva
    ? porMarca.filter(producto => condicionProducto(producto) === condicionActiva)
    : porMarca;
  const porEspec = filtrarPorEspec(porCondicion, nombre);
  const porBusqueda = palabrasBusqueda.length
    ? porEspec.filter(producto => {
        const texto = normalizarBusqueda(`${producto.nombre || ''} ${producto.marca || ''}`);
        return palabrasBusqueda.every(palabra => texto.includes(palabra));
      })
    : porEspec;
  const enCuotas = porBusqueda.filter(calificaCuotas);
  document.getElementById("cuotas-count").textContent =
    `${enCuotas.length} ${enCuotas.length === 1 ? "producto disponible" : "productos disponibles"}`;
  const candidatos = soloCuotas ? enCuotas : porBusqueda;
  pintarFiltroPrecio(candidatos);
  const productos = ordenarPorPrecio(candidatos.filter(dentroDelRango));
  document.getElementById("contador-productos").textContent = textoContador(productos.length, porBusqueda.length);
  if (soloCuotas && candidatos.length === 0 && porBusqueda.length > 0) {
    el.innerHTML = '<div class="mensaje-vacio catalog-price-empty"><p>No hay productos en cuotas en esta selección.</p>'
      + '<button type="button" class="catalog-price-reset" data-ver-todos>Ver todos los productos</button></div>';
    el.querySelector('[data-ver-todos]').addEventListener('click', () => {
      soloCuotas = false;
      document.getElementById("cuotas-filter").checked = false;
      pintarSeccion(categoriaActiva);
    });
    return;
  }
  if (productos.length === 0 && candidatos.length > 0) {
    el.innerHTML = '<div class="mensaje-vacio catalog-price-empty"><p>No hay productos en ese rango de precio.</p>'
      + '<button type="button" class="catalog-price-reset" data-reset-precio>Ver todos los precios</button></div>';
    el.querySelector('[data-reset-precio]').addEventListener('click', restablecerPrecio);
    return;
  }
  if (productos.length === 0) {
    const detalle = marcaActiva
      ? ` de ${escapeHtml(etiquetaMarca(marcaActiva))} en ${escapeHtml(nombre)}`
      : ` en ${escapeHtml(nombre)}`;
    el.innerHTML = palabrasBusqueda.length
      ? '<p class="mensaje-vacio">No encontré productos que coincidan con tu búsqueda.</p>'
      : `<p class="mensaje-vacio">Todavía no hay productos${detalle}.</p>`;
    return;
  }
  el.innerHTML = `<div class="grilla">${productos.map(tarjetaProducto).join("")}</div>`;
  window.TTRAComparar?.bind(el, productos, SECCIONES_DATA, () => ({
    categoria: categoriaActiva, marca: marcaActiva, condicion: condicionActiva, tipo: tipoActivo,
    especificaciones: { ...filtrosEspec },
    orden: ordenActivo, precioMin, precioMax, soloCuotas,
    query: document.getElementById('catalog-search').value,
    searchVisible: !document.querySelector('.catalog-search-wrap').hidden
  }));
  window.TTRACatalogImages?.enhance(el, productos);
  el.querySelectorAll('.card').forEach((card) => {
    const producto = productos[Number(card.dataset.productIndex)];
    card.addEventListener('click', () => registrarConsultaProducto(producto));
    card.addEventListener('focusin', () => registrarConsultaProducto(producto));
    card.querySelector('.btn-compartir').addEventListener('click', () => abrirCompartirCatalogo(producto));
    const select = card.querySelector('select');
    const button = card.querySelector('.btn-agregar');
    const status = card.querySelector('.catalog-card-status');
    select?.addEventListener('change', () => {
      registrarConsultaProducto(producto);
      button.disabled = !select.value;
      status.textContent = '';
    });
    button.addEventListener('click', async () => {
      const color = select?.isConnected ? select.value : (producto.colores?.[0] || null);
      if (select?.isConnected && !color) return;
      button.disabled = true;
      try {
        TTRACarrito.agregar(producto, color);
      } catch {
        status.textContent = 'No pude guardar el producto en el carrito. Probá de nuevo.';
        button.disabled = false;
        return;
      }
      status.textContent = 'Agregado al carrito.';
      try {
        await TTRACarrito.animar(card);
      } finally {
        button.disabled = Boolean(select?.isConnected && !select.value);
      }
    });
  });
}

function escapeHtml(s) {
  const div = document.createElement("div");
  div.textContent = s ?? "";
  return div.innerHTML;
}

const ICONO_CAMARA_SVG = `<svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M4 8.5C4 7.67157 4.67157 7 5.5 7H7.5L8.5 5.5H15.5L16.5 7H18.5C19.3284 7 20 7.67157 20 8.5V17.5C20 18.3284 19.3284 19 18.5 19H5.5C4.67157 19 4 18.3284 4 17.5V8.5Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>
  <circle cx="12" cy="13" r="3.4" stroke="currentColor" stroke-width="1.6"/>
</svg>`;

function botonFotoHtml(p) {
  const url = `https://www.google.com/search?tbm=isch&q=${encodeURIComponent(p.nombre || "")}`;
  return `<a class="btn-foto" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="Ver fotos en Google Imágenes" aria-label="Ver fotos en Google Imágenes">${ICONO_CAMARA_SVG}</a>`;
}

// Ícono de especificaciones (SVG, no emoji): a la derecha del de cámara,
// misma fila. Busca el producto en Google agregando siempre la palabra
// "especificaciones", para ir directo a fichas técnicas en vez de una
// búsqueda genérica del nombre.
const ICONO_ESPECIFICACIONES_SVG = `<svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <rect x="5" y="4" width="14" height="16" rx="1.5" stroke="currentColor" stroke-width="1.6"/>
  <line x1="8" y1="8.5" x2="16" y2="8.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="8" y1="12" x2="16" y2="12" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>
  <line x1="8" y1="15.5" x2="13" y2="15.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>
</svg>`;

function botonEspecificacionesHtml(p) {
  const url = `https://www.google.com/search?q=${encodeURIComponent(`${p.nombre || ""} especificaciones`)}`;
  return `<a class="btn-foto" href="${escapeHtml(url)}" target="_blank" rel="noopener" title="Ver especificaciones en Google" aria-label="Ver especificaciones en Google">${ICONO_ESPECIFICACIONES_SVG}</a>`;
}

// Compartir abre el panel con enlace directo y opciones para copiar o WhatsApp.
const ICONO_COMPARTIR_SVG = `<svg viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <circle cx="6" cy="12" r="2.6" stroke="currentColor" stroke-width="1.6"/>
  <circle cx="18" cy="6" r="2.6" stroke="currentColor" stroke-width="1.6"/>
  <circle cx="18" cy="18" r="2.6" stroke="currentColor" stroke-width="1.6"/>
  <line x1="8.3" y1="10.8" x2="15.7" y2="7.2" stroke="currentColor" stroke-width="1.6"/>
  <line x1="8.3" y1="13.2" x2="15.7" y2="16.8" stroke="currentColor" stroke-width="1.6"/>
</svg>`;

function botonCompartirHtml() {
  return `<button type="button" class="btn-foto btn-compartir" title="Compartir producto" aria-label="Compartir producto">${ICONO_COMPARTIR_SVG}</button>`;
}


function urlBusquedaCatalogo() {
  // Construir desde cero: nunca heredar producto, restaurar, ni acciones de carrito.
  const url = new URL('/catalogo', location.origin);
  url.searchParams.set('buscar', '1');
  const filtros = {
    q: document.getElementById('catalog-search').value.trim(),
    categoria: categoriaActiva === 'Todos' ? '' : categoriaActiva,
    marca: marcaActiva, tipo: tipoActivo, condicion: condicionActiva,
    orden: ordenActivo === 'destacados' ? '' : ordenActivo,
    cuotas: soloCuotas ? '1' : '', min: precioMin, max: precioMax,
  };
  for (const [clave, valor] of Object.entries(filtros)) {
    if (valor !== '' && valor != null) url.searchParams.set(clave, valor);
  }
  return url;
}

function abrirCompartirCatalogo(producto = null) {
  let panel = document.getElementById('catalog-share');
  if (!panel) {
    panel = document.createElement('dialog');
    panel.id = 'catalog-share';
    panel.setAttribute('aria-labelledby', 'catalog-share-title');
    panel.innerHTML = `<h2 id="catalog-share-title">Compartir producto</h2>
      <p class="catalog-share-name"></p>
      <input readonly aria-label="Link del producto">
      <div class="catalog-share-actions">
        <button type="button" class="catalog-share-copy">Copiar enlace</button>
        <a class="catalog-share-whatsapp" target="_blank" rel="noopener noreferrer">Compartir por WhatsApp</a>
        <button type="button" class="catalog-share-close">Cerrar</button>
      </div><p role="status"></p>`;
    document.body.append(panel);
    panel.querySelector('.catalog-share-close').addEventListener('click', () => panel.close());
    // Solo se cierra con "Cerrar": ni tocando afuera ni con Escape.
    panel.addEventListener('cancel', event => event.preventDefault());
    panel.querySelector('.catalog-share-copy').addEventListener('click', async () => {
      const input = panel.querySelector('input');
      try {
        await navigator.clipboard.writeText(input.value);
        panel.querySelector('[role="status"]').textContent = '¡Enlace copiado!';
      } catch {
        input.focus(); input.select();
        panel.querySelector('[role="status"]').textContent = 'Seleccioné el enlace para que puedas copiarlo.';
      }
    });
    panel.addEventListener('close', () => document.body.classList.remove('catalog-share-open'));
  }
  const url = producto ? new URL('/', location.origin) : urlBusquedaCatalogo();
  if (producto) url.searchParams.set('producto', producto.nombre);
  const nombre = producto ? producto.nombre : (document.getElementById('catalog-search').value.trim() || 'Todo el catálogo');
  panel.querySelector('h2').textContent = producto ? 'Compartir producto' : 'Compartir búsqueda';
  panel.querySelector('input').setAttribute('aria-label', producto ? 'Link del producto' : 'Link de la búsqueda');
  panel.querySelector('.catalog-share-name').textContent = nombre;
  panel.querySelector('input').value = url.href;
  panel.querySelector('.catalog-share-whatsapp').href = 'https://wa.me/?text=' +
    encodeURIComponent(nombre + '\n' + url.href);
  panel.querySelector('[role="status"]').textContent = '';
  document.body.classList.add('catalog-share-open');
  panel.showModal();
}

// "Black 94%" -> "Color: Black  Batería: 94%" (el color de un usado lleva la batería al final).
function colorYBateriaHtml(valor) {
  const partes = String(valor || "").match(/^(.*?)\s*(\d{1,3}\s*%)\s*$/);
  if (!partes) return `<strong>Color:</strong> <span>${escapeHtml(valor)}</span>`;
  return `<strong>Color:</strong> <span>${escapeHtml(partes[1])}</span> <strong>Batería:</strong> <span>${escapeHtml(partes[2].replace(/\s+/g, ""))}</span>`;
}

function tarjetaProducto(p, indice = 0) {
  const precios = preciosDe(p);
  const monto = (valor) => valor == null ? "-" : Number(valor).toLocaleString("es-AR");
  const sinColores = !(Array.isArray(p.colores) && p.colores.length);
  // Sin color informado el selector se ofrece igual, con una única opción
  // "Color único": todas las cards se agregan al carrito de la misma manera.
  const opciones = sinColores ? ["Color único"] : p.colores;
  const elegirColor = true;
  const esTalle = p.variante === "Talle"; // remera: S a XXL; los talles sin stock se ven pero no se eligen
  const sinStock = new Set(Array.isArray(p.sin_stock) ? p.sin_stock : []);
  const etiqueta = esTalle ? "talle" : condicionProducto(p) === "usado" ? "variante" : "color";
  // Cada usado es su propia card (una sola variante): color y batería a la vista, sin selector.
  const usadoUnico = etiqueta === "variante" && !sinColores && opciones.length === 1;
  const colores = usadoUnico ? `<p class="catalog-color-usado">${colorYBateriaHtml(opciones[0])}</p>` : `<label for="catalog-color-${indice}">${etiqueta === "talle" ? "Talle:" : etiqueta === "variante" ? "Color y % de batería:" : "Colores disponibles:"}</label>
       <select id="catalog-color-${indice}" required>
         <option value="" disabled selected hidden>${etiqueta === "talle" ? "Elegí un talle" : "Elegí una opción de color"}</option>
         ${opciones.map((color) => `<option value="${escapeHtml(color).replaceAll('"', '&quot;')}"${sinStock.has(color) ? " disabled" : ""}>${escapeHtml(color)}${sinStock.has(color) ? " (sin stock)" : ""}</option>`).join('')}
       </select>`;
  return `
    <div class="card" data-product-index="${indice}">
      <h3>${escapeHtml(p.nombre)}</h3>
      <p class="precios">${tablaMayoristaHtml(p) || `
        <strong>U$D ${monto(precios.dolares)} (contado)</strong><br>
        U$D ${monto(precios.bancoUsa)} (Transf. USA)<br>
        USDT ${monto(precios.usdt)}<br>
        $ ${monto(p.pesos)} Pesos contado.<br>
        $ ${monto(p.transferencia)} Pesos transf.${cuotasDe(precios).map((c) => `<br>
        $ ${monto(c.total)} ${escapeHtml(c.etiqueta)}`).join("")}`}
      </p>
      <div class="catalog-card-actions">
        ${colores}
        <div class="catalog-product-links">${botonFotoHtml(p)}${botonEspecificacionesHtml(p)}${botonCompartirHtml()}${typeof TTRAComparar !== "undefined" ? TTRAComparar.buttonHtml() : ""}</div>
        <button class="btn-agregar" type="button" ${elegirColor && !usadoUnico ? 'disabled' : ''}>Agregar al carrito</button>
        <p class="catalog-card-status" role="status">${elegirColor && !usadoUnico ? (etiqueta === 'talle' ? 'Elegí un talle para agregar.' : etiqueta === 'variante' ? 'Elegí una variante para agregar.' : 'Elegí un color para agregar.') : ''}</p>
      </div>
    </div>
  `;
}

function leerPrecioParametro(valor) {
  if (valor == null || !valor.trim()) return null;
  const numero = Number(valor);
  return Number.isFinite(numero) && numero >= 0 ? numero : null;
}

async function cargarCatalogo() {
  try {
    const r = await fetch("/api/catalogo");
    if (r.status === 401) {
      window.location.href = "/login.html";
      return;
    }
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const datos = await r.json();
    SECCIONES_DATA = datos.secciones || {};
    catalogoListo = true;
    if (datos.mensaje) {
      document.getElementById("secciones").innerHTML =
        `<p class="mensaje-vacio">${escapeHtml(datos.mensaje)}</p>`;
      document.getElementById("contador-productos").textContent = "0 productos";
      return;
    }
    const parametros = new URLSearchParams(window.location.search);
    if (parametros.get("filtro") === "listado") {
      ListadoCompleto.mostrar(SECCIONES_DATA);
      return;
    }
    const regreso = window.TTRAComparar?.readReturn()?.context;
    const categoriaSolicitada = regreso ? regreso.categoria : parametros.get("categoria");
    if (!regreso && parametros.get("filtro") === "marca" && !categoriaSolicitada && !parametros.get("marca")) {
      pintarLandingMarcas();
      return;
    }
    marcaActiva = (regreso ? regreso.marca : parametros.get("marca")) || "";
    const tipoSolicitado = regreso ? regreso.tipo : parametros.get('tipo');
    tipoActivo = tipoSolicitado || '';
    // Si ya se puso a escribir mientras bajaba el catálogo, no se le borra lo tipeado.
    const buscador = document.getElementById("catalog-search");
    buscador.value = regreso ? regreso.query : parametros.get("q") || buscador.value;
    const estado = regreso || {
      condicion: parametros.get('condicion'), orden: parametros.get('orden'),
      precioMin: leerPrecioParametro(parametros.get('min')),
      precioMax: leerPrecioParametro(parametros.get('max')),
      soloCuotas: parametros.get('cuotas') === '1',
    };
    condicionActiva = ['nuevo', 'usado', 'cpo'].includes(estado.condicion) ? estado.condicion : '';
    document.getElementById('condition-filter').value = condicionActiva;
    ordenActivo = ['precio-asc', 'precio-desc'].includes(estado.orden) ? estado.orden : 'destacados';
    precioMin = Number.isFinite(estado.precioMin) ? estado.precioMin : null;
    precioMax = Number.isFinite(estado.precioMax) ? estado.precioMax : null;
    if (precioMin != null && precioMax != null && precioMin > precioMax) {
      [precioMin, precioMax] = [precioMax, precioMin];
    }
    soloCuotas = estado.soloCuotas === true;
    // Comparativa -> volver: los menús de especificación se restauran tal cual.
    if (regreso && regreso.especificaciones) {
      filtrosEspec = { ...regreso.especificaciones };
      seccionEspec = regreso.categoria;
    }
    document.getElementById('cuotas-filter').checked = soloCuotas;
    document.querySelector(`#catalog-sort input[value="${ordenActivo}"]`).checked = true;
    pintarSeccion(SECCIONES.includes(categoriaSolicitada) ? categoriaSolicitada : "Todos");
    if (regreso ? regreso.searchVisible : (parametros.get("buscar") === "1" || parametros.has("q"))) {
      document.querySelector('.catalog-search-wrap').hidden = false;
      if (document.activeElement !== buscador) buscador.focus();
    }
    window.TTRAComparar?.restorePosition();
  } catch {
    document.getElementById("secciones").innerHTML =
      '<p class="mensaje-vacio">No pude cargar el catálogo. Probá de nuevo en un momento.</p>';
    document.getElementById("contador-productos").textContent = "Catálogo no disponible";
  }
}

// "Búsqueda por marca": una grilla con el logo de cada marca del catálogo;
// cada logo abre el catálogo completo filtrado por esa marca.
function pintarLandingMarcas() {
  const marcas = marcasDe(Object.values(SECCIONES_DATA).flat());
  document.getElementById("catalog-title").innerHTML = "Búsqueda por marca<span>.</span>";
  document.querySelector(".catalog-intro > p").textContent = "Elegí una marca para ver todos sus productos.";
  document.getElementById("catalog-filters").hidden = true;
  document.getElementById("contador-productos").textContent =
    `${marcas.length} ${marcas.length === 1 ? "marca" : "marcas"}`;
  document.getElementById("secciones").innerHTML = `<nav class="catalog-brand-grid" aria-label="Marcas">${marcas.map((marca) => {
    const logo = MARCA_LOGO[marca] || MARCA_LOGO["Otras marcas"];
    return `<a class="catalog-brand-card" href="/catalogo?marca=${encodeURIComponent(marca)}">`
      + `<img class="marca-logo-selector" src="/logos/${logo}.svg" alt="">`
      + `<span>${escapeHtml(etiquetaMarca(marca))}</span></a>`;
  }).join("")}</nav>`;
}

document.getElementById("tipo-filter").addEventListener("change", (event) => {
  tipoActivo = event.target.value;
  filtrosEspec = {};
  pintarSeccion(categoriaActiva);
});

document.getElementById("marca-filter").addEventListener("change", (event) => {
  marcaActiva = event.target.value;
  filtrosEspec = {};
  pintarSeccion(categoriaActiva);
});

document.getElementById("spec-filters").addEventListener("change", (event) => {
  const clave = event.target.dataset.spec;
  if (!clave) return;
  if (event.target.value) filtrosEspec[clave] = event.target.value;
  else delete filtrosEspec[clave];
  pintarSeccion(categoriaActiva);
});

document.getElementById("condition-filter").addEventListener("change", (event) => {
  condicionActiva = event.target.value;
  pintarSeccion(categoriaActiva);
});

document.getElementById('compartir-busqueda').addEventListener('click', () => abrirCompartirCatalogo());

document.getElementById('catalog-search').addEventListener('input', () => { if (catalogoListo && !document.body.classList.contains("vista-listado")) pintarSeccion(categoriaActiva); });

document.getElementById("cuotas-filter").addEventListener("change", (event) => {
  soloCuotas = event.target.checked;
  pintarSeccion(categoriaActiva);
});

document.getElementById("catalog-sort").addEventListener("change", (event) => {
  ordenActivo = event.target.value;
  pintarSeccion(categoriaActiva);
});

// Mientras se arrastra, lectura, histograma y contador responden en el acto;
// la grilla (cientos de cards) se repinta al soltar o en una pausa.
let repintadoPendiente = 0;
function repintarPorPrecio() {
  sincronizarControlesPrecio();
  document.getElementById("contador-productos").textContent =
    textoContador(candidatosPrecio.filter(dentroDelRango).length, candidatosPrecio.length);
  clearTimeout(repintadoPendiente);
  repintadoPendiente = setTimeout(() => pintarSeccion(categoriaActiva), 220);
}
function repintarYa() {
  clearTimeout(repintadoPendiente);
  pintarSeccion(categoriaActiva);
}

function restablecerPrecio() {
  precioMin = null;
  precioMax = null;
  pintarSeccion(categoriaActiva);
}

const rangoMin = document.getElementById("price-min-range");
const rangoMax = document.getElementById("price-max-range");
rangoMin.addEventListener("input", () => {
  if (Number(rangoMin.value) > Number(rangoMax.value)) rangoMin.value = rangoMax.value;
  const pos = Number(rangoMin.value);
  precioMin = pos <= 0 ? null : precioEnPosicion(pos);
  repintarPorPrecio();
});
rangoMax.addEventListener("input", () => {
  if (Number(rangoMax.value) < Number(rangoMin.value)) rangoMax.value = rangoMin.value;
  const pos = Number(rangoMax.value);
  precioMax = pos >= PRECIO_PASOS ? null : precioEnPosicion(pos);
  repintarPorPrecio();
});
// La manija de abajo queda tapada si las dos se juntan en un extremo: la que
// se toca pasa adelante.
[rangoMin, rangoMax].forEach((rango) => {
  rango.addEventListener("pointerdown", () => rangoMin.classList.toggle("arriba", rango === rangoMin));
  rango.addEventListener("pointerup", repintarYa);
});

document.getElementById("price-reset").addEventListener("click", restablecerPrecio);

pintarCarrousel();
cargarCatalogo();
