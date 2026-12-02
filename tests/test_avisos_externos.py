"""Avisos externos: ofertas de otros portales con link al aviso original como contacto."""
from pathlib import Path

import pytest

from scripts import cargar_avisos_externos as cargador
from tests.fakes_supabase import FakeSupabaseClient
from web import avisos

RAIZ = Path(__file__).resolve().parent.parent
URL = "https://empleos.clasificadoslavoz.com.ar/aviso/moza-7"


def _externo(**extra):
    base = {"puesto": "Moza/o", "empresa": "La Lita Resto", "zona": "Córdoba",
            "origen_fuente": "La Voz Empleos", "origen_url": URL,
            "grupo": "Gastronomía", "rubro": "Atención de salón", "especialidad": "Otros",
            "otros_texto": "Moza/o"}
    base.update(extra)
    return base


def test_valida_y_deja_vacios_los_campos_de_contacto():
    fila = avisos.validar_externo(_externo())
    assert fila["whatsapp"] == "" and fila["email_contacto"] == ""
    assert fila["sueldo"] == "" and fila["horario"] == ""
    assert fila["origen_url"] == URL


@pytest.mark.parametrize("url", [
    "http://empleos.clasificadoslavoz.com.ar/aviso/x",
    "https://evil.example.com/aviso/x",
    "https://user@empleos.clasificadoslavoz.com.ar/aviso/x",
    "javascript:alert(1)",
])
def test_rechaza_links_que_no_son_de_portales_conocidos(url):
    with pytest.raises(avisos.AvisoError):
        avisos.validar_externo(_externo(origen_url=url))


def test_acepta_links_de_linkedin():
    fila = avisos.validar_externo(_externo(
        origen_url="https://ar.linkedin.com/jobs/view/1234567890",
        origen_fuente="LinkedIn"))
    assert fila["origen_fuente"] == "LinkedIn"


def test_exige_puesto_zona_y_fuente():
    for campo in ("puesto", "zona", "origen_fuente"):
        with pytest.raises(avisos.AvisoError):
            avisos.validar_externo(_externo(**{campo: ""}))


def test_crear_externo_no_cuenta_para_el_maximo_por_cuenta():
    client = FakeSupabaseClient()
    for i in range(avisos.MAX_AVISOS_ACTIVOS + 2):
        avisos.crear_externo(client, "c1", avisos.validar_externo(
            _externo(origen_url=f"{URL}-{i}")))
    filas = client.table("avisos_empleo").select("*").execute().data
    assert len(filas) == avisos.MAX_AVISOS_ACTIVOS + 2
    assert all(f["estado"] == "publicada" for f in filas)


def test_contacto_devuelve_el_enlace_y_el_publico_lo_muestra():
    fila = {**avisos.validar_externo(_externo()), "id": "x"}
    assert avisos.contacto_de(fila) == {"enlace": URL}
    publico = avisos.aviso_publico(fila)
    assert publico["origen_url"] == URL and publico["origen_fuente"] == "La Voz Empleos"
    assert "whatsapp" not in publico and "email_contacto" not in publico


def test_aviso_normal_sigue_dando_whatsapp_y_mail():
    contacto = avisos.contacto_de({"whatsapp": "3513017015", "email_contacto": "a@b.com"})
    assert contacto["whatsapp"].startswith("https://wa.me/") and "enlace" not in contacto


def test_migracion_solo_agrega_columnas_nullable():
    sql = (RAIZ / "supabase" / "migrations" / "20261203_avisos_externos.sql").read_text().lower()
    assert "add column if not exists origen_url text;" in sql
    assert "add column if not exists origen_fuente text;" in sql
    assert "not null" not in sql.replace("columnas siguen siendo not null", "")


def test_cargador_categoriza_y_descarta_repetidos():
    crudos = [
        {"puesto": "Barista", "zona": "Córdoba", "origen_fuente": "Jobsora",
         "origen_url": "https://ar.jobsora.com/oferta-1"},
        {"puesto": "Barista", "zona": "Córdoba", "origen_fuente": "Jobsora",
         "origen_url": "https://ar.jobsora.com/oferta-1"},
        {"puesto": "Cosa rara", "zona": "Córdoba", "origen_fuente": "Jobsora",
         "origen_url": "https://ar.jobsora.com/oferta-2"},
    ]
    validos, errores = cargador.preparar(crudos)
    assert [v["rubro"] for v in validos] == ["Barra y bebidas", None]
    assert validos[1]["grupo"] == "Otros" and validos[1]["otros_texto"] == "Cosa rara"
    assert errores == [(2, "Barista", "link repetido")]


def test_front_muestra_el_boton_de_aviso_original():
    js = (RAIZ / "web" / "static" / "trabajo.js").read_text(encoding="utf-8")
    assert "Ir al aviso" in js and 'canal === "enlace"' in js


def test_externo_ignora_cualquier_contacto_que_venga_en_los_datos():
    fila = avisos.validar_externo(_externo(whatsapp="3513017015", email_contacto="a@b.com"))
    assert fila["whatsapp"] == "" and fila["email_contacto"] == ""
    assert avisos.contacto_de({**fila, "whatsapp": "3513017015", "email_contacto": "a@b.com"}) \
        == {"enlace": URL}


def _mantener():
    from scripts import mantener_avisos_externos as m
    return m


def _cliente_con_cuenta():
    client = FakeSupabaseClient()
    client.table("clientes").insert({"id": "ttra", "celular": "0000000000"}).execute()
    return client


def test_mantenimiento_solo_toca_avisos_externos_de_ttra():
    m, client = _mantener(), _cliente_con_cuenta()
    ext = avisos.crear_externo(client, "ttra", avisos.validar_externo(_externo()))
    ajeno = avisos.crear(client, "otro", avisos.validar_datos({
        "puesto": "Dev", "empresa": "X", "zona": "Z", "sueldo": "1", "horario": "1",
        "whatsapp": "3513017015", "email_contacto": "a@b.com",
        "grupo": "Tecnología y software", "rubro": "Desarrollo de software",
        "especialidad": "Frontend", "consentimiento": True}))
    assert m.eliminar(client, [ajeno["id"]]) == 0
    assert m.eliminar(client, [ext["id"]]) == 1
    assert [f["id"] for f in client.table("avisos_empleo").select("*").execute().data] == [ajeno["id"]]


def test_cargar_respeta_la_meta_y_no_repite_links():
    m, client = _mantener(), _cliente_con_cuenta()
    crudos = [{**_externo(origen_url=f"{URL}-{i}")} for i in range(5)]
    assert m.cargar(client, crudos, meta=3)[0] == 3
    assert m.cargar(client, crudos, meta=3)[0] == 0
    assert m.cargar(client, crudos, meta=10)[0] == 2


def test_listado_informa_el_total_real_aunque_la_pagina_sea_chica(monkeypatch):
    client = FakeSupabaseClient()
    monkeypatch.setattr(avisos, "PAGINA", 2)
    for i in range(5):
        avisos.crear_externo(client, "ttra", avisos.validar_externo(
            _externo(origen_url=f"{URL}-{i}")))
    resultado = avisos.listar_publicas(client)
    assert len(resultado["avisos"]) == 2 and resultado["hay_mas"] is True
    assert resultado["total"] == 5


def test_el_contador_del_tarjetero_usa_el_total_del_servidor():
    base = RAIZ / "web" / "static"
    tarjetero = (base / "tarjetero.js").read_text(encoding="utf-8")
    assert "setTotalReal" in tarjetero and "(act + 1) + ' de ' + totalMostrado()" in tarjetero
    assert "tarjetero.setTotalReal(datos.total)" in (base / "trabajo.js").read_text(encoding="utf-8")
