"""Apartado "Mis publicaciones" del perfil: afirma sobre el texto de los archivos."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"


def _leer(nombre):
    return (STATIC / nombre).read_text(encoding="utf-8")


def _bloque_publicaciones():
    js = _leer("perfil.js")
    ini = js.index("// --- Mis publicaciones")
    fin = js.index("// --- fin Mis publicaciones")
    return js[ini:fin]


def test_html_tiene_la_seccion():
    html = _leer("index.html")
    assert "Mis publicaciones" in html
    assert 'id="perfil-publicaciones-lista"' in html
    assert 'href="/trabajo#laburo"' in html and "Cargar mis datos" in html
    assert 'href="/trabajo#empleado"' in html and "Crear un aviso" in html
    assert html.index("Mi red") < html.index("Mis publicaciones") < html.index("Cambiar contraseña</h2>")


def test_js_consume_la_api_y_acciones():
    js = _leer("perfil.js")
    assert "/api/trabajo/mis-publicaciones" in js
    for ruta in ("/api/trabajo/mi-tarjeta", "/api/trabajo/mis-avisos/",
                 "/renovar", "/visibilidad", "/conseguido"):
        assert ruta in js


def test_js_renderiza_sin_innerhtml_ni_dialogos_nativos():
    bloque = _bloque_publicaciones()
    assert "textContent" in bloque and "createElement" in bloque
    assert "innerHTML" not in bloque
    assert "TTRAConfirmar" in bloque
    assert not re.search(r"(?<![\w.])(alert|confirm)\(", bloque)


def test_js_intencion_y_moderacion():
    bloque = _bloque_publicaciones()
    assert "ttra_trabajo_intencion" in bloque
    assert 'accion: "editar-tarjeta"' in bloque and 'accion: "editar-aviso"' in bloque
    assert "Date.now()" in bloque and "sessionStorage" in bloque
    assert 'ocultada_por === "admin"' in bloque
    assert "Oculta por moderación" in bloque
    assert "No pude cargar tus publicaciones." in bloque


def test_carga_en_cargar_perfil_con_su_propio_try():
    js = _leer("perfil.js")
    cuerpo = js[js.index("async function cargarPerfil()"):js.index("const btnAbrirFormDomicilio")]
    assert "cargarPublicaciones()" in cuerpo
    assert "async function cargarPublicaciones" in js
    f = js[js.index("async function cargarPublicaciones"):js.index("// --- fin Mis publicaciones")]
    assert "try {" in f and "catch" in f


def test_css_de_la_seccion():
    assert "perfil-publicaciones" in _leer("perfil.css")
