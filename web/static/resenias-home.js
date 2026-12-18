/* Carrusel de reseñas reales de Google: trae /api/resenias y rota de a una card.
   Si no hay reseñas (o falla la carga) la sección queda oculta. */
(function () {
  var seccion = document.getElementById('ttra-resenias');
  var pista = document.getElementById('ttra-resenias-pista');
  if (!seccion || !pista) return;
  var INTERVALO = 6000;
  var items = [], indice = 0, timer = null, pausado = false;

  function porVista() {
    var v = parseInt(getComputedStyle(pista).getPropertyValue('--por-vista'), 10);
    return v > 0 ? v : 3;
  }
  function crear(r) {
    var card = document.createElement('article');
    card.className = 'ttra-resena';
    var est = document.createElement('div');
    est.className = 'ttra-resena-estrellas';
    est.setAttribute('role', 'img');
    est.setAttribute('aria-label', r.estrellas + ' de 5 estrellas');
    est.textContent = '★★★★★'.slice(0, r.estrellas) + '☆☆☆☆☆'.slice(0, 5 - r.estrellas);
    var txt = document.createElement('p');
    txt.className = 'ttra-resena-texto';
    txt.textContent = '“' + r.texto + '”';
    var pie = document.createElement('div');
    pie.className = 'ttra-resena-pie';
    var autor = document.createElement('span');
    autor.className = 'ttra-resena-autor';
    autor.textContent = r.autor;
    var cuando = document.createElement('span');
    cuando.textContent = r.cuando ? r.cuando + ' · Google' : 'Google';
    pie.appendChild(autor); pie.appendChild(cuando);
    card.appendChild(est); card.appendChild(txt); card.appendChild(pie);
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-haspopup', 'dialog');
    card.setAttribute('aria-label', 'Leer la reseña completa de ' + r.autor);
    card.addEventListener('click', function () { abrir(r, card); });
    card.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); abrir(r, card); }
    });
    return card;
  }

  /* Reseña completa en una ventana flotante: fondo desenfocado y un único botón "Cerrar".
     No se cierra tocando afuera; Escape también la cierra por accesibilidad. */
  var modal = null, origen = null;
  function abrir(r, card) {
    if (modal) return;
    origen = card; pausado = true;
    modal = document.createElement('div');
    modal.className = 'ttra-resena-modal';
    var panel = document.createElement('div');
    panel.className = 'ttra-resena-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'true');
    panel.setAttribute('aria-label', 'Reseña de ' + r.autor);
    var det = crear(r);
    det.className = 'ttra-resena ttra-resena-completa';
    det.removeAttribute('tabindex'); det.removeAttribute('role'); det.removeAttribute('aria-haspopup');
    det.removeAttribute('aria-label');
    var cerrarBtn = document.createElement('button');
    cerrarBtn.type = 'button';
    cerrarBtn.className = 'ttra-resena-cerrar';
    cerrarBtn.textContent = 'Cerrar';
    cerrarBtn.addEventListener('click', cerrar);
    panel.appendChild(det); panel.appendChild(cerrarBtn);
    modal.appendChild(panel);
    document.body.appendChild(modal);
    document.body.classList.add('ttra-resena-abierta');
    document.addEventListener('keydown', tecla);
    cerrarBtn.focus();
  }
  function cerrar() {
    if (!modal) return;
    modal.remove(); modal = null;
    document.body.classList.remove('ttra-resena-abierta');
    document.removeEventListener('keydown', tecla);
    pausado = false;
    if (origen) { origen.focus(); origen = null; }
  }
  function tecla(e) {
    if (e.key === 'Escape') cerrar();
    else if (e.key === 'Tab') { e.preventDefault(); modal.querySelector('.ttra-resena-cerrar').focus(); }
  }
  function mover() {
    var tope = Math.max(items.length - porVista(), 0);
    if (indice > tope) indice = 0;
    var card = pista.firstElementChild;
    if (!card) return;
    var paso = card.getBoundingClientRect().width + parseFloat(getComputedStyle(pista).columnGap || 0);
    pista.style.transform = 'translateX(' + (-indice * paso) + 'px)';
  }
  function avanzar() {
    if (pausado || document.hidden) return;
    var tope = Math.max(items.length - porVista(), 0);
    indice = indice >= tope ? 0 : indice + 1;
    mover();
  }
  function iniciar() {
    if (timer || items.length <= porVista()) return;
    if (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    timer = setInterval(avanzar, INTERVALO);
  }

  fetch('/api/resenias', { headers: { Accept: 'application/json' } })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (datos) {
      if (!datos || !datos.resenias || !datos.resenias.length) return;
      items = datos.resenias;
      items.forEach(function (r) { pista.appendChild(crear(r)); });
      var meta = document.getElementById('ttra-resenias-meta');
      if (meta && datos.puntaje) {
        meta.textContent = datos.puntaje.toFixed(1).replace('.', ',') + ' ★ en Google' + (datos.total ? ' · ' + datos.total + ' reseñas' : '');
      }
      pista.parentElement.hidden = false;
      if (meta && datos.puntaje) meta.hidden = false;
      mover(); iniciar();
      seccion.addEventListener('mouseenter', function () { pausado = true; });
      seccion.addEventListener('mouseleave', function () { pausado = false; });
      seccion.addEventListener('focusin', function () { pausado = true; });
      seccion.addEventListener('focusout', function () { pausado = false; });
      window.addEventListener('resize', mover);
    })
    .catch(function () {});
})();
