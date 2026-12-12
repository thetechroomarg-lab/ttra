import json
from fastapi.testclient import TestClient
import pytest
import web.app as appmod
from web.avisos_stock import StockAlertStore


@pytest.fixture
def api(tmp_path, monkeypatch):
    catalog = tmp_path / 'productos.json'
    catalog.write_text('[]')
    monkeypatch.setattr(appmod, 'PRODUCTOS_PATH', catalog)
    monkeypatch.setenv('AVISOS_STOCK_PATH', str(tmp_path / 'avisos.sqlite3'))
    monkeypatch.setenv('AVISOS_STOCK_EMAIL_ENABLED', '0')
    monkeypatch.setattr(appmod, 'ADMIN_TOKEN', 'test-token')
    with TestClient(appmod.app, base_url='https://testserver') as client:
        yield client, StockAlertStore(tmp_path / 'avisos.sqlite3'), catalog


def test_registrar_sin_cuenta_y_deduplicar(api):
    c, store, _ = api
    body = {'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'}
    for _ in range(2):
        r = c.post('/api/avisos-stock', json=body)
        assert r.status_code == 200
        assert r.json()['estado'] == 'guardado'
    assert len(store.pendientes()) == 1


def test_producto_ya_disponible_devuelve_enlace_sin_registro(api):
    c, store, path = api
    path.write_text(json.dumps([{'nombre': 'iPhone 15 128GB', 'usd': 600, 'colores': ['Blue']}]))
    r = c.post('/api/avisos-stock', json={'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'})
    assert r.json()['estado'] == 'disponible'
    assert r.json()['url'] == 'https://thetechroomarg.com/?producto=iPhone+15+128GB'
    assert not store.listar()


@pytest.mark.parametrize('campo,valor', [('busqueda', ' '), ('busqueda', 'a'*161), ('color', ''), ('email', 'no-es-email')])
def test_valida_entrada(api, campo, valor):
    c, store, _ = api
    body = {'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com', campo: valor}
    assert c.post('/api/avisos-stock', json=body).status_code == 422
    assert not store.listar()


def test_limita_solicitudes(api):
    c, _, _ = api
    body = {'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'}
    responses = [c.post('/api/avisos-stock', json=body).status_code for _ in range(7)]
    assert responses[-1] == 429


def test_publicacion_despierta_worker_sin_enviar_desde_test(api, monkeypatch):
    c, _, path = api
    calls = []
    monkeypatch.setattr(appmod.app.state.stock_alerts, 'notify', lambda: calls.append(True))
    r = c.post('/admin/productos', headers={'x-admin-token': 'test-token'}, json=[])
    assert r.status_code == 200
    assert calls == [True]
    assert json.loads(path.read_text()) == []


def test_catalogo_invalido_no_crea_avisos(api):
    c, store, path = api
    path.write_text('{incompleto')
    r = c.post('/api/avisos-stock', json={'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'})
    assert r.status_code == 503
    assert not store.listar()


def test_actualizacion_archivo_dispara_unico_mail(api, monkeypatch):
    from web import avisos_stock_routes
    c, store, path = api
    sent = []
    monkeypatch.setattr(avisos_stock_routes, 'enviar_email', lambda *a, **kw: sent.append((a, kw)) or 'email-mock')
    c.post('/api/avisos-stock', json={'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'})
    assert not appmod.app.state.stock_alerts.tick()
    path.write_text(json.dumps([{'nombre': 'iPhone 15 128GB', 'usd': 600, 'colores': ['Blue']}]))
    assert appmod.app.state.stock_alerts.tick()
    assert not appmod.app.state.stock_alerts.tick()
    assert len(sent) == 1
    assert store.listar()[0]['estado'] == 'enviado'


def test_worker_lifespan_envia_al_publicar_una_sola_vez(tmp_path, monkeypatch):
    import threading
    from web import avisos_stock_routes
    path = tmp_path / 'productos.json'
    path.write_text('[]')
    monkeypatch.setattr(appmod, 'PRODUCTOS_PATH', path)
    monkeypatch.setattr(appmod, 'ADMIN_TOKEN', 'worker-test')
    monkeypatch.setenv('AVISOS_STOCK_PATH', str(tmp_path / 'worker.sqlite3'))
    monkeypatch.setenv('AVISOS_STOCK_EMAIL_ENABLED', '1')
    monkeypatch.setenv('RESEND_API_KEY', 'mock-never-used')
    sent = []
    done = threading.Event()
    def sender(*args, **kwargs):
        sent.append(kwargs['idempotency_key'])
        done.set()
        return 'mock-mail-id'
    monkeypatch.setattr(avisos_stock_routes, 'enviar_email', sender)
    with TestClient(appmod.app, base_url='https://testserver') as c:
        assert c.post('/api/avisos-stock', json={'busqueda': 'iPhone 15', 'color': 'azul', 'email': 'a@example.com'}).status_code == 200
        p = [{'nombre': 'iPhone 15 128GB', 'usd': 600, 'colores': ['Blue']}]
        assert c.post('/admin/productos', json=p, headers={'x-admin-token': 'worker-test'}).status_code == 200
        assert done.wait(4), 'worker did not wake after catalog publication'
    # A second publication/restart must not resend the fulfilled search.
    with TestClient(appmod.app, base_url='https://testserver') as c:
        assert c.post('/admin/productos', json=p, headers={'x-admin-token': 'worker-test'}).status_code == 200
    assert len(sent) == 1


@pytest.mark.parametrize('busqueda,color', [('iphone verde', 'azul'), ('iphone que no sea Pro', 'verde'), ('256GB verde', 'verde')])
def test_pide_aclarar_requisitos_incompatibles(api, busqueda, color):
    c, store, _ = api
    r = c.post('/api/avisos-stock', json={'busqueda': busqueda, 'color': color, 'email': 'a@example.com'})
    assert r.status_code == 422
    assert not store.listar()


def test_coincidencia_natural_devuelve_color_real(api):
    c, store, path = api
    path.write_text(json.dumps([{'nombre': 'iPhone 17 256GB', 'usd': 600, 'colores': ['White', 'Sage']}]))
    r = c.post('/api/avisos-stock', json={'busqueda': 'Quiero un iPhone de 256 gigas verde', 'color': 'verde', 'email': 'a@example.com'})
    assert r.status_code == 200
    assert r.json()['estado'] == 'disponible'
    assert r.json()['color'] == 'Sage'
    assert 'Sage' in r.json()['mensaje']


def _sesion_cliente(c, monkeypatch):
    import base64
    from itsdangerous import TimestampSigner
    from tests.fakes_supabase import FakeSupabaseClient
    fake = FakeSupabaseClient()
    fake.table('clientes').insert({'id': 'cliente-stock', 'email': 'cuenta@example.com'}).execute()
    monkeypatch.setattr(appmod, 'get_client', lambda: fake)
    value = base64.b64encode(json.dumps({'cliente_id': 'cliente-stock'}).encode())
    c.cookies.set('session', TimestampSigner(appmod._session_secret).sign(value).decode())
    return fake


def test_home_solo_cta_y_formulario_en_pagina_publica(api):
    c, _, _ = api
    home = c.get('/')
    assert 'id="aviso-stock-form"' not in home.text
    assert 'href="/avisos-stock"' in home.text
    page = c.get('/avisos-stock')
    assert page.status_code == 200
    assert 'id="aviso-stock-form"' in page.text


def test_logueado_no_necesita_email_y_usa_su_cuenta(api, monkeypatch):
    c, store, _ = api
    _sesion_cliente(c, monkeypatch)
    assert c.get('/api/avisos-stock/sesion').json() == {'autenticado': True}
    r = c.post('/api/avisos-stock', json={'busqueda': 'iphone 18', 'color': 'verde'})
    assert r.status_code == 200
    assert store.pendientes()[0]['email'] == 'cuenta@example.com'


def test_logueado_no_puede_cambiar_destinatario_desde_payload(api, monkeypatch):
    c, store, _ = api
    _sesion_cliente(c, monkeypatch)
    r = c.post('/api/avisos-stock', json={'busqueda': 'iphone 18', 'color': 'verde', 'email': 'otro@example.com'})
    assert r.status_code == 200
    assert store.pendientes()[0]['email'] == 'cuenta@example.com'


def test_invitado_debe_completar_email_sin_registro(api):
    c, store, _ = api
    assert c.get('/api/avisos-stock/sesion').json() == {'autenticado': False}
    assert c.post('/api/avisos-stock', json={'busqueda': 'iphone 18', 'color': 'verde'}).status_code == 422
    assert not store.listar()


def test_error_cuenta_no_cae_a_email_del_payload(api, monkeypatch):
    c, store, _ = api
    _sesion_cliente(c, monkeypatch)
    def falla():
        raise RuntimeError('DB temporalmente caída')
    monkeypatch.setattr(appmod, 'get_client', falla)
    r = c.post('/api/avisos-stock', json={'busqueda': 'iphone 18', 'color': 'verde', 'email': 'otro@example.com'})
    assert r.status_code == 503
    assert not store.listar()
