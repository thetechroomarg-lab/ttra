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

  const vertex = `attribute vec2 a_position;
void main() { gl_Position = vec4(a_position, 0., 1.); }`;

  // Mismo lenguaje visual que SpectralRibbon (cinta de luz con bloom amplio, domain warp líquido y
  // grano de película), pero la cinta se cierra en órbita alrededor de un horizonte negro y la
  // paleta es solo amarillo/ámbar.
  const fragment = `precision highp float;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_zoom;
uniform float u_fundido;
uniform float u_movil;
uniform float u_temblor;

float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453123); }

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  float a = hash(i);
  float b = hash(i + vec2(1.0, 0.0));
  float c = hash(i + vec2(0.0, 1.0));
  float d = hash(i + vec2(1.0, 1.0));
  return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

float fbm(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  mat2 m = mat2(0.8, 0.6, -0.6, 0.8);
  for (int i = 0; i < 4; i++) {
    v += a * noise(p);
    p = m * p * 2.02;
    a *= 0.5;
  }
  return v;
}

const float TAU = 6.28318530718;

// Órbita cerrada: elipse con un leve vaivén para que respire.
vec2 orbitPoint(float s, float time, vec2 radius, float roll, float phase) {
  float a = s * TAU;
  float wob = 1.0 + 0.035 * sin(a * 3.0 + time * 0.6 + phase) + 0.02 * cos(a * 2.0 - time * 0.4);
  vec2 q = vec2(cos(a) * radius.x, sin(a) * radius.y) * wob;
  float c = cos(roll);
  float sn = sin(roll);
  return vec2(q.x * c - q.y * sn, q.x * sn + q.y * c);
}

// Franja cálida: crema al lado del horizonte, oro en el vientre, ámbar hacia afuera.
vec3 warm(float across, float along) {
  float h = clamp(0.5 + across * 0.5 + along * 0.05, 0.0, 1.0);
  vec3 cream = vec3(1.0, 0.9, 0.62);
  vec3 gold = vec3(1.0, 0.74, 0.26);
  vec3 amber = vec3(1.0, 0.5, 0.1);
  vec3 ember = vec3(0.72, 0.24, 0.03);
  vec3 c = mix(cream, gold, smoothstep(0.1, 0.45, h));
  c = mix(c, amber, smoothstep(0.4, 0.75, h));
  return mix(c, ember, smoothstep(0.7, 1.0, h));
}

// Brillo de una órbita en el punto p: devuelve rgb y, en w, qué tan "adelante" del horizonte pasa.
vec4 ribbon(vec2 p, float time, vec2 radius, float roll, float phase, float thickness, float strength) {
  float minDist = 1e5;
  float closestT = 0.0;
  float side = 0.0;
  vec2 prev = orbitPoint(0.0, time, radius, roll, phase);
  for (int i = 1; i <= 64; i++) {
    float s = float(i) / 64.0;
    vec2 cur = orbitPoint(s, time, radius, roll, phase);
    vec2 pa = p - prev;
    vec2 ba = cur - prev;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-5), 0.0, 1.0);
    float d = length(p - (prev + ba * h));
    if (d < minDist) {
      minDist = d;
      closestT = mix(s - 1.0 / 64.0, s, h);
      side = pa.x * ba.y - pa.y * ba.x;
    }
    prev = cur;
  }

  float thick = thickness;
  float across = clamp((minDist * -sign(side)) / (thick * 2.8), -1.2, 1.2);

  float core = exp(-pow(minDist / (thick * 0.7), 2.0));
  float body = exp(-pow(minDist / (thick * 1.8), 2.0));
  float bloom = exp(-pow(minDist / (thick * 4.2), 2.0));
  float haze = exp(-pow(minDist / (thick * 7.5), 2.0));

  vec3 tint = warm(across, closestT);
  tint = mix(vec3(1.0, 0.93, 0.75), tint, smoothstep(0.0, 0.55, abs(across)));

  // Efecto Doppler: el lado izquierdo (que se acerca) brilla más.
  float a = closestT * TAU;
  float doppler = 0.55 + 0.75 * (0.5 - 0.5 * cos(a - roll));

  vec3 col = tint * (body * 0.55 + bloom * 0.85 + haze * 0.4);
  col += tint * core * 0.35;
  col += vec3(1.0, 0.96, 0.84) * pow(core, 0.85) * 0.55;
  col *= doppler * strength;

  float mask = clamp(body * 0.7 + bloom + haze * 0.55, 0.0, 1.6);
  float front = smoothstep(0.15, -0.35, sin(a)); // 1 en la mitad que pasa por delante
  return vec4(col * mask, front);
}

// Banda gruesa y recta (apenas inclinada) que cruza por detrás del horizonte; se afina hacia las puntas.
vec3 band(vec2 p, float time, float halfLen, float roll, float thickness, float strength) {
  float c = cos(roll);
  float sn = sin(roll);
  vec2 q = vec2(p.x * c + p.y * sn, -p.x * sn + p.y * c);
  q.y -= 0.012 * sin(q.x * 5.0 + time * 0.6) + 0.007 * cos(q.x * 9.0 - time * 0.4);
  float u = clamp(q.x / halfLen, -1.0, 1.0);
  float ends = smoothstep(halfLen * 1.12, halfLen * 0.86, abs(q.x));
  float thick = thickness * (1.0 - 0.4 * u * u);
  float d = abs(q.y);
  float core = exp(-pow(d / (thick * 0.7), 2.0));
  float body = exp(-pow(d / (thick * 1.8), 2.0));
  float bloom = exp(-pow(d / (thick * 4.2), 2.0));
  float haze = exp(-pow(d / (thick * 7.5), 2.0));
  float across = clamp(q.y / (thick * 2.8), -1.2, 1.2);
  vec3 tint = warm(across, u);
  tint = mix(vec3(1.0, 0.93, 0.75), tint, smoothstep(0.0, 0.55, abs(across)));
  // Doppler: el lado izquierdo (que se acerca) brilla más.
  float doppler = 0.55 + 0.75 * (0.5 - 0.5 * u);
  vec3 col = tint * (body * 0.55 + bloom * 0.85 + haze * 0.4);
  col += tint * core * 0.35;
  col += vec3(1.0, 0.96, 0.84) * pow(core, 0.85) * 0.55;
  col *= doppler * strength;
  float mask = clamp(body * 0.7 + bloom + haze * 0.55, 0.0, 1.6);
  return col * mask * ends;
}

// Una capa de estrellas: una por celda con cierta probabilidad, en posición y brillo al azar, con leve titileo.
vec3 estrellas(vec2 p, float escala, float umbral, float radio, float time) {
  vec2 g = p * escala;
  vec2 celda = floor(g);
  vec2 f = fract(g);
  float h = hash(celda);
  if (h < umbral) return vec3(0.0);
  vec2 pos = vec2(hash(celda + 17.3), hash(celda + 91.7)) * 0.7 + 0.15;
  float d = length(f - pos) / (radio * escala);
  float brillo = exp(-d * d * 2.5) * (0.5 + 0.5 * hash(celda + 5.1));
  brillo *= 0.75 + 0.25 * sin(time * (1.0 + 2.0 * h) + h * 60.0);
  float t = hash(celda + 33.3);
  vec3 tinte = mix(vec3(0.7, 0.8, 1.0), vec3(1.0, 0.85, 0.65), t);
  return tinte * brillo;
}

// Fondo de universo: dos capas de estrellas y una nebulosa muy tenue.
vec3 fondo(vec2 p, float time) {
  vec3 c = estrellas(p + 3.7, 70.0, 0.93, 0.0022, time) * 1.1;
  c += estrellas(p * 1.0 - 11.1, 30.0, 0.9, 0.0035, time) * 1.3;
  // Nebulosas fucsia, magenta y violeta: nubes grandes y suaves, con zonas más densas y núcleos brillantes.
  float n1 = fbm(p * 1.1 + vec2(5.0, 2.0) + vec2(time * 0.004, 0.0));
  float n2 = fbm(p * 1.8 - vec2(3.0, 8.0));
  float n3 = fbm(p * 3.2 + vec2(9.0, -4.0));
  c += vec3(0.85, 0.08, 0.55) * smoothstep(0.42, 0.78, n1) * 0.34;
  c += vec3(0.6, 0.1, 0.9) * smoothstep(0.45, 0.82, n2) * 0.3;
  c += vec3(1.0, 0.25, 0.7) * smoothstep(0.55, 0.85, n1 * n3 * 1.9) * 0.28;
  c += vec3(0.15, 0.1, 0.5) * smoothstep(0.35, 0.8, n3) * 0.12;

  return c;
}

void main() {
  vec2 uv = gl_FragCoord.xy / u_resolution;
  vec2 res = u_resolution;
  // En celular vertical la escena se dibuja de costado: para verla derecha hay que girar el teléfono.
  if (u_movil > 0.5 && res.x < res.y) { uv = vec2(1.0 - uv.y, uv.x); res = res.yx; }
  float aspect = res.x / max(res.y, 1.0);
  vec2 p = (uv - 0.5) * vec2(aspect, 1.0);
  // La banda (con su brillo) mide ~1.6 de ancho en estas unidades: si la pantalla es más angosta, se aleja
  // la cámara para que entre completa al inicio (después el zoom del viaje la acerca).
  p *= max(1.0, 1.6 / aspect);
  float time = u_time;
  // Turbulencia de inmersión: la cámara tiembla (sacudidas rápidas en x/y y un leve giro) y se agita más cuanto
  // más cerca del horizonte. La amplitud se mide en pantalla, antes del zoom.
  if (u_temblor > 0.0) {
    float k = u_temblor;
    vec2 sac = vec2(noise(vec2(time * 24.0, 1.7)) - 0.5, noise(vec2(time * 24.0, 8.3)) - 0.5)
             + 0.5 * vec2(noise(vec2(time * 61.0, 3.1)) - 0.5, noise(vec2(time * 61.0, 5.9)) - 0.5);
    float giro = (noise(vec2(time * 17.0, 12.4)) - 0.5) * 0.05 * k;
    float cg = cos(giro);
    float sg = sin(giro);
    p = mat2(cg, -sg, sg, cg) * p + sac * 0.05 * k;
  }
  p /= u_zoom;

  // Domain warp suave: líquido, no mecánico.
  float warp = fbm(p * 1.2 + vec2(time * 0.1, -time * 0.07));
  p += (warp - 0.5) * 0.06;

  float R = 0.2;                 // horizonte de sucesos
  float r = length(p);

  // Disco de acreción (órbita inclinada) y su imagen lensada sobre el horizonte.
  // Una sola banda gruesa que cruza por detrás del horizonte, y el anillo fino pegado a su borde.
  vec3 disk = band(p, time, 0.66, 0.1, 0.036, 0.5);
  vec4 lensed = ribbon(p, time, vec2(R * 1.14), 0.0, 2.0, 0.014, 0.5);

  // Lente gravitacional: el fondo se muestrea con la posición desviada alrededor del horizonte (lente puntual,
  // fuente = p * (1 - Rl²/r²)), así estrellas y nebulosas se estiran en arcos y se comprimen contra el borde.
  float rl2 = 0.24 * 0.24;
  // La desviación se apaga con la distancia: lejos del agujero el fondo queda quieto, sin deformar.
  float cerca = 1.0 - smoothstep(0.28, 0.5, r);
  vec2 pFondo = p * (1.0 - cerca * rl2 / max(r * r, rl2 * 1.05));
  vec3 col = disk + lensed.rgb + fondo(pFondo, time);

  // El horizonte es negro y opaco: el disco pasa por detrás de la esfera, arriba y abajo.
  float inside = 1.0 - smoothstep(R * 0.97, R * 1.01, r);
  col = mix(col, vec3(0.0), inside);

  // Línea fina que cruza el agujero por el medio, por delante del horizonte, con la inclinación de la banda.
  col += band(p, time, 0.36, 0.1, 0.01296, 0.9);

  float vignette = smoothstep(1.3, 0.3, length((uv - 0.5) * vec2(aspect, 1.0)));
  col *= mix(0.6, 1.0, vignette);

  float mask = clamp(dot(col, vec3(0.33)) * 3.0, 0.0, 1.0);
  col += (hash(gl_FragCoord.xy + time * 40.0) - 0.5) * 0.06 * 0.45 * mask;

  col *= 1.0 - u_fundido;
  gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
}`;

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
