// Tema navideño del home. Solo decora encima de la interfaz: no toca tamaños,
// layout ni funciones. Activo del 8/12/2026 al 31/12/2026 (hora Argentina,
// UTC-3 fijo); el 1/1/2027 se apaga solo.
// Para ver el boceto fuera de fecha: /?navidad=1  (y /?navidad=0 lo apaga).
(function () {
  "use strict";

  const DESDE = Date.UTC(2026, 11, 8, 3, 0, 0); // 8/12 00:00 AR
  const HASTA = Date.UTC(2027, 0, 1, 3, 0, 0); // 1/1/2027 00:00 AR (excluido)

  function activo() {
    try {
      const q = new URLSearchParams(location.search).get("navidad");
      if (q === "1") return true;
      if (q === "0") return false;
    } catch {}
    const ahora = Date.now();
    return ahora >= DESDE && ahora < HASTA;
  }
  if (!activo()) return;

  const raiz = document.documentElement;
  raiz.setAttribute("data-navidad", "on");

  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "/navidad.css";
  document.head.appendChild(css);

  // ---------- Bolas de navidad en las esquinas ----------
  let uid = 0;
  function bola({ color, brillo, sombra, tam, cuerda, clase }) {
    const id = "nv" + ++uid;
    return (
      `<div class="nv-bola ${clase}" style="--tam:${tam}px;--cuerda:${cuerda}px">` +
      `<svg viewBox="0 0 60 ${cuerda + 66}" width="${tam}" height="${(tam * (cuerda + 66)) / 60}" aria-hidden="true">` +
      `<defs><radialGradient id="${id}" cx="35%" cy="30%" r="75%">` +
      `<stop offset="0" stop-color="${brillo}"/><stop offset=".45" stop-color="${color}"/><stop offset="1" stop-color="${sombra}"/>` +
      `</radialGradient></defs>` +
      `<line x1="30" y1="0" x2="30" y2="${cuerda}" stroke="#8a8f98" stroke-width="1.2"/>` +
      `<rect x="25" y="${cuerda}" width="10" height="8" rx="2" fill="#d9b24a"/>` +
      `<circle cx="30" cy="${cuerda + 38}" r="28" fill="url(#${id})"/>` +
      `<ellipse cx="21" cy="${cuerda + 27}" rx="7" ry="4.5" fill="#fff" opacity=".55" transform="rotate(-30 21 ${cuerda + 27})"/>` +
      `</svg></div>`
    );
  }

  const PALETA = {
    oro: ["#d9a521", "#fff0b0", "#8f6410"],
    plata: ["#aeb8c4", "#ffffff", "#5d6773"],
    rojo: ["#c0392b", "#ff9b8c", "#6e1a12"],
    pino: ["#1f7a5c", "#8fe0c0", "#0d3d2d"],
    azul: ["#2f5aa8", "#a9c6ff", "#152a54"],
  };
  const mk = (p, tam, cuerda, clase) =>
    bola({ color: PALETA[p][0], brillo: PALETA[p][1], sombra: PALETA[p][2], tam, cuerda, clase });

  const deco = document.createElement("div");
  deco.className = "nv-deco";
  deco.setAttribute("aria-hidden", "true");
  deco.innerHTML =
    `<div class="nv-esquina nv-tl">` +
    mk("rojo", 30, 26, "nv-b1") + mk("oro", 22, 60, "nv-b2") + mk("plata", 18, 12, "nv-b3") +
    `</div>` +
    `<div class="nv-esquina nv-tr">` +
    mk("azul", 30, 30, "nv-b1") + mk("plata", 22, 66, "nv-b2") + mk("oro", 18, 14, "nv-b3") +
    `</div>`;


  // ---------- Pueblo nevado al pie de la página: el taller de Papá Noel ----------
  function casa(x, base, w, h, pared, techo, chim) {
    const ap = base - h - w * 0.5, lt = base - h;
    const t = 0.42, rx = x + w + 8, lx = x - 8, cx = x + w / 2;
    const pr = [cx + (rx - cx) * t, ap + (lt - ap) * t], pl = [cx - (cx - lx) * t, ap + (lt - ap) * t];
    return (
      (chim ? `<rect x="${x + w * 0.68}" y="${ap + w * 0.1}" width="${w * 0.12}" height="${w * 0.3}" fill="#7b4a3a"/>` +
        `<rect x="${x + w * 0.66}" y="${ap + w * 0.06}" width="${w * 0.16}" height="${w * 0.06}" rx="2" fill="#fff"/>` +
        `<g class="nv-humo" style="--d:${(x % 7) * 0.4}s"><circle cx="${x + w * 0.74}" cy="${ap}" r="5"/><circle cx="${x + w * 0.74 + 6}" cy="${ap - 14}" r="7"/><circle cx="${x + w * 0.74 + 2}" cy="${ap - 30}" r="9"/></g>` : "") +
      `<rect x="${x}" y="${lt}" width="${w}" height="${h}" fill="${pared}"/>` +
      `<polygon points="${lx},${lt} ${cx},${ap} ${rx},${lt}" fill="${techo}"/>` +
      `<polygon points="${cx},${ap - 3} ${pr[0]},${pr[1]} ${cx + (pr[0] - cx) * 0.5},${pr[1] + 6} ${cx},${pr[1] - 2} ${cx - (cx - pl[0]) * 0.5},${pl[1] + 6} ${pl[0]},${pl[1]}" fill="#f7fbff"/>` +
      `<rect x="${x + w * 0.14}" y="${lt + h * 0.3}" width="${w * 0.22}" height="${h * 0.3}" rx="2" fill="#ffd36b" class="nv-ven"/>` +
      `<rect x="${x + w * 0.64}" y="${lt + h * 0.3}" width="${w * 0.22}" height="${h * 0.3}" rx="2" fill="#ffd36b" class="nv-ven"/>` +
      `<rect x="${x + w * 0.42}" y="${base - h * 0.5}" width="${w * 0.16}" height="${h * 0.5}" rx="2" fill="#5a3b2c"/>`
    );
  }
  function pino(x, base, s) {
    return (
      `<rect x="${x - 3 * s}" y="${base - 10 * s}" width="${6 * s}" height="${10 * s}" fill="#5a3b2c"/>` +
      [0, 1, 2].map((i) => {
        const y = base - 10 * s - i * 22 * s, a = (34 - i * 8) * s;
        return `<polygon points="${x - a},${y} ${x},${y - 34 * s} ${x + a},${y}" fill="#1f5a46"/>` +
          `<polygon points="${x - a * 0.55},${y - 14 * s} ${x},${y - 34 * s} ${x + a * 0.55},${y - 14 * s} ${x + a * 0.25},${y - 10 * s} ${x},${y - 15 * s} ${x - a * 0.25},${y - 9 * s}" fill="#f7fbff"/>`;
      }).join("")
    );
  }
  function baston(x, base) {
    return `<rect x="${x}" y="${base - 46}" width="5" height="46" rx="2" fill="#fff"/>` +
      [8, 22, 36].map((o) => `<rect x="${x}" y="${base - 46 + o}" width="5" height="5" fill="#d33a2c"/>`).join("") +
      `<path d="M${x + 2.5} ${base - 46} q0 -9 9 -9" stroke="#d33a2c" stroke-width="5" fill="none" stroke-linecap="round"/>`;
  }
  function regalo(x, base, s, c) {
    return `<rect x="${x}" y="${base - 14 * s}" width="${14 * s}" height="${14 * s}" fill="${c}"/>` +
      `<rect x="${x + 6 * s}" y="${base - 14 * s}" width="${2.4 * s}" height="${14 * s}" fill="#ffd36b"/>` +
      `<rect x="${x}" y="${base - 8 * s}" width="${14 * s}" height="${2.4 * s}" fill="#ffd36b"/>`;
  }

  function taller(cx, base) {
    const w = 190, h = 82, x = cx - w / 2, lt = base - h, ap = lt - 70;
    return (
      // torre con estrella
      `<rect x="${cx - 14}" y="${ap - 60}" width="28" height="70" fill="#8a3b34"/>` +
      `<polygon points="${cx - 20},${ap - 60} ${cx},${ap - 96} ${cx + 20},${ap - 60}" fill="#c0392b"/>` +
      `<polygon points="${cx},${ap - 100} ${cx + 4},${ap - 108} ${cx + 12},${ap - 110} ${cx + 5},${ap - 115} ${cx + 7},${ap - 123} ${cx},${ap - 118} ${cx - 7},${ap - 123} ${cx - 5},${ap - 115} ${cx - 12},${ap - 110} ${cx - 4},${ap - 108}" fill="#ffd36b" class="nv-estrella"/>` +
      `<circle cx="${cx}" cy="${ap - 38}" r="8" fill="#ffd36b" class="nv-ven"/>` +
      // cuerpo
      `<rect x="${x}" y="${lt}" width="${w}" height="${h}" fill="#a8453a"/>` +
      `<polygon points="${x - 14},${lt} ${cx},${ap} ${x + w + 14},${lt}" fill="#6e2a25"/>` +
      `<polygon points="${cx},${ap - 3} ${cx + 70},${ap + 28} ${cx + 38},${ap + 36} ${cx + 20},${ap + 26} ${cx},${ap + 38} ${cx - 22},${ap + 27} ${cx - 40},${ap + 37} ${cx - 70},${ap + 28}" fill="#f7fbff"/>` +
      // chimeneas con humo
      [x + 24, x + w - 44].map((c, i) =>
        `<rect x="${c}" y="${ap + 18}" width="20" height="46" fill="#7b4a3a"/><rect x="${c - 3}" y="${ap + 14}" width="26" height="8" rx="3" fill="#fff"/>` +
        `<g class="nv-humo" style="--d:${i * 1.3}s"><circle cx="${c + 10}" cy="${ap + 8}" r="6"/><circle cx="${c + 16}" cy="${ap - 8}" r="8"/><circle cx="${c + 10}" cy="${ap - 26}" r="10"/></g>`).join("") +
      // trineo sobre el techo
      `<g transform="translate(${cx - 14},${lt - 44})"><path d="M0 18 q-4 -10 6 -10 h26 q6 0 6 8 l-4 6 h-30 z" fill="#c0392b"/><path d="M-4 24 h44 q6 0 6 -6" stroke="#ffd36b" stroke-width="3" fill="none" stroke-linecap="round"/></g>` +
      // ventanas grandes (herramientas / luz)
      [0.1, 0.27, 0.64, 0.81].map((f) => `<rect x="${x + w * f}" y="${lt + 16}" width="${w * 0.09}" height="26" rx="3" fill="#ffd36b" class="nv-ven"/>`).join("") +
      // cartel
      `<rect x="${cx - 52}" y="${lt + 6}" width="104" height="22" rx="4" fill="#3b2418"/>` +
      `<text x="${cx}" y="${lt + 22}" text-anchor="middle" font-family="Georgia,serif" font-weight="700" font-size="14" letter-spacing="2" fill="#ffd36b">TALLER</text>` +
      // puerta grande
      `<rect x="${cx - 20}" y="${base - 46}" width="40" height="46" rx="20 20 0 0" fill="#3b2418"/>` +
      `<rect x="${cx - 14}" y="${base - 40}" width="28" height="40" rx="14 14 0 0" fill="#ffd36b" class="nv-ven"/>` +
      // guirnalda
      `<path d="M${x} ${lt + 50} q${w / 8} 14 ${w / 4} 0 t${w / 4} 0 t${w / 4} 0 t${w / 4} 0" stroke="#2f8f64" stroke-width="3" fill="none"/>` +
      [0.1, 0.35, 0.6, 0.85].map((f, i) => `<circle cx="${x + w * f}" cy="${lt + 56}" r="3.4" fill="${["#ff6b5a", "#ffd36b", "#7db7ff", "#ff6b5a"][i]}"/>`).join("") +
      baston(cx - 56, base) + baston(cx + 51, base) +
      regalo(cx + 70, base, 1.2, "#2f5aa8") + regalo(cx - 92, base, 1, "#c0392b") + regalo(cx + 88, base, 0.8, "#2f8f64")
    );
  }

  function pueblo() {
    const base = 236;
    const casas = [
      [90, 52, 54, "#b9754f", "#7a3b2e", true], [200, 58, 62, "#7d9bb8", "#3f4f6e", false],
      [330, 50, 50, "#c08a5a", "#2f5f4b", true], [468, 60, 58, "#9b6f93", "#5a3a57", false],
      [985, 58, 58, "#c0845d", "#6a3b2f", true], [1100, 52, 56, "#6f98a6", "#3b5566", false],
      [1215, 60, 62, "#b9754f", "#2f5f4b", true], [1330, 50, 52, "#9d8a6a", "#5a4630", false],
    ];
    const pinos = [[40, 1], [165, 0.8], [290, 1.1], [425, 0.9], [560, 1.2], [880, 1.15], [945, 0.85], [1070, 1], [1185, 0.8], [1300, 1.1], [1410, 0.95]];
    return (
      `<svg viewBox="0 0 1440 300" preserveAspectRatio="xMidYMax slice" aria-hidden="true">` +
      `<defs><linearGradient id="nvNieve" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#dbe7f3"/></linearGradient>` +
      `<linearGradient id="nvCielo" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9fc2e6" stop-opacity="0"/><stop offset="1" stop-color="#9fc2e6" stop-opacity=".22"/></linearGradient></defs>` +
      `<rect width="1440" height="300" fill="url(#nvCielo)"/>` +
      `<path d="M0 205 C180 170 330 215 520 190 S900 165 1100 195 S1350 180 1440 195 V300 H0Z" fill="#cfdeee"/>` +
      pinos.map(([x, s]) => pino(x, base - 4, s * 0.8)).join("") +
      casas.map(([x, h, w, p, t, c]) => casa(x, base, w, h, p, t, c)).join("") +
      taller(720, base + 2) +
      // farolas
      [610, 840, 560, 1040].map((x) => `<rect x="${x}" y="${base - 38}" width="3" height="38" fill="#4b4f57"/><circle cx="${x + 1.5}" cy="${base - 40}" r="5" fill="#ffd36b" class="nv-ven"/>`).join("") +
      // nieve acumulada en primer plano (tapa las bases)
      `<path d="M0 252 C120 232 260 258 420 244 S700 262 900 246 S1250 258 1440 240 V300 H0Z" fill="url(#nvNieve)"/>` +
      `<path d="M0 276 C200 262 380 282 620 270 S1020 284 1240 268 S1400 276 1440 270 V300 H0Z" fill="#fff"/>` +
      `</svg>`
    );
  }

  function montarPueblo() {
    const el = document.createElement("div");
    el.className = "nv-pueblo";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = pueblo();
    document.body.appendChild(el);
  }

  // ---------- Gorro de Papá Noel enganchado en la esquina de "Estoy cerca" ----------
  function gorro() {
    return (
      `<svg viewBox="0 0 300 300" aria-hidden="true">` +
      `<defs>` +
      `<linearGradient id="nvg-rojo" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#9c2218"/><stop offset=".45" stop-color="#d93a2b"/><stop offset="1" stop-color="#a62419"/></linearGradient>` +
      `<linearGradient id="nvg-piel" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#d7dee8"/></linearGradient>` +
      `<radialGradient id="nvg-pom" cx="38%" cy="34%" r="70%"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#cfd7e2"/></radialGradient>` +
      `</defs>` +
      `<path d="M52 262 C56 150 98 56 192 38 C236 30 270 62 264 112 C260 154 250 205 248 262 Z" fill="url(#nvg-rojo)"/>` +
      `<path d="M92 250 C96 160 124 92 176 62" stroke="#ff8a7a" stroke-opacity=".35" stroke-width="10" stroke-linecap="round" fill="none"/>` +
      `<circle cx="262" cy="122" r="34" fill="url(#nvg-pom)"/>` +
      `<circle cx="252" cy="112" r="8" fill="#fff" opacity=".8"/>` +
      `<rect x="30" y="238" width="240" height="54" rx="27" fill="url(#nvg-piel)"/>` +
      `<g fill="#fff">` +
      [58, 92, 126, 160, 194, 228].map((x, i) => `<circle cx="${x}" cy="${i % 2 ? 284 : 246}" r="9"/>`).join("") +
      `</g>` +
      `</svg>`
    );
  }
  function montarGorro() {
    const sec = document.querySelector(".ttra-about");
    if (!sec || sec.querySelector(".nv-gorro")) return;
    const el = document.createElement("div");
    el.className = "nv-gorro";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = gorro();
    sec.appendChild(el);
    // Versión 3D (WebGL); si falla, queda el gorro SVG de arriba.
    import("/navidad-gorro3d.js")
      .then((m) => { if (m.montar3D(el)) el.classList.add("nv-3d"); })
      .catch(() => {});
  }

  function montar() {
    montarPueblo();
    montarGorro();
    document.body.appendChild(deco);
  }

  // ---------- Nieve (canvas fijo, detrás de todo el contenido) ----------
  const lienzo = document.createElement("canvas");
  lienzo.className = "nv-nieve";
  lienzo.setAttribute("aria-hidden", "true");
  const ctx = lienzo.getContext("2d");
  const reducir = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let w = 0, h = 0, dpr = 1, copos = [], raf = 0, t0 = 0;

  function medir() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = window.innerWidth;
    h = window.innerHeight;
    lienzo.width = Math.round(w * dpr);
    lienzo.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const n = Math.round(Math.min(170, Math.max(48, (w * h) / 8000)));
    copos = Array.from({ length: n }, () => nuevo(true));
  }

  function nuevo(inicial) {
    const z = Math.random(); // profundidad: 0 lejos, 1 cerca
    return {
      x: Math.random() * w,
      y: inicial ? Math.random() * h : -10,
      r: 1.3 + z * 3,
      vy: 14 + z * 34, // px/s
      fase: Math.random() * Math.PI * 2,
      deriva: 6 + Math.random() * 14,
      a: 0.35 + z * 0.5,
    };
  }

  function pintar(ts) {
    const dt = Math.min(0.05, (ts - t0) / 1000 || 0.016);
    t0 = ts;
    const claro = raiz.getAttribute("data-classic-theme") === "light";
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = claro ? "#8fa9c9" : "#ffffff";
    for (const c of copos) {
      c.y += c.vy * dt;
      c.fase += dt * 0.9;
      c.x += Math.sin(c.fase) * c.deriva * dt;
      if (c.y - c.r > h) Object.assign(c, nuevo(false), { x: Math.random() * w });
      if (c.x < -10) c.x = w + 10;
      else if (c.x > w + 10) c.x = -10;
      ctx.globalAlpha = claro ? c.a * 0.75 : c.a;
      ctx.beginPath();
      ctx.arc(c.x, c.y, c.r, 0, 6.2832);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    raf = requestAnimationFrame(pintar);
  }

  function arrancar() {
    cancelAnimationFrame(raf);
    t0 = performance.now();
    if (reducir) {
      pintar(t0);
      cancelAnimationFrame(raf); // un solo cuadro, sin movimiento
    } else {
      raf = requestAnimationFrame(pintar);
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancelAnimationFrame(raf);
    else arrancar();
  });
  let rt;
  window.addEventListener("resize", () => {
    clearTimeout(rt);
    rt = setTimeout(() => { medir(); arrancar(); }, 150);
  });

  function iniciar() {
    document.body.insertBefore(lienzo, document.body.firstChild);
    montar();
    medir();
    arrancar();
  }
  if (document.body) iniciar();
  else document.addEventListener("DOMContentLoaded", iniciar);
})();
