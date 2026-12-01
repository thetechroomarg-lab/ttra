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
