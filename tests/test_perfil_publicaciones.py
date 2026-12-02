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


def test_vencimiento_en_el_limite_con_node():
    import json
    import shutil
    import subprocess

    import pytest
    if shutil.which("node") is None:
        pytest.skip("node no está instalado")
    js = _leer("perfil.js")
    ini = js.index("function textoVencimientoPublicacion")
    fin = js.index("\n}\n", ini) + 3
    codigo = js[ini:fin] + """
const A = Date.parse("2026-12-01T12:00:00Z"), H = 3600000;
const iso = (ms) => new Date(A + ms).toISOString();
console.log(JSON.stringify([
  textoVencimientoPublicacion(iso(3 * H), A),
  textoVencimientoPublicacion(iso(-H), A),
  textoVencimientoPublicacion(iso(0), A),
  textoVencimientoPublicacion(iso(1), A),
  textoVencimientoPublicacion(iso(24 * H), A),
  textoVencimientoPublicacion(iso(25 * H), A),
  textoVencimientoPublicacion(iso(30 * 24 * H), A),
  textoVencimientoPublicacion(null, A),
  textoVencimientoPublicacion("basura", A),
]));"""
    out = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        "Publicada · vence hoy", "Vencida", "Vencida", "Publicada · vence hoy", "Publicada · vence en 1 día",
        "Publicada · vence en 2 días", "Publicada · vence en 30 días", "Publicada", "Publicada"]


def test_estado_de_la_publicacion_con_node():
    import json
    import shutil
    import subprocess

    import pytest
    if shutil.which("node") is None:
        pytest.skip("node no está instalado")
    js = _leer("perfil.js")
    ini = js.index("function textoEstadoPublicacion")
    fin = js.index("function irAEditarPublicacion")
    codigo = js[ini:fin] + """
const A = Date.parse("2026-12-01T12:00:00Z"), H = 3600000;
const iso = (ms) => new Date(A + ms).toISOString();
console.log(JSON.stringify([
  textoEstadoPublicacion({estado: "publicada", vence_en: iso(-H)}, A),
  textoEstadoPublicacion({estado: "publicada", vence_en: iso(3 * H)}, A),
  textoEstadoPublicacion({estado: "oculta", ocultada_por: "usuario", vence_en: iso(-H)}, A),
  textoEstadoPublicacion({estado: "oculta", ocultada_por: "admin", vence_en: iso(-H)}, A),
]));"""
    out = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == ["Vencida", "Publicada · vence hoy", "Pausada", "Oculta por moderación"]


def test_vencida_sale_de_vence_en_y_ofrece_renovar():
    bloque = _bloque_publicaciones()
    assert 'p.estado === "vencida"' not in bloque
    f = bloque[bloque.index("function itemPublicacion"):bloque.index("async function cargarPublicaciones")]
    assert '"Renovar"' in f and '"Editar"' in f and '"Borrar"' in f
