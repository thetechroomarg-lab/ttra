import pytest

from web import trabajo_categorias as tc


def test_arbol_tiene_los_12_grupos_de_la_spec_y_otros_al_final():
    nombres = [g["nombre"] for g in tc.cargar_arbol()]
    assert nombres == [
        "Oficios y construcción", "Hogar y servicios", "Gastronomía",
        "Ventas y atención al cliente", "Administración y contabilidad",
        "Tecnología y software", "Diseño y creatividad", "Salud y bienestar",
        "Educación", "Logística y transporte", "Marketing y comunicación", "Otros",
    ]


def test_cada_grupo_tiene_rubros_y_especialidades_suficientes():
    for grupo in tc.cargar_arbol()[:-1]:
        assert len(grupo["rubros"]) >= 4, grupo["nombre"]
        for rubro in grupo["rubros"]:
            assert 4 <= len(rubro["especialidades"]) <= 8, (grupo["nombre"], rubro["nombre"])


def test_validar_ruta_acepta_camino_completo():
    ruta = tc.validar_ruta("Oficios y construcción", "Carpintería", "Muebles a medida", None)
    assert ruta == ("Oficios y construcción", "Carpintería", "Muebles a medida", None)


def test_validar_ruta_ignora_texto_libre_si_no_eligio_otros():
    ruta = tc.validar_ruta("Oficios y construcción", "Carpintería", "Muebles a medida", "algo")
    assert ruta[3] is None


def test_validar_ruta_otros_en_el_rubro_exige_texto_y_corta_el_camino():
    ruta = tc.validar_ruta("Oficios y construcción", "Otros", "Muebles a medida", "  Tapicero de autos ")
    assert ruta == ("Oficios y construcción", "Otros", None, "Tapicero de autos")
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Oficios y construcción", "Otros", None, "  ")


def test_validar_ruta_otros_en_la_especialidad_exige_texto():
    ruta = tc.validar_ruta("Gastronomía", "Cocina", "Otros", "Ahumados")
    assert ruta == ("Gastronomía", "Cocina", "Otros", "Ahumados")
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Gastronomía", "Cocina", "Otros", None)


def test_validar_ruta_otros_en_el_grupo_corta_todo():
    assert tc.validar_ruta("Otros", "Cocina", None, "Domador de leones") == (
        "Otros", None, None, "Domador de leones")
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Otros", None, None, None)


def test_validar_ruta_rechaza_rubro_que_no_es_del_grupo():
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Oficios y construcción", "Cocina", "Pizzero", None)


def test_validar_ruta_rechaza_grupo_inexistente_y_especialidad_ajena_o_faltante():
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Astronauta", None, None, None)
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Oficios y construcción", "Carpintería", "Pizzero", None)
    with pytest.raises(tc.CategoriaInvalida):
        tc.validar_ruta("Oficios y construcción", "Carpintería", None, None)


def test_linkedin_obligatorio_salvo_oficios_hogar_y_gastronomia():
    for g in ("Oficios y construcción", "Hogar y servicios", "Gastronomía"):
        assert tc.linkedin_obligatorio(g) is False
    assert tc.linkedin_obligatorio("Educación") is True
    assert tc.linkedin_obligatorio("Otros") is True


def test_es_tecnologia_solo_para_el_grupo_de_software():
    assert tc.es_tecnologia("Tecnología y software") is True
    assert tc.es_tecnologia("Diseño y creatividad") is False


def test_entorno_trabajo_permite_iniciar_sesion_de_un_cliente(monkeypatch):
    from tests.helpers_trabajo import entorno_trabajo, iniciar_sesion

    cliente, fake = entorno_trabajo(monkeypatch)
    cliente.post("/registro", json={
        "nombre": "Juan", "apellido": "Pérez", "celular": "3511234567",
        "email": "juan@x.com", "password": "clave1234",
        "provincia": "Córdoba", "direccion": "Av. Colón 123, Córdoba"})
    cliente_id = fake.table("clientes").select("*").execute().data[0]["id"]
    otro = type(cliente)(cliente.app, base_url="https://testserver")
    iniciar_sesion(otro, cliente_id)
    assert otro.get("/api/me").status_code == 200


def test_entorno_trabajo_captura_los_mails_en_vez_de_enviarlos(monkeypatch):
    import web.app as appmod
    import web.email_util as email_util
    from tests.helpers_trabajo import entorno_trabajo

    _, fake = entorno_trabajo(monkeypatch)
    appmod.enviar_email("a@x.com", "Hola", "<p>hi</p>")
    email_util.enviar_email("b@x.com", "Chau", "<p>bye</p>")
    assert [c["para"] for c in fake.correos] == ["a@x.com", "b@x.com"]
