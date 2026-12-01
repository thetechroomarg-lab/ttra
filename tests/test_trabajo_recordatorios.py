from datetime import datetime, timedelta, timezone

import pytest

from tests.helpers_trabajo import entorno_trabajo
from web import email_util, trabajo_recordatorios as rec, trabajo_tokens as tok

BASE = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _secreto(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "secreto-de-prueba")


def _tarjeta(fake, id_="t1", creado=BASE, **extra):
    fila = {"id": id_, "cliente_id": "c-" + id_, "nombre": "Ana <Pérez>", "estado": "publicada",
            "ocultada_por": None, "creado_en": creado.isoformat(), "confirmada_en": None,
            "ultimo_recordatorio_en": None, "recordatorios_enviados": 0, "cv_ruta": "cv/x.pdf"}
    fila.update(extra)
    fake.table("laburantes").insert(fila).execute()
    fake.table("clientes").insert({"id": "c-" + id_, "nombre": "Ana", "email": f"{id_}@mail.test"}).execute()


def _fila(fake, id_="t1"):
    return fake.table("laburantes").select("*").eq("id", id_).execute().data[0]


def _correr(fake, ahora, enviar=None):
    enviados = []
    fn = enviar or (lambda *a, **k: enviados.append(a))
    return rec.enviar_recordatorios(fake, ahora=ahora, base_url="https://x.test", enviar=fn), enviados


def test_token_vencido_o_alterado_levanta_error():
    t = tok.crear_token("t1", "seguir")
    assert tok.leer_token(t, "seguir") == "t1"
    with pytest.raises(ValueError):
        tok.leer_token(t, "seguir", max_age_seg=-1)
    with pytest.raises(ValueError):
        tok.leer_token(t + "x", "seguir")


def test_token_de_otra_accion_no_sirve():
    with pytest.raises(ValueError):
        tok.leer_token(tok.crear_token("t1", "seguir"), "borrar")
    with pytest.raises(ValueError):
        tok.crear_token("t1", "otra")


def test_no_recuerda_antes_de_28_dias(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    r, enviados = _correr(fake, BASE + timedelta(days=27))
    assert r == {"enviados": 0, "ocultadas": 0} and enviados == []


def test_recuerda_a_los_28_dias_y_cuenta_el_aviso(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    ahora = BASE + timedelta(days=28)
    r, enviados = _correr(fake, ahora)
    assert r["enviados"] == 1 and enviados[0][0] == "t1@mail.test"
    cuerpo = enviados[0][2]
    assert "/trabajo/seguir/" in cuerpo and "/trabajo/borrar/" in cuerpo
    assert "Ana &lt;Pérez&gt;" in cuerpo
    assert "Ana <Pérez>" not in cuerpo
    f = _fila(fake)
    assert f["recordatorios_enviados"] == 1 and f["ultimo_recordatorio_en"] == ahora.isoformat()
    r2, _ = _correr(fake, ahora + timedelta(days=1))
    assert r2["enviados"] == 0


def test_segundo_aviso_a_los_56_dias(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    _correr(fake, BASE + timedelta(days=28))
    r, _ = _correr(fake, BASE + timedelta(days=56))
    assert r["enviados"] == 1 and _fila(fake)["recordatorios_enviados"] == 2


def test_oculta_14_dias_despues_del_segundo_aviso_sin_respuesta(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, recordatorios_enviados=2,
             ultimo_recordatorio_en=(BASE + timedelta(days=56)).isoformat())
    r, _ = _correr(fake, BASE + timedelta(days=69))
    assert r == {"enviados": 0, "ocultadas": 0}
    r, enviados = _correr(fake, BASE + timedelta(days=70))
    assert r["ocultadas"] == 1
    f = _fila(fake)
    assert f["estado"] == "oculta" and f["ocultada_por"] == "sistema"
    assert "/trabajo/seguir/" in enviados[0][2] and "Reactivar" in enviados[0][2]


def test_si_el_mail_falla_no_avanza_el_contador(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, "t1")
    _tarjeta(fake, "t2")
    llamados = []

    def enviar(para, asunto, html):
        llamados.append(para)
        if para == "t1@mail.test":
            raise email_util.EnvioEmailError("falla")

    r, _ = _correr(fake, BASE + timedelta(days=28), enviar=enviar)
    assert len(llamados) == 2 and r["enviados"] == 1
    assert _fila(fake, "t1")["recordatorios_enviados"] == 0
    assert _fila(fake, "t1")["ultimo_recordatorio_en"] is None
    assert _fila(fake, "t2")["recordatorios_enviados"] == 1


def test_confirmar_seguir_reinicia_el_ciclo(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, recordatorios_enviados=2, ultimo_recordatorio_en=BASE.isoformat())
    r = c.post(f"/trabajo/seguir/{tok.crear_token('t1', 'seguir')}")
    assert r.status_code == 200
    f = _fila(fake)
    assert f["recordatorios_enviados"] == 0 and f["confirmada_en"] and f["estado"] == "publicada"


def test_seguir_reactiva_una_tarjeta_ocultada_por_el_sistema(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, estado="oculta", ocultada_por="sistema", recordatorios_enviados=2)
    assert c.post(f"/trabajo/seguir/{tok.crear_token('t1', 'seguir')}").status_code == 200
    f = _fila(fake)
    assert f["estado"] == "publicada" and f["ocultada_por"] is None


def test_seguir_no_reactiva_una_tarjeta_ocultada_por_admin(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, estado="oculta", ocultada_por="admin")
    r = c.post(f"/trabajo/seguir/{tok.crear_token('t1', 'seguir')}")
    assert r.status_code == 403
    assert _fila(fake)["estado"] == "oculta"


def test_get_de_enlace_del_mail_no_modifica_la_tarjeta(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, recordatorios_enviados=1)
    antes = dict(_fila(fake))
    for accion in ("seguir", "borrar"):
        r = c.get(f"/trabajo/{accion}/{tok.crear_token('t1', accion)}")
        assert r.status_code == 200 and "<form" in r.text and "noindex" in r.text
        assert "no-store" in r.headers["cache-control"]
    assert _fila(fake) == antes


def test_post_borrar_con_token_valido_borra_tarjeta_y_cv(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    fake.storage.guardados["cv/x.pdf"] = b"%PDF"
    assert c.post(f"/trabajo/borrar/{tok.crear_token('t1', 'borrar')}").status_code == 200
    assert fake.table("laburantes").select("*").eq("id", "t1").execute().data == []
    assert "cv/x.pdf" not in fake.storage.guardados


def test_enlace_con_token_invalido_da_400(monkeypatch):
    c, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    assert c.get("/trabajo/seguir/basura").status_code == 400
    assert c.post(f"/trabajo/borrar/{tok.crear_token('t1', 'seguir')}").status_code == 400
    assert _fila(fake)["id"] == "t1"


def test_tarjeta_inexistente_da_404(monkeypatch):
    c, _ = entorno_trabajo(monkeypatch)
    assert c.get(f"/trabajo/seguir/{tok.crear_token('nada', 'seguir')}").status_code == 404


def test_error_de_red_en_un_envio_no_frena_a_las_demas(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, "t1")
    _tarjeta(fake, "t2")

    def enviar(para, asunto, html):
        if para == "t1@mail.test":
            raise RuntimeError("timeout")

    r, _ = _correr(fake, BASE + timedelta(days=28), enviar=enviar)
    assert r["enviados"] == 1
    assert _fila(fake, "t1")["recordatorios_enviados"] == 0
    assert _fila(fake, "t2")["recordatorios_enviados"] == 1


def test_oculta_aunque_el_mail_levante_cualquier_error(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, "t1", recordatorios_enviados=2,
             ultimo_recordatorio_en=(BASE + timedelta(days=56)).isoformat())
    _tarjeta(fake, "t2", recordatorios_enviados=2,
             ultimo_recordatorio_en=(BASE + timedelta(days=56)).isoformat())

    def enviar(para, asunto, html):
        raise RuntimeError("timeout")

    r, _ = _correr(fake, BASE + timedelta(days=70), enviar=enviar)
    assert r["ocultadas"] == 2
    assert _fila(fake, "t1")["estado"] == "oculta" and _fila(fake, "t2")["estado"] == "oculta"


def test_fecha_corrupta_se_saltea_y_las_demas_se_procesan(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake, "t1", creado_en="basura")
    _tarjeta(fake, "t2", recordatorios_enviados=2, ultimo_recordatorio_en="basura")
    _tarjeta(fake, "t3")
    r, enviados = _correr(fake, BASE + timedelta(days=28))
    assert r == {"enviados": 1, "ocultadas": 0}
    assert enviados[0][0] == "t3@mail.test"


def test_ahora_sin_zona_horaria_se_toma_como_utc(monkeypatch):
    _, fake = entorno_trabajo(monkeypatch)
    _tarjeta(fake)
    r, _ = _correr(fake, (BASE + timedelta(days=28)).replace(tzinfo=None))
    assert r["enviados"] == 1
