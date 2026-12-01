// Pantalla "Black Hole": un fragment shader a pantalla completa (agujero negro con disco de
// acreción amarillo, en el estilo de SpectralRibbon). Cualquier click o tap vuelve al inicio.
(() => {
  const canvas = document.getElementById('agujero');
  const volver = () => location.assign('/');
  // Si el navegador bloqueó el sonido (iOS/Safari), el primer toque lo habilita y el segundo vuelve.
  let tocado = false;
  const alTocar = () => {
    const sonido = window.blackholeAudio;
    if (sonido && !tocado && sonido.necesitaGesto()) { tocado = true; sonido.habilitar(); return; }
    if (sonido) sonido.salir(volver); else volver();
  };
  canvas.addEventListener('click', alTocar);
  // Adentro, el spiral slider captura el puntero y cancela el click que sigue a un toque, así que en el
  // celular "click" nunca llegaba. Se detecta el toque a mano (pointerdown/pointerup en captura, sin
  // movimiento ni demora), y los arrastres que giran el carrusel no cuentan como toque.
  const interior = document.getElementById('humanidad');
  let inicio = null;
  let ultimoToque = 0;
  const tocarInterior = () => {
    const ahora = Date.now();
    if (ahora - ultimoToque < 400) return;
    ultimoToque = ahora;
    alTocar();
  };
  interior.addEventListener('pointerdown', (e) => { inicio = { x: e.clientX, y: e.clientY, t: Date.now(), id: e.pointerId }; }, true);
  interior.addEventListener('pointerup', (e) => {
    if (!inicio || inicio.id !== e.pointerId) return;
    const corto = Math.hypot(e.clientX - inicio.x, e.clientY - inicio.y) < 12 && Date.now() - inicio.t < 600;
    inicio = null;
    if (corto) tocarInterior();
  }, true);
  interior.addEventListener('pointercancel', () => { inicio = null; }, true);
  interior.addEventListener('click', tocarInterior);
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') volver(); });

  const { vertex, fragment } = window.TTRABlackholeShader;

  const gl = canvas.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'high-performance' });
  if (!gl) { document.body.classList.add('sin-webgl'); return; }

  function compile(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    return gl.getShaderParameter(shader, gl.COMPILE_STATUS) ? shader : null;
  }
  const vs = compile(gl.VERTEX_SHADER, vertex);
  const fs = compile(gl.FRAGMENT_SHADER, fragment);
  const program = gl.createProgram();
  if (!vs || !fs) { document.body.classList.add('sin-webgl'); return; }
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { document.body.classList.add('sin-webgl'); return; }
  gl.useProgram(program);

  const buffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, 'a_position');
  gl.enableVertexAttribArray(position);
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  const uResolution = gl.getUniformLocation(program, 'u_resolution');
  const uTime = gl.getUniformLocation(program, 'u_time');
  const uZoom = gl.getUniformLocation(program, 'u_zoom');
  const uFundido = gl.getUniformLocation(program, 'u_fundido');
  const uMovil = gl.getUniformLocation(program, 'u_movil');
  const uTemblor = gl.getUniformLocation(program, 'u_temblor');
  // Viaje: la cámara cae lento hacia el horizonte de sucesos (45 s) y la pantalla queda negra en el
  // punto de no retorno. Adentro aparece el spiral slider con la pregunta y a los 10 s vuelve al inicio.
  const viaje = window.blackholeViaje && window.blackholeViaje.activo ? window.blackholeViaje : null;
  gl.uniform1f(uMovil, viaje && viaje.movil ? 1 : 0);
  let recorrido = 0;
  let terminado = false;

  // Adentro del horizonte: personas de todo el mundo (Wikimedia Commons, licencias libres; créditos en
  // /humanidad/creditos.json) en el spiral slider, con la pregunta debajo. Adentro no termina nunca: el spiral gira y la música sigue en loop hasta que el usuario toca la pantalla.
  let parado = false;
  let humanidad = null;
  let listo = false;
  let fotosListas = null;
  let montado = false;
  function prepararHumanidad() {
    humanidad = document.getElementById('humanidad');
    // Las fotos se precargan antes de montar: así el fondo y el spiral aparecen juntos, sin que uno llegue antes.
    fetch('/humanidad/creditos.json').then((r) => r.json()).then((fotos) => {
      const items = fotos.map((f) => ({ src: '/humanidad/' + f.archivo, alt: f.titulo, corte: f.corte ? '/humanidad/' + f.corte : null }));
      return Promise.all(items.map((item) => new Promise((resolver) => {
        const img = new Image();
        img.onload = img.onerror = resolver;
        img.src = item.src;
      }))).then(() => { fotosListas = items; });
    }).catch(() => { listo = true; });
  }
  // Se monta tarde (el shader del agujero sigue dibujando) y con el contenedor ya con su tamaño final:
  // por eso #humanidad no usa "hidden", queda transparente hasta que se le agrega .visible.
  function montarHumanidad() {
    montado = true;
    const slider = window.TTRABlackholeSlider;
    if (!slider) { listo = true; return; }
    // Por defecto adentro va el tesseract (cámara que se lanza de foto en foto); /blackhole?modo=carrusel vuelve al spiral.
    if (new URLSearchParams(location.search).get('modo') !== 'carrusel' && window.TTRATesseract && window.TTRATesseract.montar(document.getElementById('spiral'), fotosListas)) {
      document.body.classList.add('modo-tesseract');
      requestAnimationFrame(() => requestAnimationFrame(() => { listo = true; }));
      return;
    }
    // El fondo (túnel del agujero de gusano) es propio; al slider no se le pasa fondo para que no dibuje el suyo.
    if (window.TTRAAgujeroDeGusano) window.TTRAAgujeroDeGusano.montar(document.getElementById('fondo'));
    slider.montar(document.getElementById('spiral'), fotosListas, null);
    // Dos cuadros para que el canvas ya haya dibujado antes del fundido.
    requestAnimationFrame(() => requestAnimationFrame(() => { listo = true; }));
  }
  function mostrarHumanidad(esperado = 0) {
    if (!humanidad) prepararHumanidad();
    if (!montado && fotosListas) montarHumanidad();
    // Si las fotos todavía bajan, se espera (hasta 10 s) en negro.
    if (!listo && esperado < 10000) { setTimeout(() => mostrarHumanidad(esperado + 250), 250); return; }
    requestAnimationFrame(() => humanidad.classList.add('visible'));
    // El shader ya no se ve: se deja de dibujar para que el slider tenga toda la GPU del celular.
    parado = true;
    const perdida = gl.getExtension('WEBGL_lose_context');
    if (perdida) perdida.loseContext();
  }

  // Tope de 1.5x de densidad de píxeles: el shader es pesado y a pantalla completa en un celular alcanza.
  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const width = Math.max(1, Math.round(canvas.clientWidth * dpr));
    const height = Math.max(1, Math.round(canvas.clientHeight * dpr));
    if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
    gl.viewport(0, 0, width, height);
  }
  window.addEventListener('resize', resize);

  const reducido = matchMedia('(prefers-reduced-motion: reduce)');
  let previo = 0;
  let transcurrido = 0;
  let cuadro = 0;
  // El tiempo avanza con delta acotado: al volver de otra pestaña no pega un salto.
  function frame(now) {
    cuadro = 0;
    if (parado) return;
    if (previo) transcurrido += Math.min((now - previo) / 1000, 0.05) * (reducido.matches ? 0.25 : 1);
    if (viaje && previo && !terminado) recorrido += Math.min((now - previo) / 1000, 0.25);
    previo = now;
    resize();
    const avance = viaje ? Math.min(recorrido / viaje.duracion, 1) : 0;
    const fundido = Math.min(Math.max((avance - 0.9) / 0.08, 0), 1);
    // Las últimas sacudidas antes del punto de no retorno: empieza suave al ~60 % del viaje y crece hasta el fundido.
    const temblor = Math.pow(Math.min(Math.max((avance - 0.6) / 0.32, 0), 1), 2);
    gl.uniform1f(uTemblor, temblor);
    gl.uniform1f(uZoom, Math.exp(Math.log(10) * Math.pow(avance, 1.4)));
    gl.uniform1f(uFundido, fundido * fundido * (3 - 2 * fundido));
    gl.uniform2f(uResolution, canvas.width, canvas.height);
    gl.uniform1f(uTime, transcurrido);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
    if (avance >= 0.4 && !humanidad) prepararHumanidad();
    if (avance >= 0.8 && fotosListas && !montado) montarHumanidad();
    if (avance >= 1 && !terminado) {
      terminado = true;
      setTimeout(() => mostrarHumanidad(), 900);
    }
    if (!document.hidden) cuadro = requestAnimationFrame(frame);
  }
  function arrancar() {
    cancelAnimationFrame(cuadro);
    previo = 0;
    if (!document.hidden) cuadro = requestAnimationFrame(frame);
  }
  document.addEventListener('visibilitychange', arrancar);
  canvas.addEventListener('webglcontextlost', (event) => {
    event.preventDefault();
    cancelAnimationFrame(cuadro);
  });
  // Al restaurarse el contexto se recarga la pantalla: es lo más simple y no tiene estado que perder.
  canvas.addEventListener('webglcontextrestored', () => location.reload());
  arrancar();
})();
