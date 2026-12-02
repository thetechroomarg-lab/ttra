"""Tarjetero como subsección (rueda, teclado), fichas retro y ficha abierta en un <dialog>."""
import re

import web.app as appmod


def _static(nombre):
    return (appmod.BASE / "static" / nombre).read_text(encoding="utf-8")


def _panel(html, nombre):
    inicio = html.rindex("<", 0, html.index(f'id="panel-{nombre}"'))
    siguiente = html.find('role="tabpanel"', inicio + 30)
    fin = html.rindex("<", 0, siguiente) if siguiente > 0 else html.index("</section>", inicio)
    return html[inicio:fin]


def _funcion(js, nombre):
    return re.search(r"function " + nombre + r"\(.*?\n  \}\n", js, re.S).group(0)


# ── HTML: sin flechas, títulos arriba del tarjetero ─────────────────────────

def test_html_sin_botones_de_flecha():
    html = _static("trabajo.html")
    for id_ in ("trabajo-anterior", "trabajo-siguiente", "trabajo-anterior-laburo", "trabajo-siguiente-laburo"):
        assert f'id="{id_}"' not in html
    assert "trabajo-flecha" not in html
    assert "trabajo-flecha" not in _static("trabajo.css")
    js = _static("trabajo.js")
    assert "trabajo-anterior" not in js and "trabajo-siguiente" not in js


def test_html_titulos_arriba_de_cada_tarjetero_y_contador():
    html = _static("trabajo.html")
    for nombre, sufijo, titulo in (("laburo", "-laburo", "Tarjetero de empleos"),
                                   ("empleado", "", "Tarjetero de candidatos")):
        panel = _panel(html, nombre)
        m = re.search(r'<h2 class="trabajo-subtitulo[^"]*"[^>]*>' + titulo + "</h2>", panel)
        assert m, titulo
        assert m.start() < panel.index(f'id="trabajo-tarjetero{sufijo}"')
        assert panel.index(f'id="trabajo-tarjetero{sufijo}"') < panel.index(f'id="trabajo-contador{sufijo}"')
        assert re.search(r'<span class="trabajo-contador" id="trabajo-contador' + sufijo + '"', panel)
    assert "Deslizá para buscar tu nuevo laburo" in html and "Deslizá para buscar tu nuevo empleado" in html


# ── tarjetero.js: rueda como subsección y teclado ───────────────────────────

def test_tarjetero_escucha_la_rueda_no_pasiva_y_frena_solo_si_se_mueve():
    js = _static("tarjetero.js")
    assert "addEventListener('wheel', alRueda, { passive: false })" in js
    rueda = re.search(r"function alRueda\(ev\) \{.*?\n    \}\n", js, re.S).group(0)
    assert "ev.ctrlKey" in rueda and "modoLista" in rueda and "deltaMode" in rueda
    assert "Math.abs(dx) > Math.abs(dy)" in rueda
    # preventDefault solo después de comprobar que hay tarjeta para ese lado (nunca incondicional).
    corte = rueda.index("if (objetivo < 0 || objetivo > total() - 1)")
    assert corte < rueda.index("ev.preventDefault()")
    assert rueda.index("ev.preventDefault()") > rueda.index("hayDialogo()")
    assert "ESPERA_RUEDA" in rueda and "UMBRAL_RUEDA" in rueda


def test_tarjetero_teclado_previene_solo_si_mueve_y_botones_opcionales():
    js = _static("tarjetero.js")
    teclas = re.search(r"function alTeclear\(ev\) \{.*?\n    \}\n", js, re.S).group(0)
    for k in ("'ArrowUp'", "'ArrowDown'", "'PageUp'", "'PageDown'", "'Home'", "'End'"):
        assert k in teclas
    assert teclas.index("if (salto === act) return;") < teclas.rindex("ev.preventDefault()")
    assert "contenedor.setAttribute('tabindex', '0')" in js
    assert "if (opciones.anterior)" in js and "if (opciones.siguiente)" in js
    assert not re.search(r"(?<!if \()opciones\.(anterior|siguiente)\.", js.replace("if (opciones.anterior) opciones.anterior", "")
                         .replace("if (opciones.siguiente) opciones.siguiente", ""))


# ── trabajo.css: ficha retro ─────────────────────────────────────────────────

def test_css_ficha_retro():
    css = _static("trabajo.css")
    assert 'ui-monospace, "Courier New", Courier, monospace' in css
    assert re.search(r"\.trj-renglones \{[^}]*repeating-linear-gradient\(to bottom", css)
    assert re.search(r"\.trj-cabecera \{[^}]*border-bottom: 2px solid rgba\(192, 57, 43", css)
    assert re.search(r"\.trj-rubro \{[^}]*rotate\(-", css)
    assert re.search(r"\.trj-vence \{[^}]*dashed", css)
    assert re.search(r"\.trj::after \{[^}]*border-radius: 99px", css)  # ranura del Rolodex
    assert re.search(r"\.tj-escenario \{[^}]*inset", css)              # escenario enmarcado
    # Sin franjas de color al costado en las fichas.
    for regla in re.findall(r"[^{}]*\.trj[^{]*\{[^}]*\}", css):
        assert "border-left" not in regla and "border-right" not in regla, regla
    # Los botones siguen con 44 px de alto.
    assert re.search(r":is\(\.trj-wa, \.trj-mail\) \{[^}]*min-height: 44px", css)


def test_renderers_solo_texto():
    js = _static("trabajo.js")
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML"):
        assert prohibido not in js
    assert "valor.append(...contenido)" in _funcion(js, "dato")


# ── Ficha abierta en un <dialog> ────────────────────────────────────────────

def test_carrusel_sin_botones_y_ficha_expandida_con_botones():
    js = _static("trabajo.js")
    for nombre, botones in (("crearTarjeta", ('"WhatsApp"', '"CV"', '"Reportar"')),
                            ("crearTarjetaAviso", ('"WhatsApp"', '"Mail"', '"Reportar"'))):
        f = _funcion(js, nombre)
        assert f"function {nombre}(t, expandida)" in f
        corte = f.index("if (!expandida) {")
        assert "return art;" in f[corte:f.index("}", corte)]
        assert "pistaAbrir()" in f[corte:]
        for b in botones:
            assert f.index(b) > corte, b
        assert "boton(" not in f[:corte]
    assert '"Tocá para abrir"' in js


def test_ficha_abierta_es_un_dialog_modal_sin_cierre_por_fondo():
    js = _static("trabajo.js")
    f = _funcion(js, "abrirFicha")
    assert "showModal()" in f and 'el("dialog", "trj-pop")' in f
    assert 'boton("Cerrar"' in f
    assert 'addEventListener("cancel"' in f  # Escape cierra con la animación
    assert 'new Event("ttra:overlay-change")' in f and "dataset.opening" in f
    assert "aria-labelledby" in f and "render(t, true)" in f
    assert "cerrarBoton.focus()" in f and "foco.focus(" in f
    # Tocar afuera no cierra: nada compara el target del clic con el diálogo.
    assert not re.search(r"\.target\s*===?\s*dialogo|dialogo\s*===?\s*\w+\.target", js)
    assert not re.search(r'dialogo\.addEventListener\("(click|pointerdown|mousedown)"', js)
    assert "abrirFicha(dato, config.renderTarjeta, tarjeta, contenedor)" in js
    anim = _funcion(js, "animarFicha")
    assert "prefers-reduced-motion" in _funcion(js, "sinMovimiento")
    assert "getBoundingClientRect" in anim and "scale(" in anim


def test_css_backdrop_con_blur_y_ficha_completa():
    css = _static("trabajo.css")
    assert re.search(r"\.trj-pop::backdrop \{[^}]*backdrop-filter: blur\(8px\)", css)
    assert re.search(r"\.trj-pop \{[^}]*max-height: min\(90dvh", css)
    assert re.search(r"\.trj-pop \.trj-cuerpo \{[^}]*overflow-y: auto", css)
    assert "/scroll-lock.js" in _static("trabajo.html")


def test_tarjetero_abre_con_clic_sin_arrastre_y_con_enter():
    js = _static("tarjetero.js")
    assert "contenedor.addEventListener('click', alClic)" in js
    assert "sinClicDespuesDeArrastrar" in js
    teclas = re.search(r"function alTeclear\(ev\) \{.*?\n    \}\n", js, re.S).group(0)
    assert "ev.key === 'Enter'" in teclas and "ev.key === ' '" in teclas
    assert "opciones.alAbrir(i, tarjeta, datos[i])" in js
    assert "function hayDialogo()" in js
    for fn in ("alBajar", "alRueda", "alTeclear"):
        cuerpo = re.search(r"function " + fn + r"\(ev\) \{.*?\n    \}\n", js, re.S).group(0)
        assert "hayDialogo()" in cuerpo, fn
