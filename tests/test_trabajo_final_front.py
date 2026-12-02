"""Correcciones de la revisión final: lado cliente de la sección del laburante."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_laburantes import _datos
from web import laburantes as lab

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"
node = pytest.mark.skipif(shutil.which("node") is None, reason="node no está instalado")


def _static(nombre):
    return (STATIC / nombre).read_text(encoding="utf-8")


def _node(codigo):
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


# ── M1: voz en singular ────────────────────────────────────────────────────

def test_no_quedan_formas_en_plural_en_los_textos_de_la_seccion():
    for nombre in ("trabajo-publicar.js", "trabajo.js", "trabajo-home.js", "trabajo.html"):
        texto = _static(nombre)
        assert not re.search(r"Contanos|Escribinos|Avisanos|Borramos|Revisamos|nosotros|nuestr[oa]", texto), nombre
    assert "Contame qué hacés" in _static("trabajo-publicar.js")


# ── M2: paridad cliente / servidor del celular ─────────────────────────────

ENTRADAS_TELEFONO = ["0351 301-7015", "03513017015", "3513017015", "351 301-7015", "+54 9 351 301 7015",
                     "5493513017015", "543513017015", "13513017015", "0351 15 301-7015",
                     "351 15 301701", "003513017015", "35130170", "", "abc", "0351301701"]


@node
def test_normalizar_telefono_cliente_y_servidor_coinciden():
    js = _static("trabajo-publicar.js")
    fn = re.search(r"function normalizarTelefono\(valor\) \{.*?\n  \}\n", js, re.S).group(0)
    salida = _node(fn + "console.log(JSON.stringify(%s.map(normalizarTelefono)));" % json.dumps(ENTRADAS_TELEFONO))
    cliente = json.loads(salida)
    for entrada, normal in zip(ENTRADAS_TELEFONO, cliente):
        try:
            servidor = lab.validar_datos(_datos(telefono=entrada))["telefono"]
        except lab.TarjetaError:
            servidor = None
        assert (len(normal) == 10) == (servidor is not None), entrada
        if servidor is not None:
            assert normal == servidor, entrada


# ── M4 / M6 / M5 ───────────────────────────────────────────────────────────

def test_en_el_celular_el_foco_de_cada_paso_va_al_titulo_y_no_al_primer_campo():
    js = _static("trabajo-publicar.js")
    cuerpo = re.search(r"function enfocarPrimero\(panel\) \{.*?\n  \}\n", js, re.S).group(0)
    assert "(pointer: coarse)" in cuerpo and "panel.titulo" in cuerpo
    assert re.search(r"titulo\.tabIndex\s*=\s*-1", js)


def test_cerrar_el_dialogo_de_reportar_devuelve_el_foco_al_boton():
    js = _static("trabajo.js")
    cuerpo = re.search(r"async function reportar\(recurso, t, aviso, disparador\) \{.*?\n  \}\n", js, re.S).group(0)
    assert re.search(r"finally \{\s*disparador\.disabled = false;\s*disparador\.focus\(\);", cuerpo)


@node
def test_el_script_inline_del_head_no_filtra_globales():
    html = _static("trabajo.html")
    inline = [c for c in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
              if "trabajo-fondo-pendiente" in c][0]
    assert inline.lstrip().startswith("(function")
    codigo = ("globalThis.document = {documentElement: {classList: {add(){}, remove(){}}}};"
              "globalThis.navigator = {};globalThis.matchMedia = () => ({matches: true});"
              "const antes = Object.keys(globalThis);" + inline +
              ";console.log(JSON.stringify(Object.keys(globalThis).filter(k => !antes.includes(k))));")
    assert json.loads(_node(codigo)) == []


# ── I3: el tarjetero no atrapa el scroll vertical en celulares ─────────────

def test_css_escenario_con_pan_y_solo_con_puntero_grueso():
    css = _static("trabajo.css")
    assert re.search(r"\.tj-escenario \{[^}]*touch-action: none", css)
    assert re.search(r"@media \(pointer: coarse\) \{ \.tj-escenario \{ touch-action: pan-y; \} \}", css)


def test_tarjetero_bloquea_eje_con_dedo_y_escala_la_fisica_por_tiempo():
    js = _static("tarjetero.js")
    assert "(pointer: coarse)" in js and "pointerType === 'touch'" in js
    assert "Math.abs(ddx) <= Math.abs(ddy)" in js and "soltarParaScroll" in js
    assert "ev.clientX" in js
    assert "Math.min(tiempo - ultCuadro, 50) / 16.7" in js
    assert "Math.pow(FRICCION, k)" in js and "Math.pow(AMORTIGUACION, k)" in js
    assert "Deslizá para buscar tu nuevo empleado" in _static("trabajo.html")


# ── Revisión final: la tarjeta vencida no se muestra como publicada ────────

@node
def test_tarjeta_vencida_con_el_mismo_limite_que_el_perfil():
    js = _static("trabajo-publicar.js")
    fn = re.search(r"function tarjetaVencida\(venceEn, ahora\) \{.*?\n  \}\n", js, re.S).group(0)
    codigo = fn + """
const A = Date.parse("2026-12-01T12:00:00Z"), H = 3600000;
const iso = (ms) => new Date(A + ms).toISOString();
console.log(JSON.stringify([tarjetaVencida(iso(-H), A), tarjetaVencida(iso(0), A), tarjetaVencida(iso(1), A),
  tarjetaVencida(iso(30 * 24 * H), A), tarjetaVencida(null, A), tarjetaVencida("basura", A)]));"""
    assert json.loads(_node(codigo)) == [True, True, False, False, False, False]


def test_gestion_de_la_tarjeta_vencida_manda_a_mis_publicaciones():
    js = _static("trabajo-publicar.js")
    assert "Estado: Vencida. Renovala desde tu perfil, en Mis publicaciones." in js
    assert re.search(r"tarjetaVencida\(tarjeta\.vence_en, Date\.now\(\)\)", js)
