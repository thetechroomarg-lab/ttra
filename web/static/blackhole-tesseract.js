// Tesseract: un entramado infinito de cubos de luz (como el del final de Interstellar) con fotos flotando en
// las celdas. La cámara se lanza de golpe de una foto a otra, en cualquier dirección y rotando sobre su eje,
// y cada vez que frena queda mirando una foto un rato, con una deriva lenta y un temblor leve.
// WebGL puro, sin librerías. API: window.TTRATesseract.montar(contenedor, [{ src, alt }]).
(() => {
  const S = 10;            // lado de cada celda
  const CELDAS = 6;        // el entramado va de -CELDAS a +CELDAS celdas alrededor del origen
  const FOTOS = 72;        // cuántas fotos viven a la vez en el espacio
  const LAT_CORTE = 1.5;     // cuánto se corre de costado (izquierda/derecha/arriba/abajo) mientras se adelanta
  const DZ_CORTE = 4;        // cuánto se adelanta el sujeto recortado hacia la cámara
  const PULSOS = 150;        // bolas de energía que corren por las aristas (flujo de información)
  const VEL_PULSO = [6, 13]; // celdas por segundo: van a toda velocidad
  const ANCHO_TEX = 512;   // las fotos se bajan a este ancho antes de subirlas a la GPU

  // ---- matemática mínima (matrices column-major) ----
  const norm = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const resta = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const mezcla = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  function perspectiva(fov, aspecto, cerca, lejos) {
    const f = 1 / Math.tan(fov / 2);
    const m = new Float32Array(16);
    m[0] = f / aspecto; m[5] = f; m[10] = (lejos + cerca) / (cerca - lejos); m[11] = -1; m[14] = (2 * lejos * cerca) / (cerca - lejos);
    return m;
  }
  function mirarA(ojo, centro, arriba) {
    const z = norm(resta(ojo, centro));
    const x = norm(cross(arriba, z));
    const y = cross(z, x);
    return new Float32Array([
      x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0,
      -(x[0] * ojo[0] + x[1] * ojo[1] + x[2] * ojo[2]),
      -(y[0] * ojo[0] + y[1] * ojo[1] + y[2] * ojo[2]),
      -(z[0] * ojo[0] + z[1] * ojo[1] + z[2] * ojo[2]), 1,
    ]);
  }
  function multiplicar(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) {
      let s = 0;
      for (let k = 0; k < 4; k++) s += a[k * 4 + r] * b[c * 4 + k];
      o[c * 4 + r] = s;
    }
    return o;
  }
  const salidaCuartica = (t) => 1 - Math.pow(1 - t, 4);
  const salidaCubica = (t) => 1 - Math.pow(1 - t, 3);
  const suave = (t) => t * t * (3 - 2 * t);

  // Las aristas son cintas: cada extremo lleva el otro extremo y un lado (+/-1), y se ensanchan en el mundo,
  // perpendiculares a la arista y a la dirección de la cámara.
  const VERT_LINEAS = `attribute vec3 a;
attribute vec3 o;
attribute float s;
uniform mat4 uVP;
uniform vec3 uCam;
uniform float uAncho;
varying float vD;
void main() {
  vec3 dir = normalize(o - a);
  vec3 lado = cross(dir, normalize(uCam - a));
  float l = length(lado);
  lado = l > 1e-4 ? lado / l : vec3(0.0);
  vec3 p = a + lado * s * uAncho;
  vD = distance(a, uCam);
  gl_Position = uVP * vec4(p, 1.0);
}`;
  const FRAG_LINEAS = `precision mediump float;
uniform vec3 uTinte;
uniform float uGanancia;
varying float vD;
void main() { gl_FragColor = vec4(uTinte * uGanancia * exp(-vD / 26.0), 1.0); }`;
  // Brillo en cada intersección: un sprite redondo que se achica con la distancia.
  const VERT_NODOS = `attribute vec3 a;
uniform mat4 uVP;
uniform vec3 uCam;
uniform float uEscala;
varying float vD;
void main() {
  vD = distance(a, uCam);
  gl_PointSize = clamp(150.0 * uEscala / max(vD, 1.0), 3.0, 70.0);
  gl_Position = uVP * vec4(a, 1.0);
}`;
  const FRAG_NODOS = `precision mediump float;
uniform vec3 uTinte;
varying float vD;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float g = exp(-d * d * 5.0) * (1.0 - smoothstep(0.7, 1.0, d));
  gl_FragColor = vec4(uTinte * g * exp(-vD / 34.0), 1.0);
}`;
  // Pulsos de energía: puntos con estela corta, el brillo (k) también define el tamaño.
  const VERT_PULSOS = `attribute vec3 a;
attribute float k;
uniform mat4 uVP;
uniform vec3 uCam;
uniform float uEscala;
varying float vD;
varying float vK;
void main() {
  vD = distance(a, uCam);
  vK = k;
  gl_PointSize = clamp(240.0 * uEscala * (0.4 + 0.6 * k) / max(vD, 1.0), 2.0, 22.0);
  gl_Position = uVP * vec4(a, 1.0);
}`;
  const FRAG_PULSOS = `precision mediump float;
uniform vec3 uTinte;
varying float vD;
varying float vK;
void main() {
  float d = length(gl_PointCoord - 0.5) * 2.0;
  float g = exp(-d * d * 4.5) * (1.0 - smoothstep(0.75, 1.0, d));
  gl_FragColor = vec4(uTinte * g * vK * exp(-vD / 70.0), 1.0);
}`;
  const VERT_FOTO = `attribute vec3 a;
attribute vec2 b;
uniform mat4 uVP;
uniform vec3 uCam;
varying vec2 vUv;
varying float vD;
void main() { vUv = b; vD = distance(a, uCam); gl_Position = uVP * vec4(a, 1.0); }`;
  const FRAG_FOTO = `precision mediump float;
uniform sampler2D uTex;
uniform sampler2D uBlur;
uniform float uNit;
varying vec2 vUv;
varying float vD;
void main() {
  // Difusa y algo apagada de lejos; solo se aclara cuando la cámara frena sobre ella.
  vec3 c = mix(texture2D(uBlur, vUv).rgb * 0.8, texture2D(uTex, vUv).rgb, uNit);
  float f = clamp(1.25 - vD / 70.0, 0.3, 1.0);
  gl_FragColor = vec4(c * f, 1.0);
}`;

  // Capa recortada del sujeto: el mismo cuadrado de la foto, desplazado hacia la cámara (uOff), con alfa.
  const VERT_CORTE = `attribute vec3 a;
attribute vec2 b;
uniform mat4 uVP;
uniform vec3 uCam;
uniform vec3 uOff;
varying vec2 vUv;
varying float vD;
void main() { vec3 p = a + uOff; vUv = b; vD = distance(p, uCam); gl_Position = uVP * vec4(p, 1.0); }`;
  const FRAG_CORTE = `precision mediump float;
uniform sampler2D uTex;
uniform sampler2D uBlur;
uniform float uNit;
uniform float uAlfa;
varying vec2 vUv;
varying float vD;
void main() {
  vec4 c = mix(texture2D(uBlur, vUv), texture2D(uTex, vUv), uNit);
  float f = clamp(1.25 - vD / 70.0, 0.3, 1.0);
  gl_FragColor = vec4(c.rgb * f, c.a) * uAlfa;
}`;

  function montar(contenedor, items) {
    if (!contenedor || !items || !items.length) return null;
    const canvas = document.createElement('canvas');
    canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;display:block';
    contenedor.appendChild(canvas);
    const gl = canvas.getContext('webgl', { antialias: true, alpha: false });
    if (!gl) return null;

    function programa(vs, fs) {
      const p = gl.createProgram();
      for (const [tipo, fuente] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
        const sh = gl.createShader(tipo);
        gl.shaderSource(sh, fuente);
        gl.compileShader(sh);
        if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) console.warn('tesseract shader:', gl.getShaderInfoLog(sh));
        gl.attachShader(p, sh);
      }
      gl.linkProgram(p);
      return p;
    }
    const pLineas = programa(VERT_LINEAS, FRAG_LINEAS);
    const pFoto = programa(VERT_FOTO, FRAG_FOTO);
    const pNodos = programa(VERT_NODOS, FRAG_NODOS);
    const pCorte = programa(VERT_CORTE, FRAG_CORTE);
    const pPulsos = programa(VERT_PULSOS, FRAG_PULSOS);
    const locPulsos = { a: gl.getAttribLocation(pPulsos, 'a'), k: gl.getAttribLocation(pPulsos, 'k'), vp: gl.getUniformLocation(pPulsos, 'uVP'), cam: gl.getUniformLocation(pPulsos, 'uCam'), escala: gl.getUniformLocation(pPulsos, 'uEscala'), tinte: gl.getUniformLocation(pPulsos, 'uTinte') };
    const loc = {
      lineas: { a: gl.getAttribLocation(pLineas, 'a'), o: gl.getAttribLocation(pLineas, 'o'), s: gl.getAttribLocation(pLineas, 's'), ancho: gl.getUniformLocation(pLineas, 'uAncho'), vp: gl.getUniformLocation(pLineas, 'uVP'), cam: gl.getUniformLocation(pLineas, 'uCam'), tinte: gl.getUniformLocation(pLineas, 'uTinte'), gan: gl.getUniformLocation(pLineas, 'uGanancia') },
      corte: { a: gl.getAttribLocation(pCorte, 'a'), b: gl.getAttribLocation(pCorte, 'b'), vp: gl.getUniformLocation(pCorte, 'uVP'), cam: gl.getUniformLocation(pCorte, 'uCam'), off: gl.getUniformLocation(pCorte, 'uOff'), tex: gl.getUniformLocation(pCorte, 'uTex'), blur: gl.getUniformLocation(pCorte, 'uBlur'), nit: gl.getUniformLocation(pCorte, 'uNit'), alfa: gl.getUniformLocation(pCorte, 'uAlfa') },
      nodos: { a: gl.getAttribLocation(pNodos, 'a'), vp: gl.getUniformLocation(pNodos, 'uVP'), cam: gl.getUniformLocation(pNodos, 'uCam'), escala: gl.getUniformLocation(pNodos, 'uEscala'), tinte: gl.getUniformLocation(pNodos, 'uTinte') },
      foto: { a: gl.getAttribLocation(pFoto, 'a'), b: gl.getAttribLocation(pFoto, 'b'), vp: gl.getUniformLocation(pFoto, 'uVP'), cam: gl.getUniformLocation(pFoto, 'uCam'), tex: gl.getUniformLocation(pFoto, 'uTex'), blur: gl.getUniformLocation(pFoto, 'uBlur'), nit: gl.getUniformLocation(pFoto, 'uNit') },
    };

    // Entramado: aristas de cubos de lado S cuyos centros caen en los múltiplos de S. Cada arista es una cinta
    // (6 vértices: extremo, otro extremo, lado); en cada nodo hay además un brillo.
    const cintas = [];
    const nodos = [];
    const n0 = -CELDAS;
    const n1 = CELDAS;
    function cinta(p0, p1) {
      const v = (p, o, lado) => cintas.push(p[0], p[1], p[2], o[0], o[1], o[2], lado);
      v(p0, p1, -1); v(p0, p1, 1); v(p1, p0, -1);
      v(p0, p1, 1); v(p1, p0, 1); v(p1, p0, -1);
    }
    for (let i = n0; i <= n1; i++) for (let j = n0; j <= n1; j++) for (let k = n0; k <= n1; k++) {
      const x = (i - 0.5) * S;
      const y = (j - 0.5) * S;
      const z = (k - 0.5) * S;
      nodos.push(x, y, z);
      cinta([x, y, z], [x + S, y, z]);
      cinta([x, y, z], [x, y + S, z]);
      cinta([x, y, z], [x, y, z + S]);
    }
    const bufEntramado = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, bufEntramado);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(cintas), gl.STATIC_DRAW);
    const nEntramado = cintas.length / 7;
    const bufNodos = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, bufNodos);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(nodos), gl.STATIC_DRAW);
    const nNodos = nodos.length / 3;

    // Fotos: una por celda distinta, en un plano perpendicular a un eje al azar.
    const conCorte = items.filter((i) => i.corte);
    const pool = conCorte.length >= FOTOS ? conCorte : items;
    const mezcladas = pool.slice().sort(() => Math.random() - 0.5).slice(0, FOTOS);
    const usadas = new Set();
    const fotos = [];
    mezcladas.forEach((item) => {
      // La foto es una pared: el cuadrado de una cara de cubo, centrado en esa cara y calzado en las aristas.
      let centro;
      let eje;
      do {
        centro = [0, 0, 0].map(() => Math.round((Math.random() * 2 - 1) * (CELDAS - 1)) * S);
        eje = Math.floor(Math.random() * 3);
        centro[eje] += (Math.random() < 0.5 ? -1 : 1) * S / 2;
      } while (usadas.has(centro.join(',')));
      usadas.add(centro.join(','));
      const foto = { centro, eje, signo: Math.random() < 0.5 ? -1 : 1, listo: false };
      fotos.push(foto);
      const img = new Image();
      img.onload = () => {
        const w = Math.min(ANCHO_TEX, img.naturalWidth);
        const h = Math.round(w * img.naturalHeight / img.naturalWidth);
        const c2 = document.createElement('canvas');
        c2.width = w; c2.height = h;
        c2.getContext('2d').drawImage(img, 0, 0, w, h);
        const tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c2);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        // La foto llena toda la cara (cuadrada): se recorta al centro en vez de deformarse.
        const proporcion = h / w;
        const mw = S / 2;
        const mh = S / 2;
        const ru = proporcion <= 1 ? (1 - proporcion) / 2 : 0;
        const rv = proporcion > 1 ? (1 - 1 / proporcion) / 2 : 0;
        // La foto se orienta como la ve la cámara que se para frente a ella: "arriba" de la foto es el arriba de la
        // cámara (el eje y; si mira de arriba a abajo, el eje z) y "derecha" es la derecha de la cámara. Así
        // siempre se ve derecha y sin espejo.
        const nv = [0, 0, 0];
        nv[foto.eje] = foto.signo;
        const f = [-nv[0], -nv[1], -nv[2]];
        const base = Math.abs(f[1]) > 0.9 ? [0, 0, 1] : [0, 1, 0];
        const R = norm(cross(f, base));
        const U = cross(R, f);
        const punto = (du, dv) => [0, 1, 2].map((i) => foto.centro[i] + R[i] * du + U[i] * dv);
        const esq = [punto(-mw, -mh), punto(mw, -mh), punto(mw, mh), punto(-mw, mh)];
        const uvs = [[ru, 1 - rv], [1 - ru, 1 - rv], [1 - ru, rv], [ru, rv]];
        const orden = [0, 1, 2, 0, 2, 3];
        const datos = [];
        orden.forEach((q) => datos.push(...esq[q], ...uvs[q]));
        foto.buf = gl.createBuffer();
        gl.bindBuffer(gl.ARRAY_BUFFER, foto.buf);
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(datos), gl.STATIC_DRAW);
        // Versión difusa: chica y con desenfoque; al estirarla queda suave.
        const bw = 120;
        const bh = Math.max(2, Math.round(bw * h / w));
        const c3 = document.createElement('canvas');
        c3.width = bw; c3.height = bh;
        const x3 = c3.getContext('2d');
        x3.filter = 'blur(2px)';
        x3.drawImage(img, 0, 0, bw, bh);
        const texB = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, texB);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, c3);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        foto.nv = nv;
        if (item.corte) {
          const ic = new Image();
          ic.onload = () => {
            // Recorte: se sube con alfa premultiplicado, nítido y en una versión difusa chica.
            gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
            const subir = (fuente) => {
              const t = gl.createTexture();
              gl.bindTexture(gl.TEXTURE_2D, t);
              gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, fuente);
              gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
              gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
              gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
              gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
              return t;
            };
            const cw = Math.min(ANCHO_TEX, ic.naturalWidth);
            const ch = Math.round(cw * ic.naturalHeight / ic.naturalWidth);
            const cs = document.createElement('canvas');
            cs.width = cw; cs.height = ch;
            cs.getContext('2d').drawImage(ic, 0, 0, cw, ch);
            const cb = document.createElement('canvas');
            cb.width = 120; cb.height = Math.max(2, Math.round(120 * ch / cw));
            const xb = cb.getContext('2d');
            xb.filter = 'blur(3px)';
            xb.drawImage(ic, 0, 0, cb.width, cb.height);
            foto.corte = { tex: subir(cs), texB: subir(cb) };
            gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
          };
          ic.src = item.corte;
        }
        foto.prog = 0;
        foto.fade = 0;
        foto.tex = tex;
        foto.texB = texB;
        foto.nit = 0;
        foto.listo = true;
      };
      img.src = item.src;
    });

    // ---- cámara ----
    const normalDe = (f) => { const nv = [0, 0, 0]; nv[f.eje] = f.signo; return nv; };
    const hold = { pos: [0, 0, 0], tgt: [0, 0, 0], roll: 0 };
    let desde = null;
    let hasta = null;
    let actual = null;
    let fase = 'quieto';
    let tFase = 0;
    let durFase = 0;
    const DUR_MOVER = 0.85;
    const cam = { pos: [0, 0, 30], tgt: [0, 0, 0], roll: 0, fov: 62 };

    function elegirSiguiente() {
      const listas = fotos.filter((f) => f.listo && f !== actual);
      if (!listas.length) return null;
      // Entre varias al azar, la más lejana: así los saltos cambian de dirección y de lugar.
      let mejor = null;
      let dmax = -1;
      for (let i = 0; i < 4; i++) {
        const c = listas[Math.floor(Math.random() * listas.length)];
        const d = Math.hypot(...resta(c.centro, actual ? actual.centro : cam.pos));
        if (d > dmax) { dmax = d; mejor = c; }
      }
      return mejor;
    }
    function empezarMovimiento(foto) {
      const nv = normalDe(foto);
      desde = { pos: cam.pos.slice(), tgt: cam.tgt.slice(), roll: cam.roll };
            // Distancia a la que la cara entera (con su marco de aristas) entra en pantalla, también en vertical.
      const distancia = (S * 0.5 * 2.9) / (Math.tan((62 * Math.PI) / 360) * Math.min(1, canvas.width / canvas.height));
      hasta = { pos: [0, 1, 2].map((i) => foto.centro[i] + nv[i] * distancia), tgt: foto.centro.slice(), roll: 0, giro: (Math.random() < 0.5 ? -1 : 1) * (0.25 + Math.random() * 0.5), normal: nv };
      const baseUp = Math.abs(nv[1]) > 0.9 ? [0, 0, 1] : [0, 1, 0];
      hasta.der = norm(cross([-nv[0], -nv[1], -nv[2]], baseUp));
      hasta.arr = cross(hasta.der, [-nv[0], -nv[1], -nv[2]]);
      // Cada vez el sujeto recortado se adelanta hacia otro lado al azar: adelante y a la izquierda, a la derecha,
      // abajo o arriba (con un poco de variación para que no sea siempre idéntico).
      const dirs = [[-1, 0], [1, 0], [0, -1], [0, 1]];
      const d = dirs[Math.floor(Math.random() * dirs.length)];
      foto.der = hasta.der;
      foto.arr = hasta.arr;
      foto.dir = [d[0] + (Math.random() - 0.5) * 0.3, d[1] + (Math.random() - 0.5) * 0.3];
      actual = foto;
      fase = 'mover';
      tFase = 0;
      durFase = DUR_MOVER;
    }
    function empezarQuieto() {
      hold.pos = hasta.pos.slice(); hold.tgt = hasta.tgt.slice(); hold.roll = hasta.roll;
      fase = 'quieto';
      tFase = 0;
      durFase = 2.4 + Math.random() * 0.8;
    }

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      const w = Math.max(1, Math.round(canvas.clientWidth * dpr));
      const h = Math.max(1, Math.round(canvas.clientHeight * dpr));
      if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
      gl.viewport(0, 0, w, h);
    }

    // ---- Pulsos: cada bola recorre una arista del entramado y en cada nodo sigue por otra (sin volver atrás). ----
    // Se reciclan cerca de la cámara para que siempre haya flujo a la vista, aunque el viaje cruce todo el espacio.
    const ESTELA = [0, 0.16, 0.34, 0.55];     // distancia detrás de la cabeza, en celdas
    const BRILLO = [1, 0.5, 0.26, 0.12];
    const reducidoMov = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    const pulsos = [];
    const bufPulsos = gl.createBuffer();
    const datosPulsos = new Float32Array(PULSOS * ESTELA.length * 4);
    const entre = (a, b) => a + Math.random() * (b - a);
    function elegirRumbo(pu) {
      const opciones = [];
      for (let ax = 0; ax < 3; ax++) for (const sg of [-1, 1]) {
        if (pu.ax === ax && pu.sg === -sg) continue;   // nunca vuelve por donde vino
        const destino = pu.idx[ax] + sg;
        if (destino < n0 || destino > n1) continue;
        opciones.push([ax, sg]);
      }
      const [ax, sg] = opciones[Math.floor(Math.random() * opciones.length)] || [0, pu.idx[0] < 0 ? 1 : -1];
      pu.antAx = pu.ax; pu.antSg = pu.sg;
      pu.ax = ax; pu.sg = sg;
    }
    function reubicar(pu, centro) {
      const base = (v) => Math.max(n0, Math.min(n1, Math.round(v / S + 0.5)));
      pu.idx = [base(centro[0]) + Math.round(entre(-3, 3)), base(centro[1]) + Math.round(entre(-3, 3)), base(centro[2]) + Math.round(entre(-3, 3))]
        .map((v) => Math.max(n0, Math.min(n1, v)));
      pu.ax = 0; pu.sg = 1; pu.antAx = -1; pu.antSg = 0;
      elegirRumbo(pu);
      pu.p = Math.random();
      pu.v = entre(VEL_PULSO[0], VEL_PULSO[1]);
    }
    for (let i = 0; i < PULSOS; i++) { const pu = {}; reubicar(pu, [0, 0, 0]); pulsos.push(pu); }
    const nodoMundo = (idx, ax, desp) => {
      const q = [(idx[0] - 0.5) * S, (idx[1] - 0.5) * S, (idx[2] - 0.5) * S];
      q[ax] += desp;
      return q;
    };
    function actualizarPulsos(dt, centro) {
      let n = 0;
      for (const pu of pulsos) {
        pu.p += pu.v * dt * (reducidoMov ? 0.4 : 1);
        while (pu.p >= 1) { pu.idx[pu.ax] += pu.sg; pu.p -= 1; elegirRumbo(pu); }
        if (Math.hypot(pu.idx[0] * S - centro[0], pu.idx[1] * S - centro[1], pu.idx[2] * S - centro[2]) > 48) reubicar(pu, centro);
        for (let t = 0; t < ESTELA.length; t++) {
          const atras = ESTELA[t];
          let pos;
          if (atras <= pu.p) pos = nodoMundo(pu.idx, pu.ax, pu.sg * (pu.p - atras) * S);
          else if (pu.antAx >= 0) {
            // La estela dobra la esquina: sigue por la arista anterior, hacia atrás desde el nodo de salida.
            pos = nodoMundo(pu.idx, pu.antAx, -pu.antSg * (atras - pu.p) * S);
          } else pos = nodoMundo(pu.idx, pu.ax, 0);
          datosPulsos[n++] = pos[0]; datosPulsos[n++] = pos[1]; datosPulsos[n++] = pos[2]; datosPulsos[n++] = BRILLO[t];
        }
      }
      gl.bindBuffer(gl.ARRAY_BUFFER, bufPulsos);
      gl.bufferData(gl.ARRAY_BUFFER, datosPulsos, gl.DYNAMIC_DRAW);
    }

    let previo = 0;
    let parar = false;
    function frame(ahora) {
      if (parar) return;
      requestAnimationFrame(frame);
      const dt = previo ? Math.min((ahora - previo) / 1000, 0.05) : 0;
      previo = ahora;
      resize();
      tFase += dt;
      const t = ahora / 1000;

      if (!actual) {
        const primera = elegirSiguiente();
        if (primera) { empezarMovimiento(primera); cam.pos = hasta.pos.slice(); cam.tgt = hasta.tgt.slice(); cam.roll = hasta.roll; desde = null; empezarQuieto(); }
      } else if (fase === 'mover') {
        const k = Math.min(tFase / durFase, 1);
        const kp = salidaCuartica(k);
        const kt = salidaCubica(k);
        const sacudida = Math.sin(Math.PI * k);
        cam.pos = mezcla(desde.pos, hasta.pos, kp);
        cam.tgt = mezcla(desde.tgt, hasta.tgt, kt);
        cam.roll = desde.roll + (hasta.roll - desde.roll) * salidaCubica(k) + hasta.giro * Math.sin(Math.PI * k);
        // Temblor fuerte mientras se lanza.
        cam.pos = [cam.pos[0] + Math.sin(t * 61) * 0.5 * sacudida, cam.pos[1] + Math.sin(t * 53 + 1) * 0.5 * sacudida, cam.pos[2] + Math.sin(t * 47 + 2) * 0.5 * sacudida];
        cam.roll += Math.sin(t * 39) * 0.06 * sacudida;
        cam.fov = 62 + 30 * sacudida;
        if (k >= 1) empezarQuieto();
      } else {
        const k = Math.min(tFase / durFase, 1);
        // Deriva lenta hacia la foto y un temblor muy leve.
        const nv = hasta.normal;
        const avance = suave(k) * 1.1;
        // Deriva lenta hacia la foto y de costado: el paralaje es lo que hace que la capa recortada se vea en 3D.
        const lateral = (suave(k) - 0.5) * 4.5;
        const vertical = (suave(k) - 0.5) * 1.5;
        cam.pos = [0, 1, 2].map((i) => hold.pos[i] - nv[i] * avance + hasta.der[i] * lateral + hasta.arr[i] * vertical + Math.sin(t * 7 + i * 2) * 0.03);
        cam.tgt = hold.tgt.slice();
        cam.roll = hold.roll + Math.sin(t * 5) * 0.004;
        cam.fov = 62 + (cam.fov - 62) * 0.9;
        if (k >= 1) { const sig = elegirSiguiente(); if (sig) empezarMovimiento(sig); }
      }

      // Recorte: mientras la cámara está quieta sobre la foto el sujeto se adelanta (suave); cuando la cámara se va,
      // sigue avanzando, se desenfoca y se desvanece.
      for (const foto of fotos) {
        if (!foto.corte) continue;
        if (foto === actual && fase === 'quieto') { foto.prog += dt / durFase; foto.fade = 0; }
        else if (foto === actual) { foto.prog = 0; foto.fade = 0; }
        else if (foto.prog > 0) {
          foto.prog += dt * 0.5;
          foto.fade += dt / 0.9;
          if (foto.fade >= 1) { foto.prog = 0; foto.fade = 0; }
        }
      }

      // Nitidez: solo la foto en la que frena la cámara se aclara, unos segundos; las demás vuelven a quedar difusas.
      for (const foto of fotos) {
        if (!foto.listo) continue;
        const enfoque = foto === actual && ((fase === 'quieto' && tFase < durFase * 0.8) || (fase === 'mover' && tFase / durFase > 0.7));
        const veloc = enfoque ? 7 : 2.5;
        foto.nit += ((enfoque ? 1 : 0) - foto.nit) * Math.min(1, dt * veloc);
      }

      const f = norm(resta(cam.tgt, cam.pos));
      const base = Math.abs(f[1]) > 0.9 ? [0, 0, 1] : [0, 1, 0];
      const der = norm(cross(f, base));
      const arr = cross(der, f);
      const up = [0, 1, 2].map((i) => arr[i] * Math.cos(cam.roll) + der[i] * Math.sin(cam.roll));
      const vista = mirarA(cam.pos, cam.tgt, up);
      const proy = perspectiva((cam.fov * Math.PI) / 180, canvas.width / canvas.height, 0.1, 200);
      const vp = multiplicar(proy, vista);

      gl.clearColor(0, 0, 0, 1);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);

      // Fotos (opacas, con profundidad).
      gl.disable(gl.BLEND);
      gl.depthMask(true);
      gl.depthFunc(gl.LESS);
      gl.enable(gl.POLYGON_OFFSET_FILL);
      gl.polygonOffset(1, 1);
      gl.useProgram(pFoto);
      gl.uniformMatrix4fv(loc.foto.vp, false, vp);
      gl.uniform3fv(loc.foto.cam, cam.pos);
      gl.uniform1i(loc.foto.tex, 0);
      gl.uniform1i(loc.foto.blur, 1);
      gl.enableVertexAttribArray(loc.foto.a);
      gl.enableVertexAttribArray(loc.foto.b);
      for (const foto of fotos) {
        if (!foto.listo) continue;
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, foto.texB);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, foto.tex);
        // Ni bien el sujeto recortado empieza a adelantarse, la foto de fondo se desenfoca: así no se ve el sujeto duplicado atrás.
        const velo = foto.corte ? 1 - Math.min(Math.max(foto.prog / 0.1, 0), 1) : 1;
        gl.uniform1f(loc.foto.nit, foto.nit * velo);
        gl.bindBuffer(gl.ARRAY_BUFFER, foto.buf);
        gl.vertexAttribPointer(loc.foto.a, 3, gl.FLOAT, false, 20, 0);
        gl.vertexAttribPointer(loc.foto.b, 2, gl.FLOAT, false, 20, 12);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
      }
      gl.disableVertexAttribArray(loc.foto.b);
      gl.disable(gl.POLYGON_OFFSET_FILL);

      // Capas recortadas: delante de su foto, con alfa.
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.depthMask(false);
      gl.useProgram(pCorte);
      gl.uniformMatrix4fv(loc.corte.vp, false, vp);
      gl.uniform3fv(loc.corte.cam, cam.pos);
      gl.uniform1i(loc.corte.tex, 0);
      gl.uniform1i(loc.corte.blur, 1);
      gl.enableVertexAttribArray(loc.corte.a);
      gl.enableVertexAttribArray(loc.corte.b);
      for (const foto of fotos) {
        if (!foto.corte || !foto.listo || (foto.prog <= 0 && foto !== actual)) continue;
        const p = Math.max(foto.prog, 0);
        const avanzado = p <= 1 ? (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2) : 1 + (p - 1) * 0.6;
        const dz = 0.1 + DZ_CORTE * avanzado;
        const alfa = Math.pow(Math.max(1 - foto.fade, 0), 1.4);
        const nitidez = foto === actual ? 1 : Math.max(0, 1 - foto.fade * 2.2);
        gl.activeTexture(gl.TEXTURE1);
        gl.bindTexture(gl.TEXTURE_2D, foto.corte.texB);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, foto.corte.tex);
        const dir = foto.dir || [0, 0];
        const lat = LAT_CORTE * avanzado;
        const der = foto.der || [0, 0, 0];
        const arr = foto.arr || [0, 0, 0];
        gl.uniform3f(loc.corte.off,
          foto.nv[0] * dz + der[0] * dir[0] * lat + arr[0] * dir[1] * lat,
          foto.nv[1] * dz + der[1] * dir[0] * lat + arr[1] * dir[1] * lat,
          foto.nv[2] * dz + der[2] * dir[0] * lat + arr[2] * dir[1] * lat);
        gl.uniform1f(loc.corte.nit, nitidez);
        gl.uniform1f(loc.corte.alfa, alfa);
        gl.bindBuffer(gl.ARRAY_BUFFER, foto.buf);
        gl.vertexAttribPointer(loc.corte.a, 3, gl.FLOAT, false, 20, 0);
        gl.vertexAttribPointer(loc.corte.b, 2, gl.FLOAT, false, 20, 12);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
      }
      gl.disableVertexAttribArray(loc.corte.b);

      // Luz: aristas (cintas) y brillos en las intersecciones, sumando, escondidos detrás de las fotos.
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE);
      gl.depthMask(false);
      gl.depthFunc(gl.LEQUAL);
      gl.useProgram(pLineas);
      gl.uniformMatrix4fv(loc.lineas.vp, false, vp);
      gl.uniform3fv(loc.lineas.cam, cam.pos);
      gl.uniform1f(loc.lineas.ancho, 0.024);
      gl.uniform3f(loc.lineas.tinte, 1.0, 0.8, 0.45);
      gl.uniform1f(loc.lineas.gan, 0.75);
      gl.enableVertexAttribArray(loc.lineas.a);
      gl.enableVertexAttribArray(loc.lineas.o);
      gl.enableVertexAttribArray(loc.lineas.s);
      gl.bindBuffer(gl.ARRAY_BUFFER, bufEntramado);
      gl.vertexAttribPointer(loc.lineas.a, 3, gl.FLOAT, false, 28, 0);
      gl.vertexAttribPointer(loc.lineas.o, 3, gl.FLOAT, false, 28, 12);
      gl.vertexAttribPointer(loc.lineas.s, 1, gl.FLOAT, false, 28, 24);
      gl.drawArrays(gl.TRIANGLES, 0, nEntramado);
      gl.disableVertexAttribArray(loc.lineas.o);
      gl.disableVertexAttribArray(loc.lineas.s);

      gl.useProgram(pNodos);
      gl.uniformMatrix4fv(loc.nodos.vp, false, vp);
      gl.uniform3fv(loc.nodos.cam, cam.pos);
      gl.uniform1f(loc.nodos.escala, canvas.height / 900);
      gl.uniform3f(loc.nodos.tinte, 1.0, 0.88, 0.6);
      gl.enableVertexAttribArray(loc.nodos.a);
      gl.bindBuffer(gl.ARRAY_BUFFER, bufNodos);
      gl.vertexAttribPointer(loc.nodos.a, 3, gl.FLOAT, false, 0, 0);
      gl.drawArrays(gl.POINTS, 0, nNodos);

      // Pulsos de energía: sutiles, azul-blanco para distinguirse del ámbar de las aristas.
      actualizarPulsos(dt, cam.pos);
      gl.useProgram(pPulsos);
      gl.uniformMatrix4fv(locPulsos.vp, false, vp);
      gl.uniform3fv(locPulsos.cam, cam.pos);
      gl.uniform1f(locPulsos.escala, canvas.height / 900);
      gl.uniform3f(locPulsos.tinte, 0.55, 0.85, 1.0);
      gl.enableVertexAttribArray(locPulsos.a);
      gl.enableVertexAttribArray(locPulsos.k);
      gl.vertexAttribPointer(locPulsos.a, 3, gl.FLOAT, false, 16, 0);
      gl.vertexAttribPointer(locPulsos.k, 1, gl.FLOAT, false, 16, 12);
      gl.drawArrays(gl.POINTS, 0, PULSOS * ESTELA.length);
      gl.disableVertexAttribArray(locPulsos.k);
    }
    requestAnimationFrame(frame);
    return { detener() { parar = true; canvas.remove(); } };
  }

  window.TTRATesseract = { montar };
})();
