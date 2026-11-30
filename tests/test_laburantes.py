import pytest

from web import laburantes as lab

PERFIL = {
    "jornada": ["Tiempo completo"],
    "turnos": ["Mañana"],
    "inicio": "Ahora mismo",
    "modalidad": "Presencial",
    "movilidad": ["A pie"],
}
LINKEDIN = "https://www.linkedin.com/in/alguien"


def _datos(**extra):
    base = {
        "nombre": "Ana Pérez",
        "telefono": "3513017015",
        "zona": "Nueva Córdoba",
        "descripcion": "Busco trabajo en tecnología.",
        "grupo": "Tecnología y software",
        "rubro": "Desarrollo de software",
        "especialidad": "Frontend",
        "linkedin": LINKEDIN,
        "perfil": PERFIL,
        "consentimiento": True,
    }
    base.update(extra)
    return base


def _gastronomia(**extra):
    return _datos(grupo="Gastronomía", rubro="Cocina", especialidad="Cocinero", **extra)


@pytest.mark.parametrize("url", [
    "javascript:alert(1)",
    "http://www.linkedin.com/in/x",
    "https://linkedin.com.evil.com/in/x",
    "https://evil.com/linkedin.com",
    "https://evil.com@linkedin.com/in/x",
    "https://user:pass@linkedin.com/in/x",
    "https://evil.com\\@linkedin.com/in/x",
    "https://linkedin.com/in/a b",
    "https://linkedin.com/in/a\tb",
    "https://linkedin.com/in/a\nb",
    "https://linkedin.com:8443/in/x",
    "https://linkedin.com:abc/in/x",
    "",
    None,
    5,
])
def test_url_de_perfil_rechaza_javascript_y_hosts_ajenos(url):
    with pytest.raises(lab.TarjetaError):
        lab.validar_url_perfil(url, "linkedin.com")


def test_url_de_perfil_acepta_www_y_subdominio_pais():
    for url in ("https://www.linkedin.com/in/x", "https://ar.linkedin.com/in/x",
                "https://linkedin.com/in/x"):
        assert lab.validar_url_perfil("  " + url + " ", "linkedin.com") == url


def test_url_de_perfil_rechaza_mas_de_300_caracteres():
    with pytest.raises(lab.TarjetaError):
        lab.validar_url_perfil("https://linkedin.com/in/" + "a" * 300, "linkedin.com")


def test_validar_datos_exige_consentimiento():
    assert lab.validar_datos(_datos())["nombre"] == "Ana Pérez"
    for valor in (False, None, "true", 1):
        with pytest.raises(lab.TarjetaError):
            lab.validar_datos(_datos(consentimiento=valor))


def test_validar_datos_telefono_se_normaliza_a_10_digitos():
    assert lab.validar_datos(_datos(telefono="+54 9 351 301-7015"))["telefono"] == "3513017015"
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(telefono="12345"))


def test_linkedin_es_opcional_en_gastronomia_y_obligatorio_en_ventas():
    assert lab.validar_datos(_gastronomia(linkedin=""))["linkedin"] is None
    ventas = dict(grupo="Ventas y atención al cliente", rubro="Vendedor de mostrador",
                  especialidad="Indumentaria")
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(linkedin="", **ventas))
    assert lab.validar_datos(_datos(**ventas))["linkedin"] == LINKEDIN


def test_github_se_descarta_fuera_de_tecnologia():
    url = "https://github.com/ana"
    assert lab.validar_datos(_datos(github=url))["github"] == url
    assert lab.validar_datos(_gastronomia(github=url))["github"] is None


def test_validar_datos_rechaza_descripcion_de_401_caracteres():
    assert lab.validar_datos(_datos(descripcion="a" * 400))
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(descripcion="a" * 401))


def test_validar_datos_rechaza_otros_texto_de_mas_de_60_caracteres():
    otros = dict(grupo="Otros", rubro=None, especialidad=None)
    assert lab.validar_datos(_datos(otros_texto="a" * 60, **otros))["otros_texto"] == "a" * 60
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(otros_texto="a" * 61, **otros))


def test_errores_de_categoria_y_de_cuestionario_son_tarjeta_error():
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(grupo="Inexistente"))
    perfil = {k: v for k, v in PERFIL.items() if k != "inicio"}
    with pytest.raises(lab.TarjetaError) as e:
        lab.validar_datos(_datos(perfil=perfil))
    assert "inicio" in str(e.value)


def test_cv_valido_exige_cabecera_pdf_y_tope():
    assert lab.cv_valido(b"%PDF-1.7\n...")
    assert not lab.cv_valido(b"GIF89a")
    assert not lab.cv_valido(b"")
    assert not lab.cv_valido(b"%PDF-" + b"0" * lab.CV_MAX_BYTES)


@pytest.mark.parametrize("clave,valor", [
    ("perfil", "x"), ("perfil", [1]), ("perfil", 3),
    ("perfil", {"jornada": [[1]], "turnos": {}, "inicio": [1], "modalidad": {}, "movilidad": 5}),
    ("grupo", ["a"]), ("grupo", {}), ("grupo", 5),
    ("rubro", ["a"]), ("rubro", 5), ("especialidad", {}), ("especialidad", 5),
    ("otros_texto", 5), ("otros_texto", ["a"]),
    ("nombre", 5), ("nombre", ["a"]), ("zona", 5), ("descripcion", {}),
    ("telefono", 5), ("telefono", ["3"]),
    ("linkedin", 5), ("linkedin", ["x"]), ("github", 5),
])
def test_tipos_malos_son_tarjeta_error(clave, valor):
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(**{clave: valor}))


@pytest.mark.parametrize("datos", [{}, None, [], "x"])
def test_datos_que_no_son_una_tarjeta_son_tarjeta_error(datos):
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(datos)
