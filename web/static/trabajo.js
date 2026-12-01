// Sección del laburante: filtros, búsqueda y tarjetas (con el tarjetero de tarjetero.js).
// Todo el texto de las tarjetas entra con textContent; los enlaces solo si son https.
(function () {
  "use strict";

  const API = "/api/trabajo";
  const OTROS = "Otros";
  const JORNADAS = ["Tiempo completo", "Medio tiempo", "Por horas", "Fines de semana", "Changas o por trabajo"];
  const MODALIDADES = ["Presencial", "Remoto", "Híbrido"];
  const CAMPOS_URL = ["q", "grupo", "rubro", "especialidad", "jornada", "modalidad"];
  const ESPERA_BUSQUEDA = 300;
  const MAX_TAGS = 8;

  const $ = (id) => document.getElementById(id);
  const buscador = $("trabajo-buscador");
  const migas = $("trabajo-migas");
  const subcategorias = $("trabajo-subcategorias");
  const contenedor = $("trabajo-tarjetero");
  const cargando = $("trabajo-cargando");
  const vacio = $("trabajo-vacio");
  const estado = $("trabajo-estado");
  const filtrosBotones = $("trabajo-filtros-botones");
  if (!contenedor || !window.Tarjetero) return;

  const filtros = { q: "", grupo: null, rubro: null, especialidad: null, jornada: null, modalidad: null, movil: false };
  let categorias = [];
  let pagina = 0;
  let hayMas = false;
  let enCurso = false;
  let solicitud = 0;
  let controlador = null;
  let tarjetero = null;
  let temporizador = null;
  const vistas = new Set();

  function el(etiqueta, clase, texto) {
    const nodo = document.createElement(etiqueta);
    if (clase) nodo.className = clase;
    if (texto !== undefined) nodo.textContent = texto;
    return nodo;
  }

  function boton(texto, clase, alTocar) {
    const b = el("button", clase, texto);
    b.type = "button";
    b.addEventListener("click", alTocar);
    return b;
  }

  function lista(valor) {
    if (Array.isArray(valor)) return valor.filter((v) => typeof v === "string" && v.trim());
    return typeof valor === "string" && valor.trim() ? [valor] : [];
  }

  function enlaceSeguro(valor) {
    return typeof valor === "string" && valor.startsWith("https://");
  }

  function enlaceExterno(texto, href, clase) {
    const a = el("a", clase, texto);
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }

  // ---------- Tarjeta ----------

  function etiquetaEspecialidad(t) {
    const enOtros = [t.grupo, t.rubro, t.especialidad].some((v) => !v || v === OTROS);
    if (enOtros && t.otros_texto) return t.otros_texto;
    return t.especialidad || t.rubro || t.grupo || "";
  }

  function etiquetasDe(perfil) {
    const p = perfil || {};
    const tags = [...lista(p.jornada), ...lista(p.modalidad)];
    lista(p.inicio).forEach((v) => tags.push("Empieza: " + v));
    tags.push(...lista(p.movilidad), ...lista(p.experiencia));
    lista(p.hijos).forEach((v) => tags.push(v === "Sin hijos" ? v : "Hijos: " + v));
    tags.push(...lista(p.familia));
    return tags;
  }

  function pin() {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "13");
    svg.setAttribute("height", "13");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("class", "trj-pin");
    const ruta = document.createElementNS(ns, "path");
    ruta.setAttribute("d", "M12 2a7 7 0 0 0-7 7c0 5 7 13 7 13s7-8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z");
    ruta.setAttribute("fill", "currentColor");
    svg.append(ruta);
    return svg;
  }

  function abrirEnlace(url) {
    // Sin "noopener" a propósito: con esa opción window.open devuelve siempre null y no
    // se podría detectar un popup bloqueado. El opener se anula enseguida y el destino
    // ya se validó como https://wa.me antes de llegar acá.
    const ventana = window.open(url, "_blank");
    if (ventana) {
      try { ventana.opener = null; } catch (e) { /* sin opener */ }
    } else {
      window.location.href = url;
    }
  }

  async function contactar(t, boton, aviso) {
    if (boton.disabled) return;
    boton.disabled = true;
    aviso.textContent = "";
    try {
      const r = await fetch(`${API}/tarjetas/${encodeURIComponent(t.id)}/contacto`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      if (r.status === 429) {
        aviso.textContent = "Probá de nuevo en unos minutos.";
        return;
      }
      if (!r.ok) throw new Error("contacto");
      const datos = await r.json();
      const destino = datos && datos.whatsapp;
      if (!enlaceSeguro(destino) || new URL(destino).hostname !== "wa.me") throw new Error("enlace");
      abrirEnlace(destino);
    } catch (e) {
      aviso.textContent = "No pude abrir WhatsApp. Probá de nuevo.";
    } finally {
      boton.disabled = false;
    }
  }

  async function reportar(t, aviso, disparador) {
    if (disparador.disabled) return;
    if (typeof window.TTRAConfirmar !== "function") {
      aviso.textContent = "No pude abrir el formulario de reporte. Recargá la página.";
      return;
    }
    disparador.disabled = true;
    try {
      await pedirMotivoYEnviar(t, aviso);
    } finally {
      disparador.disabled = false;
      disparador.focus();
    }
  }

  async function pedirMotivoYEnviar(t, aviso) {
    const campo = el("textarea", "trj-motivo");
    campo.maxLength = 300;
    campo.rows = 4;
    campo.setAttribute("aria-label", "Motivo del reporte");
    let texto = "Contame qué pasa con esta tarjeta.";
    for (;;) {
      const espera = window.TTRAConfirmar({ titulo: "Reportar tarjeta", texto, contenido: campo });
      campo.focus(); // el diálogo ya está abierto: el foco va al motivo, no a "Aceptar"
      const acepto = await espera;
      if (!acepto) return;
      const motivo = campo.value.trim();
      if (!motivo) {
        texto = "Escribí el motivo, hasta 300 caracteres.";
        continue;
      }
      try {
        const r = await fetch(`${API}/tarjetas/${encodeURIComponent(t.id)}/reportar`, {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify({ motivo }),
        });
        if (r.status === 429) aviso.textContent = "Demasiados reportes. Probá más tarde.";
        else if (!r.ok) aviso.textContent = "No pude enviar el reporte. Probá de nuevo.";
        else aviso.textContent = "Gracias, lo reviso.";
      } catch (e) {
        aviso.textContent = "No pude enviar el reporte. Probá de nuevo.";
      }
      return;
    }
  }

  function crearTarjeta(t) {
    const art = el("article", "trj");
    const cuerpo = el("div", "trj-cuerpo");
    const info = el("div", "trj-info");
    art.append(cuerpo);
    const rotulo = etiquetaEspecialidad(t);
    if (rotulo) info.append(el("p", "trj-rubro", rotulo));
    info.append(el("h2", "trj-nombre", t.nombre || ""));
    if (t.zona) {
      const zona = el("p", "trj-zona");
      zona.append(pin(), document.createTextNode(" " + t.zona));
      info.append(zona);
    }
    if (t.descripcion) info.append(el("p", "trj-desc", t.descripcion));

    const tags = etiquetasDe(t.perfil);
    if (tags.length) {
      const ul = el("ul", "trj-tags");
      tags.forEach((tag, i) => ul.append(el("li", i < MAX_TAGS ? "trj-tag" : "trj-tag trj-tag-extra", tag)));
      if (tags.length > MAX_TAGS) ul.append(el("li", "trj-tag trj-tag-mas", "+" + (tags.length - MAX_TAGS)));
      info.append(ul);
    }

    const aviso = el("p", "trj-aviso-estado");
    aviso.setAttribute("role", "status");
    const acciones = el("div", "trj-acciones");
    const wa = boton("WhatsApp", "trj-wa", () => contactar(t, wa, aviso));
    acciones.append(wa);
    const cv = el("a", "trj-enlace", "CV");
    cv.href = `${API}/tarjetas/${encodeURIComponent(t.id)}/cv`;
    cv.target = "_blank";
    cv.rel = "noopener noreferrer";
    acciones.append(cv);
    if (enlaceSeguro(t.linkedin)) acciones.append(enlaceExterno("LinkedIn", t.linkedin, "trj-enlace"));
    if (enlaceSeguro(t.github)) acciones.append(enlaceExterno("GitHub", t.github, "trj-enlace"));
    acciones.append(boton("Reportar", "trj-reportar", (ev) => reportar(t, aviso, ev.currentTarget)));
    cuerpo.append(info, acciones, aviso);
    return art;
  }

  // ---------- Estado de la lista ----------

  function mostrarEstado(texto, rotuloBoton, alTocar) {
    estado.replaceChildren(el("span", "trabajo-estado-texto", texto));
    if (rotuloBoton) estado.append(boton(rotuloBoton, "trabajo-estado-boton", alTocar));
    estado.hidden = false;
  }

  function limpiarEstado() {
    estado.replaceChildren();
    estado.hidden = true;
  }

  const botonMas = boton("Ver más tarjetas", "trabajo-mas", () => pedir(pagina + 1));
  botonMas.hidden = true;
  contenedor.after(botonMas);

  function actualizarMas() {
    botonMas.hidden = !(hayMas && contenedor.hasAttribute("data-lista") && !enCurso);
  }

  function hayFiltros() {
    return Boolean(filtros.q || filtros.grupo || filtros.rubro || filtros.especialidad ||
      filtros.jornada || filtros.modalidad || filtros.movil);
  }

  function limpiarFiltros() {
    Object.assign(filtros, { q: "", grupo: null, rubro: null, especialidad: null, jornada: null, modalidad: null, movil: false });
    buscador.value = "";
    cambiaronFiltros(true);
  }

  // ---------- Carga ----------

  function consulta(n) {
    const p = new URLSearchParams();
    CAMPOS_URL.forEach((c) => { if (filtros[c]) p.set(c, filtros[c]); });
    if (filtros.movil) p.set("movilidad_propia", "true");
    if (n > 0) p.set("pagina", String(n));
    return p.toString();
  }

  async function pedir(n) {
    if (controlador) controlador.abort();
    controlador = new AbortController();
    const mia = ++solicitud;
    enCurso = true;
    limpiarEstado();
    botonMas.hidden = true;
    if (n === 0) {
      cargando.hidden = false;
      vacio.hidden = true;
    }
    try {
      const qs = consulta(n);
      const r = await fetch(`${API}/tarjetas${qs ? "?" + qs : ""}`, {
        signal: controlador.signal,
        headers: { Accept: "application/json" },
      });
      if (!r.ok) throw new Error("tarjetas");
      const datos = await r.json();
      if (mia !== solicitud) return;
      const tarjetas = Array.isArray(datos.tarjetas) ? datos.tarjetas : [];
      pagina = n;
      hayMas = Boolean(datos.hay_mas);
      if (n === 0) {
        vistas.clear();
        tarjetas.forEach((t) => vistas.add(t.id));
        tarjetero.setTarjetas(tarjetas);
      } else {
        // La paginación por desplazamiento puede repetir una tarjeta: se agrega una sola vez.
        const nuevas = tarjetas.filter((t) => !vistas.has(t.id));
        nuevas.forEach((t) => vistas.add(t.id));
        tarjetero.agregarTarjetas(nuevas);
      }
      if (n === 0 && !tarjetas.length) {
        if (hayFiltros()) mostrarEstado("Sin resultados", "Limpiar filtros", limpiarFiltros);
        else vacio.hidden = false;
      }
    } catch (e) {
      if (mia !== solicitud || (e && e.name === "AbortError")) return;
      if (n === 0) tarjetero.setTarjetas([]);
      hayMas = false;
      mostrarEstado("No pude cargar las tarjetas. Probá de nuevo.", "Reintentar", () => pedir(n));
    } finally {
      if (mia === solicitud) {
        enCurso = false;
        cargando.hidden = true;
        actualizarMas();
      }
    }
  }

  function recargar() {
    return pedir(0);
  }

  // ---------- Categorías, migas y filtros ----------

  function nodoGrupo() {
    return categorias.find((g) => g.nombre === filtros.grupo) || null;
  }

  function nodoRubro() {
    const g = nodoGrupo();
    return g && (g.rubros || []).find((r) => r.nombre === filtros.rubro) || null;
  }

  function opcionesDelNivel() {
    if (filtros.especialidad) return [];
    if (!filtros.grupo) {
      return categorias.map((g) => ({ nombre: g.nombre, alElegir: () => { filtros.grupo = g.nombre; } }));
    }
    if (!filtros.rubro) {
      const g = nodoGrupo();
      const opciones = ((g && g.rubros) || []).map((r) => ({ nombre: r.nombre, alElegir: () => { filtros.rubro = r.nombre; } }));
      if (filtros.grupo !== OTROS) opciones.push({ nombre: OTROS, alElegir: () => { filtros.rubro = OTROS; } });
      return opciones;
    }
    if (filtros.rubro === OTROS) return [];
    const r = nodoRubro();
    const opciones = ((r && r.especialidades) || []).map((e) => ({ nombre: e, alElegir: () => { filtros.especialidad = e; } }));
    opciones.push({ nombre: OTROS, alElegir: () => { filtros.especialidad = OTROS; } });
    return opciones;
  }

  function pintarNavegacion() {
    const ruta = [
      { nombre: "Todos", alIr: () => { filtros.grupo = filtros.rubro = filtros.especialidad = null; } },
    ];
    if (filtros.grupo) ruta.push({ nombre: filtros.grupo, alIr: () => { filtros.rubro = filtros.especialidad = null; } });
    if (filtros.rubro) ruta.push({ nombre: filtros.rubro, alIr: () => { filtros.especialidad = null; } });
    if (filtros.especialidad) ruta.push({ nombre: filtros.especialidad, alIr: null });

    migas.replaceChildren();
    if (ruta.length > 1) {
      ruta.forEach((paso, i) => {
        if (i > 0) migas.append(el("span", "trabajo-miga-sep", "›"));
        if (i === ruta.length - 1) {
          const actual = el("span", "trabajo-miga-actual", paso.nombre);
          actual.setAttribute("aria-current", "page");
          actual.tabIndex = -1;
          migas.append(actual);
        } else {
          migas.append(boton(paso.nombre, "trabajo-miga", () => { paso.alIr(); cambiaronFiltros(true); }));
        }
      });
    }

    subcategorias.replaceChildren();
    opcionesDelNivel().forEach((op) => {
      subcategorias.append(boton(op.nombre, "trabajo-sub", () => { op.alElegir(); cambiaronFiltros(true); }));
    });
  }

  // Los botones de filtro se arman una sola vez; después solo cambia aria-pressed,
  // así el foco no se pierde y el lector anuncia el nuevo estado.
  const botonesFiltro = [];

  function botonFiltro(texto, activo, alTocar) {
    const b = boton(texto, "trabajo-filtro", alTocar);
    b.setAttribute("aria-pressed", "false");
    botonesFiltro.push({ boton: b, activo });
    return b;
  }

  function actualizarFiltros() {
    botonesFiltro.forEach(({ boton: b, activo }) => b.setAttribute("aria-pressed", activo() ? "true" : "false"));
  }

  function pintarFiltros() {
    filtrosBotones.replaceChildren();
    const grupo = (rotulo, opciones, clave) => {
      const fila = el("div", "trabajo-filtros-fila");
      fila.setAttribute("role", "group");
      fila.setAttribute("aria-label", rotulo);
      fila.append(el("span", "trabajo-filtros-rotulo", rotulo));
      opciones.forEach((o) => {
        fila.append(botonFiltro(o, () => filtros[clave] === o, () => {
          filtros[clave] = filtros[clave] === o ? null : o;
          cambiaronFiltros();
        }));
      });
      filtrosBotones.append(fila);
    };
    grupo("Jornada", JORNADAS, "jornada");
    grupo("Modalidad", MODALIDADES, "modalidad");
    const movil = el("div", "trabajo-filtros-fila");
    movil.append(botonFiltro("Con movilidad propia", () => filtros.movil, () => {
      filtros.movil = !filtros.movil;
      cambiaronFiltros();
    }));
    filtrosBotones.append(movil);
  }

  function sincronizarUrl() {
    const p = new URLSearchParams();
    CAMPOS_URL.forEach((c) => { if (filtros[c]) p.set(c, filtros[c]); });
    if (filtros.movil) p.set("movilidad_propia", "1");
    const s = p.toString();
    try { window.history.replaceState(null, "", window.location.pathname + (s ? "?" + s : "")); } catch (e) { /* sin historial */ }
  }

  let claveNavegacion = "";

  function cambiaronFiltros(enfocar) {
    const clave = [filtros.grupo, filtros.rubro, filtros.especialidad].join("|");
    if (clave !== claveNavegacion) {
      claveNavegacion = clave;
      pintarNavegacion();
    }
    actualizarFiltros();
    sincronizarUrl();
    if (enfocar) {
      const destino = migas.querySelector(".trabajo-miga-actual") || subcategorias.querySelector("button") ||
        document.querySelector("#trabajo-filtros summary");
      if (destino) destino.focus({ preventScroll: true });
    }
    recargar();
  }

  function leerUrl() {
    const p = new URLSearchParams(window.location.search);
    CAMPOS_URL.forEach((c) => { filtros[c] = (p.get(c) || "").trim().slice(0, 100) || (c === "q" ? "" : null); });
    filtros.movil = ["1", "true"].includes((p.get("movilidad_propia") || "").toLowerCase());
    if (!filtros.grupo) filtros.rubro = filtros.especialidad = null;
    if (!filtros.rubro) filtros.especialidad = null;
    if (!JORNADAS.includes(filtros.jornada)) filtros.jornada = null;
    if (!MODALIDADES.includes(filtros.modalidad)) filtros.modalidad = null;
    buscador.value = filtros.q;
    const extra = filtros.jornada || filtros.modalidad || filtros.movil;
    const detalles = $("trabajo-filtros");
    if (extra && detalles) detalles.open = true;
  }

  async function cargarCategorias() {
    try {
      const r = await fetch(`${API}/categorias`, { headers: { Accept: "application/json" } });
      if (!r.ok) return;
      const datos = await r.json();
      if (Array.isArray(datos)) categorias = datos;
    } catch (e) { /* sin árbol: la búsqueda y los filtros siguen andando */ }
    pintarNavegacion();
  }

  // ---------- Arranque ----------

  buscador.addEventListener("input", () => {
    clearTimeout(temporizador);
    temporizador = setTimeout(() => {
      const q = buscador.value.trim();
      if (q === filtros.q) return;
      filtros.q = q;
      sincronizarUrl();
      recargar();
    }, ESPERA_BUSQUEDA);
  });

  tarjetero = window.Tarjetero.crear(contenedor, {
    renderTarjeta: crearTarjeta,
    alLlegarAlFinal: () => { if (hayMas && !enCurso) pedir(pagina + 1); },
    contador: $("trabajo-contador"),
    anterior: $("trabajo-anterior"),
    siguiente: $("trabajo-siguiente"),
  });

  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const alCambiarModo = () => setTimeout(actualizarMas, 0);
    if (mq.addEventListener) mq.addEventListener("change", alCambiarModo);
  }

  leerUrl();
  claveNavegacion = [filtros.grupo, filtros.rubro, filtros.especialidad].join("|");
  pintarNavegacion();
  pintarFiltros();
  actualizarFiltros();
  cargarCategorias();
  recargar();

  window.Trabajo = { recargar };
})();
