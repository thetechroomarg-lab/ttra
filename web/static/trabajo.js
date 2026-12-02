// Sección del laburante: dos pestañas (Busco Laburo = avisos, Busco Empleado = candidatos),
// cada una con su buscador, filtros y tarjetero (tarjetero.js), armadas por crearVista().
// Todo el texto de las tarjetas entra con textContent; los enlaces solo si son https.
(function () {
  "use strict";

  const API = "/api/trabajo";
  const OTROS = "Otros";
  const JORNADAS = ["Tiempo completo", "Medio tiempo", "Por horas", "Fines de semana", "Changas o por trabajo"];
  const MODALIDADES = ["Presencial", "Remoto", "Híbrido"];
  const ESPERA_BUSQUEDA = 300;
  const MAX_TAGS = 8;
  const DIA_MS = 24 * 60 * 60 * 1000;

  const $ = (id) => document.getElementById(id);
  if (!window.Tarjetero) return;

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

  // ---------- Tarjetas ----------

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
    // ya se validó (https://wa.me o mailto:) antes de llegar acá.
    const ventana = window.open(url, "_blank");
    if (ventana) {
      try { ventana.opener = null; } catch (e) { /* sin opener */ }
    } else {
      window.location.href = url;
    }
  }

  // canal: "whatsapp" o "mail" (este último solo en los avisos).
  async function contactar(recurso, t, canal, disparador, aviso) {
    if (disparador.disabled) return;
    disparador.disabled = true;
    aviso.textContent = "";
    const fallo = canal === "mail" ? "No pude abrir el mail. Probá de nuevo." : canal === "enlace" ? "No pude abrir el aviso. Probá de nuevo." : "No pude abrir WhatsApp. Probá de nuevo.";
    try {
      const r = await fetch(`${API}/${recurso}/${encodeURIComponent(t.id)}/contacto`, {
        method: "POST",
        headers: { Accept: "application/json" },
      });
      if (r.status === 429) {
        aviso.textContent = "Probá de nuevo en unos minutos.";
        return;
      }
      if (!r.ok) throw new Error("contacto");
      const datos = await r.json();
      const destino = datos && datos[canal];
      if (typeof destino !== "string") throw new Error("enlace");
      if (canal === "enlace") {
        if (!enlaceSeguro(destino)) throw new Error("enlace");
        abrirEnlace(destino);
      } else if (canal === "mail") {
        if (new URL(destino).protocol !== "mailto:") throw new Error("enlace");
        window.location.href = destino;
      } else {
        if (!enlaceSeguro(destino) || new URL(destino).hostname !== "wa.me") throw new Error("enlace");
        abrirEnlace(destino);
      }
    } catch (e) {
      aviso.textContent = fallo;
    } finally {
      disparador.disabled = false;
    }
  }

  async function reportar(recurso, t, aviso, disparador) {
    if (disparador.disabled) return;
    if (typeof window.TTRAConfirmar !== "function") {
      aviso.textContent = "No pude abrir el formulario de reporte. Recargá la página.";
      return;
    }
    disparador.disabled = true;
    try {
      await pedirMotivoYEnviar(recurso, t, aviso);
    } finally {
      disparador.disabled = false;
      disparador.focus();
    }
  }

  async function pedirMotivoYEnviar(recurso, t, aviso) {
    const esAviso = recurso === "avisos";
    const campo = el("textarea", "trj-motivo");
    campo.maxLength = 300;
    campo.rows = 4;
    campo.setAttribute("aria-label", "Motivo del reporte");
    const titulo = esAviso ? "Reportar aviso" : "Reportar tarjeta";
    let texto = esAviso ? "Contame qué pasa con este aviso." : "Contame qué pasa con esta tarjeta.";
    for (;;) {
      const espera = window.TTRAConfirmar({ titulo, texto, contenido: campo });
      campo.focus(); // el diálogo ya está abierto: el foco va al motivo, no a "Aceptar"
      const acepto = await espera;
      if (!acepto) return;
      const motivo = campo.value.trim();
      if (!motivo) {
        texto = "Escribí el motivo, hasta 300 caracteres.";
        continue;
      }
      try {
        const r = await fetch(`${API}/${recurso}/${encodeURIComponent(t.id)}/reportar`, {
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

  // Las tarjetas imitan una ficha de fichero: rótulos a máquina (en CSS) y renglones.
  // Una fila "RÓTULO valor" de la ficha. El contenido entra con append (texto o nodos), nunca como HTML.
  function dato(rotulo, clase, ...contenido) {
    const fila = el("div", clase ? "trj-dato " + clase : "trj-dato");
    const valor = el("dd");
    valor.append(...contenido);
    fila.append(el("dt", "trj-rotulo", rotulo), valor);
    return fila;
  }

  function lineaZona(t) {
    return dato("Zona", "trj-zona", pin(), t.zona);
  }

  // Cabecera de la ficha: rótulo chico, sello con el rubro y el título, cerrada por el renglón rojo.
  function cabecera(rotulo, sello, titulo) {
    const cab = el("div", "trj-cabecera");
    const fila = el("div", "trj-cabecera-fila");
    fila.append(el("span", "trj-rotulo", rotulo));
    if (sello) fila.append(el("p", "trj-rubro", sello));
    cab.append(fila, titulo);
    return cab;
  }

  function avisoEstado() {
    const aviso = el("p", "trj-aviso-estado");
    aviso.setAttribute("role", "status");
    return aviso;
  }

  // En el tarjetero la ficha solo informa y muestra cómo abrirla; los botones de contacto
  // viven en la ficha abierta (expandida), así un toque nunca se confunde con un arrastre.
  function pistaAbrir() {
    return el("p", "trj-abrir", "Tocá para abrir");
  }

  function crearTarjeta(t, expandida) {
    const art = el("article", "trj");
    const cuerpo = el("div", "trj-cuerpo");
    const info = el("div", "trj-info");
    art.append(cuerpo);
    info.append(cabecera("Nombre", etiquetaEspecialidad(t), el("h2", "trj-nombre", t.nombre || "")));
    const renglones = el("div", "trj-renglones");
    if (t.zona) {
      const datos = el("dl", "trj-datos");
      datos.append(lineaZona(t));
      renglones.append(datos);
    }
    if (t.descripcion) renglones.append(el("p", "trj-desc", t.descripcion));

    const tags = etiquetasDe(t.perfil);
    if (tags.length) {
      renglones.append(el("p", "trj-rotulo", "Perfil"));
      const ul = el("ul", "trj-tags");
      tags.forEach((tag, i) => ul.append(el("li", i < MAX_TAGS ? "trj-tag" : "trj-tag trj-tag-extra", tag)));
      if (tags.length > MAX_TAGS) ul.append(el("li", "trj-tag trj-tag-mas", "+" + (tags.length - MAX_TAGS)));
      renglones.append(ul);
    }
    info.append(renglones);
    if (!expandida) {
      cuerpo.append(info, pistaAbrir());
      return art;
    }

    const aviso = avisoEstado();
    const acciones = el("div", "trj-acciones");
    const wa = boton("WhatsApp", "trj-wa", () => contactar("tarjetas", t, "whatsapp", wa, aviso));
    acciones.append(wa);
    const cv = el("a", "trj-enlace", "CV");
    cv.href = `${API}/tarjetas/${encodeURIComponent(t.id)}/cv`;
    cv.target = "_blank";
    cv.rel = "noopener noreferrer";
    acciones.append(cv);
    if (enlaceSeguro(t.linkedin)) acciones.append(enlaceExterno("LinkedIn", t.linkedin, "trj-enlace"));
    if (enlaceSeguro(t.github)) acciones.append(enlaceExterno("GitHub", t.github, "trj-enlace"));
    acciones.append(boton("Reportar", "trj-reportar", (ev) => reportar("tarjetas", t, aviso, ev.currentTarget)));
    cuerpo.append(info, acciones, aviso);
    return art;
  }

  function textoVencimiento(venceEn) {
    const fecha = Date.parse(venceEn || "");
    if (!Number.isFinite(fecha)) return "";
    const dias = Math.ceil((fecha - Date.now()) / DIA_MS);
    if (dias < 1) return "";
    return dias === 1 ? "Vence en 1 día" : `Vence en ${dias} días`;
  }

  function crearTarjetaAviso(t, expandida) {
    const art = el("article", "trj trj-de-aviso");
    const cuerpo = el("div", "trj-cuerpo");
    const info = el("div", "trj-info");
    art.append(cuerpo);
    info.append(cabecera("Puesto", etiquetaEspecialidad(t), el("h2", "trj-nombre", t.puesto || "")));
    const renglones = el("div", "trj-renglones");
    const datos = el("dl", "trj-datos");
    if (t.empresa) datos.append(dato("Empresa", "trj-empresa", t.empresa));
    if (t.zona) datos.append(lineaZona(t));
    [["Sueldo", t.sueldo], ["Horario", t.horario]].forEach(([rotuloDato, valor]) => {
      if (valor) datos.append(dato(rotuloDato, "", valor));
    });
    if (datos.childElementCount) renglones.append(datos);
    const vence = textoVencimiento(t.vence_en);
    if (vence) renglones.append(el("p", "trj-vence", vence));
    info.append(renglones);
    if (!expandida) {
      cuerpo.append(info, pistaAbrir());
      return art;
    }

    const aviso = avisoEstado();
    const acciones = el("div", "trj-acciones");
    if (t.origen_url) {
      const ver = boton("Ir al aviso", "trj-wa", () => contactar("avisos", t, "enlace", ver, aviso));
      acciones.append(ver);
      if (t.origen_fuente) info.append(el("p", "trj-vence", "Publicado en " + t.origen_fuente));
    } else {
      const wa = boton("WhatsApp", "trj-wa", () => contactar("avisos", t, "whatsapp", wa, aviso));
      const mail = boton("Mail", "trj-mail", () => contactar("avisos", t, "mail", mail, aviso));
      acciones.append(wa, mail);
    }
    acciones.append(boton("Reportar", "trj-reportar", (ev) => reportar("avisos", t, aviso, ev.currentTarget)));
    cuerpo.append(info, acciones, aviso);
    return art;
  }

  // ---------- Ficha abierta: la tarjeta salta al frente en un <dialog> modal ----------
  // showModal deja el fondo inert (sin clics, sin rueda, sin teclas) y el ::backdrop lo blurea.
  // Se cierra solo con "Cerrar" o Escape: tocar afuera no la cierra (regla de los paneles flotantes).

  const DURACION_FICHA = 280;
  let fichaAbierta = null;

  function sinMovimiento() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // FLIP: la ficha arranca encima de la tarjeta tocada y viaja (escala + traslado) hasta el centro.
  // Al cerrar hace el camino inverso. Con movimiento reducido es solo un fundido.
  function animarFicha(ficha, origen, abriendo) {
    if (!ficha.animate) return Promise.resolve();
    let cuadros = [{ opacity: 0 }, { opacity: 1 }];
    const quieto = sinMovimiento();
    if (!quieto && origen && origen.isConnected) {
      const a = origen.getBoundingClientRect();
      const b = ficha.getBoundingClientRect();
      if (a.width && b.width) {
        const dx = a.left + a.width / 2 - (b.left + b.width / 2);
        const dy = a.top + a.height / 2 - (b.top + b.height / 2);
        cuadros = [
          { transform: `translate(${dx}px, ${dy}px) scale(${a.width / b.width})`, opacity: 0.5 },
          { transform: "none", opacity: 1 },
        ];
      }
    }
    if (!abriendo) cuadros.reverse();
    const anim = ficha.animate(cuadros, {
      duration: quieto ? 150 : DURACION_FICHA,
      easing: abriendo ? "cubic-bezier(.2, .8, .2, 1)" : "cubic-bezier(.4, 0, .8, .4)",
      fill: abriendo ? "none" : "forwards",
    });
    return anim.finished.catch(() => {});
  }

  function abrirFicha(t, render, origen, respaldo) {
    if (fichaAbierta || !t) return;
    const dialogo = el("dialog", "trj-pop");
    const ficha = render(t, true);
    ficha.classList.add("trj-expandida");
    const titulo = ficha.querySelector(".trj-nombre");
    if (titulo) {
      titulo.id = "trj-pop-titulo";
      dialogo.setAttribute("aria-labelledby", titulo.id);
    }
    const pie = el("div", "trj-pop-pie");
    const cerrarBoton = boton("Cerrar", "trj-pop-cerrar", () => cerrar());
    pie.append(cerrarBoton);
    dialogo.append(ficha, pie);

    let cerrando = false;
    async function cerrar() {
      if (cerrando) return;
      cerrando = true;
      await animarFicha(ficha, origen, false);
      if (dialogo.open) dialogo.close();
    }
    // Escape cierra (no hay nada escrito que perder), con la misma animación que "Cerrar".
    dialogo.addEventListener("cancel", (ev) => {
      ev.preventDefault();
      cerrar();
    });
    dialogo.addEventListener("close", () => {
      dialogo.remove();
      fichaAbierta = null;
      document.dispatchEvent(new Event("ttra:overlay-change"));
      const foco = origen && origen.isConnected && !origen.inert ? origen : respaldo;
      if (foco) foco.focus({ preventScroll: true });
    });

    document.body.append(dialogo);
    fichaAbierta = dialogo;
    // Se bloquea el scroll antes de que el foco nativo del diálogo pueda mover la página.
    dialogo.dataset.opening = "";
    document.dispatchEvent(new Event("ttra:overlay-change"));
    dialogo.showModal();
    delete dialogo.dataset.opening;
    cerrarBoton.focus();
    animarFicha(ficha, origen, true);
  }

  // ---------- Árbol de categorías (uno solo para las dos pestañas) ----------

  let categorias = [];
  let pedidoCategorias = null;

  function cargarCategorias() {
    if (!pedidoCategorias) {
      pedidoCategorias = (async () => {
        try {
          const r = await fetch(`${API}/categorias`, { headers: { Accept: "application/json" } });
          if (!r.ok) return;
          const datos = await r.json();
          if (Array.isArray(datos)) categorias = datos;
        } catch (e) { /* sin árbol: la búsqueda y los filtros siguen andando */ }
      })();
    }
    return pedidoCategorias;
  }

  // ---------- Vista: buscador + pills + tarjetero de una pestaña ----------

  // config.camposUrl: filtro -> parámetro de la query string de la página.
  // A la API siempre se le pasa el nombre del filtro (q, grupo, rubro, ...).
  function crearVista(config) {
    const ids = config.ids;
    const buscador = $(ids.buscador);
    const migas = $(ids.migas);
    const subcategorias = $(ids.subcategorias);
    const contenedor = $(ids.tarjetero);
    const cargando = $(ids.cargando);
    const vacio = $(ids.vacio);
    const estado = $(ids.estado);
    const filtrosBotones = config.conFiltrosExtra ? $(ids.filtrosBotones) : null;
    const detalles = config.conFiltrosExtra ? $(ids.filtros) : null;
    const campos = Object.keys(config.camposUrl);
    const textos = config.textos;
    if (!contenedor || !buscador) return null;

    const filtros = { q: "", grupo: null, rubro: null, especialidad: null, jornada: null, modalidad: null, movil: false };
    let pagina = 0;
    let hayMas = false;
    let enCurso = false;
    let solicitud = 0;
    let controlador = null;
    let tarjetero = null;
    let temporizador = null;
    let iniciada = false;
    const vistas = new Set();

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

    const botonMas = boton(textos.mas, "trabajo-mas", () => pedir(pagina + 1));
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
      campos.forEach((c) => { if (filtros[c]) p.set(c, filtros[c]); });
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
        const r = await fetch(`${API}/${config.endpoint}${qs ? "?" + qs : ""}`, {
          signal: controlador.signal,
          headers: { Accept: "application/json" },
        });
        if (!r.ok) throw new Error(config.endpoint);
        const datos = await r.json();
        if (mia !== solicitud) return;
        const tarjetas = Array.isArray(datos[config.claveLista]) ? datos[config.claveLista] : [];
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
        tarjetero.setTotalReal(datos.total);
        if (n === 0 && !tarjetas.length) {
          if (hayFiltros()) mostrarEstado("Sin resultados", "Limpiar filtros", limpiarFiltros);
          else vacio.hidden = false;
        }
      } catch (e) {
        if (mia !== solicitud || (e && e.name === "AbortError")) return;
        if (n === 0) tarjetero.setTarjetas([]);
        hayMas = false;
        mostrarEstado(textos.error, "Reintentar", () => pedir(n));
      } finally {
        if (mia === solicitud) {
          enCurso = false;
          cargando.hidden = true;
          actualizarMas();
        }
      }
    }

    function recargar() {
      // Si la pestaña todavía no se abrió, no hay nada que recargar: carga fresca al mostrarla.
      return iniciada ? pedir(0) : Promise.resolve();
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
      if (!filtrosBotones) return;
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

    // Solo toca los parámetros de esta vista: los de la otra pestaña y el hash quedan como están.
    function sincronizarUrl() {
      const p = new URLSearchParams(window.location.search);
      campos.forEach((c) => {
        if (filtros[c]) p.set(config.camposUrl[c], filtros[c]);
        else p.delete(config.camposUrl[c]);
      });
      if (config.conFiltrosExtra) {
        if (filtros.movil) p.set("movilidad_propia", "1");
        else p.delete("movilidad_propia");
      }
      const s = p.toString();
      try {
        window.history.replaceState(null, "", window.location.pathname + (s ? "?" + s : "") + window.location.hash);
      } catch (e) { /* sin historial */ }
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
          (detalles && detalles.querySelector("summary"));
        if (destino) destino.focus({ preventScroll: true });
      }
      pedir(0);
    }

    function leerUrl() {
      const p = new URLSearchParams(window.location.search);
      campos.forEach((c) => { filtros[c] = (p.get(config.camposUrl[c]) || "").trim().slice(0, 100) || (c === "q" ? "" : null); });
      if (!filtros.grupo) filtros.rubro = filtros.especialidad = null;
      if (!filtros.rubro) filtros.especialidad = null;
      if (config.conFiltrosExtra) {
        filtros.movil = ["1", "true"].includes((p.get("movilidad_propia") || "").toLowerCase());
        if (!JORNADAS.includes(filtros.jornada)) filtros.jornada = null;
        if (!MODALIDADES.includes(filtros.modalidad)) filtros.modalidad = null;
        if ((filtros.jornada || filtros.modalidad || filtros.movil) && detalles) detalles.open = true;
      }
      buscador.value = filtros.q;
    }

    // ---------- Arranque (la primera vez que se muestra la pestaña) ----------

    function activar() {
      if (iniciada) return;
      iniciada = true;

      buscador.addEventListener("input", () => {
        clearTimeout(temporizador);
        temporizador = setTimeout(() => {
          const q = buscador.value.trim();
          if (q === filtros.q) return;
          filtros.q = q;
          sincronizarUrl();
          pedir(0);
        }, ESPERA_BUSQUEDA);
      });

      tarjetero = window.Tarjetero.crear(contenedor, {
        renderTarjeta: config.renderTarjeta,
        alLlegarAlFinal: () => { if (hayMas && !enCurso) pedir(pagina + 1); },
        contador: $(ids.contador),
        alAbrir: (i, tarjeta, dato) => abrirFicha(dato, config.renderTarjeta, tarjeta, contenedor),
      });
      contenedor.setAttribute("aria-label", textos.region);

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
      cargarCategorias().then(pintarNavegacion);
      pedir(0);
    }

    return { activar, recargar };
  }

  // ---------- Las dos vistas ----------

  const vistaAvisos = crearVista({
    tipo: "avisos",
    endpoint: "avisos",
    claveLista: "avisos",
    renderTarjeta: crearTarjetaAviso,
    camposUrl: { q: "l_q", grupo: "l_grupo", rubro: "l_rubro", especialidad: "l_especialidad" },
    conFiltrosExtra: false,
    ids: {
      buscador: "trabajo-buscador-laburo", migas: "trabajo-migas-laburo", subcategorias: "trabajo-subcategorias-laburo",
      tarjetero: "trabajo-tarjetero-laburo", cargando: "trabajo-cargando-laburo", vacio: "trabajo-vacio-laburo",
      estado: "trabajo-estado-laburo", contador: "trabajo-contador-laburo",
    },
    textos: {
      mas: "Ver más avisos",
      error: "No pude cargar los avisos. Probá de nuevo.",
      region: "Avisos de empleo",
    },
  });

  const vistaCandidatos = crearVista({
    tipo: "candidatos",
    endpoint: "tarjetas",
    claveLista: "tarjetas",
    renderTarjeta: crearTarjeta,
    camposUrl: { q: "q", grupo: "grupo", rubro: "rubro", especialidad: "especialidad", jornada: "jornada", modalidad: "modalidad" },
    conFiltrosExtra: true,
    ids: {
      buscador: "trabajo-buscador", migas: "trabajo-migas", subcategorias: "trabajo-subcategorias",
      tarjetero: "trabajo-tarjetero", cargando: "trabajo-cargando", vacio: "trabajo-vacio",
      estado: "trabajo-estado", contador: "trabajo-contador",
      filtros: "trabajo-filtros", filtrosBotones: "trabajo-filtros-botones",
    },
    textos: {
      mas: "Ver más tarjetas",
      error: "No pude cargar las tarjetas. Probá de nuevo.",
      region: "Tarjetas de personas que buscan trabajo",
    },
  });

  // ---------- Pestañas ----------

  const PESTAÑAS = {
    laburo: { tab: $("tab-laburo"), panel: $("panel-laburo"), vista: vistaAvisos },
    empleado: { tab: $("tab-empleado"), panel: $("panel-empleado"), vista: vistaCandidatos },
  };
  const ORDEN = ["laburo", "empleado"];

  function activarPestaña(nombre, enfocar) {
    if (!PESTAÑAS[nombre]) nombre = "laburo";
    ORDEN.forEach((n) => {
      const { tab, panel } = PESTAÑAS[n];
      if (!tab || !panel) return;
      const activa = n === nombre;
      tab.setAttribute("aria-selected", activa ? "true" : "false");
      tab.tabIndex = activa ? 0 : -1;
      panel.hidden = !activa;
    });
    if (window.location.hash !== "#" + nombre) {
      try {
        window.history.replaceState(null, "", window.location.pathname + window.location.search + "#" + nombre);
      } catch (e) { /* sin historial */ }
    }
    const { tab, vista } = PESTAÑAS[nombre];
    if (vista) vista.activar();
    if (enfocar && tab) tab.focus();
  }

  ORDEN.forEach((n, i) => {
    const { tab } = PESTAÑAS[n];
    if (!tab) return;
    tab.addEventListener("click", () => activarPestaña(n));
    tab.addEventListener("keydown", (ev) => {
      let destino = null;
      if (ev.key === "ArrowRight") destino = ORDEN[(i + 1) % ORDEN.length];
      else if (ev.key === "ArrowLeft") destino = ORDEN[(i - 1 + ORDEN.length) % ORDEN.length];
      else if (ev.key === "Home") destino = ORDEN[0];
      else if (ev.key === "End") destino = ORDEN[ORDEN.length - 1];
      if (!destino) return;
      ev.preventDefault();
      activarPestaña(destino, true);
    });
  });

  window.addEventListener("hashchange", () => activarPestaña(window.location.hash.slice(1)));

  function recargar(tipo) {
    const vista = tipo === "avisos" ? vistaAvisos : vistaCandidatos;
    return vista ? vista.recargar() : Promise.resolve();
  }

  activarPestaña(window.location.hash.slice(1));

  window.Trabajo = Object.assign(window.Trabajo || {}, { recargar, activarPestaña });

  // Crear un aviso pide cuenta; si ya hay, abre el panel (lo agrega la tarea de avisos).
  const botonAviso = document.getElementById("trabajo-crear-aviso");
  if (botonAviso) {
    botonAviso.addEventListener("click", async () => {
      if (!(await window.TrabajoSesion.asegurar(botonAviso, { tab: "empleado", accion: "crear-aviso" }))) return;
      if (window.Trabajo.abrirAviso) window.Trabajo.abrirAviso();
    });
  }
})();
