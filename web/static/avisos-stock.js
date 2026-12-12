(() => {
  'use strict';
  const form = document.getElementById('aviso-stock-form');
  if (!form) return;
  const fields = form.querySelector('[data-stock-fields]');
  const color = form.elements.color;
  const other = form.elements.otro_color;
  const otherWrap = document.getElementById('aviso-stock-otro');
  const button = form.querySelector('[type="submit"]');
  const buttonText = button.querySelector('span');
  const status = document.getElementById('aviso-stock-status');
  const result = document.getElementById('aviso-stock-result');
  const link = document.getElementById('aviso-stock-link');
  const reset = document.getElementById('aviso-stock-reset');
  const emailWrap = document.getElementById('aviso-stock-email-wrap');
  const accountNote = document.getElementById('aviso-stock-cuenta');
  const retrySession = document.getElementById('aviso-stock-reintentar');
  let busy = false;
  let sessionReady = false;
  let loggedIn = false;
  function setSession(authenticated) {
    loggedIn = authenticated;
    emailWrap.hidden = loggedIn;
    form.elements.email.disabled = loggedIn;
    form.elements.email.required = !loggedIn;
    accountNote.hidden = !loggedIn;
  }
  async function loadSession() {
    button.disabled = true;
    retrySession.hidden = true;
    status.textContent = 'Preparando el formulario…';
    delete status.dataset.error;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch('/api/avisos-stock/sesion', {cache: 'no-store', signal: controller.signal});
      const payload = await response.json();
      if (!response.ok || typeof payload.autenticado !== 'boolean') throw new Error('session');
      setSession(payload.autenticado);
      sessionReady = true;
      button.disabled = false;
      status.textContent = '';
    } catch {
      sessionReady = false;
      status.dataset.error = 'true';
      status.textContent = 'No pude preparar el formulario. Revisá tu conexión y volvé a intentar.';
      retrySession.hidden = false;
    } finally { clearTimeout(timeout); }
  }
  retrySession.addEventListener('click', loadSession);
  loadSession();
  color.addEventListener('change', () => {
    const custom = color.value === 'otro';
    otherWrap.hidden = !custom;
    other.required = custom;
    other.disabled = !custom;
    if (custom) other.focus();
  });
  reset.addEventListener('click', () => {
    form.reset();
    otherWrap.hidden = true;
    other.required = false;
    other.disabled = true;
    fields.hidden = false;
    result.hidden = true;
    status.textContent = '';
    delete status.dataset.error;
    form.elements.busqueda.focus();
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy || !sessionReady || !form.reportValidity()) return;
    const data = {
      busqueda: form.elements.busqueda.value.trim(),
      color: color.value === 'otro' ? other.value.trim() : color.value,
      ...(!loggedIn ? {email: form.elements.email.value.trim()} : {}),
      sitio_web: form.elements.sitio_web.value,
    };
    busy = true;
    button.disabled = true;
    form.setAttribute('aria-busy', 'true');
    buttonText.textContent = 'Guardando aviso…';
    status.textContent = '';
    delete status.dataset.error;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch('/api/avisos-stock', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data), signal: controller.signal,
      });
      const payload = await response.json();
      if (payload.email_requerido) {
        setSession(false);
        form.elements.email.focus();
      }
      if (!response.ok) throw new Error(typeof payload.detail === 'string' ? payload.detail : 'Revisá el producto, el color y tu email e intentá de nuevo.');
      if (!['guardado', 'disponible'].includes(payload.estado)) throw new Error('No pude confirmar el aviso. Intentá de nuevo.');
      status.textContent = payload.mensaje;
      fields.hidden = true;
      result.hidden = false;
      link.hidden = payload.estado !== 'disponible';
      if (payload.estado === 'disponible') {
        const url = new URL(payload.url, location.origin);
        if (url.origin !== 'https://thetechroomarg.com') throw new Error('No pude abrir el producto. Buscalo en el catálogo.');
        link.href = url.href;
        link.textContent = 'Ver ' + payload.nombre;
      }
      reset.focus();
    } catch (error) {
      fields.hidden = false;
      result.hidden = true;
      status.dataset.error = 'true';
      status.textContent = error.name === 'AbortError' || error instanceof TypeError
        ? 'No pude confirmar el aviso. Revisá tu conexión e intentá de nuevo; no se duplicará.'
        : error.message;
      status.scrollIntoView({block: 'center', behavior: 'instant'});
    } finally {
      clearTimeout(timeout);
      busy = false;
      button.disabled = false;
      buttonText.textContent = 'Enviar aviso';
      form.removeAttribute('aria-busy');
    }
  });
})();
