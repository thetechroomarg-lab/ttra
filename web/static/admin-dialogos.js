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
