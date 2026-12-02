from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import web.app as appmod
import web.email_util as email_util
import web.supabase_client as supabase_client


@pytest.fixture
def servidor_falso(monkeypatch):
    # monkeypatch restaura get_client/enviar_email al terminar, así no se filtra al resto de la suite.
    monkeypatch.setattr(appmod, "get_client", appmod.get_client)
    monkeypatch.setattr(appmod, "enviar_email", appmod.enviar_email)
    monkeypatch.setattr(email_util, "enviar_email", email_util.enviar_email)
    monkeypatch.setattr(supabase_client, "get_client", supabase_client.get_client)
    from scripts import dev_trabajo_fake
    app, fake = dev_trabajo_fake.armar()
    yield app, fake
    # Las rutas de desarrollo se insertan en la app real: se sacan para no dejarlas en otras pruebas.
    dev_trabajo_fake.quitar_rutas_dev(app)


def test_armar_reemplaza_el_cliente_y_carga_ejemplos(servidor_falso):
    app, fake = servidor_falso
    assert appmod.get_client() is fake
    publicadas = [f for f in fake.table("laburantes")._filas if f["estado"] == "publicada"]
    assert len(publicadas) == 12


def test_api_de_tarjetas_responde_con_los_ejemplos(servidor_falso):
    app, fake = servidor_falso
    r = TestClient(app).get("/api/trabajo/tarjetas")
    assert r.status_code == 200
    assert len(r.json()["tarjetas"]) == 12


def test_no_deja_get_client_reemplazado_al_terminar(monkeypatch):
    original = appmod.get_client
    from scripts import dev_trabajo_fake
    with monkeypatch.context() as m:
        m.setattr(appmod, "get_client", original)
        m.setattr(appmod, "enviar_email", appmod.enviar_email)
        m.setattr(email_util, "enviar_email", email_util.enviar_email)
        m.setattr(supabase_client, "get_client", supabase_client.get_client)
        app, fake = dev_trabajo_fake.armar()
        assert appmod.get_client is not original
        dev_trabajo_fake.quitar_rutas_dev(app)
    assert appmod.get_client is original


def test_api_de_avisos_con_ejemplos_y_sin_el_vencido(servidor_falso):
    app, fake = servidor_falso
    filas = fake.table("avisos_empleo")._filas
    assert len(filas) >= 9
    assert len({f["grupo"] for f in filas}) >= 8
    vencidos = [f for f in filas if f["vence_en"] < datetime.now(timezone.utc).isoformat()]
    assert len(vencidos) == 1
    r = TestClient(app).get("/api/trabajo/avisos")
    assert r.status_code == 200
    avisos = r.json()["avisos"]
    assert len(avisos) == len(filas) - 1
    assert vencidos[0]["id"] not in {a["id"] for a in avisos}
    for a in avisos:
        assert "whatsapp" not in a and "email_contacto" not in a


def test_hay_segundo_cliente_y_envejecer_vence_tambien_los_avisos(servidor_falso):
    app, fake = servidor_falso
    assert len(fake.table("clientes")._filas) == 2
    c = TestClient(app)
    assert c.get("/dev-envejecer").status_code == 200
    assert c.get("/api/trabajo/avisos").json()["avisos"] == []


def test_limite_de_login_siempre_en_un_temporal_propio_y_sin_hash_inexistente():
    from pathlib import Path
    texto = (Path(__file__).resolve().parent.parent / "scripts" / "dev_trabajo_fake.py").read_text(encoding="utf-8")
    assert 'setdefault("LOGIN_RATE_LIMIT_DB"' not in texto
    assert 'os.environ["LOGIN_RATE_LIMIT_DB"] = ' in texto
    assert "atexit.register" in texto and "shutil.rmtree" in texto
    assert "#empleo" not in texto
    assert "/trabajo#laburo" in texto and "/trabajo#empleado" in texto
