"""Exporta /blackhole a video cuadro por cuadro (reloj virtual, sin depender de la velocidad de la GPU).

Modos:
  zoom  --dur 510 --t0 A --t1 B   cae al horizonte (duración total del zoom = dur) y graba de A a B segundos
  tess  --len 90                  graba el tesseract desde que aparece (fundido incluido) durante len segundos
  audio --total 600 --dur 510     renderiza la banda sonora completa (offline) a un WAV

Uso: .venv/bin/python scripts/render_blackhole_video.py zoom --t0 0 --t1 60 --out output/blackhole/z0.mp4
"""
import argparse, base64, struct, subprocess, sys, threading, http.server, functools, socketserver
from pathlib import Path
from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
FPS = 30
W, H = 1920, 1080


def servir():
    class Q(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Q, directory=str(STATIC))
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), h)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def parchear(page, dur, r0=0.0, audio_off=True):
    def audio(route):
        r = route.fetch()
        js = r.text().replace("const DURACION = 45;", f"const DURACION = {dur};")
        route.fulfill(response=r, body=js)

    def main(route):
        r = route.fetch()
        js = r.text().replace("let recorrido = 0;", f"let recorrido = {r0};").replace("let transcurrido = 0;", f"let transcurrido = {r0};")
        route.fulfill(response=r, body=js)

    page.route("**/blackhole-audio.js", audio)
    page.route("**/blackhole.js", main)
    # Sin sonido en el video: el audio se renderiza aparte. La pantalla "necesita gesto" y no hace falta.
    page.add_init_script("window.AudioContext = undefined; window.webkitAudioContext = undefined;")
    # El fundido de adentro es una transición CSS (no sigue el reloj virtual): se maneja a mano.
    page.add_init_script("""
      window.__fade = function(vt){
        const h = document.getElementById('humanidad'); if(!h) return -1;
        h.style.transition = 'none';
        if (h.classList.contains('visible')) {
          if (window.__vis == null) window.__vis = vt;
          const k = Math.min((vt - window.__vis) / 6000, 1);
          h.style.opacity = k * k * (3 - 2 * k);
          return window.__vis;
        }
        return -1;
      };""")


def abrir(p, port, dur, r0=0.0):
    b = p.chromium.launch(args=["--use-angle=metal", "--enable-gpu-rasterization", "--ignore-gpu-blocklist"])
    page = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
    parchear(page, dur, r0)
    page.clock.install(time=0)
    page.clock.pause_at(1000)  # el tiempo solo avanza con run_for (si no, corre también en tiempo real)
    page.goto(f"http://127.0.0.1:{port}/blackhole.html")
    return b, page


def ffmpeg(out):
    return subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                             "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)], stdin=subprocess.PIPE)


def grabar(page, frames, out, fade=False, t_ini=0):
    ff = ffmpeg(out)
    for i in range(frames):
        delta = round((i + 1) * 1000 / FPS) - round(i * 1000 / FPS)
        page.clock.run_for(delta // 2)  # dos ticks (~1/60 s) por cuadro de video
        page.clock.run_for(delta - delta // 2)
        if fade:
            page.evaluate("vt => window.__fade(vt)", t_ini + (i + 1) * 1000 / FPS)
        ff.stdin.write(page.screenshot(type="jpeg", quality=95))
        if i % 300 == 0:
            print(f"{out.name}: {i}/{frames}", flush=True)
    ff.stdin.close(); ff.wait()


def cmd_zoom(a):
    srv, port = servir()
    with sync_playwright() as p:
        b, page = abrir(p, port, a.dur, max(0.0, a.t0 - 0.2))
        page.wait_for_timeout(1500)
        page.clock.run_for(200)  # calentamiento: esos 0,2 s ya están descontados en r0
        grabar(page, int((a.t1 - a.t0) * FPS), Path(a.out))
        b.close()


def cmd_tess(a):
    srv, port = servir()
    with sync_playwright() as p:
        b, page = abrir(p, port, 1.0, 0)
        # Avanza el reloj virtual hasta que las fotos bajen y el interior quede visible.
        t = 0
        for _ in range(2000):
            page.clock.run_for(100); t += 100
            page.wait_for_timeout(15)
            if page.evaluate("document.getElementById('humanidad').classList.contains('visible')"):
                break
        else:
            sys.exit("el interior nunca apareció")
        page.evaluate("vt => window.__fade(vt)", t)
        grabar(page, int(a.len * FPS), Path(a.out), fade=True, t_ini=t)
        b.close()


def cmd_audio(a):
    srv, port = servir()
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = b.new_page()
        def audio(route):
            r = route.fetch()
            js = r.text().replace("const DURACION = 45;", f"const DURACION = {a.dur};")
            js = js.replace("while (proximo < ctx.currentTime + BARRA * 2)", f"while (proximo < {a.total + 4})")
            js = js.replace("timer = setInterval(agendar, 1000);", "")
            route.fulfill(response=r, body=js)
        page.route("**/blackhole-audio.js", audio)
        page.add_init_script(f"""
          const OAC = window.OfflineAudioContext;
          window.__ctx = null;
          window.AudioContext = class extends OAC {{
            constructor() {{ super(2, 44100 * {a.total}, 44100); window.__ctx = this; }}
            get state() {{ return 'running'; }}
            resume() {{ return Promise.resolve(); }}
            suspend() {{ return Promise.resolve(); }}
          }};
          const pn = performance.now.bind(performance);
          performance.now = () => 0;
        """)
        page.goto(f"http://127.0.0.1:{port}/blackhole.html")
        page.wait_for_timeout(1000)
        page.evaluate("""async () => {
          const buf = await window.__ctx.startRendering();
          window.__buf = [buf.getChannelData(0), buf.getChannelData(1)];
        }""")
        n = 44100 * a.total
        out = bytearray()
        paso = 44100 * 10
        for i in range(0, n, paso):
            b64 = page.evaluate("""([i, paso]) => {
              const [l, r] = window.__buf; const m = Math.min(paso, l.length - i);
              const x = new Int16Array(m * 2);
              for (let k = 0; k < m; k++) {
                x[2*k] = Math.max(-1, Math.min(1, l[i+k])) * 32767;
                x[2*k+1] = Math.max(-1, Math.min(1, r[i+k])) * 32767;
              }
              let s = ''; const u = new Uint8Array(x.buffer);
              for (let k = 0; k < u.length; k += 32768) s += String.fromCharCode.apply(null, u.subarray(k, k + 32768));
              return btoa(s);
            }""", [i, paso])
            out += base64.b64decode(b64)
        b.close()
    with open(a.out, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(out)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 2, 44100, 44100 * 4, 4, 16) + b"data" + struct.pack("<I", len(out)))
        f.write(out)
    print("audio listo", a.out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("modo", choices=["zoom", "tess", "audio"])
    ap.add_argument("--dur", type=float, default=510)
    ap.add_argument("--t0", type=float, default=0)
    ap.add_argument("--t1", type=float, default=510)
    ap.add_argument("--len", type=float, default=90)
    ap.add_argument("--total", type=int, default=600)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    {"zoom": cmd_zoom, "tess": cmd_tess, "audio": cmd_audio}[a.modo](a)
