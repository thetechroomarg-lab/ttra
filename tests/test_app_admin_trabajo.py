import pytest
from fastapi.testclient import TestClient

import web.app as appmod
from tests.helpers_trabajo import entorno_trabajo
from web import laburantes as lab
from web.paginas_trabajo_admin import render_admin_trabajo


def _admin(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    assert c.post("/admin/clientes/login", json={"password": "clave-admin"}).status_code == 200
    return c, fake


def _tarjeta(fake, id_="t1", nombre="Ana Pérez", estado="publicada", ocultada_por=None, **extra):
    fila = {"id": id_, "cliente_id": "c-" + id_, "nombre": nombre, "telefono": "3511112222",
            "zona": "Centro", "descripcion": "Busco trabajo", "grupo": "Gastronomía",
            "rubro": "Cocina", "especialidad": "Cocinero", "otros_texto": None,
            "linkedin": None, "github": None, "cv_ruta": "cv/x.pdf", "estado": estado,
            "ocultada_por": ocultada_por, "creado_en": "2026-11-30T10:00:00+00:00",
            "actualizado_en": "2026-11-30T10:00:00+00:00"}
    fila.update(extra)
    fake.table("laburantes").insert(fila).execute()
    return fila


TID = "3f2b8c1e-5a4d-4e6f-9a7b-1c2d3e4f5a6b"


def _estado(fake, id_):
    return fake.table("laburantes").select("*").eq("id", id_).execute().data[0]


def test_admin_trabajo_sin_sesion_redirige(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    r = c.get("/admin/trabajo", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/clientes"


@pytest.mark.parametrize("ruta", ["/admin/trabajo/t1/ocultar", "/admin/trabajo/t1/mostrar",
                                  "/admin/trabajo/t1/borrar", "/admin/trabajo/reportes/r1/resolver"])
def test_admin_trabajo_post_sin_sesion_da_401(monkeypatch, ruta):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    assert c.post(ruta).status_code == 401
    assert _estado(fake, "t1")["estado"] == "publicada"


def test_admin_trabajo_lista_tarjetas_reportes_y_otros(monkeypatch):
    c, fake = _admin(monkeypatch)
    _tarjeta(fake, "t1", "Ana Pérez", otros_texto="Plomero")
    _tarjeta(fake, "t2", "Luis Gómez", estado="oculta", ocultada_por="sistema", otros_texto="Plomero")
    lab.reportar(fake, "t1", "Parece spam")
    html = c.get("/admin/trabajo").text
    assert "Ana Pérez" in html and "Luis Gómez" in html
    assert "Cocina" in html and "Cocinero" in html and "Centro" in html
    assert "Parece spam" in html
    assert "Plomero" in html and "2" in html
    assert "sistema" in html
    assert "3511112222" not in html and "cv/x.pdf" not in html
    assert "confirm(" not in html and "alert(" not in html


def test_admin_trabajo_escapa_html(monkeypatch):
    c, fake = _admin(monkeypatch)
    malo = "<script>alert(1)</script>"
    _tarjeta(fake, "t1", malo, zona=malo, descripcion=malo, otros_texto=malo,
             linkedin=malo, github=malo)
    fake.table("laburantes_reportes").insert({"id": "r1", "laburante_id": "t1", "motivo": malo,
                                              "creado_en": "2026-11-30T10:00:00+00:00",
                                              "resuelto_en": None}).execute()
    html = c.get("/admin/trabajo").text
    assert malo not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_render_escapa_directo():
    html = render_admin_trabajo(
        [{"id": "<b>", "nombre": "<i>x</i>", "estado": "publicada", "reportes_abiertos": 0}],
        [{"id": "r", "motivo": "<u>m</u>", "nombre": "<i>x</i>", "zona": "z"}],
        [("<s>o</s>", 1)])
    for crudo in ("<i>x</i>", "<u>m</u>", "<s>o</s>", 'data-id="<b>"'):
        assert crudo not in html


def test_admin_oculta_muestra_y_borra(monkeypatch):
    c, fake = _admin(monkeypatch)
    _tarjeta(fake, TID)
    assert c.post(f"/admin/trabajo/{TID}/ocultar").json() == {"ok": True}
    fila = _estado(fake, TID)
    assert fila["estado"] == "oculta" and fila["ocultada_por"] == "admin"
    assert c.post(f"/admin/trabajo/{TID}/mostrar").json() == {"ok": True}
    fila = _estado(fake, TID)
    assert fila["estado"] == "publicada" and fila["ocultada_por"] is None
    assert c.post(f"/admin/trabajo/{TID}/borrar").json() == {"ok": True}
    assert fake.table("laburantes").select("*").eq("id", TID).execute().data == []


def test_admin_ocultar_tarjeta_inexistente_da_404(monkeypatch):
    c, _ = _admin(monkeypatch)
    assert c.post("/admin/trabajo/00000000-0000-4000-8000-000000000000/ocultar").status_code == 404


def test_resolver_reporte_lo_marca_resuelto(monkeypatch):
    c, fake = _admin(monkeypatch)
    _tarjeta(fake)
    r = lab.reportar(fake, "t1", "spam")
    assert c.post(f"/admin/trabajo/reportes/{r['id']}/resolver").json() == {"ok": True}
    assert fake.table("laburantes_reportes").select("*").execute().data[0]["resuelto_en"]
    assert "spam" not in c.get("/admin/trabajo").text
    assert c.post("/admin/trabajo/reportes/00000000-0000-4000-8000-000000000000/resolver").status_code == 404


# ---- avisos de empleo ----

def _aviso(fake, id_="a1", **extra):
    fila = {"id": id_, "cliente_id": "c-sec", "puesto": "Cajero", "empresa": "Kiosco SA",
            "zona": "Centro", "sueldo": "A convenir", "horario": "9 a 18",
            "whatsapp": "3519998877", "email_contacto": "secreto@kiosco.com",
            "grupo": "Comercio", "rubro": "Ventas", "especialidad": "Cajero",
            "estado": "publicada", "ocultada_por": None,
            "creado_en": "2026-11-30T10:00:00+00:00", "actualizado_en": "2026-11-30T10:00:00+00:00",
            "vence_en": "2026-12-30T10:00:00+00:00"}
    fila.update(extra)
    fake.table("avisos_empleo").insert(fila).execute()
    return fila


AVID = "7a1b8c1e-5a4d-4e6f-9a7b-1c2d3e4f5a6b"


def _aviso_estado(fake, id_):
    return fake.table("avisos_empleo").select("*").eq("id", id_).execute().data[0]


def test_admin_lista_avisos_sin_contacto_y_escapado(monkeypatch):
    c, fake = _admin(monkeypatch)
    _aviso(fake, "a1", puesto="<script>alert(1)</script>")
    _aviso(fake, "a2", puesto="Mozo", estado="oculta", ocultada_por="admin")
    fake.table("avisos_reportes").insert({"id": "r9", "aviso_id": "a2", "motivo": "Falso",
                                          "creado_en": "2026-12-01T10:00:00+00:00"}).execute()
    html = c.get("/admin/trabajo").text
    assert "Avisos de empleo" in html and "Reportes de avisos" in html
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "Kiosco SA" in html and "Mozo" in html and "Falso" in html
    assert "2026-12-30" in html and "admin" in html
    assert "3519998877" not in html and "secreto@kiosco.com" not in html


def test_render_sin_avisos_sigue_funcionando():
    html = render_admin_trabajo([], [], [])
    assert "Avisos de empleo" in html


@pytest.mark.parametrize("ruta", ["/admin/trabajo/avisos/a1/ocultar", "/admin/trabajo/avisos/a1/mostrar",
                                  "/admin/trabajo/avisos/a1/borrar",
                                  "/admin/trabajo/avisos/reportes/r1/resolver"])
def test_admin_avisos_post_sin_sesion_da_401(monkeypatch, ruta):
    c, fake = entorno_trabajo(monkeypatch)
    _aviso(fake)
    assert c.post(ruta).status_code == 401
    assert _aviso_estado(fake, "a1")["estado"] == "publicada"


def test_admin_avisos_ocultar_mostrar_borrar_resolver(monkeypatch):
    c, fake = _admin(monkeypatch)
    _aviso(fake, AVID)
    assert c.post(f"/admin/trabajo/avisos/{AVID}/ocultar").json() == {"ok": True}
    f = _aviso_estado(fake, AVID)
    assert f["estado"] == "oculta" and f["ocultada_por"] == "admin"
    assert c.post(f"/admin/trabajo/avisos/{AVID}/mostrar").status_code == 200
    f = _aviso_estado(fake, AVID)
    assert f["estado"] == "publicada" and f["ocultada_por"] is None
    RID = "9b1b8c1e-5a4d-4e6f-9a7b-1c2d3e4f5a6b"
    fake.table("avisos_reportes").insert({"id": RID, "aviso_id": AVID, "motivo": "x",
                                          "creado_en": "2026-12-01T10:00:00+00:00"}).execute()
    assert c.post(f"/admin/trabajo/avisos/reportes/{RID}/resolver").status_code == 200
    assert fake.table("avisos_reportes").select("*").eq("id", RID).execute().data[0]["resuelto_en"]
    assert c.post(f"/admin/trabajo/avisos/{AVID}/borrar").status_code == 200
    assert fake.table("avisos_empleo").select("*").execute().data == []


def test_admin_avisos_id_invalido_o_inexistente_da_404(monkeypatch):
    c, fake = _admin(monkeypatch)
    _tarjeta(fake, TID)
    assert c.post("/admin/trabajo/avisos/x/ocultar").status_code == 404
    assert c.post(f"/admin/trabajo/avisos/{AVID}/ocultar").json() == {"error": "Aviso no encontrado."}
    assert c.post("/admin/trabajo/avisos/reportes/x/resolver").status_code == 404
    assert _estado(fake, TID)["estado"] == "publicada"
