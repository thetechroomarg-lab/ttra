// Sección del laburante: publicar, editar y gestionar la propia tarjeta.
// Panel flotante (<dialog> modal) con el mismo formato que los diálogos del sitio;
// no se cierra con Escape ni tocando afuera, solo con ✕ o con sus botones.
// Todo el texto entra con textContent; el CV nunca se lee en el navegador.
(function () {
  "use strict";

  const API = "/api/trabajo";
  const OTROS = "Otros";
  const TECNOLOGIA = "Tecnología y software";
  const CV_MAX_BYTES = 5000000;
  const URL_MAX = 300;
  const TELEFONO_MAX = 13;
  const ERROR_TELEFONO = "Poné el código de área y el número, sin 0 ni 15. Ejemplo: 3513017015.";
  const PASOS = 5;
  const CONSENTIMIENTO = "Mi teléfono y mi CV quedan públicos. Los puedo borrar cuando quiera.";
  const ROTULO_PUBLICAR = "Publicar mi tarjeta";
  const ROTULO_CARGAR = "Cargar datos";
  const TITULO_SIN_TARJETA = "Cargá tus datos así alguien puede darte laburo";
  const TITULO_CON_TARJETA = "Tus datos ya están cargados. Mirá cómo se ven o editalos.";
  const ROTULO_MI_TARJETA = "Mi tarjeta";
  const ERROR_RED = "No pude conectarme. Probá de nuevo en un momento.";

  const boton = document.getElementById("trabajo-publicar");
  const titulo = document.getElementById("trabajo-cta-titulo");
  if (!boton) return;

  let tarjeta = null;
  let prefill = { nombre: "", telefono: "" };
  let sesion = null;
  let categorias = null;
  let preguntas = null;
  let ocupado = false;
  let abierto = false;

  function el(etiqueta, clase, texto) {
    const nodo = document.createElement(etiqueta);
    if (clase) nodo.className = clase;
    if (texto !== undefined) nodo.textContent = texto;
    return nodo;
  }

  function boton_(texto, clase, alTocar) {
    const b = el("button", clase, texto);
    b.type = "button";
    if (alTocar) b.addEventListener("click", alTocar);
    return b;
  }

  async function pedir(url, opciones) {
    try {
      const r = await fetch(url, Object.assign({ credentials: "same-origin", headers: { Accept: "application/json" } }, opciones));
      let cuerpo = null;
      try { cuerpo = await r.json(); } catch { cuerpo = null; }
      return { ok: r.ok, estado: r.status, cuerpo };
    } catch {
      return { ok: false, estado: 0, cuerpo: null };
    }
  }

  function mensajeDe(r, general) {
    return (r.cuerpo && typeof r.cuerpo.error === "string" && r.cuerpo.error) || (r.estado === 0 ? ERROR_RED : general);
  }

  function rotuloBoton() {
    boton.textContent = tarjeta ? ROTULO_MI_TARJETA : ROTULO_CARGAR;
    if (titulo) titulo.textContent = tarjeta ? TITULO_CON_TARJETA : TITULO_SIN_TARJETA;
  }

  async function cargarMiTarjeta() {
    const r = await pedir(`${API}/mi-tarjeta`);
    if (r.estado === 401) { sesion = false; tarjeta = null; }
    else if (r.ok && r.cuerpo) {
      sesion = true;
      tarjeta = r.cuerpo.tarjeta || null;
      prefill = Object.assign({ nombre: "", telefono: "" }, r.cuerpo.prefill || {});
    }
    rotuloBoton();
    return r;
  }

  async function cargarDatos() {
    if (categorias && preguntas) return true;
    const [c, q] = await Promise.all([pedir(`${API}/categorias`), pedir(`${API}/formulario`)]);
    if (!c.ok || !q.ok || !Array.isArray(c.cuerpo) || !q.cuerpo || !Array.isArray(q.cuerpo.preguntas)) return false;
    categorias = c.cuerpo;
    preguntas = q.cuerpo.preguntas;
    return true;
  }

  const INTENCION_CARGAR = { tab: "laburo", accion: "cargar" };
  function pedirCuenta() { return window.TrabajoSesion.asegurar(boton, INTENCION_CARGAR); }

  // Devuelve true si hay sesión; si no, abre el modal de login (o avisa si no hay red).
  async function asegurarSesion() {
    if (sesion === true) return true;
    if (!(await pedirCuenta())) return false;
    const r = await cargarMiTarjeta();
    if (r.estado === 401) { await pedirCuenta(); return false; }
    if (sesion !== true) { await window.TTRAAviso({ titulo: "No pude abrir tu tarjeta", texto: mensajeDe(r, "Probá de nuevo en un momento.") }); return false; }
    return true;
  }

  const soloDigitos = (valor) => String(valor || "").replace(/\D/g, "").slice(0, TELEFONO_MAX);

  // Igual que validar_datos del servidor: saca 549 (13 dígitos), 54 (12) o el 0 de área (11).
  // Mismo límite que "Mis publicaciones" del perfil: vencida cuando ya pasó vence_en.
  function tarjetaVencida(venceEn, ahora) {
    const vence = Date.parse(venceEn);
    return !Number.isNaN(vence) && vence - ahora <= 0;
  }

  function normalizarTelefono(valor) {
    let d = String(valor || "").replace(/\D/g, "");
    if (d.startsWith("549") && d.length === 13) d = d.slice(3);
    else if (d.startsWith("54") && d.length === 12) d = d.slice(2);
    // El autofill da "0351 301-7015": con 11 dígitos y un 0 adelante se descarta ese 0 (igual que el servidor).
    else if (d.length === 11 && d.startsWith("0")) d = d.slice(1);
    return d;
  }

  function rutaTexto(d) {
    const camino = [d.grupo, d.rubro, d.especialidad].filter(Boolean).join(" › ");
    return d.otros_texto ? `${camino}: ${d.otros_texto}` : camino;
  }

  // ---------- Panel ----------

  // volverA: el botón que recibe el foco al cerrar (por defecto, el de la tarjeta).
  function crearPanel(volverA) {
    const dialog = el("dialog", "ttra-oferta-cargador ttra-dialogo tp-panel");
    dialog.setAttribute("aria-labelledby", "tp-titulo");
    const cab = el("div", "tp-cab");
    const textos = el("div", "tp-cab-textos");
    textos.setAttribute("aria-live", "polite");
    textos.setAttribute("aria-atomic", "true");
    const etiqueta = el("p", "ttra-oferta-cargador-etiqueta tp-etiqueta");
    const titulo = el("h2");
    titulo.id = "tp-titulo";
    titulo.tabIndex = -1;
    textos.append(etiqueta, titulo);
    const cerrar = boton_("✕", "tp-cerrar");
    cerrar.setAttribute("aria-label", "Cerrar");
    cab.append(textos, cerrar);
    const error = el("div", "tp-error");
    error.setAttribute("role", "alert");
    error.hidden = true;
    const forma = el("form", "tp-forma");
    forma.noValidate = true;
    const cuerpo = el("div", "tp-cuerpo");
    const pie = el("div", "ttra-oferta-cargador-acciones tp-pie");
    forma.append(cuerpo, pie);
    dialog.append(cab, error, forma);

    const panel = {
      dialog, etiqueta, titulo, error, forma, cuerpo, pie, cerrarBtn: cerrar,
      sinGuardar: () => false,
      bloqueado: () => false,
      cerrando: false,
      alEnviar: null,
      mostrarError(texto, rotuloAccion, accion) {
        error.replaceChildren();
        if (texto) error.append(el("span", "", texto));
        if (texto && accion) error.append(boton_(rotuloAccion, "tp-error-accion", accion));
        error.hidden = !texto;
      },
      cerrar() {
        if (!dialog.isConnected) return;
        panel.cerrando = true;
        dialog.close();
        dialog.remove();
        abierto = false;
        (volverA || boton).focus();
      },
    };
    // Escape no cierra y tocar afuera tampoco: solo ✕ y los botones del panel.
    // Chrome solo respeta preventDefault en "cancel" una vez por activación: se frena
    // también la tecla y, si el diálogo igual se cierra por afuera, se vuelve a abrir.
    dialog.addEventListener("cancel", (evento) => evento.preventDefault());
    dialog.addEventListener("keydown", (evento) => { if (evento.key === "Escape") evento.preventDefault(); }, true);
    dialog.addEventListener("close", () => {
      if (panel.cerrando) return;
      if (dialog.isConnected) dialog.showModal();
      else abierto = false;
    });
    cerrar.addEventListener("click", async () => {
      if (panel.bloqueado()) return;
      if (panel.sinGuardar()) {
        const salir = await window.TTRAConfirmar({ titulo: "¿Salís sin guardar?", texto: "Lo que cargaste se pierde." });
        if (!salir) return;
      }
      panel.cerrar();
    });
    forma.addEventListener("submit", (evento) => {
      evento.preventDefault();
      if (panel.alEnviar) panel.alEnviar();
    });
    return panel;
  }

  function enfocarPrimero(panel) {
    // Con el dedo, enfocar un campo abre el teclado en pantalla sobre el panel en cada paso: ahí el foco va al título.
    const tactil = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
    const primero = tactil ? null : panel.cuerpo.querySelector("input:not([type=hidden]), textarea, [role=radio][tabindex='0'], button");
    (primero || panel.titulo).focus?.();
    panel.cuerpo.scrollTop = 0;
  }

  // ---------- Campos y errores (también los usa trabajo-avisos.js) ----------

  // Errores en línea: aria-invalid + aria-describedby apuntando al mensaje.
  function ponerError(elemento, nodoError, texto) {
    nodoError.textContent = texto;
    nodoError.hidden = false;
    elemento.setAttribute("aria-invalid", "true");
    elemento.setAttribute("aria-describedby", [elemento.dataset.ayudaId, nodoError.id].filter(Boolean).join(" "));
  }
  function quitarError(elemento, nodoError) {
    nodoError.textContent = "";
    nodoError.hidden = true;
    elemento.removeAttribute("aria-invalid");
    if (elemento.dataset.ayudaId) elemento.setAttribute("aria-describedby", elemento.dataset.ayudaId);
    else elemento.removeAttribute("aria-describedby");
  }
  // Aplica los fallos y lleva el foco al primero. Devuelve true si no hubo ninguno.
  function chequear(fallos) {
    fallos.forEach(({ elemento, error, texto }) => ponerError(elemento, error, texto));
    if (fallos.length) fallos[0].elemento.focus();
    return fallos.length === 0;
  }

  // Campo de texto con etiqueta, ayuda, contador y error en línea. alTocar avisa que hubo cambios.
  function campoPanel(objeto, clave, { id, etiqueta, ayuda, max, tipo = "text", multilinea, obligatorio, modo, autocompletar, digitos }, alTocar) {
    const caja = el("div", "tp-campo");
    const rotulo = el("label", "tp-rotulo", obligatorio ? `${etiqueta} (obligatorio)` : etiqueta);
    rotulo.htmlFor = id;
    const entrada = multilinea ? el("textarea", "tp-entrada") : el("input", "tp-entrada");
    if (!multilinea) entrada.type = tipo;
    if (multilinea) entrada.rows = 4;
    entrada.id = id;
    entrada.value = objeto[clave] || "";
    if (max && !digitos) entrada.maxLength = max;
    if (modo) entrada.inputMode = modo;
    if (autocompletar) entrada.autocomplete = autocompletar;
    if (digitos) {
      entrada.inputMode = "numeric";
      entrada.pattern = "[0-9]*";
      entrada.maxLength = TELEFONO_MAX;
      entrada.value = soloDigitos(objeto[clave]);
      objeto[clave] = entrada.value;
      // Deja pasar solo dígitos; pegar y soltar se limpian aparte.
      entrada.addEventListener("beforeinput", (e) => {
        if (e.inputType === "insertText" && e.data && /\D/.test(e.data)) e.preventDefault();
      });
      const insertar = (texto) => {
        const limpio = soloDigitos(texto);
        if (limpio) entrada.setRangeText(limpio, entrada.selectionStart, entrada.selectionEnd, "end");
        entrada.dispatchEvent(new Event("input", { bubbles: true }));
      };
      entrada.addEventListener("paste", (e) => { e.preventDefault(); insertar(e.clipboardData && e.clipboardData.getData("text")); });
      entrada.addEventListener("drop", (e) => { e.preventDefault(); insertar(e.dataTransfer && e.dataTransfer.getData("text")); });
      entrada.addEventListener("input", () => {
        const pos = entrada.selectionStart ?? entrada.value.length;
        const antes = entrada.value.slice(0, pos).replace(/\D/g, "").length;
        const limpio = soloDigitos(entrada.value);
        if (limpio !== entrada.value) {
          entrada.value = limpio;
          const nueva = Math.min(antes, limpio.length);
          entrada.setSelectionRange(nueva, nueva);
        }
      }, true);
    }
    caja.append(rotulo);
    if (ayuda) {
      const a = el("p", "tp-ayuda", ayuda);
      a.id = `${id}-ayuda`;
      entrada.dataset.ayudaId = a.id;
      entrada.setAttribute("aria-describedby", a.id);
      caja.append(a);
    }
    caja.append(entrada);
    const pie = el("div", "tp-campo-pie");
    const error = el("p", "tp-campo-error");
    error.id = `${id}-error`;
    error.hidden = true;
    pie.append(error);
    let contador = null;
    if (max) {
      contador = el("span", "tp-contador");
      pie.append(contador);
    }
    caja.append(pie);
    const contar = () => { if (contador) contador.textContent = `${entrada.value.length}/${max}`; };
    contar();
    entrada.addEventListener("input", () => {
      objeto[clave] = entrada.value;
      if (alTocar) alTocar();
      contar();
      if (!error.hidden) quitarError(entrada, error);
    });
    return { caja, entrada, error };
  }

  // ---------- Rubro en cascada: grupo › rubro › especialidad (también lo usa trabajo-avisos.js) ----------

  // En qué nivel está la ruta de f: "grupo", "rubro", "especialidad" o "completo".
  function nivelRuta(f) {
    if (!f.grupo) return "grupo";
    if (f.grupo === OTROS) return "completo";
    if (!f.rubro) return "rubro";
    if (f.rubro === OTROS) return "completo";
    if (!f.especialidad) return "especialidad";
    return "completo";
  }

  // Las opciones del nivel actual, con "Otros" siempre al final (los grupos van como vienen).
  function opcionesRuta(f, categorias) {
    const n = nivelRuta(f);
    if (n === "completo") return [];
    if (n === "grupo") return categorias.map((g) => g.nombre);
    const g = categorias.find((x) => x.nombre === f.grupo);
    let lista = g ? g.rubros.map((r) => r.nombre) : [];
    if (n === "especialidad") {
      const r = g && g.rubros.find((x) => x.nombre === f.rubro);
      lista = r ? r.especialidades : [];
    }
    return [...lista.filter((x) => x !== OTROS), OTROS];
  }

  // Aplica la opción elegida en el nivel n y limpia lo que cuelga de él.
  function elegirRuta(f, n, nombre) {
    f.otros_texto = "";
    if (n === "grupo") { f.grupo = nombre; f.rubro = ""; f.especialidad = ""; }
    else if (n === "rubro") { f.rubro = nombre; f.especialidad = ""; }
    else f.especialidad = nombre;
  }

  // Botones del nivel actual; al tocar uno se aplica y se avisa con alElegir.
  function botonesRuta(f, categorias, alElegir) {
    const n = nivelRuta(f);
    const caja = el("div", "tp-opciones");
    opcionesRuta(f, categorias).forEach((nombre) => {
      caja.append(boton_(nombre, "tp-opcion", () => {
        elegirRuta(f, n, nombre);
        alElegir();
      }));
    });
    return caja;
  }

  // ---------- Formulario por pasos ----------

  function datosIniciales(editando) {
    const t = editando && tarjeta ? tarjeta : {};
    const perfil = t.perfil && typeof t.perfil === "object" ? JSON.parse(JSON.stringify(t.perfil)) : {};
    return {
      grupo: t.grupo || "", rubro: t.rubro || "", especialidad: t.especialidad || "", otros_texto: t.otros_texto || "",
      nombre: t.nombre || prefill.nombre || "", telefono: soloDigitos(prefill.telefono), zona: t.zona || "", descripcion: t.descripcion || "",
      linkedin: t.linkedin || "", github: t.github || "", respuestas: perfil, consentimiento: false, cv: null,
    };
  }

  function mostrarFormulario(panel, editando) {
    const f = datosIniciales(editando);
    if (editando && tarjeta && tarjeta.telefono) f.telefono = soloDigitos(tarjeta.telefono);
    const secciones = [...new Set(preguntas.map((p) => p.seccion))];
    let paso = 1;
    let sub = 0;
    let sucio = false;
    let enviando = false;
    let validar = () => true;
    panel.dialog.classList.remove("tp-gestion");
    panel.dialog.classList.add("tp-fijo");
    panel.sinGuardar = () => sucio;
    panel.bloqueado = () => enviando;

    const tocar = () => { sucio = true; };
    const esTecnologia = () => f.grupo === TECNOLOGIA;

    const nivel = () => nivelRuta(f);

    const campo = (objeto, clave, opciones) => campoPanel(objeto, clave, opciones, tocar);

    // ----- Paso 1: rubro -----
    function pasoRubro() {
      const n = nivel();
      const cuerpo = panel.cuerpo;
      if (n !== "completo") {
        const camino = [f.grupo, f.rubro].filter(Boolean).join(" › ");
        if (camino) cuerpo.append(el("p", "tp-ruta", camino));
        cuerpo.append(botonesRuta(f, categorias, () => { tocar(); render(); }));
        validar = () => false;
        return n === "grupo" ? "¿A qué te dedicás?" : n === "rubro" ? "¿En qué rubro?" : "¿Qué especialidad?";
      }
      cuerpo.append(el("p", "tp-ruta tp-ruta-final", [f.grupo, f.rubro, f.especialidad].filter(Boolean).join(" › ")));
      const hayOtros = f.grupo === OTROS || f.rubro === OTROS || f.especialidad === OTROS;
      if (hayOtros) {
        const c = campo(f, "otros_texto", { id: "tp-otros", etiqueta: "Contame qué hacés", ayuda: "Con pocas palabras, por ejemplo: armado de stands.", max: 60, obligatorio: true });
        cuerpo.append(c.caja);
        validar = () => chequear(f.otros_texto.trim() ? [] : [{ elemento: c.entrada, error: c.error, texto: "Contame qué hacés." }]);
      } else {
        cuerpo.append(el("p", "tp-ayuda", "Si querés elegir otro, tocá Atrás."));
        validar = () => true;
      }
      return "Tu rubro";
    }

    // ----- Paso 2: datos -----
    function pasoDatos() {
      const nombre = campo(f, "nombre", { id: "tp-nombre", etiqueta: "Nombre", max: 80, obligatorio: true, autocompletar: "name" });
      const tel = campo(f, "telefono", { id: "tp-telefono", etiqueta: "Teléfono", ayuda: "Solo números, sin 0 ni 15. Se usa para el botón de WhatsApp: lo ve quien lo toque.", type: "tel", tipo: "tel", modo: "numeric", digitos: true, obligatorio: true, autocompletar: "tel-national" });
      const zona = campo(f, "zona", { id: "tp-zona", etiqueta: "Zona", ayuda: "Barrio o ciudad", max: 80, obligatorio: true });
      const desc = campo(f, "descripcion", { id: "tp-descripcion", etiqueta: "Descripción", ayuda: "Contá qué sabés hacer y qué buscás.", max: 400, multilinea: true, obligatorio: true });
      panel.cuerpo.append(nombre.caja, tel.caja, zona.caja, desc.caja);
      validar = () => {
        const fallos = [];
        if (!f.nombre.trim()) fallos.push({ elemento: nombre.entrada, error: nombre.error, texto: "Falta tu nombre." });
        if (normalizarTelefono(f.telefono).length !== 10) fallos.push({ elemento: tel.entrada, error: tel.error, texto: ERROR_TELEFONO });
        if (!f.zona.trim()) fallos.push({ elemento: zona.entrada, error: zona.error, texto: "Falta tu zona." });
        if (!f.descripcion.trim()) fallos.push({ elemento: desc.entrada, error: desc.error, texto: "Contá algo sobre vos." });
        return chequear(fallos);
      };
      return "Tus datos";
    }

    // ----- Paso 3: planilla (una sección por subpaso) -----
    function preguntaUna(p, grupo) {
      const botones = [];
      const sincronizar = () => {
        const actual = f.respuestas[p.id];
        botones.forEach((b, i) => {
          const activo = b.dataset.valor === actual;
          b.setAttribute("aria-checked", activo ? "true" : "false");
          b.tabIndex = activo || (!actual && i === 0) ? 0 : -1;
        });
      };
      p.opciones.forEach((opcion, i) => {
        const b = boton_(opcion, "tp-opcion");
        b.setAttribute("role", "radio");
        b.dataset.valor = opcion;
        const elegir = () => {
          tocar();
          if (f.respuestas[p.id] === opcion && !p.obligatoria) delete f.respuestas[p.id];
          else f.respuestas[p.id] = opcion;
          sincronizar();
          grupo.dispatchEvent(new CustomEvent("tp-cambio"));
        };
        b.addEventListener("click", elegir);
        b.addEventListener("keydown", (e) => {
          const paso_ = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
          if (!paso_) return;
          e.preventDefault();
          const siguiente = botones[(i + paso_ + botones.length) % botones.length];
          siguiente.focus();
          siguiente.click();
        });
        botones.push(b);
        grupo.append(b);
      });
      sincronizar();
    }

    function preguntaVarias(p, grupo) {
      p.opciones.forEach((opcion) => {
        const b = boton_(opcion, "tp-opcion");
        const activa = () => Array.isArray(f.respuestas[p.id]) && f.respuestas[p.id].includes(opcion);
        b.setAttribute("aria-pressed", activa() ? "true" : "false");
        b.addEventListener("click", () => {
          tocar();
          const actuales = Array.isArray(f.respuestas[p.id]) ? f.respuestas[p.id] : [];
          f.respuestas[p.id] = activa() ? actuales.filter((x) => x !== opcion) : [...actuales, opcion];
          b.setAttribute("aria-pressed", activa() ? "true" : "false");
          grupo.dispatchEvent(new CustomEvent("tp-cambio"));
        });
        grupo.append(b);
      });
    }

    function pasoPlanilla() {
      const seccion = secciones[sub];
      const lista = preguntas.filter((p) => p.seccion === seccion);
      const obligatorias = [];
      lista.forEach((p) => {
        if (p.tipo === "texto") {
          const c = campo(f.respuestas, p.id, { id: `tp-r-${p.id}`, etiqueta: p.etiqueta + (p.obligatoria ? " (obligatoria)" : ""), ayuda: p.ayuda || undefined, max: p.max });
          panel.cuerpo.append(c.caja);
          if (p.obligatoria) obligatorias.push({ p, elemento: c.entrada, error: c.error, vacio: () => !String(f.respuestas[p.id] || "").trim(), texto: "Esta respuesta es obligatoria." });
          return;
        }
        const caja = el("div", "tp-pregunta");
        const rotulo = el("p", "tp-rotulo", p.etiqueta + (p.obligatoria ? " (obligatoria)" : ""));
        rotulo.id = `tp-q-${p.id}`;
        caja.append(rotulo);
        const grupo = el("div", "tp-opciones");
        grupo.setAttribute("role", p.tipo === "una" ? "radiogroup" : "group");
        grupo.setAttribute("aria-labelledby", rotulo.id);
        if (p.ayuda) {
          const a = el("p", "tp-ayuda", p.ayuda);
          a.id = `tp-q-${p.id}-ayuda`;
          grupo.dataset.ayudaId = a.id;
          grupo.setAttribute("aria-describedby", a.id);
          caja.append(a);
        }
        const error = el("p", "tp-campo-error");
        error.id = `tp-q-${p.id}-error`;
        error.hidden = true;
        if (p.tipo === "una") preguntaUna(p, grupo); else preguntaVarias(p, grupo);
        grupo.addEventListener("tp-cambio", () => { if (!error.hidden) quitarError(grupo, error); });
        caja.append(grupo, error);
        panel.cuerpo.append(caja);
        if (p.obligatoria) {
          obligatorias.push({
            p, elemento: grupo.querySelector("[tabindex='0']") || grupo.querySelector("button"), aviso: grupo, error,
            vacio: () => { const v = f.respuestas[p.id]; return Array.isArray(v) ? v.length === 0 : !v; },
            texto: p.tipo === "una" ? "Elegí una opción." : "Elegí al menos una.",
          });
        }
      });
      validar = () => chequear(obligatorias.filter((o) => o.vacio()).map((o) => {
        if (o.aviso) {
          // El error se cuelga del grupo; el foco va al primer botón.
          o.aviso.setAttribute("aria-invalid", "true");
          o.aviso.setAttribute("aria-describedby", [o.aviso.dataset.ayudaId, o.error.id].filter(Boolean).join(" "));
        }
        return { elemento: o.elemento, error: o.error, texto: o.texto };
      }));
      return seccion;
    }

    // ----- Paso 4: perfiles -----
    // Igual que validar_url_perfil del servidor: con o sin esquema, siempre queda https://.
    // Devuelve el link normalizado o null si no sirve.
    function normalizarEnlace(valor, host) {
      const texto = valor.trim();
      if (!texto) return null;
      let resto;
      if (/^https:\/\//i.test(texto)) resto = texto.slice(8);
      else if (/^http:\/\//i.test(texto)) resto = texto.slice(7);
      else if (texto.startsWith("//") || /^[a-z][a-z0-9+.-]*:/i.test(texto.split("/")[0])) return null;
      else resto = texto;
      const completa = `https://${resto}`;
      if (completa.length > URL_MAX || /[\\\s\u0000-\u001f\u007f]/.test(completa)) return null;
      const inicio = resto.split("/")[0];
      if (inicio.includes("@") || inicio.includes(":")) return null;
      let url;
      try { url = new URL(completa); } catch { return null; }
      const nombre = url.hostname.toLowerCase();
      if (!(nombre === host || nombre.endsWith(`.${host}`))) return null;
      if ((url.pathname === "" || url.pathname === "/") && !url.search && !url.hash) return null;
      const i = resto.indexOf("/");
      return `https://${resto.slice(0, i < 0 ? resto.length : i).toLowerCase()}${i < 0 ? "" : resto.slice(i)}`;
    }

    function pasoPerfiles() {
      const ln = campo(f, "linkedin", {
        id: "tp-linkedin", etiqueta: "LinkedIn", tipo: "url", modo: "url",
        ayuda: "Opcional. Pegá tu link como lo tengas: www.linkedin.com/in/tu-nombre",
      });
      panel.cuerpo.append(ln.caja);
      let gh = null;
      if (esTecnologia()) {
        gh = campo(f, "github", { id: "tp-github", etiqueta: "GitHub", tipo: "url", modo: "url", ayuda: "Opcional. Por ejemplo: github.com/tu-usuario" });
        panel.cuerpo.append(gh.caja);
      }
      validar = () => {
        const fallos = [];
        if (f.linkedin.trim() && !normalizarEnlace(f.linkedin, "linkedin.com")) {
          fallos.push({ elemento: ln.entrada, error: ln.error, texto: "El link de LinkedIn no parece válido. Ejemplo: www.linkedin.com/in/tu-nombre." });
        }
        if (gh && f.github.trim() && !normalizarEnlace(f.github, "github.com")) {
          fallos.push({ elemento: gh.entrada, error: gh.error, texto: "El link de GitHub no parece válido. Ejemplo: github.com/tu-usuario." });
        }
        return chequear(fallos);
      };
      return "Tus perfiles";
    }

    // ----- Paso 5: CV y publicación -----
    function respuestasLimpias() {
      const limpio = {};
      preguntas.forEach((p) => {
        const v = f.respuestas[p.id];
        if (p.tipo === "varias") {
          const elegidas = Array.isArray(v) ? p.opciones.filter((o) => v.includes(o)) : [];
          if (elegidas.length) limpio[p.id] = elegidas;
        } else if (typeof v === "string" && v.trim()) limpio[p.id] = v.trim();
      });
      return limpio;
    }

    function pasoCv() {
      const cuerpo = panel.cuerpo;
      const resumen = el("ul", "tp-resumen");
      const limpias = respuestasLimpias();
      const lineas = [
        ["Rubro", rutaTexto(f)], ["Nombre", f.nombre.trim()], ["Zona", f.zona.trim()], ["Descripción", f.descripcion.trim()],
        ["Teléfono (público)", normalizarTelefono(f.telefono)], ["LinkedIn", normalizarEnlace(f.linkedin, "linkedin.com") || ""],
        ["GitHub", esTecnologia() ? normalizarEnlace(f.github, "github.com") || "" : ""], ["Respuestas de la planilla", String(Object.keys(limpias).length)],
      ];
      lineas.forEach(([k, v]) => {
        if (!v) return;
        const li = el("li");
        li.append(el("strong", "", `${k}: `), document.createTextNode(v));
        resumen.append(li);
      });
      cuerpo.append(el("p", "tp-rotulo", "Esto es lo que se va a mostrar"), resumen);

      const caja = el("div", "tp-campo");
      const rotulo = el("label", "tp-rotulo", editando ? "CV en PDF (opcional)" : "CV en PDF (obligatorio)");
      rotulo.htmlFor = "tp-cv";
      const ayuda = el("p", "tp-ayuda", editando ? "Dejalo vacío para conservar tu CV actual. Hasta 5 MB." : "Solo PDF, hasta 5 MB.");
      ayuda.id = "tp-cv-ayuda";
      const archivo = el("input", "tp-archivo");
      archivo.type = "file";
      archivo.id = "tp-cv";
      archivo.accept = "application/pdf";
      archivo.dataset.ayudaId = ayuda.id;
      archivo.setAttribute("aria-describedby", ayuda.id);
      const errorCv = el("p", "tp-campo-error");
      errorCv.id = "tp-cv-error";
      errorCv.hidden = true;
      const elegido = el("p", "tp-ayuda", f.cv ? `CV elegido: ${f.cv.name}` : "");
      elegido.setAttribute("aria-live", "polite");
      archivo.addEventListener("change", () => {
        const a = archivo.files && archivo.files[0];
        quitarError(archivo, errorCv);
        tocar();
        f.cv = null;
        elegido.textContent = "";
        if (!a) return;
        const esPdf = a.type === "application/pdf" || (!a.type && /\.pdf$/i.test(a.name));
        if (!esPdf) { ponerError(archivo, errorCv, "El CV tiene que ser un PDF."); archivo.value = ""; return; }
        if (a.size > CV_MAX_BYTES) { ponerError(archivo, errorCv, "El CV pesa más de 5 MB. Subí uno más liviano."); archivo.value = ""; return; }
        if (a.size === 0) { ponerError(archivo, errorCv, "El archivo está vacío."); archivo.value = ""; return; }
        f.cv = a;
        elegido.textContent = `CV elegido: ${a.name}`;
      });
      caja.append(rotulo, ayuda, archivo, elegido, errorCv);
      cuerpo.append(caja);

      const consent = el("div", "tp-campo tp-consentimiento");
      const etiquetaCheck = el("label", "tp-check");
      const check = el("input");
      check.type = "checkbox";
      check.id = "tp-consentimiento";
      check.checked = f.consentimiento;
      etiquetaCheck.append(check, el("span", "", CONSENTIMIENTO));
      const errorCheck = el("p", "tp-campo-error");
      errorCheck.id = "tp-consentimiento-error";
      errorCheck.hidden = true;
      check.addEventListener("change", () => { f.consentimiento = check.checked; tocar(); quitarError(check, errorCheck); });
      consent.append(etiquetaCheck, errorCheck);
      cuerpo.append(consent);

      validar = () => {
        const fallos = [];
        if (!editando && !f.cv) fallos.push({ elemento: archivo, error: errorCv, texto: "Subí tu CV en PDF." });
        if (!f.consentimiento) fallos.push({ elemento: check, error: errorCheck, texto: "Tenés que aceptar para publicar." });
        return chequear(fallos);
      };
      return editando ? "Revisá y guardá" : "CV y publicación";
    }

    // ----- Navegación -----
    function avanzar() {
      if (paso === 3 && sub < secciones.length - 1) sub += 1;
      else { paso += 1; sub = 0; }
      render();
    }
    function retroceder() {
      if (enviando) return;
      if (paso === 1) {
        tocar();
        f.otros_texto = "";
        if (f.especialidad) f.especialidad = "";
        else if (f.rubro) f.rubro = "";
        else f.grupo = "";
      } else if (paso === 3 && sub > 0) sub -= 1;
      else { paso -= 1; sub = paso === 3 ? secciones.length - 1 : 0; }
      render();
    }

    function render() {
      panel.mostrarError("");
      panel.cuerpo.replaceChildren();
      panel.pie.replaceChildren();
      panel.etiqueta.textContent = `Paso ${paso} de ${PASOS}`;
      const vistas = [pasoRubro, pasoDatos, pasoPlanilla, pasoPerfiles, pasoCv];
      panel.titulo.textContent = vistas[paso - 1]();
      const botones = [];
      if (paso > 1 || f.grupo) botones.push(boton_("Atrás", "", retroceder));
      if (paso !== 1 || nivel() === "completo") {
        const ultimo = paso === PASOS;
        const sig = el("button", "", ultimo ? (editando ? "Guardar cambios" : ROTULO_PUBLICAR) : "Siguiente");
        sig.type = "submit";
        sig.value = "aceptar";
        sig.id = "tp-siguiente";
        botones.push(sig);
      }
      if (botones.length === 1) panel.pie.classList.add("ttra-dialogo-un-boton");
      else panel.pie.classList.remove("ttra-dialogo-un-boton");
      panel.pie.append(...botones);
      enfocarPrimero(panel);
    }

    // ----- Envío -----
    function pasoDelError(texto) {
      const q = /pregunta/i.test(texto) && preguntas.find((p) => new RegExp(`(^|[^\\w])${p.id}([^\\w]|$)`).test(texto));
      if (q) { paso = 3; sub = Math.max(0, secciones.indexOf(q.seccion)); return; }
      if (/CV|PDF/.test(texto)) paso = 5;
      else if (/aceptar|publique/i.test(texto)) paso = 5;
      else if (/linkedin|github|link/i.test(texto)) paso = 4;
      else if (/nombre|celular|tel[eé]fono|zona|descripci[oó]n/i.test(texto)) paso = 2;
      else if (/categor[ií]a|rubro|especialidad|Otros|qu[eé] hac[eé]s/i.test(texto)) paso = 1;
      else return;
      sub = 0;
    }

    async function enviar() {
      if (enviando) return;
      enviando = true;
      panel.cerrarBtn.setAttribute("aria-disabled", "true");
      const sig = document.getElementById("tp-siguiente");
      sig.disabled = true;
      sig.textContent = editando ? "Guardando…" : "Publicando…";
      const datos = new FormData();
      datos.append("nombre", f.nombre.trim());
      datos.append("telefono", normalizarTelefono(f.telefono));
      datos.append("zona", f.zona.trim());
      datos.append("descripcion", f.descripcion.trim());
      datos.append("grupo", f.grupo);
      if (f.rubro) datos.append("rubro", f.rubro);
      if (f.especialidad) datos.append("especialidad", f.especialidad);
      if (f.otros_texto.trim()) datos.append("otros_texto", f.otros_texto.trim());
      const ln = normalizarEnlace(f.linkedin, "linkedin.com");
      if (ln) datos.append("linkedin", ln);
      const gh = esTecnologia() ? normalizarEnlace(f.github, "github.com") : null;
      if (gh) datos.append("github", gh);
      datos.append("perfil", JSON.stringify(respuestasLimpias()));
      datos.append("consentimiento", "true");
      if (f.cv) datos.append("cv", f.cv, f.cv.name);
      const r = await pedir(`${API}/mi-tarjeta`, { method: editando ? "PUT" : "POST", body: datos });
      enviando = false;
      panel.cerrarBtn.removeAttribute("aria-disabled");
      if (r.ok) {
        panel.cerrar();
        await cargarMiTarjeta();
        await window.TTRAAviso(editando
          ? { titulo: "Listo, guardé los cambios", texto: "Tu tarjeta ya está actualizada." }
          : { titulo: "Listo, tu tarjeta ya está publicada", texto: "Ahora la puede ver cualquiera que entre a la sección. Mucha suerte, ojalá te llamen pronto." });
        boton.focus();
        if (window.Trabajo && window.Trabajo.recargar) window.Trabajo.recargar();
        return;
      }
      if (r.estado === 409) await cargarMiTarjeta();
      const texto = r.estado === 401 ? "Tu sesión venció. Ingresá de nuevo y volvé a intentar." : mensajeDe(r, "No pude guardar tu tarjeta. Probá de nuevo.");
      if (r.estado === 400) pasoDelError(texto);
      render();
      if (r.estado === 401) { sesion = false; panel.mostrarError(texto, "Ingresar", pedirCuenta); }
      else panel.mostrarError(texto);
    }

    panel.alEnviar = () => {
      if (enviando || !validar()) return;
      if (paso === PASOS) enviar(); else avanzar();
    };
    render();
  }

  // ---------- Gestión de la tarjeta propia ----------

  function mostrarGestion(panel) {
    panel.dialog.classList.remove("tp-fijo");
    panel.dialog.classList.add("tp-gestion");
    panel.sinGuardar = () => false;
    panel.bloqueado = () => false;
    panel.alEnviar = null;
    panel.etiqueta.textContent = "Mi tarjeta";
    panel.titulo.textContent = tarjeta.nombre || "Tu tarjeta";
    panel.mostrarError("");
    panel.cuerpo.replaceChildren();
    panel.pie.replaceChildren();
    panel.pie.classList.add("ttra-dialogo-un-boton");

    const porModeracion = tarjeta.estado === "oculta" && tarjeta.ocultada_por === "admin";
    const publicada = tarjeta.estado === "publicada";
    const resumen = el("ul", "tp-resumen");
    [["Rubro", rutaTexto(tarjeta)], ["Zona", tarjeta.zona], ["Descripción", tarjeta.descripcion]].forEach(([k, v]) => {
      if (!v) return;
      const li = el("li");
      li.append(el("strong", "", `${k}: `), document.createTextNode(v));
      resumen.append(li);
    });
    const vencida = publicada && tarjetaVencida(tarjeta.vence_en, Date.now());
    const estado = el("p", "tp-estado", porModeracion ? "Tu tarjeta está oculta por moderación. Escribime y lo vemos."
      : vencida ? "Estado: Vencida. Renovala desde tu perfil, en Mis publicaciones."
      : publicada ? "Estado: Publicada" : "Estado: Oculta");
    estado.setAttribute("role", "status");
    panel.cuerpo.append(resumen, estado);

    const acciones = el("div", "tp-acciones");
    acciones.append(boton_("Editar", "tp-accion", () => mostrarFormulario(panel, true)));
    if (!porModeracion) {
      const alternar = boton_(publicada ? "Ocultar mi tarjeta" : "Mostrar mi tarjeta", "tp-accion", async () => {
        alternar.disabled = true;
        const r = await pedir(`${API}/mi-tarjeta/visibilidad`, {
          method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ visible: !publicada }),
        });
        if (!r.ok) { alternar.disabled = false; panel.mostrarError(mensajeDe(r, "No pude cambiar la visibilidad. Probá de nuevo.")); return; }
        await cargarMiTarjeta();
        if (tarjeta) { mostrarGestion(panel); panel.cuerpo.querySelector(".tp-acciones button:nth-child(2)")?.focus(); }
        if (window.Trabajo && window.Trabajo.recargar) window.Trabajo.recargar();
      });
      acciones.append(alternar);
    }
    const conseguido = boton_("¡Conseguí trabajo!", "tp-accion tp-conseguido", async () => {
      const acepta = await window.TTRAConfirmar({ titulo: "¿Conseguiste trabajo?", texto: "Me alegra un montón. Voy a borrar tu tarjeta y tu CV." });
      if (!acepta) return;
      conseguido.disabled = true;
      const r = await pedir(`${API}/mi-tarjeta/conseguido`, { method: "POST" });
      if (!r.ok) { conseguido.disabled = false; panel.mostrarError(mensajeDe(r, "No pude borrar tu tarjeta. Probá de nuevo.")); return; }
      panel.cerrar();
      tarjeta = null;
      rotuloBoton();
      await window.TTRAAviso({ titulo: "¡Felicitaciones!", texto: "Me alegra un montón que lo hayas conseguido. Ya borré tu tarjeta y tu CV. Mucha suerte en este laburo nuevo." });
      boton.focus();
      if (window.Trabajo && window.Trabajo.recargar) window.Trabajo.recargar();
    });
    acciones.append(conseguido);
    panel.cuerpo.append(acciones);
    panel.pie.append(boton_("Cerrar", "", () => panel.cerrar()));
    panel.cuerpo.querySelector("button")?.focus();
  }

  // ---------- Apertura ----------

  async function abrir(opciones) {
    if (abierto || ocupado) return;
    ocupado = true;
    boton.disabled = true;
    try {
      if (!(await asegurarSesion())) return;
      if (!(await cargarDatos())) {
        await window.TTRAAviso({ titulo: "No pude cargar el formulario", texto: "Probá de nuevo en un momento." });
        return;
      }
      const panel = crearPanel();
      document.body.append(panel.dialog);
      abierto = true;
      panel.dialog.showModal();
      if (opciones && opciones.editar && tarjeta) mostrarFormulario(panel, true);
      else if (tarjeta) mostrarGestion(panel); else mostrarFormulario(panel, false);
    } finally {
      ocupado = false;
      boton.disabled = false;
    }
  }

  // Lo que la persona quería hacer antes de ingresar (ver trabajo-sesion.js).
  function ejecutarAccion(accion, id) {
    const T = window.Trabajo || {};
    if (accion === "cargar") return abrir();
    if (accion === "editar-tarjeta") return abrir({ editar: true });
    if (accion === "crear-aviso" && T.abrirAviso) return T.abrirAviso();
    if (accion === "editar-aviso" && T.abrirAviso) return T.abrirAviso(id);
  }

  boton.addEventListener("click", () => abrir());
  window.Trabajo = Object.assign(window.Trabajo || {}, { abrirPublicar: abrir, ejecutarAccion });
  // Piezas del panel que reutiliza el de avisos (trabajo-avisos.js).
  window.TrabajoPanel = {
    el, boton: boton_, pedir, mensajeDe, crearPanel, enfocarPrimero, campo: campoPanel,
    ponerError, quitarError, chequear, soloDigitos, normalizarTelefono, ERROR_RED, ERROR_TELEFONO, OTROS,
    nivelRuta, opcionesRuta, elegirRuta, botonesRuta,
  };
  cargarMiTarjeta();
})();
