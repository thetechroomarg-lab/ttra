// Sección del laburante: cuenta obligatoria para publicar, con retorno.
// Si no hay sesión abre el modal de login sobre esta misma página y, al entrar,
// sigue con lo que la persona quería hacer. Se guarda solo la intención
// (pestaña, acción y, para editar un aviso, su id); nunca datos de formularios.
(function () {
  "use strict";

  const CLAVE = "ttra_trabajo_intencion";
  const VIGENCIA_MS = 30 * 60 * 1000;
  const PESTAÑAS = ["laburo", "empleado"];
  const ACCIONES = ["cargar", "crear-aviso", "editar-aviso", "editar-tarjeta"];
  const ERROR_RED = "No pude conectarme. Probá de nuevo en un momento.";

  function guardar(intencion) {
    try {
      const dato = { tab: intencion.tab, accion: intencion.accion, t: Date.now() };
      if (typeof intencion.id === "string" && intencion.accion === "editar-aviso") dato.id = intencion.id;
      sessionStorage.setItem(CLAVE, JSON.stringify(dato));
    } catch (e) { /* sin sessionStorage: el modal igual devuelve a esta pestaña */ }
  }

  function borrar() {
    try { sessionStorage.removeItem(CLAVE); } catch (e) { /* nada que borrar */ }
  }

  // Devuelve la intención válida y vigente, o null (y limpia lo inválido o vencido).
  function leer() {
    let crudo = null;
    try { crudo = sessionStorage.getItem(CLAVE); } catch (e) { return null; }
    if (crudo === null) return null;
    let dato = null;
    try { dato = JSON.parse(crudo); } catch (e) { dato = null; }
    const valido = dato && typeof dato === "object"
      && PESTAÑAS.includes(dato.tab) && ACCIONES.includes(dato.accion)
      && typeof dato.t === "number" && Date.now() - dato.t <= VIGENCIA_MS && Date.now() - dato.t >= -60000
      && (dato.id === undefined || typeof dato.id === "string");
    if (!valido) { borrar(); return null; }
    const salida = { tab: dato.tab, accion: dato.accion };
    if (dato.id !== undefined) salida.id = dato.id;
    return salida;
  }

  async function hayCuenta() {
    try {
      const r = await fetch("/api/me", { credentials: "same-origin" });
      return r.ok ? true : (r.status === 401 ? false : null);
    } catch (e) { return null; }
  }

  async function reanudar() {
    const intencion = leer();
    if (!intencion) return;
    if ((await hayCuenta()) !== true) return;
    if (!leer()) return;
    const T = window.Trabajo || {};
    // Si los demás scripts todavía no cargaron, la intención se conserva.
    if (!T.activarPestaña || !T.ejecutarAccion) return false;
    borrar();
    T.activarPestaña(intencion.tab);
    T.ejecutarAccion(intencion.accion, intencion.id);
  }

  async function asegurar(disparador, intencion) {
    const cuenta = await hayCuenta();
    if (cuenta === true) return true;
    if (cuenta === null) {
      await window.TTRAAviso({ titulo: "Sin conexión", texto: ERROR_RED });
      return false;
    }
    guardar(intencion);
    try {
      const { abrirLoginEnPagina } = await import("/login-drawer.js");
      abrirLoginEnPagina(disparador || document.body, reanudar);
    } catch (e) {
      window.location.href = "/login.html?volver=" + encodeURIComponent("/trabajo#" + intencion.tab);
    }
    return false;
  }

  window.TrabajoSesion = { asegurar, reanudar };

  // Retorno por navegación completa: DOMContentLoaded se dispara después de
  // todos los scripts diferidos; si algo faltara, se reintenta una vez en load.
  async function alCargar() {
    if ((await reanudar()) === false) window.addEventListener("load", reanudar, { once: true });
  }
  if (document.readyState === "complete") alCargar();
  else document.addEventListener("DOMContentLoaded", alCargar, { once: true });
})();
