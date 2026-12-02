"""Cuenta obligatoria con retorno: login en el modal y vuelta a la misma pestaña."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
node = pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")


def _t(nombre):
    return (STATIC / nombre).read_text(encoding="utf-8")


def test_publicar_ya_no_redirige_al_login():
    js = _t("trabajo-publicar.js")
    assert "login.html?volver" not in js
    assert "irAlLogin" not in js
    assert 'TrabajoSesion.asegurar(boton, INTENCION_CARGAR)' in js
    assert '{ tab: "laburo", accion: "cargar" }' in js


def test_sesion_guarda_solo_la_intencion():
    js = _t("trabajo-sesion.js")
    assert "ttra_trabajo_intencion" in js
    for prohibido in ("password", "perfil", "cv", "FormData", "localStorage"):
        assert prohibido not in js.replace("cvs", ""), prohibido
    assert 'import("/login-drawer.js")' in js
    assert "abrirLoginEnPagina" in js
    # todo acceso a sessionStorage va dentro de un try
    for m in re.finditer(r"sessionStorage\.", js):
        previo = js[max(0, m.start() - 300):m.start()]
        assert "try" in previo, previo


def test_html_carga_sesion_antes_que_publicar():
    html = _t("trabajo.html")
    assert html.index("/trabajo-sesion.js") < html.index("/trabajo-publicar.js")


def test_crear_aviso_pasa_por_asegurar():
    js = _t("trabajo.js")
    assert 'TrabajoSesion.asegurar(botonAviso, { tab: "empleado", accion: "crear-aviso" })' in js
    assert "abrirAviso" in js
    assert "ejecutarAccion" in _t("trabajo-publicar.js")


@node
def test_destino_interno_seguro_conserva_hash_y_rechaza_externos():
    src = _t("login.js")
    m = re.search(r"function destinoInternoSeguro\(valor\) \{.*?\n\}\n", src, re.S)
    assert m
    codigo = (
        "const location = new URL('https://ttra.test/login.html');" + m.group(0) +
        "console.log(JSON.stringify(['/trabajo#empleado','//evil.com#x','/\\\\evil','https://evil.com/x','javascript:alert(1)'].map(destinoInternoSeguro)));"
    )
    out = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == '["https://ttra.test/trabajo#empleado",null,null,null,null]'


def test_trabajo_html_carga_los_estilos_del_modal_de_login():
    html = _t("trabajo.html")
    assert "/login-dialog.css" in html and "/scroll-lock.js" in html
    assert ".ttra-login-dialog" in _t("login-dialog.css")
    assert "::backdrop" in _t("login-dialog.css") and "blur(" in _t("login-dialog.css")


def test_reanudar_espera_a_los_demas_scripts_sin_perder_la_intencion():
    js = _t("trabajo-sesion.js")
    assert 'addEventListener("DOMContentLoaded"' in js
    assert 'readyState === "loading"' not in js
    assert 'addEventListener("load", reanudar' in js
    # la intención se borra solo después de comprobar que las acciones existen
    assert js.index("!T.ejecutarAccion") < js.index("    borrar();\n    T.activar")
