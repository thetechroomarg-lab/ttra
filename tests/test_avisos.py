from datetime import datetime, timedelta, timezone

import pytest

from tests.fakes_supabase import FakeSupabaseClient
from tests.test_trabajo_migracion_avisos import _tabla_sql
from web import avisos
from web import cuentas

RUBRO = {"grupo": "Tecnología y software", "rubro": "Desarrollo de software",
         "especialidad": "Frontend"}


def _datos(**extra):
    base = {
        "puesto": "Desarrollador frontend", "empresa": "Acme SA", "zona": "Nueva Córdoba",
        "sueldo": "A convenir", "horario": "Lunes a viernes de 9 a 18",
        "whatsapp": "3513017015", "email_contacto": "rrhh@acme.com",
        **RUBRO, "consentimiento": True,
    }
    base.update(extra)
    return base


def _validos(**extra):
    return avisos.validar_datos(_datos(**extra))


def _tabla(client):
    return client.table("avisos_empleo")


def _crear(client, cliente_id="c1", **extra):
    return avisos.crear(client, cliente_id, _validos(**extra))


def _fila(client, aviso_id):
    return _tabla(client).select("*").eq("id", aviso_id).execute().data[0]


def _mod(client, aviso_id, **cambios):
    _tabla(client).update(cambios).eq("id", aviso_id).execute()


def _iso(dias):
    return (datetime.now(timezone.utc) + timedelta(days=dias)).isoformat()


def test_validar_acepta_aviso_completo():
    v = _validos()
    assert v["puesto"] == "Desarrollador frontend"
    assert v["whatsapp"] == "3513017015"
    assert v["email_contacto"] == "rrhh@acme.com"
    assert v["grupo"] == "Tecnología y software"
    assert "consentimiento" not in v


@pytest.mark.parametrize("campo,maximo", [
    ("puesto", avisos.PUESTO_MAX), ("empresa", avisos.EMPRESA_MAX),
    ("zona", avisos.ZONA_MAX), ("sueldo", avisos.SUELDO_MAX),
    ("horario", avisos.HORARIO_MAX), ("whatsapp", None), ("email_contacto", avisos.EMAIL_MAX),
])
def test_validar_rechaza_cada_campo_vacio_o_largo(campo, maximo):
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(**{campo: ""}))
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(**{campo: "   "}))
    largo = "x" * ((maximo or 30) + 1)
    if campo == "email_contacto":
        largo = "a" * (maximo - 8) + "@acme.com" + "a"
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(**{campo: largo}))


def test_validar_exige_consentimiento():
    with pytest.raises(avisos.AvisoError, match="Tenés que aceptar que tu aviso se publique."):
        avisos.validar_datos(_datos(consentimiento=False))


def test_validar_rechaza_rubro_invalido():
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(grupo="Inventado"))


def test_whatsapp_normaliza_como_las_tarjetas():
    assert _validos(whatsapp="0351 301-7015")["whatsapp"] == "3513017015"
    assert _validos(whatsapp="+54 9 351 301 7015")["whatsapp"] == "3513017015"
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(whatsapp="12345"))


@pytest.mark.parametrize("mail", ["sin-arroba", "a@b", "a b@c.com", "@c.com", "a@.com", "a@c.",
                                  "rrhh@empresa.com?cc=x%40otro.com&subject=hola",
                                  "rrhh@empresa.com?subject=x", "rrhh&x@empresa.com", "rr%40hh@empresa.com",
                                  "rrhh@empresa.com#x", "rrhh@empresa.com/x", "mailto:rrhh@empresa.com",
                                  "<rrhh@empresa.com>", "a,b@empresa.com", "a;b@empresa.com",
                                  '"rrhh"@empresa.com', "rr'hh@empresa.com", "rr\\hh@empresa.com"])
def test_mail_invalido_rechazado(mail):
    with pytest.raises(avisos.AvisoError):
        avisos.validar_datos(_datos(email_contacto=mail))


def test_sueldo_a_convenir_vale():
    assert _validos(sueldo="A convenir")["sueldo"] == "A convenir"


def test_crear_setea_vence_en_30_dias_y_solo_los_not_null_del_contrato():
    client = FakeSupabaseClient()
    antes = datetime.now(timezone.utc)
    aviso = _crear(client)
    fila = _fila(client, aviso["id"])
    obligatorias = {
        c for c, d in _tabla_sql("avisos_empleo").items()
        if "not null" in d and "default" not in d and "primary key" not in d
    }
    assert obligatorias <= set(fila)
    for c in obligatorias:
        assert fila[c] not in (None, "")
    assert fila["estado"] == "publicada"
    assert fila["cliente_id"] == "c1"
    vence = datetime.fromisoformat(fila["vence_en"])
    assert timedelta(days=30) - timedelta(seconds=5) <= vence - antes <= timedelta(days=30, seconds=5)
    assert avisos.AVISO_VIDA_DIAS == 30 and avisos.MAX_AVISOS_ACTIVOS == 3


def test_cuarto_aviso_activo_da_limite():
    client = FakeSupabaseClient()
    for _ in range(3):
        _crear(client)
    with pytest.raises(avisos.AvisoError, match="limite"):
        _crear(client)
    _crear(client, cliente_id="c2")


def test_pausados_vencidos_y_ocultos_no_cuentan_para_el_limite():
    client = FakeSupabaseClient()
    a, b, c = (_crear(client) for _ in range(3))
    _mod(client, a["id"], estado="oculta", ocultada_por="usuario")
    _mod(client, b["id"], vence_en=_iso(-1))
    _crear(client)
    _crear(client)
    with pytest.raises(avisos.AvisoError, match="limite"):
        _crear(client)


def test_listar_publicas_descarta_vencidos_ocultos_y_no_expone_contacto():
    client = FakeSupabaseClient()
    ok = _crear(client)
    vencido = _crear(client, puesto="Vencido")
    oculto = _crear(client, puesto="Oculto")
    _mod(client, vencido["id"], vence_en=_iso(-1))
    _mod(client, oculto["id"], estado="oculta", ocultada_por="admin")
    r = avisos.listar_publicas(client)
    assert [a["id"] for a in r["avisos"]] == [ok["id"]]
    for a in r["avisos"]:
        assert set(a) == set(avisos.CAMPOS_PUBLICOS)
        for prohibida in ("whatsapp", "email_contacto", "cliente_id"):
            assert prohibida not in a


def test_busqueda_por_puesto_empresa_zona_y_rubro_sin_tildes():
    client = FakeSupabaseClient()
    a = _crear(client, puesto="Cajero", empresa="Almacén Ñandú", zona="Güemes")
    b = _crear(client, puesto="Repositor", empresa="Otra", zona="Centro")
    ids = lambda q: [x["id"] for x in avisos.listar_publicas(client, q=q)["avisos"]]
    assert ids("cajero") == [a["id"]]
    assert ids("nandu") == [a["id"]]
    assert ids("guemes") == [a["id"]]
    assert ids("tecnologia frontend") == [b["id"], a["id"]]
    assert ids("cajero centro") == []
    assert ids("repositor otra centro") == [b["id"]]


def test_filtro_por_grupo_rubro_especialidad():
    client = FakeSupabaseClient()
    a = _crear(client)
    b = _crear(client, especialidad="Backend")
    r = lambda **kw: {x["id"] for x in avisos.listar_publicas(client, **kw)["avisos"]}
    assert r(grupo="Tecnología y software") == {a["id"], b["id"]}
    assert r(rubro="Desarrollo de software") == {a["id"], b["id"]}
    assert r(especialidad="Backend") == {b["id"]}
    assert r(grupo="Otro") == set()


def test_paginacion_y_hay_mas():
    client = FakeSupabaseClient()
    for i in range(avisos.laburantes.PAGINA + 2):
        a = _crear(client, cliente_id=f"c{i}")
        _mod(client, a["id"], creado_en=f"2026-01-01T00:{i:02d}:00+00:00")
    p0 = avisos.listar_publicas(client)
    p1 = avisos.listar_publicas(client, pagina=1)
    assert len(p0["avisos"]) == avisos.laburantes.PAGINA and p0["hay_mas"] is True
    assert len(p1["avisos"]) == 2 and p1["hay_mas"] is False
    assert p0["avisos"][0]["id"] != p1["avisos"][0]["id"]


def test_obtener_de_cliente_ajeno_es_none():
    client = FakeSupabaseClient()
    a = _crear(client)
    assert avisos.obtener_de_cliente(client, "c1", a["id"])["id"] == a["id"]
    assert avisos.obtener_de_cliente(client, "otro", a["id"]) is None


def test_listar_de_cliente_sin_cliente_id_y_con_estado():
    client = FakeSupabaseClient()
    a = _crear(client)
    _crear(client, cliente_id="otro")
    lista = avisos.listar_de_cliente(client, "c1")
    assert [x["id"] for x in lista] == [a["id"]]
    assert "cliente_id" not in lista[0]
    for k in ("vence_en", "estado", "ocultada_por"):
        assert k in lista[0]


def test_actualizar_no_toca_vence_ni_estado_y_ajeno_da_no_encontrada():
    client = FakeSupabaseClient()
    a = _crear(client)
    antes = _fila(client, a["id"])
    avisos.actualizar(client, "c1", a["id"], _validos(puesto="Nuevo puesto"))
    despues = _fila(client, a["id"])
    assert despues["puesto"] == "Nuevo puesto"
    assert despues["vence_en"] == antes["vence_en"] and despues["estado"] == "publicada"
    with pytest.raises(avisos.AvisoError, match="no_encontrada"):
        avisos.actualizar(client, "otro", a["id"], _validos())


def test_cambiar_estado():
    client = FakeSupabaseClient()
    a = _crear(client)
    f = avisos.cambiar_estado(client, a["id"], "oculta", "usuario")
    assert f["estado"] == "oculta" and f["ocultada_por"] == "usuario"
    f = avisos.cambiar_estado(client, a["id"], "publicada", "usuario")
    assert f["ocultada_por"] is None
    with pytest.raises(avisos.AvisoError):
        avisos.cambiar_estado(client, a["id"], "rara", "usuario")
    with pytest.raises(avisos.AvisoError, match="no_encontrada"):
        avisos.cambiar_estado(client, "nada", "oculta", "usuario")


def test_renovar_vencido_lo_deja_visible():
    client = FakeSupabaseClient()
    a = _crear(client)
    _mod(client, a["id"], vence_en=_iso(-1), estado="oculta", ocultada_por="sistema")
    assert avisos.listar_publicas(client)["avisos"] == []
    avisos.renovar(client, a["id"])
    assert [x["id"] for x in avisos.listar_publicas(client)["avisos"]] == [a["id"]]
    fila = _fila(client, a["id"])
    assert fila["ocultada_por"] is None
    assert datetime.fromisoformat(fila["vence_en"]) > datetime.now(timezone.utc) + timedelta(days=29)


def test_renovar_de_admin_da_moderado():
    client = FakeSupabaseClient()
    a = _crear(client)
    _mod(client, a["id"], estado="oculta", ocultada_por="admin")
    with pytest.raises(avisos.AvisoError, match="moderado"):
        avisos.renovar(client, a["id"])
    with pytest.raises(avisos.AvisoError, match="no_encontrada"):
        avisos.renovar(client, "nada")


def test_borrar_y_borrar_de_cliente():
    client = FakeSupabaseClient()
    a = _crear(client)
    _crear(client)
    _crear(client, cliente_id="otro")
    avisos.borrar(client, a["id"])
    assert len(avisos.listar_de_cliente(client, "c1")) == 1
    avisos.borrar_de_cliente(client, "c1")
    assert avisos.listar_de_cliente(client, "c1") == []
    assert len(avisos.listar_de_cliente(client, "otro")) == 1


def test_publico_y_contacto():
    client = FakeSupabaseClient()
    a = _crear(client)
    fila = _fila(client, a["id"])
    assert set(avisos.aviso_publico(fila)) == set(avisos.CAMPOS_PUBLICOS)
    assert avisos.contacto_de(fila) == {"whatsapp": "https://wa.me/5493513017015",
                                        "mail": "mailto:rrhh@acme.com"}
    assert avisos.obtener_publico(client, a["id"])["id"] == a["id"]
    _mod(client, a["id"], vence_en=_iso(-1))
    assert avisos.obtener_publico(client, a["id"]) is None


def test_listar_admin_sin_contacto():
    client = FakeSupabaseClient()
    a = _crear(client)
    avisos.reportar(client, a["id"], "Spam")
    lista = avisos.listar_admin(client)
    assert lista[0]["reportes_abiertos"] == 1
    for prohibida in ("whatsapp", "email_contacto", "cliente_id"):
        assert prohibida not in lista[0]


def test_reportar_aviso_vencido_o_oculto_da_no_encontrada():
    client = FakeSupabaseClient()
    v, o = _crear(client), _crear(client)
    _mod(client, v["id"], vence_en=_iso(-1))
    _mod(client, o["id"], estado="oculta", ocultada_por="admin")
    for x in (v, o):
        with pytest.raises(avisos.AvisoError, match="no_encontrada"):
            avisos.reportar(client, x["id"], "Spam")


def test_reportar_valida_motivo_y_resolver():
    client = FakeSupabaseClient()
    a = _crear(client)
    with pytest.raises(avisos.AvisoError):
        avisos.reportar(client, a["id"], "  ")
    with pytest.raises(avisos.AvisoError):
        avisos.reportar(client, a["id"], "x" * (avisos.MOTIVO_MAX + 1))
    r = avisos.reportar(client, a["id"], "Spam")
    abiertos = avisos.reportes_abiertos(client)
    assert [x["id"] for x in abiertos] == [r["id"]]
    assert abiertos[0]["puesto"] == "Desarrollador frontend"
    avisos.resolver_reporte(client, r["id"])
    assert avisos.reportes_abiertos(client) == []
    with pytest.raises(avisos.AvisoError, match="no_encontrada"):
        avisos.resolver_reporte(client, "nada")


def test_eliminar_cliente_borra_sus_avisos():
    client = FakeSupabaseClient()
    cliente = cuentas.registrar_cliente(client, "Ana", "Gómez", "351 123-4567",
                                        "ana@x.com", "clave1234")
    _crear(client, cliente_id=cliente["id"])
    _crear(client, cliente_id="otro")
    cuentas.eliminar_cliente(client, cliente["id"])
    assert avisos.listar_de_cliente(client, cliente["id"]) == []
    assert len(avisos.listar_de_cliente(client, "otro")) == 1


# ---- límite de activos al mostrar y al renovar ----

def _tres_activos(client, cliente_id="c1"):
    return [_crear(client, cliente_id) for _ in range(3)]


def test_activos_de_cuenta_y_excluye():
    client = FakeSupabaseClient()
    a, b, c = _tres_activos(client)
    _mod(client, c["id"], vence_en=_iso(-1))
    assert avisos.activos_de(client, "c1") == 2
    assert avisos.activos_de(client, "c1", excluir_id=a["id"]) == 1
    assert avisos.activos_de(client, "otro") == 0


def test_mostrar_pausado_con_tres_activos_da_limite():
    client = FakeSupabaseClient()
    pausado = _crear(client)
    _mod(client, pausado["id"], estado="oculta", ocultada_por="usuario")
    _tres_activos(client)
    with pytest.raises(avisos.AvisoError, match="limite"):
        avisos.cambiar_estado(client, pausado["id"], "publicada", "usuario")
    assert _fila(client, pausado["id"])["estado"] == "oculta"


def test_mostrar_pausado_bajo_el_limite_funciona():
    client = FakeSupabaseClient()
    pausado = _crear(client)
    _mod(client, pausado["id"], estado="oculta", ocultada_por="usuario")
    _crear(client)
    _crear(client)
    avisos.cambiar_estado(client, pausado["id"], "publicada", "usuario")
    assert _fila(client, pausado["id"])["estado"] == "publicada"


def test_mostrar_ya_activo_con_tres_activos_no_cuenta_contra_si_mismo():
    client = FakeSupabaseClient()
    a, _, _ = _tres_activos(client)
    avisos.cambiar_estado(client, a["id"], "publicada", "usuario")
    assert _fila(client, a["id"])["estado"] == "publicada"


def test_admin_mostrar_no_respeta_el_limite():
    client = FakeSupabaseClient()
    oculto = _crear(client)
    _mod(client, oculto["id"], estado="oculta", ocultada_por="admin")
    _tres_activos(client)
    avisos.cambiar_estado(client, oculto["id"], "publicada", "admin")
    assert _fila(client, oculto["id"])["estado"] == "publicada"


def test_pausar_con_tres_activos_siempre_funciona():
    client = FakeSupabaseClient()
    a, _, _ = _tres_activos(client)
    avisos.cambiar_estado(client, a["id"], "oculta", "usuario")
    assert _fila(client, a["id"])["estado"] == "oculta"


def test_renovar_vencido_con_tres_activos_da_limite():
    client = FakeSupabaseClient()
    vencido = _crear(client)
    _mod(client, vencido["id"], vence_en=_iso(-1))
    _tres_activos(client)
    antes = _fila(client, vencido["id"])
    with pytest.raises(avisos.AvisoError, match="limite"):
        avisos.renovar(client, vencido["id"])
    assert _fila(client, vencido["id"]) == antes


def test_renovar_pausado_sin_vencer_con_tres_activos_da_limite():
    client = FakeSupabaseClient()
    pausado = _crear(client)
    _mod(client, pausado["id"], estado="oculta", ocultada_por="usuario")
    _tres_activos(client)
    with pytest.raises(avisos.AvisoError, match="limite"):
        avisos.renovar(client, pausado["id"])
    assert _fila(client, pausado["id"])["estado"] == "oculta"


def test_renovar_activo_con_tres_activos_funciona():
    client = FakeSupabaseClient()
    a, _, _ = _tres_activos(client)
    _mod(client, a["id"], vence_en=_iso(2))
    avisos.renovar(client, a["id"])
    assert datetime.fromisoformat(_fila(client, a["id"])["vence_en"]) > datetime.now(timezone.utc) + timedelta(days=29)


def test_renovar_vencido_bajo_el_limite_funciona():
    client = FakeSupabaseClient()
    vencido = _crear(client)
    _mod(client, vencido["id"], vence_en=_iso(-1))
    _crear(client)
    _crear(client)
    avisos.renovar(client, vencido["id"])
    assert avisos.esta_activo(_fila(client, vencido["id"]))


def test_contacto_mail_sin_parametros():
    client = FakeSupabaseClient()
    a = _crear(client)
    assert avisos.contacto_de(_fila(client, a["id"]))["mail"] == "mailto:rrhh@acme.com"
