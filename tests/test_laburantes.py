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
    "data:text/html,x",
    "mailto:a@b.com",
    "ftp://linkedin.com/in/x",
    "file:///etc/passwd",
    "//linkedin.com/in/x",
    "https://linkedin.com.evil.com/in/x",
    "linkedin.com.evil.com/in/x",
    "evil.com/linkedin.com",
    "https://evil.com/linkedin.com",
    "https://evil.com@linkedin.com/in/x",
    "linkedin.com@evil.com",
    "https://user:pass@linkedin.com/in/x",
    "https://evil.com\\@linkedin.com/in/x",
    "evil.com\\@linkedin.com",
    "https://linkedin.com/in/a b",
    "www.linkedin.com/in/x y",
    "https://linkedin.com/in/a\tb",
    "https://linkedin.com/in/a\nb",
    "https://linkedin.com:8443/in/x",
    "www.linkedin.com:8443/in/x",
    "https://linkedin.com:abc/in/x",
    "www.linkedin.com",
    "https://www.linkedin.com/",
    "",
    None,
    5,
])
def test_url_de_perfil_rechaza_javascript_y_hosts_ajenos(url):
    with pytest.raises(lab.TarjetaError) as e:
        lab.validar_url_perfil(url, "linkedin.com")
    assert "linkedin.com" in str(e.value)


@pytest.mark.parametrize("entrada,esperado", [
    ("www.linkedin.com/nombre", "https://www.linkedin.com/nombre"),
    ("linkedin.com/in/x", "https://linkedin.com/in/x"),
    ("ar.linkedin.com/in/x", "https://ar.linkedin.com/in/x"),
    ("http://www.linkedin.com/in/x", "https://www.linkedin.com/in/x"),
    ("HTTPS://www.linkedin.com/in/x", "https://www.linkedin.com/in/x"),
    ("https://www.linkedin.com/in/x", "https://www.linkedin.com/in/x"),
    ("  www.linkedin.com/in/x  ", "https://www.linkedin.com/in/x"),
    ("LinkedIn.com/in/Ana", "https://linkedin.com/in/Ana"),
])
def test_url_de_perfil_acepta_con_o_sin_https_y_normaliza(entrada, esperado):
    assert lab.validar_url_perfil(entrada, "linkedin.com") == esperado


def test_url_de_github_acepta_sin_https():
    assert lab.validar_url_perfil("github.com/usuario/repo", "github.com") == \
        "https://github.com/usuario/repo"
    with pytest.raises(lab.TarjetaError) as e:
        lab.validar_url_perfil("www.linkedin.com/in/x", "github.com")
    assert "github.com" in str(e.value)


def test_url_de_perfil_tope_de_300_caracteres_despues_de_normalizar():
    ok = "linkedin.com/in/" + "a" * 276   # https:// + 292 = 300
    assert len(lab.validar_url_perfil(ok, "linkedin.com")) == 300
    with pytest.raises(lab.TarjetaError):
        lab.validar_url_perfil(ok + "a", "linkedin.com")
    with pytest.raises(lab.TarjetaError):
        lab.validar_url_perfil("http://" + ok + "a", "linkedin.com")


def test_validar_datos_exige_consentimiento():
    assert lab.validar_datos(_datos())["nombre"] == "Ana Pérez"
    for valor in (False, None, "true", 1):
        with pytest.raises(lab.TarjetaError):
            lab.validar_datos(_datos(consentimiento=valor))


def test_validar_datos_telefono_se_normaliza_a_10_digitos():
    assert lab.validar_datos(_datos(telefono="+54 9 351 301-7015"))["telefono"] == "3513017015"
    with pytest.raises(lab.TarjetaError):
        lab.validar_datos(_datos(telefono="12345"))


def test_linkedin_es_opcional_en_todos_los_grupos():
    for extra in (dict(linkedin=""), dict(linkedin=None), dict(linkedin="   ")):
        assert lab.validar_datos(_gastronomia(**extra))["linkedin"] is None
        assert lab.validar_datos(_datos(**extra))["linkedin"] is None


def test_tarjeta_de_ventas_se_crea_sin_linkedin():
    fake = _cliente_fake()
    datos = _datos(grupo="Ventas y atención al cliente", rubro="Vendedor de mostrador",
                   especialidad="Indumentaria", linkedin="")
    fila = lab.crear(fake, "c1", lab.validar_datos(datos), PDF)
    assert fila["linkedin"] is None


def test_crear_guarda_los_links_normalizados_a_https():
    fake = _cliente_fake()
    datos = _datos(linkedin="www.linkedin.com/nombre", github="http://github.com/ana/repo")
    fila = lab.crear(fake, "c1", lab.validar_datos(datos), PDF)
    assert fila["linkedin"] == "https://www.linkedin.com/nombre"
    assert fila["github"] == "https://github.com/ana/repo"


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


# ---- persistencia, listado y lectura pública ----

from tests.fakes_supabase import FakeSupabaseClient
from tests.helpers_trabajo import FakeStorageTrabajo

PDF = b"%PDF-1.4 contenido"


def _cliente_fake():
    fake = FakeSupabaseClient()
    fake.storage = FakeStorageTrabajo()
    return fake


def _crear(fake, cliente_id="c1", **extra):
    return lab.crear(fake, cliente_id, lab.validar_datos(_datos(**extra)), PDF)


def _filas(fake):
    return fake.table("laburantes").select("*").execute().data


def test_crear_guarda_fila_publicada_y_sube_el_cv():
    fake = _cliente_fake()
    fila = _crear(fake)
    assert fila["estado"] == "publicada"
    assert fila["cliente_id"] == "c1"
    assert fila["ocultada_por"] is None
    assert fila["cv_ruta"].endswith(".pdf")
    assert fake.storage.guardados == {fila["cv_ruta"]: PDF}
    assert len(_filas(fake)) == 1


def test_crear_dos_veces_misma_cuenta_levanta_ya_existe():
    fake = _cliente_fake()
    _crear(fake)
    with pytest.raises(lab.TarjetaError, match="ya_existe"):
        _crear(fake)
    assert len(fake.storage.guardados) == 1
    assert len(_filas(fake)) == 1


def test_crear_rechaza_cv_invalido_sin_guardar():
    fake = _cliente_fake()
    with pytest.raises(lab.TarjetaError):
        lab.crear(fake, "c1", lab.validar_datos(_datos()), b"no es pdf")
    assert _filas(fake) == []
    assert fake.storage.guardados == {}


def test_listado_publico_no_incluye_telefono_ni_ruta_de_cv():
    fake = _cliente_fake()
    _crear(fake)
    r = lab.listar_publicas(fake)
    assert len(r["tarjetas"]) == 1
    t = r["tarjetas"][0]
    assert set(t) == {"id", "nombre", "zona", "descripcion", "grupo", "rubro",
                      "especialidad", "otros_texto", "linkedin", "github", "perfil"}
    assert "telefono" not in t and "cv_ruta" not in t


def test_listado_oculta_las_tarjetas_ocultas():
    fake = _cliente_fake()
    a = _crear(fake, "c1")
    _crear(fake, "c2")
    lab.cambiar_estado(fake, a["id"], "oculta", "usuario")
    ids = [t["id"] for t in lab.listar_publicas(fake)["tarjetas"]]
    assert a["id"] not in ids and len(ids) == 1


def test_listar_filtra_por_rubro_y_por_texto_sin_tildes():
    fake = _cliente_fake()
    _crear(fake, "c1", nombre="Ana Pérez")
    _crear(fake, "c2", nombre="Luis Gómez", **{"grupo": "Gastronomía", "rubro": "Cocina",
                                                 "especialidad": "Cocinero", "linkedin": None})
    assert len(lab.listar_publicas(fake, rubro="Cocina")["tarjetas"]) == 1
    r = lab.listar_publicas(fake, q="PEREZ")
    assert [t["nombre"] for t in r["tarjetas"]] == ["Ana Pérez"]
    assert [t["nombre"] for t in lab.listar_publicas(fake, q="gomez")["tarjetas"]] == ["Luis Gómez"]
    assert lab.listar_publicas(fake, q="cordoba")["tarjetas"]  # zona con tilde


def test_listar_filtra_por_jornada_modalidad_y_movilidad_propia():
    fake = _cliente_fake()
    _crear(fake, "c1")
    _crear(fake, "c2", perfil={**PERFIL, "jornada": ["Medio tiempo"], "modalidad": "Remoto",
                               "movilidad": ["Moto propia"]})
    assert len(lab.listar_publicas(fake, jornada="Medio tiempo")["tarjetas"]) == 1
    assert len(lab.listar_publicas(fake, jornada="Tiempo completo")["tarjetas"]) == 1
    assert len(lab.listar_publicas(fake, modalidad="Remoto")["tarjetas"]) == 1
    assert len(lab.listar_publicas(fake, movilidad_propia=True)["tarjetas"]) == 1
    assert len(lab.listar_publicas(fake)["tarjetas"]) == 2


def test_listar_pagina_de_a_30_y_avisa_hay_mas():
    fake = _cliente_fake()
    for i in range(31):
        _crear(fake, f"c{i}")
    p0 = lab.listar_publicas(fake)
    assert len(p0["tarjetas"]) == 30 and p0["hay_mas"] is True
    p1 = lab.listar_publicas(fake, pagina=1)
    assert len(p1["tarjetas"]) == 1 and p1["hay_mas"] is False


def test_listar_ordena_mas_nuevas_primero():
    fake = _cliente_fake()
    vieja = _crear(fake, "c1", nombre="Vieja")
    nueva = _crear(fake, "c2", nombre="Nueva")
    fake.table("laburantes").update({"creado_en": "2020-01-01T00:00:00+00:00"}).eq("id", vieja["id"]).execute()
    nombres = [t["nombre"] for t in lab.listar_publicas(fake)["tarjetas"]]
    assert nombres == ["Nueva", "Vieja"]


def test_obtener_publica_de_tarjeta_oculta_es_none():
    fake = _cliente_fake()
    a = _crear(fake)
    assert lab.obtener_publica(fake, a["id"])["id"] == a["id"]
    lab.cambiar_estado(fake, a["id"], "oculta", "admin")
    assert lab.obtener_publica(fake, a["id"]) is None
    assert lab.obtener_de_cliente(fake, "c1")["ocultada_por"] == "admin"
    assert lab.obtener_de_cliente(fake, "otro") is None


def test_cambiar_estado_publicada_limpia_ocultada_por():
    fake = _cliente_fake()
    a = _crear(fake)
    lab.cambiar_estado(fake, a["id"], "oculta", "sistema")
    fila = lab.cambiar_estado(fake, a["id"], "publicada", "usuario")
    assert fila["estado"] == "publicada" and fila["ocultada_por"] is None
    with pytest.raises(lab.TarjetaError):
        lab.cambiar_estado(fake, a["id"], "borrada", "usuario")
    with pytest.raises(lab.TarjetaError):
        lab.cambiar_estado(fake, a["id"], "oculta", "otro")
    with pytest.raises(lab.TarjetaError, match="no_encontrada"):
        lab.cambiar_estado(fake, "no-existe", "oculta", "admin")


def test_actualizar_con_cv_nuevo_borra_el_viejo():
    fake = _cliente_fake()
    ruta_vieja = _crear(fake)["cv_ruta"]
    nuevo = b"%PDF-1.7 nuevo"
    fila = lab.actualizar(fake, "c1", lab.validar_datos(_datos(nombre="Ana Nueva")), nuevo)
    assert fila["nombre"] == "Ana Nueva"
    assert fila["cv_ruta"] != ruta_vieja
    assert fake.storage.guardados == {fila["cv_ruta"]: nuevo}


def test_actualizar_sin_cv_conserva_el_cv_y_sin_tarjeta_falla():
    fake = _cliente_fake()
    a = _crear(fake)
    fila = lab.actualizar(fake, "c1", lab.validar_datos(_datos(zona="Centro")), None)
    assert fila["zona"] == "Centro" and fila["cv_ruta"] == a["cv_ruta"]
    assert list(fake.storage.guardados) == [a["cv_ruta"]]
    with pytest.raises(lab.TarjetaError, match="no_encontrada"):
        lab.actualizar(fake, "nadie", lab.validar_datos(_datos()), None)


def test_borrar_elimina_cv_y_fila():
    fake = _cliente_fake()
    a = _crear(fake)
    lab.borrar(fake, a["id"])
    assert _filas(fake) == [] and fake.storage.guardados == {}


def test_borrar_sigue_aunque_falle_el_storage():
    fake = _cliente_fake()
    a = _crear(fake)

    def roto(rutas):
        raise RuntimeError("storage caído")

    fake.storage.from_ = lambda b: type("B", (), {"remove": staticmethod(roto)})()
    lab.borrar(fake, a["id"])
    assert _filas(fake) == []


def test_borrar_de_cliente_borra_la_propia_y_sin_tarjeta_no_hace_nada():
    fake = _cliente_fake()
    _crear(fake, "c1")
    _crear(fake, "c2")
    lab.borrar_de_cliente(fake, "c1")
    lab.borrar_de_cliente(fake, "nadie")
    assert [f["cliente_id"] for f in _filas(fake)] == ["c2"]
    assert len(fake.storage.guardados) == 1


def test_whatsapp_url_arma_formato_argentino():
    assert lab.whatsapp_url({"telefono": "3513017015"}) == "https://wa.me/5493513017015"


def test_url_cv_firmada_devuelve_la_url_del_storage():
    fake = _cliente_fake()
    a = _crear(fake)
    url = lab.url_cv_firmada(fake, a)
    assert url == f"https://storage.test/firmada/{a['cv_ruta']}?exp=300"


def test_reportar_solo_publicadas_y_valida_motivo():
    fake = _cliente_fake()
    a = _crear(fake)
    r = lab.reportar(fake, a["id"], "  Es spam  ")
    assert r["motivo"] == "Es spam" and r["laburante_id"] == a["id"] and r["resuelto_en"] is None
    assert len(fake.table("laburantes_reportes").select("*").execute().data) == 1
    for malo in ["", "   ", "x" * 301]:
        with pytest.raises(lab.TarjetaError):
            lab.reportar(fake, a["id"], malo)
    lab.cambiar_estado(fake, a["id"], "oculta", "admin")
    with pytest.raises(lab.TarjetaError, match="no_encontrada"):
        lab.reportar(fake, a["id"], "otra vez")


def test_listar_admin_incluye_ocultas_sin_cv_ruta_con_reportes_abiertos():
    fake = _cliente_fake()
    a = _crear(fake, "c1", nombre="Vieja")
    b = _crear(fake, "c2", nombre="Nueva")
    fake.table("laburantes").update({"creado_en": "2020-01-01T00:00:00+00:00"}).eq("id", a["id"]).execute()
    lab.reportar(fake, a["id"], "spam")
    lab.reportar(fake, a["id"], "otro motivo")
    lab.cambiar_estado(fake, b["id"], "oculta", "admin")
    filas = lab.listar_admin(fake)
    assert [f["nombre"] for f in filas] == ["Nueva", "Vieja"]
    assert filas[0]["estado"] == "oculta" and filas[0]["reportes_abiertos"] == 0
    assert filas[1]["reportes_abiertos"] == 2
    assert all("cv_ruta" not in f for f in filas)
    primero = fake.table("laburantes_reportes").select("*").execute().data[0]
    lab.resolver_reporte(fake, primero["id"])
    assert lab.listar_admin(fake)[1]["reportes_abiertos"] == 1


def test_reportes_abiertos_trae_nombre_y_zona_y_omite_resueltos():
    fake = _cliente_fake()
    a = _crear(fake, "c1", nombre="Ana Pérez", zona="Centro")
    lab.reportar(fake, a["id"], "primero")
    lab.reportar(fake, a["id"], "segundo")
    filas = fake.table("laburantes_reportes").select("*").execute().data
    filas[0]["creado_en"] = "2020-01-01T00:00:00+00:00"
    abiertos = lab.reportes_abiertos(fake)
    assert [r["motivo"] for r in abiertos] == ["segundo", "primero"]
    assert abiertos[0]["nombre"] == "Ana Pérez" and abiertos[0]["zona"] == "Centro"
    r = lab.resolver_reporte(fake, abiertos[0]["id"])
    assert r["resuelto_en"]
    assert [x["motivo"] for x in lab.reportes_abiertos(fake)] == ["primero"]
    with pytest.raises(lab.TarjetaError, match="no_encontrada"):
        lab.resolver_reporte(fake, "no-existe")


def test_conteo_otros_ordena_por_frecuencia_e_ignora_vacios():
    tarjetas = [{"otros_texto": "Plomero"}, {"otros_texto": "Albañil"}, {"otros_texto": "Plomero"},
                {"otros_texto": ""}, {"otros_texto": None}, {}]
    assert lab.conteo_otros(tarjetas) == [("Plomero", 2), ("Albañil", 1)]


# ── Vencimiento a los 60 días ──────────────────────────────────────────────

from datetime import datetime, timedelta, timezone


def _vence(fake, tid, delta):
    fake.table("laburantes").update(
        {"vence_en": (datetime.now(timezone.utc) + delta).isoformat()}).eq("id", tid).execute()


def test_crear_pone_vence_en_a_60_dias():
    fake = _cliente_fake()
    fila = _crear(fake)
    assert lab.TARJETA_VIDA_DIAS == 60
    vence = datetime.fromisoformat(fila["vence_en"])
    assert abs((vence - datetime.now(timezone.utc)) - timedelta(days=60)) < timedelta(minutes=1)


def test_esta_vencida_acepta_z_y_fila_sin_vence_en():
    ahora = datetime(2026, 12, 1, tzinfo=timezone.utc)
    assert lab.esta_vencida({"vence_en": "2026-11-30T00:00:00Z"}, ahora) is True
    assert lab.esta_vencida({"vence_en": "2026-12-02T00:00:00+00:00"}, ahora) is False
    assert lab.esta_vencida({}, ahora) is False
    assert lab.esta_vencida({"vence_en": None}, ahora) is False


def test_listar_publicas_descarta_vencidas():
    fake = _cliente_fake()
    vieja = _crear(fake, "c1")
    nueva = _crear(fake, "c2")
    _vence(fake, vieja["id"], timedelta(days=-1))
    _vence(fake, nueva["id"], timedelta(days=1))
    ids = [t["id"] for t in lab.listar_publicas(fake)["tarjetas"]]
    assert ids == [nueva["id"]]


def test_obtener_publica_vencida_es_none():
    fake = _cliente_fake()
    t = _crear(fake)
    assert lab.obtener_publica(fake, t["id"]) is not None
    _vence(fake, t["id"], timedelta(days=-1))
    assert lab.obtener_publica(fake, t["id"]) is None


def test_renovar_vencida_la_deja_visible_y_con_60_dias():
    fake = _cliente_fake()
    t = _crear(fake)
    _vence(fake, t["id"], timedelta(days=-3))
    fake.table("laburantes").update({"estado": "oculta", "ocultada_por": "sistema"}).eq("id", t["id"]).execute()
    fila = lab.renovar(fake, t["id"])
    assert fila["estado"] == "publicada" and fila["ocultada_por"] is None
    assert abs((datetime.fromisoformat(fila["vence_en"]) - datetime.now(timezone.utc)) - timedelta(days=60)) < timedelta(minutes=1)
    assert lab.obtener_publica(fake, t["id"]) is not None


def test_renovar_de_admin_lanza_moderada():
    fake = _cliente_fake()
    t = _crear(fake)
    lab.cambiar_estado(fake, t["id"], "oculta", "admin")
    with pytest.raises(lab.TarjetaError, match="moderada"):
        lab.renovar(fake, t["id"])


def test_renovar_sin_fila_lanza_no_encontrada():
    with pytest.raises(lab.TarjetaError, match="no_encontrada"):
        lab.renovar(_cliente_fake(), "nada")


def test_cambiar_estado_no_toca_recordatorios():
    fake = _cliente_fake()
    t = _crear(fake)
    antes = _filas(fake)[0]
    lab.cambiar_estado(fake, t["id"], "oculta", "usuario")
    lab.cambiar_estado(fake, t["id"], "publicada", "usuario")
    despues = _filas(fake)[0]
    for col in ("confirmada_en", "recordatorios_enviados", "ultimo_recordatorio_en"):
        assert despues.get(col) == antes.get(col)
