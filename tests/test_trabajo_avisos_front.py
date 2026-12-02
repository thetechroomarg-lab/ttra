"""Panel de crear y editar avisos de empleo (lado cliente)."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "web" / "static"


def _static(nombre):
    return (STATIC / nombre).read_text(encoding="utf-8")


def test_trabajo_html_carga_avisos_despues_del_panel_de_la_tarjeta():
    html = _static("trabajo.html")
    assert re.search(r'<script src="/trabajo-avisos\.js" defer></script>', html)
    assert html.index("/trabajo-publicar.js") < html.index("/trabajo-avisos.js")


def test_trabajo_publicar_expone_las_piezas_del_panel():
    js = _static("trabajo-publicar.js")
    assert "window.TrabajoPanel" in js
    exportado = re.search(r"window\.TrabajoPanel = \{(.*?)\};", js, re.S).group(1)
    for pieza in ("crearPanel", "campo", "ponerError", "quitarError", "chequear", "enfocarPrimero",
                  "normalizarTelefono", "soloDigitos", "pedir", "mensajeDe", "el", "boton"):
        assert re.search(rf"\b{pieza}\b", exportado), pieza


def test_trabajo_avisos_define_abrir_aviso():
    js = _static("trabajo-avisos.js")
    assert "window.TrabajoPanel" in js
    assert re.search(r"window\.Trabajo = Object\.assign\(window\.Trabajo \|\| \{\}, \{[^}]*abrirAviso", js)


def test_trabajo_avisos_whatsapp_numerico():
    js = _static("trabajo-avisos.js")
    bloque = re.search(r'campo\("whatsapp", \{[^}]*\}', js).group(0)
    assert 'tipo: "tel"' in bloque and 'modo: "numeric"' in bloque and "digitos: true" in bloque
    assert re.search(r'campo\("email_contacto", \{[^}]*tipo: "email"', js)


def test_trabajo_avisos_sin_alert_ni_confirm_ni_innerhtml():
    js = _static("trabajo-avisos.js")
    assert not re.search(r"(?<![\w.])(alert|confirm|prompt)\s*\(", js)
    assert not re.search(r"window\.(alert|confirm|prompt)\b", js)
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    assert "textContent" in js


def test_trabajo_avisos_textos_y_rotulos():
    js = _static("trabajo-avisos.js")
    for texto in ("Datos del puesto", "Contacto y rubro", '"Puesto"', '"Empresa"', '"Zona"',
                  "Sueldo (podés poner A convenir)", '"Horario"', '"WhatsApp"', '"Mail de contacto"',
                  "Acepto que mi aviso se publique y que cualquiera pueda ver mi WhatsApp y mi mail de contacto",
                  "Tu aviso ya está publicado. Se baja solo a los 30 días.",
                  "Listo, guardé los cambios de tu aviso.", "No encontré ese aviso."):
        assert texto in js, texto
    assert not re.search(r"Contanos|Escribinos|Avisanos|nosotros|nuestr[oa]", js)


def test_trabajo_avisos_usa_la_api_y_la_sesion():
    js = _static("trabajo-avisos.js")
    assert "/mis-avisos" in js and '"POST"' in js and '"PUT"' in js
    assert "encodeURIComponent" in js
    assert "TrabajoSesion.asegurar" in js and "401" in js
    assert 'accion: "editar-aviso"' in js and 'accion: "crear-aviso"' in js
    assert 'activarPestaña("laburo")' in js and 'recargar("avisos")' in js
    assert "TTRAConfirmar" in js or "sinGuardar" in js


def test_trabajo_avisos_compara_el_id_como_texto():
    js = _static("trabajo-avisos.js")
    assert re.search(r"String\(a\.id\) === String\(id\)|String\(a\.id\) === idTexto", js)


def test_boton_crear_aviso_pasa_por_la_sesion():
    js = _static("trabajo.js")
    assert 'TrabajoSesion.asegurar(botonAviso, { tab: "empleado", accion: "crear-aviso" })' in js


def test_la_cascada_de_rubro_se_comparte_y_no_se_copia():
    publicar = _static("trabajo-publicar.js")
    avisos = _static("trabajo-avisos.js")
    exportado = re.search(r"window\.TrabajoPanel = \{(.*?)\};", publicar, re.S).group(1)
    for pieza in ("nivelRuta", "opcionesRuta", "elegirRuta", "botonesRuta"):
        assert re.search(rf"\bfunction {pieza}\(", publicar), pieza
        assert re.search(rf"\b{pieza}\b", exportado), pieza
    # El panel de avisos usa las piezas compartidas y no repite el árbol.
    for copia in ("function nivel(", "function rubrosDe(", "function especialidadesDe(", "categorias.find("):
        assert copia not in avisos, copia
    assert "nivelRuta(f)" in avisos and "botonesRuta(" in avisos
    # La tarjeta también pasa por las piezas compartidas.
    assert "nivelRuta(f)" in publicar and "botonesRuta(" in publicar


# ---- revisión final: mail sin parámetros y ruteo de errores del servidor ----

MAILS = ["rrhh@acme.com", "a.b-c_d+e@sub.empresa.com.ar", "sin-arroba", "a@b", "a b@c.com", "@c.com",
         "a@.com", "a@c.", "rrhh@empresa.com?cc=x%40otro.com&subject=hola", "rrhh&x@empresa.com",
         "rrhh@empresa.com#x", "rrhh@empresa.com/x", "mailto:rrhh@empresa.com", "<rrhh@empresa.com>",
         "a,b@empresa.com", "a;b@empresa.com", '"rrhh"@empresa.com', "rr'hh@empresa.com", "rr\\hh@empresa.com"]


def _node(codigo):
    import shutil
    import subprocess

    import pytest
    if shutil.which("node") is None:
        pytest.skip("node no está instalado")
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return r.stdout


def test_mail_valido_cliente_y_servidor_coinciden_y_rechazan_parametros():
    import json

    from web import avisos
    js = _static("trabajo-avisos.js")
    fn = re.search(r"function mailValido\(mail\) \{.*?\n  \}\n", js, re.S).group(0)
    cliente = json.loads(_node(fn + "console.log(JSON.stringify(%s.map(mailValido)));" % json.dumps(MAILS)))
    servidor = [avisos._mail_valido(m) for m in MAILS]
    assert cliente == servidor
    assert cliente[:2] == [True, True] and not any(cliente[2:])


def test_error_de_mail_que_menciona_empresa_va_al_campo_mail():
    import json
    js = _static("trabajo-avisos.js")
    fn = re.search(r"function campoDelError\(texto\) \{.*?\n    \}\n", js, re.S).group(0)
    textos = ["El mail de contacto no parece válido. Ejemplo: rrhh@tuempresa.com.",
              "Falta completar: mail de contacto.", "Falta completar: empresa.", "Falta completar: puesto.",
              "El WhatsApp tiene que tener 10 dígitos, con código de área."]
    salida = json.loads(_node("let paso = 0;" + fn +
                              "console.log(JSON.stringify(%s.map(campoDelError)));" % json.dumps(textos)))
    assert salida == ["email_contacto", "email_contacto", "empresa", "puesto", "whatsapp"]
