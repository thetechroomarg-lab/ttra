import json

import pytest

from tests.helpers_trabajo import entorno_trabajo, iniciar_sesion
from web import laburantes as lab

PDF = b"%PDF-1.4 contenido"
PERFIL = {
    "jornada": ["Tiempo completo"], "turnos": ["Mañana"], "inicio": "Ahora mismo",
    "modalidad": "Presencial", "movilidad": ["A pie"],
}


def _campos(**extra):
    base = {
        "nombre": "Ana Pérez", "telefono": "3513017015", "zona": "Nueva Córdoba",
        "descripcion": "Busco trabajo en tecnología.", "grupo": "Tecnología y software",
        "rubro": "Desarrollo de software", "especialidad": "Frontend",
        "otros_texto": "", "linkedin": "https://www.linkedin.com/in/alguien", "github": "",
        "perfil": json.dumps(PERFIL), "consentimiento": "true",
    }
    base.update(extra)
    return base


def _cliente(fake, cid="c1"):
    fake.table("clientes").insert({
        "id": cid, "nombre": "Ana", "apellido": "Pérez", "celular": "3513017015",
        "email": f"{cid}@x.com"}).execute()


def _publicar(c, campos=None, cv=PDF, metodo="post"):
    archivos = {"cv": ("cv.pdf", cv, "application/pdf")} if cv is not None else None
    return getattr(c, metodo)("/api/trabajo/mi-tarjeta", data=campos or _campos(), files=archivos)


def _sembrar(c, fake, cid="c1"):
    _cliente(fake, cid)
    iniciar_sesion(c, cid)
    r = _publicar(c)
    assert r.status_code == 201, r.text
    return _id(fake)


def _id(fake):
    return fake.table("laburantes").select("*").execute().data[0]["id"]


def test_formulario_devuelve_las_preguntas_de_la_planilla(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    r = c.get("/api/trabajo/formulario")
    assert r.status_code == 200
    assert {p["id"] for p in r.json()["preguntas"]} >= {"jornada", "turnos", "inicio"}
    assert c.get("/api/trabajo/categorias").status_code == 200


def test_listado_api_no_incluye_telefono(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    r = c.get("/api/trabajo/tarjetas")
    assert r.status_code == 200
    assert len(r.json()["tarjetas"]) == 1
    assert "telefono" not in r.text and "3513017015" not in r.text and "cv_ruta" not in r.text
    assert "no-store" in r.headers["cache-control"]
    assert len(c.get("/api/trabajo/tarjetas?q=cocina").json()["tarjetas"]) == 0
    assert len(c.get("/api/trabajo/tarjetas?movilidad_propia=true&pagina=x").json()["tarjetas"]) == 0


def test_contacto_devuelve_whatsapp_y_se_limita_por_ip(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    r = c.post(f"/api/trabajo/tarjetas/{tid}/contacto")
    assert r.status_code == 200 and r.json() == {"whatsapp": "https://wa.me/5493513017015"}
    for _ in range(19):
        assert c.post(f"/api/trabajo/tarjetas/{tid}/contacto").status_code == 200
    r = c.post(f"/api/trabajo/tarjetas/{tid}/contacto")
    assert r.status_code == 429 and "error" in r.json()


def test_tarjeta_oculta_da_404_en_contacto_cv_y_reporte(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    lab.cambiar_estado(fake, tid, "oculta", "admin")
    assert c.post(f"/api/trabajo/tarjetas/{tid}/contacto").status_code == 404
    assert c.get(f"/api/trabajo/tarjetas/{tid}/cv", follow_redirects=False).status_code == 404
    assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "x"}).status_code == 404


def test_cv_redirige_a_url_firmada(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    r = c.get(f"/api/trabajo/tarjetas/{tid}/cv", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("https://storage.test/firmada/")
    assert "no-store" in r.headers["cache-control"]


def test_cv_se_limita_por_ip(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    for _ in range(20):
        assert c.get(f"/api/trabajo/tarjetas/{tid}/cv", follow_redirects=False).status_code == 302
    assert c.get(f"/api/trabajo/tarjetas/{tid}/cv", follow_redirects=False).status_code == 429


def test_reportar_manda_mail_a_vlad_y_no_oculta_la_tarjeta(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    r = c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "Es spam"})
    assert r.status_code == 201
    assert len(fake.correos) == 1 and fake.correos[0]["para"] == "thetechroomarg@gmail.com"
    assert "Es spam" in fake.correos[0]["html"]
    assert len(fake.table("laburantes_reportes").select("*").execute().data) == 1
    assert fake.table("laburantes").select("*").execute().data[0]["estado"] == "publicada"
    assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": ""}).status_code == 400


def test_reportar_no_falla_si_el_mail_falla(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)

    def roto(*a, **k):
        raise RuntimeError("smtp")

    monkeypatch.setattr("web.email_util.enviar_email", roto)
    assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "spam"}).status_code == 201


def test_reportar_se_limita_a_5_por_hora(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    tid = _id(fake)
    for _ in range(5):
        assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "x"}).status_code == 201
    assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "x"}).status_code == 429


def test_mi_tarjeta_sin_sesion_da_401(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    r = c.get("/api/trabajo/mi-tarjeta")
    assert r.status_code == 401 and r.json() == {"error": "Sesión requerida"}
    assert _publicar(c).status_code == 401
    assert c.post("/api/trabajo/mi-tarjeta/conseguido").status_code == 401


def test_mi_tarjeta_sin_tarjeta_trae_prefill(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    r = c.get("/api/trabajo/mi-tarjeta")
    assert r.status_code == 200
    assert r.json() == {"tarjeta": None, "prefill": {"nombre": "Ana Pérez", "telefono": "3513017015"}}


def test_mi_tarjeta_devuelve_la_propia_con_telefono(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    t = c.get("/api/trabajo/mi-tarjeta").json()["tarjeta"]
    assert t["telefono"] == "3513017015" and t["estado"] == "publicada"
    assert "cliente_id" not in t and "cv_ruta" not in t


def test_publicar_sin_consentimiento_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    r = _publicar(c, _campos(consentimiento="no"))
    assert r.status_code == 400 and "error" in r.json()
    assert fake.table("laburantes").select("*").execute().data == []


def test_segunda_tarjeta_de_la_misma_cuenta_da_409(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    assert _publicar(c).status_code == 409


def test_creacion_en_carrera_da_409(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    real = lab.crear

    def carrera(client, cid, datos, cv):
        real(client, cid, datos, cv)
        raise RuntimeError("duplicate key")

    monkeypatch.setattr(lab, "crear", carrera)
    assert _publicar(c).status_code == 409


def test_error_inesperado_al_crear_se_propaga(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")

    def falla(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(lab, "crear", falla)
    with pytest.raises(RuntimeError):
        _publicar(c)


def test_cv_que_no_es_pdf_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert _publicar(c, cv=b"GIF89a no soy pdf").status_code == 400


def test_publicar_sin_cv_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert _publicar(c, cv=None).status_code == 400


def test_cv_de_mas_de_5mb_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    r = _publicar(c, cv=PDF + b"0" * lab.CV_MAX_BYTES)
    assert r.status_code == 400 and "error" in r.json()


def test_perfil_con_json_invalido_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert _publicar(c, _campos(perfil="{no es json")).status_code == 400


def test_publicar_sin_una_pregunta_obligatoria_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    sin = {k: v for k, v in PERFIL.items() if k != "jornada"}
    assert _publicar(c, _campos(perfil=json.dumps(sin))).status_code == 400


def test_put_actualiza_sin_cv_y_con_cv_nuevo(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    r = _publicar(c, _campos(zona="Alta Córdoba"), cv=None, metodo="put")
    assert r.status_code == 200
    assert fake.table("laburantes").select("*").execute().data[0]["zona"] == "Alta Córdoba"
    assert len(fake.storage.guardados) == 1
    r = _publicar(c, _campos(), cv=PDF + b"nuevo", metodo="put")
    assert r.status_code == 200
    assert list(fake.storage.guardados.values()) == [PDF + b"nuevo"]


def test_put_sin_tarjeta_da_404(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert _publicar(c, cv=None, metodo="put").status_code == 404


def test_visibilidad_oculta_y_vuelve_a_publicar(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": False}).status_code == 200
    fila = fake.table("laburantes").select("*").execute().data[0]
    assert fila["estado"] == "oculta" and fila["ocultada_por"] == "usuario"
    assert c.get("/api/trabajo/tarjetas").json()["tarjetas"] == []
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 200
    assert fake.table("laburantes").select("*").execute().data[0]["estado"] == "publicada"


def test_conseguido_borra_tarjeta_y_cv(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    assert len(fake.storage.guardados) == 1
    r = c.post("/api/trabajo/mi-tarjeta/conseguido")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert fake.table("laburantes").select("*").execute().data == []
    assert fake.storage.guardados == {}
    assert c.post("/api/trabajo/mi-tarjeta/conseguido").status_code == 404
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 404


@pytest.mark.parametrize("perfil", ["[]", "5", '"x"', "[" * 100000])
def test_perfil_que_no_es_objeto_da_400(monkeypatch, perfil):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert _publicar(c, _campos(perfil=perfil)).status_code == 400


def test_cv_de_exactamente_el_tope_mas_uno_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    cv = PDF + b"0" * (lab.CV_MAX_BYTES + 1 - len(PDF))
    assert len(cv) == lab.CV_MAX_BYTES + 1
    assert _publicar(c, cv=cv).status_code == 400
    assert _publicar(c, cv=cv, metodo="put").status_code == 400


def _estado(fake):
    return fake.table("laburantes").select("*").execute().data[0]


def test_tarjeta_ocultada_por_admin_no_se_republica_desde_visibilidad(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    lab.cambiar_estado(fake, tid, "oculta", "admin")
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 403
    assert _estado(fake)["estado"] == "oculta" and _estado(fake)["ocultada_por"] == "admin"
    # ocultarla de nuevo no le saca la marca de moderación
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": False}).status_code == 200
    assert _estado(fake)["ocultada_por"] == "admin"
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 403
    assert c.post("/api/trabajo/mi-tarjeta/conseguido").status_code == 200
    assert fake.table("laburantes").select("*").execute().data == []


@pytest.mark.parametrize("por", ["sistema", "usuario"])
def test_tarjeta_ocultada_por_sistema_o_usuario_se_republica(monkeypatch, por):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    lab.cambiar_estado(fake, tid, "oculta", por)
    assert c.post("/api/trabajo/mi-tarjeta/visibilidad", json={"visible": True}).status_code == 200
    assert _estado(fake)["estado"] == "publicada"


# ── Vencimiento y renovación ───────────────────────────────────────────────

from datetime import datetime, timedelta, timezone


def _vencer(fake, tid):
    fake.table("laburantes").update(
        {"vence_en": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}).eq("id", tid).execute()


def test_contacto_cv_y_reportar_de_vencida_dan_404(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    _vencer(fake, tid)
    assert c.post(f"/api/trabajo/tarjetas/{tid}/contacto").status_code == 404
    assert c.get(f"/api/trabajo/tarjetas/{tid}/cv", follow_redirects=False).status_code == 404
    assert c.post(f"/api/trabajo/tarjetas/{tid}/reportar", json={"motivo": "x"}).status_code == 404
    assert c.get("/api/trabajo/tarjetas").json()["tarjetas"] == []


def test_mi_tarjeta_incluye_vence_en(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _sembrar(c, fake)
    assert c.get("/api/trabajo/mi-tarjeta").json()["tarjeta"]["vence_en"]


def test_renovar_sin_sesion_401(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    assert c.post("/api/trabajo/mi-tarjeta/renovar").status_code == 401


def test_renovar_sin_tarjeta_404(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _cliente(fake)
    iniciar_sesion(c, "c1")
    assert c.post("/api/trabajo/mi-tarjeta/renovar").status_code == 404


def test_renovar_de_admin_403(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    lab.cambiar_estado(fake, tid, "oculta", "admin")
    r = c.post("/api/trabajo/mi-tarjeta/renovar")
    assert r.status_code == 403
    assert r.json()["error"] == "Esta tarjeta fue ocultada por moderación."


def test_renovar_ok(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    tid = _sembrar(c, fake)
    _vencer(fake, tid)
    assert c.get("/api/trabajo/tarjetas").json()["tarjetas"] == []
    assert c.post("/api/trabajo/mi-tarjeta/renovar").json() == {"ok": True}
    assert len(c.get("/api/trabajo/tarjetas").json()["tarjetas"]) == 1


def test_los_enlaces_de_mail_ya_no_son_rutas_de_la_api(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    for ruta in ("/trabajo/seguir/x", "/trabajo/borrar/x"):
        assert c.get(ruta).status_code == 404
        assert c.post(ruta).status_code in (404, 405)
