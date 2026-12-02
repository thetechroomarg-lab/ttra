// Sección del laburante: crear y editar avisos de empleo.
// Reutiliza el panel de la tarjeta (window.TrabajoPanel, de trabajo-publicar.js):
// mismo diálogo, que no se cierra con Escape ni tocando afuera, y los mismos campos.
// Todo el texto entra con textContent; el id de un aviso a editar viene de afuera
// (intención guardada o URL): solo se compara como texto y se escapa en la URL.
(function () {
  "use strict";

  const P = window.TrabajoPanel;
  if (!P) return;
  const { el, boton: boton_, pedir, mensajeDe, ponerError, quitarError, chequear, soloDigitos, normalizarTelefono, OTROS } = P;

  const API = "/api/trabajo";
  const PASOS = 2;
  const CONSENTIMIENTO = "Acepto que mi aviso se publique y que cualquiera pueda ver mi WhatsApp y mi mail de contacto";
  const ERROR_MAIL = "El mail de contacto no parece válido. Ejemplo: rrhh@tuempresa.com.";
  const SESION_VENCIDA = "Tu sesión venció. Ingresá de nuevo y volvé a intentar.";

  const disparador = document.getElementById("trabajo-crear-aviso");
  let categorias = null;
  let actual = null;
  let ocupado = false;

  const tactil = () => Boolean(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);

  function intencion(id) {
    return id === undefined ? { tab: "empleado", accion: "crear-aviso" } : { tab: "laburo", accion: "editar-aviso", id };
  }
  function pedirCuenta(id) {
    return window.TrabajoSesion.asegurar(disparador || document.body, intencion(id));
  }

  async function cargarCategorias() {
    if (categorias) return true;
    const r = await pedir(`${API}/categorias`);
    if (!r.ok || !Array.isArray(r.cuerpo)) return false;
    categorias = r.cuerpo;
    return true;
  }

  // Igual que _mail_valido del servidor.
  function mailValido(mail) {
    if (/\s/.test(mail) || mail.split("@").length !== 2) return false;
    const [local, dominio] = mail.split("@");
    if (!local || !dominio.includes(".")) return false;
    return dominio.split(".").every(Boolean);
  }

  function datosIniciales(a) {
    const t = a || {};
    const texto = (v) => (typeof v === "string" ? v : "");
    return {
      puesto: texto(t.puesto), empresa: texto(t.empresa), zona: texto(t.zona), sueldo: texto(t.sueldo), horario: texto(t.horario),
      whatsapp: soloDigitos(t.whatsapp), email_contacto: texto(t.email_contacto),
      grupo: texto(t.grupo), rubro: texto(t.rubro), especialidad: texto(t.especialidad), otros_texto: texto(t.otros_texto),
      consentimiento: Boolean(a),
    };
  }

  function mostrarFormulario(panel, aviso) {
    const editando = Boolean(aviso);
    const idTexto = editando ? String(aviso.id) : undefined;
    const f = datosIniciales(aviso);
    let paso = 1;
    let sucio = false;
    let enviando = false;
    let validar = () => true;
    let campos = {};
    panel.dialog.classList.add("tp-fijo");
    panel.sinGuardar = () => sucio;
    panel.bloqueado = () => enviando;
    const tocar = () => { sucio = true; };
    const campo = (clave, opciones) => {
      const c = P.campo(f, clave, opciones, tocar);
      campos[clave] = c;
      return c;
    };

    function nivel() {
      if (!f.grupo) return "grupo";
      if (f.grupo === OTROS) return "completo";
      if (!f.rubro) return "rubro";
      if (f.rubro === OTROS) return "completo";
      if (!f.especialidad) return "especialidad";
      return "completo";
    }
    function rubrosDe(grupo) {
      const g = categorias.find((x) => x.nombre === grupo);
      return g ? g.rubros.map((r) => r.nombre) : [];
    }
    function especialidadesDe(grupo, rubro) {
      const g = categorias.find((x) => x.nombre === grupo);
      const r = g && g.rubros.find((x) => x.nombre === rubro);
      return r ? r.especialidades : [];
    }
    const hayOtros = () => f.grupo === OTROS || f.rubro === OTROS || f.especialidad === OTROS;

    // ----- Paso 1: datos del puesto -----
    function pasoPuesto() {
      panel.cuerpo.append(el("p", "tp-ayuda", "Completá todos los campos."));
      const puesto = campo("puesto", { id: "ta-puesto", etiqueta: "Puesto", ayuda: "Por ejemplo: vendedor de mostrador.", max: 80 });
      const empresa = campo("empresa", { id: "ta-empresa", etiqueta: "Empresa", max: 80, autocompletar: "organization" });
      const zona = campo("zona", { id: "ta-zona", etiqueta: "Zona", ayuda: "Barrio o ciudad", max: 80 });
      const sueldo = campo("sueldo", { id: "ta-sueldo", etiqueta: "Sueldo (podés poner A convenir)", max: 60 });
      const horario = campo("horario", { id: "ta-horario", etiqueta: "Horario", ayuda: "Por ejemplo: lunes a viernes de 9 a 17.", max: 80 });
      panel.cuerpo.append(puesto.caja, empresa.caja, zona.caja, sueldo.caja, horario.caja);
      const faltas = [
        [puesto, "puesto", "Falta el puesto."], [empresa, "empresa", "Falta la empresa."], [zona, "zona", "Falta la zona."],
        [sueldo, "sueldo", "Falta el sueldo. Si no lo querés poner, escribí A convenir."], [horario, "horario", "Falta el horario."],
      ];
      validar = () => chequear(faltas.filter(([, clave]) => !f[clave].trim())
        .map(([c, , texto]) => ({ elemento: c.entrada, error: c.error, texto })));
      return "Datos del puesto";
    }

    // ----- Paso 2: contacto, rubro y consentimiento -----
    function pasoContacto() {
      const wa = campo("whatsapp", {
        id: "ta-whatsapp", etiqueta: "WhatsApp", ayuda: "Solo números, sin 0 ni 15. Lo ve quien toque el botón de WhatsApp del aviso.",
        tipo: "tel", modo: "numeric", digitos: true, autocompletar: "tel-national",
      });
      const mail = campo("email_contacto", { id: "ta-email", etiqueta: "Mail de contacto", ayuda: "Lo ve quien toque el botón de Mail del aviso.", tipo: "email", modo: "email", max: 120, autocompletar: "email" });
      panel.cuerpo.append(wa.caja, mail.caja);

      // Rubro en cascada: grupo › rubro › especialidad, con "Otros" y texto libre.
      const rubro = el("div", "tp-pregunta");
      const rotulo = el("p", "tp-rotulo", "Rubro del puesto");
      rotulo.id = "ta-rubro-rotulo";
      const contenido = el("div", "tp-campo");
      const errorRubro = el("p", "tp-campo-error");
      errorRubro.id = "ta-rubro-error";
      errorRubro.hidden = true;
      rubro.append(rotulo, contenido, errorRubro);
      panel.cuerpo.append(rubro);
      let grupoOpciones = null;
      let otros = null;

      function pintarRubro(enfocar) {
        contenido.replaceChildren();
        grupoOpciones = null;
        otros = null;
        delete campos.otros_texto;
        const n = nivel();
        if (n !== "completo") {
          const camino = [f.grupo, f.rubro].filter(Boolean).join(" › ");
          if (camino) contenido.append(el("p", "tp-ruta", camino));
          let opciones;
          if (n === "grupo") opciones = categorias.map((g) => g.nombre);
          else {
            const lista = n === "rubro" ? rubrosDe(f.grupo) : especialidadesDe(f.grupo, f.rubro);
            opciones = [...lista.filter((x) => x !== OTROS), OTROS];
          }
          contenido.append(el("p", "tp-ayuda", n === "grupo" ? "¿De qué es el puesto?" : n === "rubro" ? "¿En qué rubro?" : "¿Qué especialidad?"));
          grupoOpciones = el("div", "tp-opciones");
          grupoOpciones.setAttribute("role", "group");
          grupoOpciones.setAttribute("aria-labelledby", rotulo.id);
          opciones.forEach((nombre) => {
            grupoOpciones.append(boton_(nombre, "tp-opcion", () => {
              tocar();
              f.otros_texto = "";
              if (n === "grupo") { f.grupo = nombre; f.rubro = ""; f.especialidad = ""; }
              else if (n === "rubro") { f.rubro = nombre; f.especialidad = ""; }
              else f.especialidad = nombre;
              quitarError(rubro, errorRubro);
              pintarRubro(true);
            }));
          });
          contenido.append(grupoOpciones);
        } else {
          contenido.append(el("p", "tp-ruta tp-ruta-final", [f.grupo, f.rubro, f.especialidad].filter(Boolean).join(" › ")));
          if (hayOtros()) {
            otros = campo("otros_texto", { id: "ta-otros", etiqueta: "Contame qué buscás", ayuda: "Con pocas palabras, por ejemplo: armado de stands.", max: 60 });
            contenido.append(otros.caja);
          }
        }
        if (f.grupo) {
          contenido.append(boton_("Elegir otro rubro", "tp-opcion", () => {
            tocar();
            f.grupo = ""; f.rubro = ""; f.especialidad = ""; f.otros_texto = "";
            quitarError(rubro, errorRubro);
            pintarRubro(true);
          }));
        }
        if (enfocar) {
          const destino = (!tactil() && otros && otros.entrada) || contenido.querySelector(".tp-opcion");
          if (destino) destino.focus();
        }
      }
      pintarRubro(false);

      const consent = el("div", "tp-campo tp-consentimiento");
      const etiquetaCheck = el("label", "tp-check");
      const check = el("input");
      check.type = "checkbox";
      check.id = "ta-consentimiento";
      check.checked = f.consentimiento;
      etiquetaCheck.append(check, el("span", "", CONSENTIMIENTO));
      const errorCheck = el("p", "tp-campo-error");
      errorCheck.id = "ta-consentimiento-error";
      errorCheck.hidden = true;
      check.addEventListener("change", () => { f.consentimiento = check.checked; tocar(); quitarError(check, errorCheck); });
      consent.append(etiquetaCheck, errorCheck);
      panel.cuerpo.append(consent);

      // Para ubicar los errores que devuelve el servidor.
      campos.rubro = { entrada: rubro, error: errorRubro, foco: () => contenido.querySelector("input, .tp-opcion") };
      campos.consentimiento = { entrada: check, error: errorCheck };

      validar = () => {
        const fallos = [];
        if (normalizarTelefono(f.whatsapp).length !== 10) fallos.push({ elemento: wa.entrada, error: wa.error, texto: P.ERROR_TELEFONO });
        if (!mailValido(f.email_contacto.trim())) fallos.push({ elemento: mail.entrada, error: mail.error, texto: ERROR_MAIL });
        if (nivel() !== "completo") {
          fallos.push({ elemento: grupoOpciones.querySelector(".tp-opcion"), error: errorRubro, texto: "Elegí el rubro del puesto.", bloque: grupoOpciones });
        } else if (otros && !f.otros_texto.trim()) {
          fallos.push({ elemento: otros.entrada, error: otros.error, texto: "Contame qué buscás." });
        }
        if (!f.consentimiento) fallos.push({ elemento: check, error: errorCheck, texto: "Tenés que aceptar que tu aviso se publique." });
        const ok = chequear(fallos);
        // El error del rubro se cuelga del grupo de opciones; el foco queda en la primera.
        fallos.filter((x) => x.bloque).forEach((x) => {
          x.elemento.removeAttribute("aria-invalid");
          x.elemento.removeAttribute("aria-describedby");
          ponerError(x.bloque, x.error, x.texto);
        });
        return ok;
      };
      return "Contacto y rubro";
    }

    // ----- Navegación -----
    function render() {
      panel.mostrarError("");
      panel.cuerpo.replaceChildren();
      panel.pie.replaceChildren();
      campos = {};
      panel.etiqueta.textContent = `${editando ? "Editar aviso" : "Nuevo aviso"} · Paso ${paso} de ${PASOS}`;
      panel.titulo.textContent = paso === 1 ? pasoPuesto() : pasoContacto();
      const botones = [];
      if (paso > 1) botones.push(boton_("Atrás", "", () => { if (enviando) return; paso -= 1; render(); }));
      const sig = el("button", "", paso === PASOS ? (editando ? "Guardar cambios" : "Publicar aviso") : "Siguiente");
      sig.type = "submit";
      sig.value = "aceptar";
      sig.id = "ta-siguiente";
      botones.push(sig);
      panel.pie.classList.toggle("ttra-dialogo-un-boton", botones.length === 1);
      panel.pie.append(...botones);
      P.enfocarPrimero(panel);
    }

    // ----- Envío -----
    // Ubica el mensaje del servidor en su paso y su campo; devuelve la clave del campo o null.
    function campoDelError(texto) {
      const mapa = [
        [/puesto/i, 1, "puesto"], [/empresa/i, 1, "empresa"], [/zona/i, 1, "zona"], [/sueldo/i, 1, "sueldo"], [/horario/i, 1, "horario"],
        [/whatsapp/i, 2, "whatsapp"], [/mail/i, 2, "email_contacto"], [/aceptar|publique/i, 2, "consentimiento"],
        [/Otros|busc[aá]s|hac[eé]s/i, 2, "otros_texto"], [/categor[ií]a|rubro|especialidad/i, 2, "rubro"],
      ];
      const hallado = mapa.find(([re]) => re.test(texto));
      if (!hallado) return null;
      paso = hallado[1];
      return hallado[2];
    }

    async function enviar() {
      if (enviando) return;
      enviando = true;
      panel.cerrarBtn.setAttribute("aria-disabled", "true");
      const sig = document.getElementById("ta-siguiente");
      sig.disabled = true;
      sig.textContent = editando ? "Guardando…" : "Publicando…";
      const cuerpo = {
        puesto: f.puesto.trim(), empresa: f.empresa.trim(), zona: f.zona.trim(), sueldo: f.sueldo.trim(), horario: f.horario.trim(),
        whatsapp: normalizarTelefono(f.whatsapp), email_contacto: f.email_contacto.trim(),
        grupo: f.grupo, rubro: f.rubro || null, especialidad: f.especialidad || null,
        otros_texto: hayOtros() ? f.otros_texto.trim() : null, consentimiento: f.consentimiento === true,
      };
      const url = editando ? `${API}/mis-avisos/${encodeURIComponent(idTexto)}` : `${API}/mis-avisos`;
      const r = await pedir(url, {
        method: editando ? "PUT" : "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(cuerpo),
      });
      enviando = false;
      panel.cerrarBtn.removeAttribute("aria-disabled");
      if (r.ok) {
        panel.cerrar();
        const T = window.Trabajo || {};
        if (T.activarPestaña) T.activarPestaña("laburo");
        if (T.recargar) T.recargar("avisos");
        await window.TTRAAviso(editando
          ? { titulo: "Listo", texto: "Listo, guardé los cambios de tu aviso." }
          : { titulo: "Listo", texto: "Tu aviso ya está publicado. Se baja solo a los 30 días." });
        return;
      }
      if (r.estado === 401) {
        render();
        panel.mostrarError(SESION_VENCIDA, "Ingresar", () => pedirCuenta(idTexto));
        return;
      }
      const texto = mensajeDe(r, editando ? "No pude guardar tu aviso. Probá de nuevo." : "No pude publicar tu aviso. Probá de nuevo.");
      const clave = r.estado === 400 ? campoDelError(texto) : null;
      render();
      const c = clave && campos[clave];
      if (c) {
        ponerError(c.entrada, c.error, texto);
        const foco = c.foco ? c.foco() : c.entrada;
        if (foco) foco.focus();
      } else panel.mostrarError(texto);
    }

    panel.alEnviar = () => {
      if (enviando || !validar()) return;
      if (paso === PASOS) enviar(); else { paso += 1; render(); }
    };
    render();
  }

  // ---------- Apertura ----------

  async function abrirAviso(id) {
    if (ocupado || (actual && actual.dialog.isConnected)) return;
    const editando = id !== undefined && id !== null;
    const idTexto = editando ? String(id) : undefined;
    ocupado = true;
    if (disparador) disparador.disabled = true;
    try {
      if (!(await pedirCuenta(idTexto))) return;
      let aviso = null;
      if (editando) {
        const r = await pedir(`${API}/mis-avisos`);
        if (r.estado === 401) { await pedirCuenta(idTexto); return; }
        if (!r.ok || !r.cuerpo || !Array.isArray(r.cuerpo.avisos)) {
          await window.TTRAAviso({ titulo: "No pude abrir tu aviso", texto: mensajeDe(r, "Probá de nuevo en un momento.") });
          return;
        }
        aviso = r.cuerpo.avisos.find((a) => a && String(a.id) === idTexto) || null;
        if (!aviso) {
          await window.TTRAAviso({ titulo: "No encontré ese aviso.", texto: "Puede que ya lo hayas borrado." });
          return;
        }
      }
      if (!(await cargarCategorias())) {
        await window.TTRAAviso({ titulo: "No pude cargar el formulario", texto: "Probá de nuevo en un momento." });
        return;
      }
      const panel = P.crearPanel(disparador);
      actual = panel;
      document.body.append(panel.dialog);
      panel.dialog.showModal();
      mostrarFormulario(panel, aviso);
    } finally {
      ocupado = false;
      if (disparador) disparador.disabled = false;
    }
  }

  window.Trabajo = Object.assign(window.Trabajo || {}, { abrirAviso });
})();
