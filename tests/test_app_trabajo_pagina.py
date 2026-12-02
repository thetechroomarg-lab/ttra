import re

from fastapi.testclient import TestClient

import web.app as appmod

HOOKS = (
    "trabajo-buscador", "trabajo-migas", "trabajo-subcategorias", "trabajo-tarjetero",
    "trabajo-contador", "trabajo-publicar", "trabajo-vacio", "trabajo-cargando",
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


def test_tarjetero_js_usa_region_y_no_listbox():
    js = _static("tarjetero.js")
    assert "'region'" in js and "aria-roledescription" in js
    assert "listbox" not in js and "'option'" not in js
    assert "ArrowLeft" not in js and "ArrowRight" not in js
    assert "lostpointercapture" in js and "dragstart" in js


def test_trabajo_vacio_oculto_por_defecto_y_cargando_visible():
    html = _static("trabajo.html")
    assert re.search(r'id="trabajo-vacio"[^>]*\bhidden\b', html)
    assert re.search(r'id="trabajo-cargando"[^>]*role="status"', html)
    assert "Necesito JavaScript para mostrarte las tarjetas." in html
    assert not re.search(r":empty[^{]*trabajo-vacio|trabajo-vacio[^{]*:empty", _static("trabajo.css"))


def test_trabajo_js_no_usa_innerhtml():
    assert "innerHTML" not in _static("trabajo.js")


def test_trabajo_js_no_usa_alert_ni_confirm_ni_prompt():
    js = _static("trabajo.js")
    assert not re.search(r"(?<![\w.])(alert|confirm|prompt)\s*\(", js)
    assert not re.search(r"window\.(alert|confirm|prompt)\b", js)


def test_trabajo_js_no_incluye_audio():
    js = _static("trabajo.js")
    assert "AudioContext" not in js and "new Audio" not in js
    assert not re.search(r"\bAudio\b", js)


def test_trabajo_html_carga_trabajo_js_y_el_dialogo():
    html = _static("trabajo.html")
    assert "/trabajo.js" in html and "/dialogo-confirmar.js" in html
    assert "/carrito.css" in html
    assert html.index("/tarjetero.js") < html.index("/trabajo.js")


def test_trabajo_js_usa_post_para_el_contacto_y_no_guarda_numeros():
    js = _static("trabajo.js")
    assert "/contacto" in js and 'method: "POST"' in js
    assert "wa.me/" not in js


def test_trabajo_js_valida_https_en_los_enlaces():
    js = _static("trabajo.js")
    assert 'startsWith("https://")' in js
    assert "noopener noreferrer" in js


def test_trabajo_css_recorta_los_textos_largos_y_deja_visible_el_contacto():
    css = _static("trabajo.css")
    assert "line-clamp" in css and ".trj-nombre" in css
    assert "trj-tag-extra" in css and "trj-tag-mas" in css
    assert "margin-top: auto" in css


def test_trabajo_js_deduplica_por_id_y_no_reconstruye_los_filtros():
    js = _static("trabajo.js")
    assert "vistas.has" in js
    assert "actualizarFiltros" in js and 'setAttribute("aria-pressed"' in js
    assert "JORNADAS.includes" in js and "MODALIDADES.includes" in js


def test_trabajo_publicar_js_pide_consentimiento_y_valida_pdf():
    js = _static("trabajo-publicar.js")
    assert "consentimiento" in js and "application/pdf" in js
    assert "5000000" in js or "5_000_000" in js
    assert "Mi teléfono y mi CV quedan públicos. Los puedo borrar cuando quiera." in js


def test_trabajo_publicar_js_sin_alert_ni_confirm_ni_innerhtml():
    js = _static("trabajo-publicar.js")
    assert not re.search(r"(?<![\w.])(alert|confirm|prompt)\s*\(", js)
    assert not re.search(r"window\.(alert|confirm|prompt)\b", js)
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js


def test_trabajo_publicar_js_no_incluye_audio():
    js = _static("trabajo-publicar.js")
    assert "AudioContext" not in js and "new Audio" not in js
    assert not re.search(r"\bAudio\b", js)


def test_trabajo_html_carga_trabajo_publicar_js():
    html = _static("trabajo.html")
    assert "/trabajo-publicar.js" in html
    assert html.index("/trabajo.js") < html.index("/trabajo-publicar.js")
    assert re.search(r'<script src="/trabajo-publicar\.js" defer>', html)


def test_trabajo_publicar_js_no_cierra_con_escape_ni_afuera():
    js = _static("trabajo-publicar.js")
    assert '"cancel"' in js and "preventDefault" in js
    assert "TTRAConfirmar" in js and "¿Salís sin guardar?" in js


def test_trabajo_publicar_js_pide_la_cuenta_con_el_modal():
    js = _static("trabajo-publicar.js")
    assert "login.html?volver" not in js and "TrabajoSesion.asegurar" in js
    assert "/api/me" in _static("trabajo-sesion.js")


def test_trabajo_publicar_js_linkedin_opcional_para_todos():
    js = _static("trabajo-publicar.js")
    assert "GRUPOS_SIN_LINKEDIN" not in js and "linkedinObligatorio" not in js
    assert "Opcional. Pegá tu link como lo tengas: www.linkedin.com/in/tu-nombre" in js
    assert "Opcional. Por ejemplo: github.com/tu-usuario" in js
    assert "El link de LinkedIn no parece válido. Ejemplo: www.linkedin.com/in/tu-nombre." in js
    assert "El link de GitHub no parece válido. Ejemplo: github.com/tu-usuario." in js
    assert "Falta tu LinkedIn" not in js
    assert re.search(r"esTecnologia\s*=\s*\(\)\s*=>\s*f\.grupo === TECNOLOGIA", js)
    assert 'TECNOLOGIA = "Tecnología y software"' in js


def test_trabajo_html_copy_nuevo():
    html = _static("trabajo.html")
    assert "directo.</p>" not in html and "trabajo-intro" not in html  # la meta description se conserva
    assert "<h1" in html and "Sección del laburante" in html
    assert 'placeholder="Buscá laburo que encaje con vos"' in html
    assert 'aria-label="Buscá laburo que encaje con vos"' in html
    for h2 in ("Filtrá por categorías", "Deslizá para buscar tu nuevo empleado",
               "Cargá tus datos así alguien puede darte laburo"):
        assert re.search(r"<h2[^>]*>" + re.escape(h2) + "</h2>", html), h2
    assert 'id="trabajo-cta-titulo"' in html
    assert re.search(r'id="trabajo-publicar">Cargar datos</button>', html)
    # Mismo orden dentro de cada pestaña: categorías, migas, tarjetero, "Deslizá…", controles y CTA.
    for nombre, sufijo, deslizar, cta in (("laburo", "-laburo", "Deslizá para buscar tu nuevo laburo", "Cargá tus datos"),
                                          ("empleado", "", "Deslizá para buscar tu nuevo empleado", "Publicá lo que necesitás")):
        panel = _panel(html, nombre)
        assert panel.index("Filtrá por categorías") < panel.index(f'id="trabajo-migas{sufijo}"')
        assert panel.index(f'id="trabajo-tarjetero{sufijo}"') < panel.index(deslizar) < panel.index("trabajo-controles")
        assert panel.index("trabajo-controles") < panel.index(cta)


def test_trabajo_publicar_js_cambia_el_titulo_y_el_boton_cuando_ya_hay_tarjeta():
    js = _static("trabajo-publicar.js")
    assert "Mi tarjeta" in js and "Cargar datos" in js
    assert "Tus datos ya están cargados. Mirá cómo se ven o editalos." in js
    assert "trabajo-cta-titulo" in js


def test_trabajo_publicar_js_frena_escape_y_reabre_si_se_cierra_solo():
    js = _static("trabajo-publicar.js")
    assert re.search(r'addEventListener\("keydown".*"Escape".*preventDefault', js)
    assert 'addEventListener("close"' in js and "showModal()" in js
    assert "cerrando" in js


def test_trabajo_publicar_js_bloquea_cerrar_mientras_envia_y_ofrece_ingresar():
    js = _static("trabajo-publicar.js")
    assert "bloqueado" in js and 'aria-disabled' in js
    assert "sesion = false" in js and '"Ingresar"' in js


def test_trabajo_publicar_js_telefono_numerico():
    js = _static("trabajo-publicar.js")
    assert 'inputMode = "numeric"' in js and 'type: "tel"' in js
    assert '"tel-national"' in js and "[0-9]*" in js
    assert "beforeinput" in js and '"paste"' in js and '"drop"' in js
    assert re.search(r"replace\(/\\D/g,\s*\"\"\)", js)
    assert "Solo números, sin 0 ni 15. Se usa para el botón de WhatsApp: lo ve quien lo toque." in js
    assert "Poné el código de área y el número, sin 0 ni 15. Ejemplo: 3513017015." in js
    assert "TELEFONO_MAX = 13" in js
    assert 'startsWith("549")' in js and 'startsWith("54")' in js


# --- Fondo de fotos desenfocadas (solo desktop) ---

FONDOS = (
    "fondo-01-refineria-noche", "fondo-02-refineria-crepusculo", "fondo-03-torres-alta-tension",
    "fondo-04-siderurgia", "fondo-05-deposito", "fondo-06-puerto", "fondo-07-supermercado",
    "fondo-08-oficina", "fondo-09-silos-agro", "fondo-10-gruas-obra",
)


def test_fondo_js_solo_desktop():
    assert "min-width: 1024px" in _static("trabajo-fondo.js")


def test_fondo_js_respeta_reduced_motion_y_ahorro_de_datos():
    js = _static("trabajo-fondo.js")
    for clave in ("prefers-reduced-motion", "saveData", "prefers-reduced-data"):
        assert clave in js


def test_fondo_js_no_usa_innerhtml_ni_blur_en_vivo():
    js = _static("trabajo-fondo.js")
    css = _static("trabajo-fondo.css")
    assert "innerHTML" not in js
    assert "blur(" not in js
    assert "filter: blur" not in css and "filter:blur" not in css
    assert "backdrop-filter" not in css


def test_fondo_assets_existen_y_son_livianos():
    carpeta = appmod.BASE / "static" / "trabajo-fondos"
    total = 0
    for nombre in FONDOS:
        datos = (carpeta / f"{nombre}.webp").read_bytes()
        assert len(datos) < 150 * 1024, nombre
        if nombre == FONDOS[0]:
            assert len(datos) < 110 * 1024, "la primera foto es la que pinta el primer fotograma"
        assert datos[:4] == b"RIFF" and datos[8:12] == b"WEBP", nombre
        total += len(datos)
    assert total < 1200 * 1024


def test_fondo_creditos():
    texto = (appmod.BASE / "static" / "trabajo-fondos" / "CREDITOS.txt").read_text(encoding="utf-8")
    for autor in ("Tom Fisk", "Igor Passchier", "Macdonald Mohlala", "Kateryna Babaieva", "iam luisao",
                  "Rafael Rodrigues", "Swarup Sarkar", "cottonbro studio", "Mark Stebnicki", "Siarhei Nester"):
        assert autor in texto
    assert "https://www.pexels.com/license/" in texto


def test_trabajo_html_precarga_solo_el_primer_fondo_en_desktop():
    html = _static("trabajo.html")
    precargas = re.findall(r'<link[^>]*rel="preload"[^>]*as="image"[^>]*>', html)
    assert len(precargas) == 1
    assert 'media="(min-width: 1024px)"' in precargas[0]
    assert "trabajo-fondos/fondo-01-refineria-noche.webp" in precargas[0]
    assert "fondo-02" not in html
    assert "con ahorro de datos igual se baja la primera foto" in html


def _reglas_fuera_de_media(css):
    """CSS sin los bloques @media (min-width: 1024px) { ... } (cuenta llaves)."""
    fuera, i = [], 0
    while i < len(css):
        j = css.find("@media (min-width: 1024px)", i)
        if j < 0:
            fuera.append(css[i:])
            break
        fuera.append(css[i:j])
        k = css.index("{", j)
        nivel = 1
        k += 1
        while nivel:
            nivel += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        i = k
    return "".join(fuera)


def test_fondo_css_pendiente_solo_en_desktop_y_una_foto_sola_no_se_congela():
    css = _static("trabajo-fondo.css")
    assert "trabajo-fondo-pendiente" in css and "#141513" in css
    assert "trabajo-fondo-pendiente" not in _reglas_fuera_de_media(css)
    assert "infinite alternate" in css


def test_fondo_js_siempre_retira_la_clase_pendiente():
    js = _static("trabajo-fondo.js")
    quitas = re.findall(r"""\.remove\(\s*['"]trabajo-fondo-pendiente['"]""", js)
    assert len(quitas) >= 3


def test_trabajo_html_marca_pendiente_con_un_script_inline_y_salvaguarda():
    html = _static("trabajo.html")
    inline = [c for c in re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S) if "trabajo-fondo-pendiente" in c]
    assert len(inline) == 1
    cuerpo = inline[0]
    for clave in ("min-width: 1024px", "saveData", "prefers-reduced-data", "try", "catch"):
        assert clave in cuerpo
    assert re.search(r"setTimeout\(.*\},\s*4000\s*\)", cuerpo, re.S)
    assert html.index("trabajo-fondo-pendiente") < html.index("<link rel=\"icon\"")


def test_script_generar_fondos_tiene_la_perilla_del_desenfoque():
    py = (appmod.BASE.parent / "scripts" / "generar_fondos_trabajo.py").read_text(encoding="utf-8")
    assert re.search(r"^RADIO_BLUR\s*=\s*6\b", py, re.M)
    assert re.search(r"^CALIDAD_WEBP\s*=\s*75\b", py, re.M)


def test_script_generar_fondos_no_descarga_nada():
    py = (appmod.BASE.parent / "scripts" / "generar_fondos_trabajo.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(import|from)\s+(urllib|requests|httpx|socket|http)\b", py, re.M)


def test_trabajo_html_tiene_la_capa_del_fondo():
    html = _static("trabajo.html")
    assert 'id="trabajo-fondo"' in html and 'aria-hidden="true"' in html
    assert re.search(r"<body[^>]*>\s*<div id=\"trabajo-fondo\"", html)
    assert "/trabajo-fondo.js" in html and "/trabajo-fondo.css" in html


# --- Pestañas Busco Laburo / Busco Empleado ---

def _panel(html, nombre):
    """Texto del tabpanel `panel-<nombre>` (hasta el próximo tabpanel o el cierre de la isla)."""
    inicio = html.index(f'id="panel-{nombre}"')
    inicio = html.rindex("<", 0, inicio)
    siguiente = html.find('role="tabpanel"', inicio + 30)
    fin = html.rindex("<", 0, siguiente) if siguiente > 0 else html.index("</section>", inicio)
    return html[inicio:fin]


def test_html_tiene_tablist_con_dos_pestañas_y_paneles():
    html = _static("trabajo.html")
    assert html.count('role="tablist"') == 1
    assert html.index("</h1>") < html.index('role="tablist"') < html.index('id="panel-laburo"')
    tab_l = re.search(r'<button[^>]*id="tab-laburo"[^>]*>Busco Laburo</button>', html).group(0)
    tab_e = re.search(r'<button[^>]*id="tab-empleado"[^>]*>Busco Empleado</button>', html).group(0)
    for tab, panel, sel, idx in ((tab_l, "panel-laburo", "true", "0"), (tab_e, "panel-empleado", "false", "-1")):
        assert 'role="tab"' in tab and 'type="button"' in tab
        assert f'aria-controls="{panel}"' in tab
        assert f'aria-selected="{sel}"' in tab and f'tabindex="{idx}"' in tab
    p_l = re.search(r'<div[^>]*id="panel-laburo"[^>]*>', html).group(0)
    p_e = re.search(r'<div[^>]*id="panel-empleado"[^>]*>', html).group(0)
    assert 'role="tabpanel"' in p_l and 'aria-labelledby="tab-laburo"' in p_l and "hidden" not in p_l
    assert 'role="tabpanel"' in p_e and 'aria-labelledby="tab-empleado"' in p_e and re.search(r"\bhidden\b", p_e)
    js = _static("trabajo.js")
    for clave in ('"ArrowLeft"', '"ArrowRight"', '"Home"', '"End"', '"hashchange"', "replaceState",
                  '"aria-selected"', "activarPestaña", "crearVista("):
        assert clave in js, clave
    # Se suma a lo que agrega trabajo-publicar.js, no lo pisa.
    assert re.search(r"window\.Trabajo = Object\.assign\(window\.Trabajo \|\| \{\}, \{ recargar, activarPestaña \}\)", js)


def test_copy_de_cada_pestaña():
    html = _static("trabajo.html")
    laburo, empleado = _panel(html, "laburo"), _panel(html, "empleado")
    assert 'placeholder="Buscá laburo que encaje con vos"' in laburo
    assert 'aria-label="Buscá laburo que encaje con vos"' in laburo
    assert 'id="trabajo-buscador-laburo"' in laburo
    for h2 in ("Filtrá por categorías", "Deslizá para buscar tu nuevo laburo",
               "Cargá tus datos así alguien puede darte laburo"):
        assert re.search(r"<h2[^>]*>" + re.escape(h2) + "</h2>", laburo), h2
    assert re.search(r'id="trabajo-publicar">Cargar datos</button>', laburo)
    assert 'id="trabajo-cta-titulo"' in laburo
    assert "Todavía no hay avisos. Volvé pronto o cargá tus datos para que te encuentren." in laburo
    for hook in ("migas", "subcategorias", "tarjetero", "estado", "cargando", "vacio",
                 "anterior", "contador", "siguiente"):
        assert f'id="trabajo-{hook}-laburo"' in laburo, hook
        assert f'id="trabajo-{hook}"' in empleado, hook

    assert 'placeholder="Buscá a quien necesitás"' in empleado
    assert 'aria-label="Buscá a quien necesitás"' in empleado
    assert 'id="trabajo-buscador"' in empleado
    for h2 in ("Filtrá por categorías", "Deslizá para buscar tu nuevo empleado", "Publicá lo que necesitás"):
        assert re.search(r"<h2[^>]*>" + re.escape(h2) + "</h2>", empleado), h2
    assert 'id="trabajo-cta-titulo-empleado"' in empleado
    assert re.search(r'id="trabajo-crear-aviso">Crear aviso de empleo</button>', empleado)
    assert "Todavía no hay candidatos cargados. Volvé pronto." in empleado
    assert "Publicá la tuya" not in empleado
    # Un solo <noscript> en el cuerpo.
    cuerpo = html[html.index("<body"):]
    assert cuerpo.count("<noscript>") == 1


def test_mas_filtros_solo_en_empleado():
    html = _static("trabajo.html")
    assert html.count("Más filtros") == 1
    assert "Más filtros" in _panel(html, "empleado")
    assert "trabajo-filtros" not in _panel(html, "laburo")
    js = _static("trabajo.js")
    assert len(re.findall(r"conFiltrosExtra: true", js)) == 1
    assert re.search(r'tipo: "candidatos",(?:(?!crearVista).)*?conFiltrosExtra: true', js, re.S)
    assert re.search(r'tipo: "avisos",(?:(?!crearVista).)*?conFiltrosExtra: false', js, re.S)
    for campo in ("l_q", "l_grupo", "l_rubro", "l_especialidad"):
        assert f'"{campo}"' in js


def _funcion(js, nombre):
    return re.search(r"function " + nombre + r"\(.*?\n  \}\n", js, re.S).group(0)


def test_js_tarjeta_de_aviso_usa_textcontent_y_valida_esquema():
    js = _static("trabajo.js")
    tarjeta = _funcion(js, "crearTarjetaAviso")
    assert 'el("h2"' in tarjeta and "t.puesto" in tarjeta
    for campo in ("t.empresa", "t.zona", "t.sueldo", "t.horario", "etiquetaEspecialidad(t)", "lineaZona(t)"):
        assert campo in tarjeta, campo
    assert "pin()" in _funcion(js, "lineaZona")
    assert "Vence en" in js
    assert '"WhatsApp"' in tarjeta and '"Mail"' in tarjeta and '"Reportar"' in tarjeta
    # La tarjeta nunca usa datos de contacto: salen solo del POST.
    assert "whatsapp" not in tarjeta.replace('"whatsapp"', "") and "email_contacto" not in js
    contactar = _funcion(js, "contactar")
    assert 'method: "POST"' in contactar and "/contacto" in contactar
    assert 'hostname !== "wa.me"' in contactar and 'startsWith("https://")' in js
    assert '.protocol !== "mailto:"' in contactar
    assert "`${API}/${recurso}/${encodeURIComponent(" in js
    assert '"avisos"' in js and '"tarjetas"' in js


def test_js_no_usa_innerhtml_con_datos_de_aviso():
    js = _static("trabajo.js")
    for prohibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert prohibido not in js, prohibido
    # Lo que viene del servidor solo entra como texto (helper el() con textContent).
    assert "nodo.textContent = texto" in js
    assert not re.search(r"\.href = (t|datos)\.", js)


def test_nota_bajo_las_pestanas_es_neutra():
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "web" / "static" / "trabajo.html").read_text(encoding="utf-8")
    assert "Cada publicación la hace su dueña o dueño." in html
    assert "Cada tarjeta la publica" not in html
