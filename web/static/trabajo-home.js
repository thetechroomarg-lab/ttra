/* Módulo "Sección del laburante" del home: dispara la animación de la frase
   cuando el módulo se ve (>= 50 %) y la repite como mucho cada 12 s mientras
   siga a la vista. Con movimiento reducido no hace nada: el CSS ya muestra
   el estado final completo. */
(() => {
  const modulo = document.getElementById('ttra-laburante');
  const frase = modulo?.querySelector('.ttra-laburante-frase');
  if (!frase) return;
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

  const REPETIR_CADA_MS = 12000;
  let ultima = 0;
  let timer = null;

  function reproducir() {
    frase.classList.remove('play');
    void frase.offsetWidth;
    frase.classList.add('play');
    ultima = Date.now();
  }
  function parar() {
    clearTimeout(timer);
    timer = null;
  }
  function programar() {
    parar();
    timer = setTimeout(() => { reproducir(); programar(); }, REPETIR_CADA_MS);
  }

  // Las animaciones infinitas (pala, tarjetas, puntos) solo corren con el
  // módulo a la vista y la pestaña activa.
  let enPantalla = true;
  function pausa() {
    modulo.classList.toggle('en-vista', enPantalla && !document.hidden);
  }
  document.addEventListener('visibilitychange', pausa);

  frase.classList.add('lista');
  pausa();
  if (!('IntersectionObserver' in window)) {
    frase.classList.add('play');
    return;
  }
  new IntersectionObserver(entries => {
    const visible = entries[entries.length - 1].isIntersecting;
    enPantalla = visible;
    pausa();
    if (!visible) { parar(); return; }
    const espera = REPETIR_CADA_MS - (Date.now() - ultima);
    if (!ultima || espera <= 0) { reproducir(); programar(); }
    else { parar(); timer = setTimeout(() => { reproducir(); programar(); }, espera); }
  }, {threshold: .5}).observe(modulo);
})();
