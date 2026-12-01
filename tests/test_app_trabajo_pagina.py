import re

from fastapi.testclient import TestClient

import web.app as appmod

HOOKS = (
    "trabajo-buscador", "trabajo-migas", "trabajo-subcategorias", "trabajo-tarjetero",
    "trabajo-contador", "trabajo-publicar", "trabajo-vacio",
)


def _static(nombre):
    return (appmod.BASE / "static" / nombre).read_text(encoding="utf-8")


def test_trabajo_sirve_la_pagina():
    with TestClient(appmod.app) as c:
        for ruta in ("/trabajo", "/trabajo/"):
            r = c.get(ruta)
            assert r.status_code == 200
            assert 'id="trabajo-tarjetero"' in r.text
            assert "Sección del laburante" in r.text


def test_trabajo_html_incluye_los_hooks():
    html = _static("trabajo.html")
    for hook in HOOKS:
        assert f'id="{hook}"' in html
    assert "<noscript>" in html
    assert 'lang="es"' in html and 'data-modo="classic"' in html
    assert "<title>Sección del laburante · The Tech Room Arg</title>" in html
    assert "/tarjetero.js" in html


def test_tarjetero_js_no_usa_audio():
    js = _static("tarjetero.js")
    assert "AudioContext" not in js and "new Audio" not in js
    assert not re.search(r"\bAudio\b", js)


def test_tarjetero_js_expone_la_api():
    js = _static("tarjetero.js")
    for nombre in ("window.Tarjetero", "setTarjetas", "agregarTarjetas", "irA", "indice"):
        assert nombre in js


def test_tarjetero_js_respeta_reduced_motion():
    assert "prefers-reduced-motion" in _static("tarjetero.js")


def test_trabajo_html_no_tiene_scripts_con_datos_inline():
    html = _static("trabajo.html")
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
    # Solo se tolera el snippet de tema y el de analytics, nunca datos.
    for cuerpo in inline:
        assert "JSON" not in cuerpo and "tarjetas" not in cuerpo.lower()
