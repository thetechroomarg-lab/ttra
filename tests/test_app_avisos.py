from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers_trabajo import entorno_trabajo, iniciar_sesion
from tests.test_app_trabajo import _cliente, _publicar
from web import avisos

RUBRO = {"grupo": "Tecnología y software", "rubro": "Desarrollo de software",
         "especialidad": "Frontend"}
NO_ENC = {"error": "Aviso no encontrado."}
_UUID = "00000000-0000-0000-0000-000000000000"


def _datos(**extra):
    base = {
        "puesto": "Desarrollador frontend", "empresa": "Acme SA", "zona": "Nueva Córdoba",
        "sueldo": "A convenir", "horario": "Lunes a viernes de 9 a 18",
        "whatsapp": "3513017015", "email_contacto": "rrhh@acme.com",
        **RUBRO, "consentimiento": True,
    }
    base.update(extra)
    return base


def _sembrar(fake, cid="c1", **extra):
    fila = avisos.crear(fake, cid, avisos.validar_datos(_datos(**extra)))
    return fila["id"]


def _fila(fake, aid):
    return fake.table("avisos_empleo").select("*").eq("id", aid).execute().data[0]


def _mod(fake, aid, **cambios):
    fake.table("avisos_empleo").update(cambios).eq("id", aid).execute()


def _vencer(fake, aid):
    _mod(fake, aid, vence_en=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat())


# ---- públicas ----

def test_lista_sin_contacto_ni_vencidos_y_con_filtros(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(fake, puesto="Frontend senior")
    _vencer(fake, _sembrar(fake, puesto="Vencido"))
    r = c.get("/api/trabajo/avisos")
    assert r.status_code == 200
    assert "no-store" in r.headers["cache-control"]
    cuerpo = r.json()
    assert [a["puesto"] for a in cuerpo["avisos"]] == ["Frontend senior"]
    assert cuerpo["hay_mas"] is False
    assert "3513017015" not in r.text and "rrhh@acme.com" not in r.text
    assert "cliente_id" not in r.text
    assert c.get("/api/trabajo/avisos?grupo=Inventado").json()["avisos"] == []
    assert len(c.get("/api/trabajo/avisos?grupo=Tecnología y software").json()["avisos"]) == 1
    assert len(c.get("/api/trabajo/avisos?q=frontend").json()["avisos"]) == 1
    assert c.get("/api/trabajo/avisos?q=zzzz").json()["avisos"] == []


def test_contacto_devuelve_ambos_enlaces(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    aid = _sembrar(fake)
    r = c.post(f"/api/trabajo/avisos/{aid}/contacto")
    assert r.status_code == 200
    assert r.json() == {"whatsapp": "https://wa.me/5493513017015", "mail": "mailto:rrhh@acme.com"}
    assert "no-store" in r.headers["cache-control"]


def test_contacto_limitado_a_la_21(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    aid = _sembrar(fake)
    for _ in range(20):
        assert c.post(f"/api/trabajo/avisos/{aid}/contacto").status_code == 200
    assert c.post(f"/api/trabajo/avisos/{aid}/contacto").status_code == 429


@pytest.mark.parametrize("ruta", ["contacto", "reportar"])
def test_contacto_y_reporte_404_si_no_es_publico(monkeypatch, ruta):
    c, fake = entorno_trabajo(monkeypatch)
    vencido = _sembrar(fake)
    _vencer(fake, vencido)
    oculto = _sembrar(fake)
    _mod(fake, oculto, estado="oculta", ocultada_por="usuario")
    for aid in (vencido, oculto, "no-es-uuid", _UUID):
        r = c.post(f"/api/trabajo/avisos/{aid}/{ruta}", json={"motivo": "x"})
        assert r.status_code == 404, aid
        assert r.json() == NO_ENC
    assert fake.table("avisos_reportes").select("*").execute().data == []


def test_reportar_crea_fila_y_manda_mail(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    aid = _sembrar(fake)
    r = c.post(f"/api/trabajo/avisos/{aid}/reportar", json={"motivo": "Es falso"})
    assert r.status_code == 201
    filas = fake.table("avisos_reportes").select("*").execute().data
    assert len(filas) == 1 and filas[0]["aviso_id"] == aid and filas[0]["motivo"] == "Es falso"
    assert len(fake.correos) == 1
    assert fake.correos[0]["asunto"] == "Reporte de un aviso de empleo"
    assert aid in fake.correos[0]["html"]


def test_reportar_motivo_invalido_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    aid = _sembrar(fake)
    assert c.post(f"/api/trabajo/avisos/{aid}/reportar", json={}).status_code == 400
    assert c.post(f"/api/trabajo/avisos/{aid}/reportar", content="no json").status_code == 400
    assert fake.correos == []


# ---- del dueño ----

@pytest.mark.parametrize("metodo,ruta", [
    ("get", "/api/trabajo/mis-avisos"),
    ("post", "/api/trabajo/mis-avisos"),
    ("put", f"/api/trabajo/mis-avisos/{_UUID}"),
    ("delete", f"/api/trabajo/mis-avisos/{_UUID}"),
    ("post", f"/api/trabajo/mis-avisos/{_UUID}/visibilidad"),
    ("post", f"/api/trabajo/mis-avisos/{_UUID}/renovar"),
    ("get", "/api/trabajo/mis-publicaciones"),
])
def test_sin_sesion_401(monkeypatch, metodo, ruta):
    c, _ = entorno_trabajo(monkeypatch)
    assert getattr(c, metodo)(ruta).status_code == 401


def test_crear_ok_y_no_devuelve_la_fila_completa(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    r = c.post("/api/trabajo/mis-avisos", json=_datos())
    assert r.status_code == 201
    assert r.json()["ok"] is True
    assert "cliente_id" not in r.text and "3513017015" not in r.text
    filas = fake.table("avisos_empleo").select("*").execute().data
    assert len(filas) == 1 and filas[0]["cliente_id"] == "c1"
    assert r.json()["id"] == filas[0]["id"]


def test_crear_invalido_400_con_mensaje(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    r = c.post("/api/trabajo/mis-avisos", json=_datos(puesto=""))
    assert r.status_code == 400
    assert r.json() == {"error": "Falta completar: puesto."}
    assert c.post("/api/trabajo/mis-avisos", content="no json").status_code == 400
    assert fake.table("avisos_empleo").select("*").execute().data == []


def test_cuarto_activo_409(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    for _ in range(3):
        assert c.post("/api/trabajo/mis-avisos", json=_datos()).status_code == 201
    r = c.post("/api/trabajo/mis-avisos", json=_datos())
    assert r.status_code == 409
    assert r.json() == {"error": "Ya tenés 3 avisos activos. Pausá o borrá uno para publicar otro."}


def test_mis_avisos_lista_solo_los_propios_sin_cliente_id(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    mio = _sembrar(fake, "c1")
    _sembrar(fake, "c2", puesto="Ajeno")
    iniciar_sesion(c, "c1")
    r = c.get("/api/trabajo/mis-avisos")
    assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    assert [a["id"] for a in r.json()["avisos"]] == [mio]
    assert "cliente_id" not in r.text


def test_editar_propio(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake)
    iniciar_sesion(c, "c1")
    r = c.put(f"/api/trabajo/mis-avisos/{aid}", json=_datos(puesto="Otro puesto"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert _fila(fake, aid)["puesto"] == "Otro puesto"
    r = c.put(f"/api/trabajo/mis-avisos/{aid}", json=_datos(puesto=""))
    assert r.status_code == 400
    assert _fila(fake, aid)["puesto"] == "Otro puesto"


@pytest.mark.parametrize("metodo,sufijo,cuerpo", [
    ("put", "", _datos(puesto="Hackeado")),
    ("delete", "", None),
    ("post", "/visibilidad", {"visible": False}),
    ("post", "/renovar", None),
])
def test_ajeno_404_y_no_modifica(monkeypatch, metodo, sufijo, cuerpo):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake, "c2")
    iniciar_sesion(c, "c1")
    antes = _fila(fake, aid)
    r = getattr(c, metodo)(f"/api/trabajo/mis-avisos/{aid}{sufijo}",
                           **({"json": cuerpo} if cuerpo is not None else {}))
    assert r.status_code == 404
    assert r.json() == NO_ENC
    assert _fila(fake, aid) == antes


def test_id_invalido_404(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert c.delete("/api/trabajo/mis-avisos/no-es-uuid").status_code == 404


def test_borrar_propio(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake)
    iniciar_sesion(c, "c1")
    assert c.delete(f"/api/trabajo/mis-avisos/{aid}").json() == {"ok": True}
    assert fake.table("avisos_empleo").select("*").execute().data == []


def test_pausar_y_mostrar(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake)
    iniciar_sesion(c, "c1")
    url = f"/api/trabajo/mis-avisos/{aid}/visibilidad"
    assert c.post(url, json={"visible": False}).json() == {"ok": True}
    assert _fila(fake, aid)["estado"] == "oculta" and _fila(fake, aid)["ocultada_por"] == "usuario"
    assert c.get("/api/trabajo/avisos").json()["avisos"] == []
    assert c.post(url, json={"visible": True}).json() == {"ok": True}
    assert _fila(fake, aid)["estado"] == "publicada"
    assert c.post(url, json={"visible": "si"}).status_code == 400


def test_mostrar_oculto_por_admin_403_y_ocultar_es_noop(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake)
    _mod(fake, aid, estado="oculta", ocultada_por="admin")
    iniciar_sesion(c, "c1")
    url = f"/api/trabajo/mis-avisos/{aid}/visibilidad"
    r = c.post(url, json={"visible": True})
    assert r.status_code == 403
    assert r.json() == {"error": "Este aviso fue ocultado por moderación."}
    assert c.post(url, json={"visible": False}).json() == {"ok": True}
    fila = _fila(fake, aid)
    assert fila["estado"] == "oculta" and fila["ocultada_por"] == "admin"


def test_renovar_vencido_ok_y_moderado_403(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    aid = _sembrar(fake)
    _vencer(fake, aid)
    iniciar_sesion(c, "c1")
    assert c.post(f"/api/trabajo/mis-avisos/{aid}/renovar").json() == {"ok": True}
    assert avisos.esta_activo(_fila(fake, aid))
    _mod(fake, aid, estado="oculta", ocultada_por="admin")
    assert c.post(f"/api/trabajo/mis-avisos/{aid}/renovar").status_code == 403


def test_mis_publicaciones_tarjeta_y_avisos_sin_cliente_id(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert c.get("/api/trabajo/mis-publicaciones").json() == {"tarjeta": None, "avisos": []}
    assert _publicar(c).status_code == 201
    aid = _sembrar(fake)
    r = c.get("/api/trabajo/mis-publicaciones")
    cuerpo = r.json()
    assert "no-store" in r.headers["cache-control"]
    assert cuerpo["tarjeta"]["nombre"] == "Ana Pérez"
    assert [a["id"] for a in cuerpo["avisos"]] == [aid]
    assert "cliente_id" not in r.text and "cv_ruta" not in r.text


# ---- límite de activos al mostrar y al renovar ----

LIMITE = {"error": "Ya tenés 3 avisos activos. Pausá o borrá uno para publicar otro."}


def test_mostrar_con_tres_activos_409(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    pausado = _sembrar(fake)
    _mod(fake, pausado, estado="oculta", ocultada_por="usuario")
    for _ in range(3):
        _sembrar(fake)
    iniciar_sesion(c, "c1")
    r = c.post(f"/api/trabajo/mis-avisos/{pausado}/visibilidad", json={"visible": True})
    assert r.status_code == 409 and r.json() == LIMITE
    assert _fila(fake, pausado)["estado"] == "oculta"


def test_escenario_pausar_tres_publicar_tres_y_mostrar(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    primeros = [c.post("/api/trabajo/mis-avisos", json=_datos()).json()["id"] for _ in range(3)]
    for aid in primeros:
        assert c.post(f"/api/trabajo/mis-avisos/{aid}/visibilidad", json={"visible": False}).status_code == 200
    for _ in range(3):
        assert c.post("/api/trabajo/mis-avisos", json=_datos()).status_code == 201
    for aid in primeros:
        assert c.post(f"/api/trabajo/mis-avisos/{aid}/visibilidad", json={"visible": True}).status_code == 409
    assert sum(1 for f in fake.table("avisos_empleo").select("*").execute().data
               if avisos.esta_activo(f)) == 3


def test_renovar_vencido_con_tres_activos_409(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    vencido = _sembrar(fake)
    _vencer(fake, vencido)
    for _ in range(3):
        _sembrar(fake)
    iniciar_sesion(c, "c1")
    r = c.post(f"/api/trabajo/mis-avisos/{vencido}/renovar")
    assert r.status_code == 409 and r.json() == LIMITE


def test_mostrar_y_renovar_bajo_el_limite_y_renovar_activo(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    pausado, vencido = _sembrar(fake), _sembrar(fake)
    _mod(fake, pausado, estado="oculta", ocultada_por="usuario")
    _vencer(fake, vencido)
    _sembrar(fake)
    iniciar_sesion(c, "c1")
    assert c.post(f"/api/trabajo/mis-avisos/{pausado}/visibilidad", json={"visible": True}).status_code == 200
    assert c.post(f"/api/trabajo/mis-avisos/{vencido}/renovar").status_code == 200
    assert c.post(f"/api/trabajo/mis-avisos/{pausado}/renovar").status_code == 200
