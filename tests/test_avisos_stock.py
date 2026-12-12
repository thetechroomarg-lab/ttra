from concurrent.futures import ThreadPoolExecutor
import httpx
import pytest
from web.avisos_stock import StockAlertStore, coincide, procesar_uno


def producto(nombre='iPhone 15 128GB', colores=None, **extra):
    return {'nombre': nombre, 'colores': ['Blue'] if colores is None else colores, 'usd': 600, **extra}


@pytest.mark.parametrize('busqueda,color,p,esperado', [
    ('iPhone 15', 'azul', producto(), True),
    ('iphone 15 128 gb', 'azul', producto(), True),
    ('iphone 15', 'azul', producto('iPhone 15 Pro 128GB'), False),
    ('iphone 15 pro', 'azul', producto('iPhone 15 Pro Max 128GB'), False),
    ('iphone 15', 'azul', producto('iPhone 16 128GB'), False),
    ('iphone 15 256GB', 'azul', producto(), False),
    ('iphone 15', 'rojo', producto(), False),
    ('iphone 15', 'azul', producto(colores=[]), False),
    ('iphone 15', 'cualquiera', producto(colores=[]), True),
    ('iphone 15', 'azul', producto('iPhone 15 128GB (Usado)'), False),
    ('iphone 15 usado', 'azul', producto('iPhone 15 128GB (Usado)'), True),
    ('iphone 15', 'azul', producto(stock=0), False),
    ('iphone 15', 'azul', producto(stock='sin stock'), False),
    ('iphone 15', 'azul', producto(usd=0), False),
    ('moto edge 50', 'azul', producto('Moto Edge 50', ['Forest Blue']), True),
    ('iphone 15', 'Deep Blue', producto(colores=['Blue']), False),
    ('iphone 15', 'Deep Blue', producto(colores=['Deep Blue']), True),
])
def test_coincidencias(busqueda, color, p, esperado):
    assert coincide(busqueda, color, p) == esperado


@pytest.fixture
def store(tmp_path):
    return StockAlertStore(tmp_path / 'avisos.sqlite3')


def test_registro_duplicado_y_persistencia(store):
    a = store.registrar('a@example.com', 'iPhone 15', 'azul', now=10)
    b = StockAlertStore(store.path).registrar('A@example.com', 'IPHONE 15', 'azul', now=11)
    assert a == b
    assert len(store.pendientes()) == 1


def test_envio_unico_concurrente_y_otra_actualizacion(store):
    store.registrar('a@example.com', 'iPhone 15', 'azul', now=10)
    enviados = []
    def sender(*args, **kwargs):
        enviados.append((args, kwargs))
        return 'mail-1'
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: procesar_uno(store, [producto()], sender, now=20), range(4)))
    procesar_uno(StockAlertStore(store.path), [producto()], sender, now=200)
    assert len(enviados) == 1
    assert not store.pendientes()
    row = store.listar()[0]
    assert row['estado'] == 'enviado'
    assert row['email_id'] == 'mail-1'
    assert '?producto=iPhone+15+128GB' in enviados[0][0][2]


def test_no_envia_sin_coincidencia(store):
    store.registrar('a@example.com', 'iPhone 15', 'rojo', now=10)
    assert procesar_uno(store, [producto()], lambda *a, **kw: pytest.fail('envió'), now=20) is False
    assert len(store.pendientes()) == 1


def test_timeout_reintenta_misma_clave_y_payload(store):
    store.registrar('a@example.com', 'iPhone 15', 'azul', now=10)
    calls = []
    def sender(*args, **kwargs):
        calls.append((args, kwargs))
        if len(calls) == 1:
            raise httpx.ReadTimeout('respuesta perdida')
        return 'mail-1'
    procesar_uno(store, [producto()], sender, now=20)
    procesar_uno(StockAlertStore(store.path), [producto('iPhone 15 256GB')], sender, now=200)
    assert len(calls) == 2
    assert calls[0] == calls[1]
    assert store.listar()[0]['estado'] == 'enviado'


def test_no_reintenta_fuera_de_ventana_idempotente(store):
    store.registrar('a@example.com', 'iPhone 15', 'azul', now=10)
    def falla(*a, **kw):
        raise httpx.ReadTimeout('timeout')
    procesar_uno(store, [producto()], falla, now=20)
    procesar_uno(store, [producto()], lambda *a, **kw: pytest.fail('duplicado posible'), now=20+24*3600)
    assert store.listar()[0]['estado'] == 'revision'


def test_reserva_sobrevive_reinicio_y_recupera_lease(store):
    store.registrar('a@example.com', 'iPhone 15', 'azul', now=10)
    claim = store.reservar([producto()], now=20)
    assert claim
    assert StockAlertStore(store.path).reservar([producto()], now=21) is None
    again = StockAlertStore(store.path).reservar([producto()], now=200)
    assert again['id'] == claim['id']
    assert again['payload'] == claim['payload']


@pytest.mark.parametrize('nombre', ['Funda iPhone 15', 'Cargador iPhone 15', 'iPhone 15 Plus 128GB', 'iPhone 15 Pro Max 256GB'])
def test_no_confunde_accesorios_ni_variantes(store, nombre):
    assert not coincide('iPhone 15', 'azul', producto(nombre))


def test_accesorios_solicitados_si_coinciden():
    assert coincide('Funda iPhone 15', 'azul', producto('Funda iPhone 15'))


def test_telefono_sin_cargador_sigue_siendo_telefono():
    assert coincide('Moto Edge 50 Fusion', 'azul', producto('MOTO EDGE 50 FUSION 5G 8GB 256GB s/cargador', ['Forest Blue']))


def test_color_compuesto_no_es_nombre_de_otro_producto():
    assert not coincide('iphone 15', 'azul', producto('iPhone 15', ['Forest Green']))


@pytest.mark.parametrize('busqueda,nombre', [
    ('Xiaomi Redmi Note 15 Pro', 'Xiaomi Redmi Note 15 Pro+ 256GB'),
    ('Xiaomi Redmi Note 15 Pro+', 'Xiaomi Redmi Note 15 Pro 256GB'),
    ('Samsung S25', 'Samsung S25 Edge 5G 12GB 256GB'),
    ('Moto Edge 50', 'Moto Edge 50 Fusion 256GB'),
])
def test_variantes_del_catalogo_no_son_intercambiables(busqueda, nombre):
    assert not coincide(busqueda, 'cualquiera', producto(nombre))


def test_plus_textual_equivale_al_simbolo():
    assert coincide('Xiaomi Redmi Note 15 Pro+', 'cualquiera', producto('Xiaomi Redmi Note 15 Pro Plus 256GB'))


@pytest.mark.parametrize('busqueda,color,p,expected', [
    ('Quiero recibir una notificación cuando llegue el iPhone de 256 GB color verde', 'verde', producto('iPhone 17 256GB', ['Sage']), True),
    ('Busco un iPhone de 256 gigas verde', 'cualquiera', producto('iPhone 17 256GB', ['Sage']), True),
    ('iPhone de 256 GB', 'verde', producto('iPhone 17 Pro 256GB', ['Green']), True),
    ('iPhone 15 de 256 GB', 'verde', producto('iPhone 17 256GB', ['Sage']), False),
    ('iPhone de 256 GB verde', 'verde', producto('iPhone 17 512GB', ['Sage']), False),
    ('iPhone de 256 GB verde', 'verde', producto('iPhone 17 256GB', ['White']), False),
    ('iPhone verde', 'azul', producto('iPhone 17 256GB', ['Sage', 'Blue']), False),
    ('iPhone verde salvia', 'verde', producto('iPhone 17 256GB', ['Sage']), True),
    ('iPhone verde salvia', 'verde', producto('iPhone 15 256GB', ['Green']), False),
    ('iPhone 17', 'salvia', producto('iPhone 17 256GB', ['Sage']), True),
    ('iPhone 17', 'verde', producto('iPhone 17 256GB', ['Sage']), True),
    ('Auricular Sage', 'verde', producto('Auricular Sage', ['Sage']), False),
    ('iPhone que no sea Pro', 'verde', producto('iPhone 17 Pro 256GB', ['Green']), False),
])
def test_busqueda_natural_y_colores_comerciales(busqueda, color, p, expected):
    assert coincide(busqueda, color, p) is expected


def test_mail_identifica_color_comercial_que_disparo_aviso(store):
    store.registrar('a@example.com', 'iPhone de 256 GB verde', 'verde', now=10)
    sent = []
    procesar_uno(store, [producto('iPhone 17 256GB', ['White', 'Sage'])], lambda *a, **kw: sent.append(a) or 'mail-1', now=20)
    assert len(sent) == 1
    assert 'Sage' in sent[0][2]
    assert 'verde' in sent[0][2]


def test_mejor_coincidencia_no_depende_del_orden():
    from web.avisos_stock import mejor_coincidencia
    base = producto('iPhone 17 256GB', ['Sage'])
    pro = producto('iPhone 17 Pro 256GB', ['Green'])
    for catalogo in ([pro, base], [base, pro]):
        assert mejor_coincidencia('iPhone 256GB verde', 'verde', catalogo) == base


def test_alias_ingles_verde_se_resuelve_tambien():
    assert coincide('iPhone 256GB green', 'cualquiera', producto('iPhone 17 256GB', ['Sage']))


def test_acabado_lavender_no_se_amplia_a_purple():
    assert not coincide('iphone 17 lavender', 'violeta', producto('iPhone 17 256GB', ['Purple']))
    assert coincide('iphone 17 lavanda', 'violeta', producto('iPhone 17 256GB', ['Lavender']))
