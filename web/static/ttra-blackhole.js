// Entrada a /blackhole desde la home: el mismo agujero negro de la pantalla /blackhole, en chico (mismo shader,
// sin zoom de viaje ni música). Al tocarlo, se traga la pantalla antes de navegar. Sin JS, sin WebGL (queda el
// dibujo en CSS de antes) o con movimiento reducido (un solo cuadro quieto) es un link común.
(() => {
  const link = document.querySelector('.ttra-blackhole-link');
  const egg = link && link.querySelector('.ttra-bh');
  if (!egg) return;
  const reducido = matchMedia('(prefers-reduced-motion: reduce)');
  const RADIO = 340; // px a partir de los cuales el agujero "siente" el cursor
  let cuadro = 0;
  let punto = null;

  // ---- el agujero: el shader de /blackhole en un canvas que llena el módulo ----
  // La escala se calcula para que el disco mida de ancho lo mismo que la banda del dibujo CSS de antes (5.6 veces la
  // esfera de la home); el resto del encuadre (estrellas, nebulosas, lente) es el de /blackhole.
  let canvas = null;
  let gl = null;
  let uniformes = null;
  let escala = 1;
  let diametro = 0; // px de la esfera negra, para que la boca de "tragar" arranque del mismo tamaño
  const ANCHO_DISCO = 5.6;
  function montarCanvas() {
    const sh = window.TTRABlackholeShader;
    if (!sh) return;
    const el = document.createElement('canvas');
    el.className = 'ttra-bh-canvas';
    el.setAttribute('aria-hidden', 'true');
    const ctx = el.getContext('webgl', { antialias: false, alpha: false, powerPreference: 'low-power' });
    if (!ctx) return;
    const compilar = (tipo, fuente) => {
      const s = ctx.createShader(tipo);
      ctx.shaderSource(s, fuente);
      ctx.compileShader(s);
      return ctx.getShaderParameter(s, ctx.COMPILE_STATUS) ? s : null;
    };
    const vs = compilar(ctx.VERTEX_SHADER, sh.vertex);
    const fs = compilar(ctx.FRAGMENT_SHADER, sh.fragment);
    if (!vs || !fs) return;
    const prog = ctx.createProgram();
    ctx.attachShader(prog, vs);
    ctx.attachShader(prog, fs);
    ctx.linkProgram(prog);
    if (!ctx.getProgramParameter(prog, ctx.LINK_STATUS)) return;
    ctx.useProgram(prog);
    const buf = ctx.createBuffer();
    ctx.bindBuffer(ctx.ARRAY_BUFFER, buf);
    ctx.bufferData(ctx.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), ctx.STATIC_DRAW);
    const pos = ctx.getAttribLocation(prog, 'a_position');
    ctx.enableVertexAttribArray(pos);
    ctx.vertexAttribPointer(pos, 2, ctx.FLOAT, false, 0, 0);
    uniformes = {
      res: ctx.getUniformLocation(prog, 'u_resolution'), t: ctx.getUniformLocation(prog, 'u_time'),
      zoom: ctx.getUniformLocation(prog, 'u_zoom'), fundido: ctx.getUniformLocation(prog, 'u_fundido'), movil: ctx.getUniformLocation(prog, 'u_movil'),
    };
    ctx.uniform1f(uniformes.fundido, 0);
    ctx.uniform1f(uniformes.movil, 0);
    // El tamaño de la esfera CSS (la que se reemplaza) marca la escala; hay que leerlo antes de ocultarla.
    const bh = egg.getBoundingClientRect().width || 66;
    link.insertBefore(el, link.firstChild);
    canvas = el;
    gl = ctx;
    link.dataset.bhBase = String(bh);
    link.classList.add('ttra-bh-ok');
  }
  function medir() {
    if (!canvas) return;
    const dpr = Math.min(devicePixelRatio || 1, 1.25);
    const w = Math.max(1, Math.round(canvas.clientWidth * dpr));
    const h = Math.max(1, Math.round(canvas.clientHeight * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    gl.uniform2f(uniformes.res, w, h);
    // El shader mide el disco 1.32 de alto de pantalla (o de ancho/1.6 si la pantalla es angosta).
    const base = Math.min(canvas.clientHeight, canvas.clientWidth / 1.6);
    const bh = parseFloat(link.dataset.bhBase) || 66;
    escala = Math.min(1.4, Math.max(0.3, (ANCHO_DISCO * bh) / (1.32 * base)));
    gl.uniform1f(uniformes.zoom, escala);
    diametro = 0.4 * base * escala;
  }
  let reloj = 0;
  let ultimo = 0;
  let visible = true;
  function dibujar(ahora) {
    reloj = 0;
    if (!canvas) return;
    if (ahora - ultimo >= 33) { // 30 cuadros por segundo alcanzan para un agujero chico
      if (ultimo) tiempo += Math.min((ahora - ultimo) / 1000, 0.1);
      ultimo = ahora;
      gl.uniform1f(uniformes.t, tiempo);
      gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    if (visible && !document.hidden && !reducido.matches) reloj = requestAnimationFrame(dibujar);
  }
  let tiempo = 3;
  function arrancar() {
    if (!canvas || reloj) return;
    ultimo = 0;
    reloj = requestAnimationFrame(dibujar);
  }
  montarCanvas();
  if (canvas) {
    medir();
    window.addEventListener('resize', () => { medir(); if (reducido.matches) arrancar(); });
    document.addEventListener('visibilitychange', arrancar);
    // Solo se dibuja mientras el módulo está en pantalla: es lo último de la home y pesa.
    new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible) arrancar(); }, { rootMargin: '120px' }).observe(link);
    arrancar();
  }

  function actualizar() {
    cuadro = 0;
    const r = egg.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    if (!punto) { link.style.setProperty('--pull', '0'); link.style.setProperty('--tx', '0px'); link.style.setProperty('--ty', '0px'); return; }
    const dx = punto.x - cx, dy = punto.y - cy, d = Math.hypot(dx, dy);
    const pull = Math.max(0, 1 - d / RADIO);
    const k = d ? Math.min(6, d * 0.04) * pull / Math.max(pull, 0.001) : 0; // se corre hasta 6 px hacia el cursor
    link.style.setProperty('--pull', (pull * pull * (3 - 2 * pull)).toFixed(3));
    link.style.setProperty('--tx', d ? `${((dx / d) * k * pull).toFixed(2)}px` : '0px');
    link.style.setProperty('--ty', d ? `${((dy / d) * k * pull).toFixed(2)}px` : '0px');
  }
  const pedir = () => { if (!cuadro) cuadro = requestAnimationFrame(actualizar); };
  if (matchMedia('(hover: hover)').matches) {
    window.addEventListener('pointermove', (e) => { punto = { x: e.clientX, y: e.clientY }; pedir(); }, { passive: true });
    document.addEventListener('pointerleave', () => { punto = null; pedir(); });
  }
  window.addEventListener('scroll', pedir, { passive: true });
  link.addEventListener('focus', () => { link.style.setProperty('--pull', '1'); });
  link.addEventListener('blur', pedir);

  link.addEventListener('click', (e) => {
    if (reducido.matches || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (document.querySelector('.ttra-bh-traga')) return;
    const core = canvas
      ? (() => { const r = canvas.getBoundingClientRect(); return { left: r.left + r.width / 2 - diametro / 2, top: r.top + r.height / 2 - diametro / 2, width: diametro, height: diametro }; })()
      : egg.querySelector('.ttra-bh-core').getBoundingClientRect();
    const cx = core.left + core.width / 2, cy = core.top + core.height / 2;
    const lejos = Math.hypot(Math.max(cx, innerWidth - cx), Math.max(cy, innerHeight - cy));
    const boca = document.createElement('div');
    boca.className = 'ttra-bh-traga';
    boca.style.left = `${cx}px`; boca.style.top = `${cy}px`;
    boca.style.setProperty('--s0', String(core.width / 40));
    boca.style.setProperty('--s1', String((lejos * 2.4) / 40));
    document.body.append(boca);
    boca.getBoundingClientRect();
    boca.classList.add('va');
    setTimeout(() => location.assign(link.href), 980);
  });
  // Al volver con "atrás" la página puede venir del caché con la boca abierta.
  window.addEventListener('pageshow', () => document.querySelectorAll('.ttra-bh-traga').forEach((n) => n.remove()));
})();
