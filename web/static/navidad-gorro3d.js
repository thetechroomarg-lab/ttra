// Gorro de Papá Noel en 3D (WebGL) para la esquina de "Estoy cerca".
// Terciopelo con sheen, felpa y pompón hechos con capas de fibras, y la punta
// del bonete con un resorte que reacciona al scroll. Si WebGL no está
// disponible se queda el gorro SVG de navidad.js.
import * as T from "./vendor/three/three.module.min.js";

function ruido(w, h, fn) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const g = c.getContext("2d");
  fn(g, w, h);
  return c;
}

// Semilla fija: el gorro se ve igual en cada carga.
let semilla = 7;
const rnd = () => ((semilla = (semilla * 16807) % 2147483647) / 2147483647);

function texFibras() {
  const c = ruido(256, 256, (g, w, h) => {
    g.fillStyle = "#000"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 5200; i++) {
      const v = 70 + Math.floor(rnd() * 185);
      g.fillStyle = `rgb(${v},${v},${v})`;
      g.beginPath(); g.arc(rnd() * w, rnd() * h, 0.7 + rnd() * 1.3, 0, 7); g.fill();
    }
  });
  const t = new T.CanvasTexture(c);
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.colorSpace = T.NoColorSpace;
  return t;
}

function texTela() {
  const c = ruido(256, 256, (g, w, h) => {
    g.fillStyle = "#808080"; g.fillRect(0, 0, w, h);
    for (let i = 0; i < 9000; i++) {
      const v = 90 + Math.floor(rnd() * 80);
      g.fillStyle = `rgba(${v},${v},${v},.5)`;
      g.fillRect(rnd() * w, rnd() * h, 1 + rnd() * 2, 1 + rnd() * 2);
    }
  });
  const t = new T.CanvasTexture(c);
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.repeat.set(10, 10);
  return t;
}

function entorno(renderer) {
  const esc = new T.Scene();
  const cielo = new T.Mesh(
    new T.SphereGeometry(10, 32, 16),
    new T.MeshBasicMaterial({ side: T.BackSide, vertexColors: true })
  );
  const pos = cielo.geometry.attributes.position, col = [];
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i) / 10;
    const k = 0.18 + 0.5 * Math.max(0, y);
    col.push(k * 0.9, k * 0.95, k * 1.05);
  }
  cielo.geometry.setAttribute("color", new T.Float32BufferAttribute(col, 3));
  esc.add(cielo);
  const panel = (x, y, z, w, h, c) => {
    const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(6), side: T.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); esc.add(m);
  };
  panel(-6, 6, 5, 6, 5, "#fff3e0");
  panel(6, 3, -4, 4, 6, "#bcd6ff");
  panel(0, 7, 0, 8, 3, "#ffffff");
  const pm = new T.PMREMGenerator(renderer);
  const rt = pm.fromScene(esc, 0.04);
  pm.dispose();
  return rt.texture;
}

export function montar3D(contenedor) {
  let renderer;
  try {
    renderer = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
  } catch {
    return false;
  }
  renderer.setClearColor(0x000000, 0);
  renderer.outputColorSpace = T.SRGBColorSpace;
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  const canvas = renderer.domElement;
  canvas.className = "nv-gorro-canvas";

  const escena = new T.Scene();
  escena.environment = entorno(renderer);
  escena.environmentIntensity = 0.75;

  const cam = new T.PerspectiveCamera(22, 1, 1, 40);
  const elev = 0.34, dist = 16.9, miraY = 1.5;
  cam.position.set(0, miraY + dist * Math.sin(elev), dist * Math.cos(elev));
  cam.lookAt(0, miraY, 0);

  const luzClave = new T.DirectionalLight(0xfff0dc, 2.4);
  luzClave.position.set(-4, 6, 5);
  const luzBorde = new T.DirectionalLight(0x9cc0ff, 1.1);
  luzBorde.position.set(5, 2, -4);
  escena.add(luzClave, luzBorde, new T.HemisphereLight(0xffffff, 0x553333, 0.5));

  // ----- Materiales -----
  const bumpTela = texTela();
  const terciopelo = new T.MeshPhysicalMaterial({
    color: 0x7b1230, roughness: 0.85, metalness: 0,
    sheen: 1, sheenColor: new T.Color(0xd9566f), sheenRoughness: 0.45,
    bumpMap: bumpTela, bumpScale: 1.4, side: T.DoubleSide,
  });
  const fibras = texFibras();
  const capasFelpa = (geomFn, n, c0, c1, repeat) => {
    const grupo = new T.Group();
    for (let i = 0; i <= n; i++) {
      const k = i / n;
      const mat = new T.MeshStandardMaterial({
        color: new T.Color(c0).lerp(new T.Color(c1), k),
        roughness: 0.95, metalness: 0,
        alphaMap: fibras, alphaTest: i === 0 ? 0 : 0.06 + k * 0.7,
        side: T.DoubleSide,
      });
      if (i > 0) mat.alphaMap = fibras.clone(), mat.alphaMap.needsUpdate = true;
      if (mat.alphaMap) mat.alphaMap.repeat.set(repeat[0], repeat[1]);
      const m = new T.Mesh(geomFn(k), mat);
      grupo.add(m);
    }
    return grupo;
  };

  const gorro = new T.Group();
  escena.add(gorro);

  // ----- Puño de felpa: banda gruesa y redondeada (como el del gorro real) -----
  const CX = 1.0, HW = 0.17, HH = 0.3, N = 3.4;
  const perfil = [];
  for (let i = 0; i <= 48; i++) {
    const a = (i / 48) * Math.PI * 2;
    const c = Math.cos(a), s = Math.sin(a);
    perfil.push(new T.Vector2(CX + HW * Math.sign(c) * Math.pow(Math.abs(c), 2 / N), HH * Math.sign(s) * Math.pow(Math.abs(s), 2 / N)));
  }
  const borde = capasFelpa(
    (k) => {
      const g = new T.LatheGeometry(perfil, 96);
      g.computeVertexNormals();
      const p = g.attributes.position, n = g.attributes.normal;
      for (let i = 0; i < p.count; i++) {
        const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
        const rr = Math.hypot(x, z);
        const a = Math.atan2(z, x);
        const bulto = 1 + 0.035 * Math.sin(a * 5) + 0.02 * Math.sin(a * 11 + 1);
        // empuja hacia afuera del perfil para armar las capas de fibras
        const dx = rr - CX, dy = y;
        const len = Math.hypot(dx, dy) || 1;
        const d = k * 0.075;
        const rn = (rr + (dx / len) * d) * bulto;
        p.setXYZ(i, Math.cos(a) * rn, y + (dy / len) * d, Math.sin(a) * rn);
      }
      g.computeVertexNormals();
      return g;
    },
    9, 0xc9cfd9, 0xfffaf2, [26, 5]
  );
  gorro.add(borde);

  // ----- Cono de terciopelo (se rearma cada cuadro para doblar la punta) -----
  const SEG_R = 56, SEG_L = 70, LARGO = 2.6, R0 = 0.97;
  const geoCono = new T.BufferGeometry();
  const pos = new Float32Array((SEG_R + 1) * (SEG_L + 1) * 3);
  const uv = new Float32Array((SEG_R + 1) * (SEG_L + 1) * 2);
  const idx = [];
  for (let l = 0; l <= SEG_L; l++) {
    for (let r = 0; r <= SEG_R; r++) {
      const i = l * (SEG_R + 1) + r;
      uv[i * 2] = r / SEG_R; uv[i * 2 + 1] = l / SEG_L;
      if (l < SEG_L && r < SEG_R) {
        const a = i, b = i + 1, c = i + SEG_R + 1, d = c + 1;
        idx.push(a, c, b, b, c, d);
      }
    }
  }
  geoCono.setAttribute("position", new T.BufferAttribute(pos, 3));
  geoCono.setAttribute("uv", new T.BufferAttribute(uv, 2));
  geoCono.setIndex(idx);
  const cono = new T.Mesh(geoCono, terciopelo);
  gorro.add(cono);

  const LEAN = 0.25; // el cono se inclina hacia la diagonal de la esquina; el aro queda alineado a los ejes de la foto
  const BASE_CURVA = 1.3; // cuánto se dobla la punta en reposo (rad)
  const punta = new T.Vector3(), dirPunta = new T.Vector3();

  function armarCono(dinamico) {
    let px = 0, py = -0.2, ang = 0, prevT = 0;
    const ds = LARGO / SEG_L;
    for (let l = 0; l <= SEG_L; l++) {
      const t = l / SEG_L;
      const th = LEAN * t + BASE_CURVA * Math.pow(t, 1.9) + dinamico * Math.pow(t, 3.2);
      if (l > 0) {
        const m = (th + ang) / 2;
        px += -Math.sin(m) * ds;
        py += Math.cos(m) * ds;
      }
      ang = th; prevT = t;
      const radio = R0 * Math.pow(1 - t, 0.75) * (1 + 0.14 * Math.sin(Math.PI * Math.min(1, t * 1.15))) + 0.05;
      const nx = Math.cos(th), ny = Math.sin(th);
      for (let r = 0; r <= SEG_R; r++) {
        const phi = (r / SEG_R) * Math.PI * 2;
        const arruga = 1 + 0.05 * t * Math.sin(5 * phi + 2.5 * t) + 0.025 * Math.sin(9 * phi - 4 * t) * t;
        const rr = radio * arruga;
        const i = (l * (SEG_R + 1) + r) * 3;
        pos[i] = px + nx * rr * Math.cos(phi);
        pos[i + 1] = py + ny * rr * Math.cos(phi);
        pos[i + 2] = rr * Math.sin(phi);
      }
    }
    punta.set(px, py, 0);
    dirPunta.set(-Math.sin(ang), Math.cos(ang), 0);
    geoCono.attributes.position.needsUpdate = true;
    geoCono.computeVertexNormals();
  }

  // ----- Pompón (esfera con capas de fibras) -----
  const radioPom = 0.46;
  const pompon = capasFelpa(
    (k) => new T.SphereGeometry(radioPom + k * 0.11, 48, 32),
    12, 0xaeb7c4, 0xffffff, [7, 4]
  );
  gorro.add(pompon);

  // Resorte de la punta
  let ang = 0, vel = 0;
  const K = 55, C = 3.6;
  let ultimoY = window.scrollY, impulso = 0;
  function alScroll() {
    const y = window.scrollY;
    impulso += y - ultimoY;
    ultimoY = y;
  }
  window.addEventListener("scroll", alScroll, { passive: true });

  const reducir = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function medir() {
    const r = contenedor.getBoundingClientRect();
    const w = Math.max(2, Math.round(r.width)), h = Math.max(2, Math.round(r.height));
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h, false);
    cam.aspect = w / h;
    cam.updateProjectionMatrix();
    // El centro del aro (donde iría la cabeza) cae justo sobre el vértice
    // superior izquierdo de la sección.
    const v = new T.Vector3(0, 0, 0).project(cam);
    // y se mete un poco en la foto para que el puño apoye sobre la imagen
    const s = r.width / 2.86;
    // En pantallas angostas el pompón colgando se saldría por el borde: el
    // gorro se corre hacia adentro de la foto lo justo para que entre entero.
    const izq = contenedor.parentElement.getBoundingClientRect().left;
    const falta = window.innerWidth < 720 ? Math.max(0, s * 1.05 + 8 - izq - s * 0.2) : 0;
    contenedor.style.left = -((v.x * 0.5 + 0.5) * r.width) + s * 0.2 + falta + "px";
    contenedor.style.top = -((-v.y * 0.5 + 0.5) * r.height) + s * 0.2 + "px";
  }

  // El puño queda con su abertura mirando la esquina; el gorro se acuesta
  // hacia la izquierda como el de la referencia.
  gorro.rotation.set(0.22, 0, 0.75);

  let raf = 0, t0 = performance.now(), visible = true;
  function cuadro(ahora) {
    raf = 0;
    const dt = Math.min(0.033, (ahora - t0) / 1000);
    t0 = ahora;
    if (!reducir) {
      // La punta se queda atrás respecto del scroll: baja el scroll, sube la punta.
      vel += Math.max(-1, Math.min(1, impulso * 0.02)) * 26;
      impulso = 0;
      vel += (-K * ang - C * vel) * dt;
      ang += vel * dt;
      ang = Math.max(-1.4, Math.min(1.4, ang));
    }
    const balanceo = reducir ? 0 : Math.sin(ahora / 1500) * 0.05;
    armarCono(ang + balanceo);
    pompon.position.copy(punta).addScaledVector(dirPunta, 0.06);
    renderer.render(escena, cam);
    if (visible && !document.hidden && !reducir) raf = requestAnimationFrame(cuadro);
  }
  const arrancar = () => { if (!raf) { t0 = performance.now(); raf = requestAnimationFrame(cuadro); } };

  new IntersectionObserver((es) => {
    visible = es.some((e) => e.isIntersecting);
    if (visible) arrancar();
  }, { rootMargin: "200px" }).observe(contenedor);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) arrancar(); });
  new ResizeObserver(() => { medir(); arrancar(); }).observe(contenedor);
  window.addEventListener("resize", () => { medir(); arrancar(); });

  contenedor.appendChild(canvas);
  contenedor.classList.add("nv-3d");
  medir();
  arrancar();
  return true;
}
