// Diálogos de presentación del panel operativo. No modifican acciones ni datos.
(() => {
  let cola = Promise.resolve();
  function mostrar({ mensaje, pedir = false, inicial = '', aceptar = 'Aceptar', cancelar = true, modo = 'text' }) {
    const ejecutar = () => new Promise((resolver) => {
      const foco = document.activeElement;
      const panel = document.createElement('dialog');
      panel.className = 'admin-dialogo';
      panel.setAttribute('aria-labelledby', 'admin-dialogo-titulo');
      const titulo = document.createElement('h2');
      titulo.id = 'admin-dialogo-titulo';
      titulo.textContent = String(mensaje);
      panel.append(titulo);
      const formulario = document.createElement('form');
      formulario.method = 'dialog';
      let entrada;
      if (pedir) {
        entrada = document.createElement('input');
        entrada.type = 'text';
        entrada.inputMode = modo;
        entrada.value = String(inicial ?? '');
        entrada.setAttribute('aria-labelledby', titulo.id);
        formulario.append(entrada);
      }
      const acciones = document.createElement('div');
      acciones.className = 'admin-dialogo-acciones';
      if (cancelar) {
        const boton = document.createElement('button');
        boton.type = 'button';
        boton.textContent = 'Cancelar';
        boton.addEventListener('click', () => panel.close('cancelar'));
        acciones.append(boton);
      }
      const enviar = document.createElement('button');
      enviar.type = 'submit';
      enviar.className = 'admin-dialogo-primario';
      enviar.textContent = aceptar;
      acciones.append(enviar);
      formulario.append(acciones);
      formulario.addEventListener('submit', (evento) => {
        evento.preventDefault();
        panel.close('aceptar');
      });
      panel.append(formulario);
      panel.addEventListener('cancel', (evento) => {
        evento.preventDefault();
        panel.close(cancelar ? 'cancelar' : 'aceptar');
      });
      panel.addEventListener('close', () => {
        const resultado = panel.returnValue === 'aceptar';
        panel.remove();
        if (foco?.isConnected) foco.focus({ preventScroll: true });
        resolver(pedir ? (resultado ? entrada.value : null) : resultado);
      }, { once: true });
      document.body.append(panel);
      panel.showModal();
      if (entrada) { entrada.focus(); entrada.select(); }
      else (acciones.querySelector('button[type="button"]') || enviar).focus();
    });
    // Una ventana a la vez, incluso ante dos avisos asincrónicos simultáneos.
    const pendiente = cola.then(ejecutar);
    cola = pendiente.catch(() => {});
    return pendiente;
  }
  window.TTRAdminAviso = (mensaje) => mostrar({ mensaje, cancelar: false, aceptar: 'Entendido' });
  window.TTRAdminConfirmar = (mensaje, aceptar = 'Aceptar') => mostrar({ mensaje, aceptar });
  window.TTRAdminPedir = (mensaje, inicial = '', aceptar = 'Aceptar', modo = 'text') => mostrar({ mensaje, inicial, aceptar, modo, pedir: true });
})();

// Los overlays anteriores al componente también deben impedir clicks, foco y
// scroll en todo lo que queda detrás. Conservamos sus IDs y sus handlers.
(() => {
  const selectores = '.modal-series, .modal-direccion, .modal-fecha-entrega, .modal-mail, .modal-confirmar-completado, .modal-direccion-cadete, .modal-recibo-manual, .canje-modal';
  const controles = 'button, input:not([type="hidden"]), select, textarea, a[href], [contenteditable="true"], [tabindex]';
  const bloqueados = new Set();
  let activo = null;
  let focoAnterior = null;
  const visible = (el) => !el.closest('[hidden]') && el.getClientRects().length > 0;
  const nativo = () => document.querySelector('dialog:modal');
  const disponibles = (panel) => [...panel.querySelectorAll(controles)].filter(el =>
    !el.disabled && el.tabIndex >= 0 && !el.closest('[inert]') && visible(el));
  function enfocar(panel) {
    if (nativo() || panel.contains(document.activeElement)) return;
    const control = disponibles(panel)[0];
    if (control) control.focus({ preventScroll: true });
  }
  function actualizar() {
    const abiertos = [...document.querySelectorAll(selectores)].filter(visible);
    const siguiente = abiertos.at(-1) || null;
    const bloquear = new Set();
    if (siguiente) {
      // Inertizar hermanos en cada nivel permite mantener activo un panel
      // anidado (p. ej. Canjes o Mailing) sin mover su estructura ni sus datos.
      for (let nodo = siguiente; nodo && nodo !== document.body; nodo = nodo.parentElement) {
        for (const hermano of nodo.parentElement.children) {
          // Los dialog nativos ya gestionan su propia modalidad, incluso
          // si se abren por encima de un overlay existente.
          if (hermano !== nodo && !hermano.matches('dialog, script, style, link, template')) bloquear.add(hermano);
        }
      }
    }
    for (const el of bloqueados) {
      if (!bloquear.has(el)) { el.inert = false; bloqueados.delete(el); }
    }
    for (const el of bloquear) {
      if (!el.inert) { el.inert = true; bloqueados.add(el); }
    }
    document.documentElement.classList.toggle('admin-modal-abierto', Boolean(siguiente));
    const anterior = activo;
    activo = siguiente;
    if (activo) enfocar(activo);
    else if (anterior && !nativo() && (document.activeElement === document.body || anterior.contains(document.activeElement))) {
      if (focoAnterior?.isConnected && visible(focoAnterior) && !focoAnterior.closest('[inert]')) focoAnterior.focus({ preventScroll: true });
    }
  }
  function iniciar() {
    document.addEventListener('focusin', (e) => {
      if (nativo()) return;
      if (activo && !activo.contains(e.target)) enfocar(activo);
      else if (!activo && !e.target.closest(selectores)) focoAnterior = e.target;
    });
    document.addEventListener('keydown', (e) => {
      if (!activo || nativo() || e.key !== 'Tab') return;
      const lista = disponibles(activo);
      if (!lista.length) { e.preventDefault(); return; }
      const indice = lista.indexOf(document.activeElement);
      if (indice === -1 || (!e.shiftKey && indice === lista.length - 1) || (e.shiftKey && indice === 0)) {
        e.preventDefault(); (e.shiftKey ? lista.at(-1) : lista[0]).focus();
      }
    });
    new MutationObserver(actualizar).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['hidden', 'open'] });
    actualizar();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar, { once: true });
  else iniciar();
})();
